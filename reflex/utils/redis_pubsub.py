"""Redis pub/sub subscriptions that follow the master through a Sentinel failover."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import functools
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Any, Self, TypedDict

from redis.asyncio import Redis
from redis.asyncio.connection import Connection, ConnectionPool, SSLConnection
from redis.asyncio.retry import Retry
from redis.asyncio.sentinel import SentinelConnectionPool
from redis.backoff import NoBackoff
from redis.exceptions import AuthenticationError, AuthorizationError, ResponseError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from reflex_base.environment import environment

logger = logging.getLogger(__name__)

NOTIFY_KEYSPACE_EVENTS = (
    "K"  # Enable keyspace notifications (target a particular key)
    "$"  # For String commands (like setting keys)
    "s"  # For Set commands (SADD, SREM, etc)
    "g"  # For generic commands (DEL, EXPIRE, etc)
    "x"  # For expired events
    "e"  # For evicted events (i.e. maxmemory exceeded)
)

# The types of the messages listen() yields that subscribers act on.
PMESSAGE = "pmessage"
PSUBSCRIBE = "psubscribe"
PUNSUBSCRIBE = "punsubscribe"

# How often a subscription asks the Sentinels for the master. A subscription on
# a master that went silent receives nothing, without its connection failing.
TOPOLOGY_CHECK_INTERVAL = 1.0

# The first and the longest pause before subscribing again after a node failed.
RESUBSCRIBE_DELAY_MIN = 0.05
RESUBSCRIBE_DELAY_MAX = 1.0


class RedisPubSubMessage(TypedDict):
    """A Redis Pub/Sub message."""

    type: str
    pattern: bytes | None
    channel: bytes
    data: bytes | int


PubSubHandler = Callable[[RedisPubSubMessage], Awaitable[None]]


async def enable_keyspace_notifications(
    redis: Redis, events: str = NOTIFY_KEYSPACE_EVENTS
) -> None:
    """Enable keyspace notifications for the redis server.

    Args:
        redis: The redis client to configure.
        events: The keyspace notification flags to set.

    Raises:
        ResponseError: when the keyspace config cannot be set.
    """
    try:
        await redis.config_set("notify-keyspace-events", events)
    except ResponseError:
        # Some redis servers only allow out-of-band configuration, so ignore errors here.
        if not environment.REFLEX_IGNORE_REDIS_CONFIG_ERROR.get():
            raise


def _is_node_failure(error: BaseException) -> bool:
    """Whether an error means that the node is gone, rather than a fault to report.

    Args:
        error: The error a node subscription failed with.

    Returns:
        True for a connection error or timeout other than refused credentials.
    """
    return isinstance(
        error, (RedisConnectionError, RedisTimeoutError, OSError)
    ) and not isinstance(error, (AuthenticationError, AuthorizationError))


@dataclasses.dataclass(frozen=True, slots=True)
class _NodeConfirmed:
    """A node confirmed all patterns of the subscription."""

    task: asyncio.Task[None]


@dataclasses.dataclass(frozen=True, slots=True)
class _NodeEnded:
    """A node subscription ended."""

    task: asyncio.Task[None]


@dataclasses.dataclass(eq=False)
class _NodeSubscription:
    """The subscription on one node, run by a task of its own."""

    address: tuple[str, int]
    task: asyncio.Task[None]

    async def stop(self) -> None:
        """Cancel the subscription and wait for it to end."""
        self.task.cancel()
        # Unlike awaiting the task, this neither raises its error nor swallows
        # a cancellation of the task that stops it.
        await asyncio.wait({self.task})


@dataclasses.dataclass(eq=False)
class TopologyPubSub:
    """A pattern subscription on the node that publishes what it subscribes to.

    With a single server it is the client's own pub/sub. With the master of a
    Sentinel deployment it subscribes on the master the Sentinels name, and
    on the new master after a failover. It then retries until a master is
    reachable again instead of raising its connection errors.

    ``listen()`` yields a ``psubscribe`` message each time the subscription
    takes effect, and a ``punsubscribe`` message when it stopped receiving
    messages and subscribes again.
    """

    redis: Redis

    # The keyspace notification flags to set on the node each time before it
    # subscribes there, as a restarted server or promoted replica may lack them.
    keyspace_events: str | None = None

    # The subscribed patterns and their handlers.
    _patterns: dict[str, PubSubHandler | None] = dataclasses.field(
        default_factory=dict, init=False
    )
    _listener: AsyncGenerator[dict[str, Any]] | None = dataclasses.field(
        default=None, init=False
    )

    async def __aenter__(self) -> Self:
        """Enter the subscription.

        Returns:
            The subscription.
        """
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        """Close the subscription.

        Args:
            exc_info: The exception raised in the block, if any.
        """
        await self.aclose()

    async def psubscribe(self, *patterns: str, **handlers: PubSubHandler) -> None:
        """Subscribe to channel patterns, which takes effect once listening.

        Args:
            patterns: Patterns whose messages ``listen()`` yields.
            handlers: Patterns mapped to the handler that receives their messages.
        """
        self._patterns.update(dict.fromkeys(patterns))
        self._patterns.update(handlers)

    def listen(self) -> AsyncGenerator[dict[str, Any]]:
        """Subscribe and listen for messages.

        Returns:
            The messages of patterns without a handler, and the subscription changes.
        """
        if isinstance(self.redis.connection_pool, SentinelConnectionPool):
            self._listener = self._listen_following(self.redis.connection_pool)
        else:
            self._listener = self._subscribe(self.redis)
        return self._listener

    async def aclose(self) -> None:
        """Unsubscribe and close the connections."""
        if self._listener is not None:
            await self._listener.aclose()
            self._listener = None

    async def _subscribe(self, client: Redis) -> AsyncGenerator[dict[str, Any]]:
        """Subscribe on the client's server and listen until an error.

        Args:
            client: The client of the server.

        Yields:
            The messages of patterns without a handler and the confirmations.
        """
        if self.keyspace_events is not None:
            await enable_keyspace_notifications(client, self.keyspace_events)
        handlers = {
            pattern: handler
            for pattern, handler in self._patterns.items()
            if handler is not None
        }
        patterns = [pattern for pattern in self._patterns if pattern not in handlers]
        async with client.pubsub() as pubsub:
            await pubsub.psubscribe(*patterns, **handlers)  # pyright: ignore[reportArgumentType]
            async for message in pubsub.listen():
                yield message

    def _node_client(self, pool: SentinelConnectionPool, host: str, port: int) -> Redis:
        """Create a client for one node with the options of the Sentinel client.

        It does not retry: its subscription fails when the node does, and is
        then made again on the node the Sentinels name.

        Args:
            pool: The Sentinel client's connection pool.
            host: The node's host.
            port: The node's port.

        Returns:
            The client.
        """
        kwargs = {
            name: value
            for name, value in pool.connection_kwargs.items()
            if name != "connection_pool"
        }
        connection_class = (
            SSLConnection
            if issubclass(pool.connection_class, SSLConnection)
            else Connection
        )
        return Redis.from_pool(
            ConnectionPool(
                connection_class=connection_class,
                **{
                    **kwargs,
                    "host": host,
                    "port": port,
                    "retry": Retry(NoBackoff(), 0),
                },
            )
        )

    async def _subscribe_node(
        self,
        client: Redis,
        events: asyncio.Queue[dict[str, Any] | _NodeConfirmed | _NodeEnded],
    ) -> None:
        """Subscribe on one node and pass on what it sends until it fails.

        Args:
            client: The node's client, which this closes.
            events: The queue to put the messages and the confirmation in.
        """
        task = asyncio.current_task()
        assert task is not None
        try:
            async with contextlib.aclosing(self._subscribe(client)) as messages:
                async for message in messages:
                    if message["type"] != PSUBSCRIBE:
                        events.put_nowait(message)
                    elif message["data"] == len(self._patterns):
                        # Each pattern is confirmed with the number subscribed so far.
                        events.put_nowait(_NodeConfirmed(task))
        finally:
            await client.aclose()

    async def _listen_following(
        self, pool: SentinelConnectionPool
    ) -> AsyncGenerator[dict[str, Any]]:
        """Subscribe on the master the Sentinels name and follow it to a new one.

        Args:
            pool: The Sentinel client's connection pool.

        Yields:
            The messages of patterns without a handler and the subscription changes.

        Raises:
            BaseException: The error of a node subscription other than a node failure.
        """
        nodes = _NodeSet()
        try:
            while True:
                if nodes.failures and nodes.node is None:
                    await asyncio.sleep(_resubscribe_delay(nodes.failures))
                try:
                    address = await pool.get_master_address()
                except (RedisConnectionError, RedisTimeoutError) as err:
                    # Keep listening while discovery is down. The master may be fine.
                    if nodes.node is None:
                        nodes.failed("found no master", err)
                        continue
                else:
                    if nodes.node is not None and nodes.node.address != address:
                        async for message in nodes.leave():
                            yield message
                        logger.info(
                            f"Redis pub/sub moves to the master {address[0]}:{address[1]}"
                        )
                    if nodes.node is None:
                        nodes.start(self, pool, address)
                async for message in nodes.messages():
                    yield message
        finally:
            if nodes.node is not None:
                await nodes.node.stop()


@dataclasses.dataclass(slots=True)
class _NodeSet:
    """Own the active subscription and its queue across master changes."""

    events: asyncio.Queue[dict[str, Any] | _NodeConfirmed | _NodeEnded] = (
        dataclasses.field(default_factory=asyncio.Queue)
    )
    node: _NodeSubscription | None = None
    subscribed: bool = False
    failures: int = 0

    def start(
        self,
        owner: TopologyPubSub,
        pool: SentinelConnectionPool,
        address: tuple[str, int],
    ) -> None:
        """Listen on the newly discovered master.

        Args:
            owner: The subscription whose patterns to follow.
            pool: The Sentinel pool.
            address: The master's host and port.
        """
        host, port = address
        task = asyncio.create_task(
            owner._subscribe_node(owner._node_client(pool, host, port), self.events),
            name=f"reflex_redis_pubsub|{host}:{port}",
        )
        task.add_done_callback(functools.partial(_put_ended, self.events))
        self.node = _NodeSubscription(address, task)

    async def leave(self) -> AsyncGenerator[dict[str, Any]]:
        """Stop the previous subscription before moving to a new master.

        Yields:
            Messages received during discovery, then any subscription lapse.
        """
        if self.node is None:
            return
        await self.node.stop()
        self.node = None
        while not self.events.empty():
            event = self.events.get_nowait()
            if isinstance(event, dict):
                yield event
        if self.subscribed:
            self.subscribed = False
            yield _subscription_change(PUNSUBSCRIBE)

    def failed(self, reason: str, error: BaseException | None) -> None:
        """Log the first failure of each outage.

        Args:
            reason: The failed operation.
            error: The node's error, if any.
        """
        self.failures += 1
        if self.failures == 1:
            logger.warning(
                f"Redis pub/sub {reason} and retries until it succeeds: {error!r}"
            )

    async def messages(self) -> AsyncGenerator[dict[str, Any]]:
        """Drain the current subscription until failure or the next topology check.

        Yields:
            Received messages and subscription changes.

        Raises:
            BaseException: A subscription error unrelated to node availability.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + TOPOLOGY_CHECK_INTERVAL
        # A nonempty queue never suspends, so also check the clock explicitly.
        while loop.time() < deadline:
            try:
                async with asyncio.timeout_at(deadline):
                    event = await self.events.get()
            except TimeoutError:
                return
            if isinstance(event, dict):
                yield event
                continue
            if self.node is None or event.task is not self.node.task:
                continue
            if isinstance(event, _NodeConfirmed):
                self.subscribed = True
                if self.failures:
                    logger.info(
                        f"Redis pub/sub subscribed again on {self.node.address[0]}:{self.node.address[1]}"
                    )
                    self.failures = 0
                yield _subscription_change(PSUBSCRIBE)
                continue
            error = None if event.task.cancelled() else event.task.exception()
            self.node = None
            if error is not None and not _is_node_failure(error):
                raise error
            if self.subscribed:
                self.subscribed = False
                yield _subscription_change(PUNSUBSCRIBE)
            self.failed("lost its node", error)
            return


def _resubscribe_delay(failures: int) -> float:
    """The pause before subscribing again after successive failures.

    Args:
        failures: The number of failures in a row.

    Returns:
        The pause in seconds.
    """
    # The pause reaches its cap long before 2 ** 30, while an unbounded power
    # overflows a float after about a thousand failures.
    return min(
        RESUBSCRIBE_DELAY_MIN * 2 ** min(failures - 1, 30), RESUBSCRIBE_DELAY_MAX
    )


def _put_ended(
    events: asyncio.Queue[dict[str, Any] | _NodeConfirmed | _NodeEnded],
    task: asyncio.Task[None],
) -> None:
    """Report the end of a node subscription to its listener.

    Args:
        events: The listener's queue.
        task: The ended subscription task.
    """
    events.put_nowait(_NodeEnded(task))


def _subscription_change(kind: str) -> dict[str, Any]:
    """Build the message announcing that a subscription took effect or lapsed.

    Args:
        kind: PSUBSCRIBE or PUNSUBSCRIBE.

    Returns:
        The message.
    """
    return {"type": kind, "pattern": None, "channel": b"", "data": 0}


def pubsub(redis: Redis, keyspace_events: str | None = None) -> TopologyPubSub:
    """Create a pattern subscription that follows the master of a client.

    Args:
        redis: The client.
        keyspace_events: The keyspace notification flags to set on the node
            subscribed on, or None to leave its configuration alone.

    Returns:
        The subscription.
    """
    return TopologyPubSub(redis, keyspace_events)
