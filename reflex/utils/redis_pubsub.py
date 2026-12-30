"""Redis pub/sub subscriptions that follow the nodes of a Sentinel or Cluster deployment."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import functools
import logging
import random
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterable
from typing import Any, Self, TypedDict

from redis.asyncio import Redis, RedisCluster
from redis.asyncio.connection import Connection, ConnectionPool, SSLConnection
from redis.asyncio.retry import Retry
from redis.asyncio.sentinel import SentinelConnectionPool
from redis.backoff import NoBackoff
from redis.exceptions import AuthenticationError, AuthorizationError, ResponseError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from reflex_base.environment import environment

from reflex.utils import redis_cluster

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

# How often a subscription asks the Sentinels for the master, or a cluster for
# its nodes. A subscription on a master that went silent receives nothing,
# without its connection failing.
TOPOLOGY_CHECK_INTERVAL = 1.0

# The channels a node publishes its keyspace notifications on. A cluster node
# only notifies of its own keys, while it forwards other published messages to
# every node.
KEYSPACE_CHANNEL_PREFIXES = ("__keyspace@", "__keyevent@")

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

Address = tuple[str, int]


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


def _node_error(task: asyncio.Task[None]) -> BaseException | None:
    """Get the node failure an ended subscription task failed with.

    Args:
        task: The ended task.

    Returns:
        The node failure, or None if the task was cancelled or ended without one.

    Raises:
        BaseException: The task's error if it is unrelated to node availability.
    """
    error = None if task.cancelled() else task.exception()
    if error is not None and not _is_node_failure(error):
        raise error
    return error


@dataclasses.dataclass(frozen=True, slots=True)
class _NodeConfirmed:
    """A node confirmed all patterns of the subscription."""

    address: Address
    task: asyncio.Task[None]


@dataclasses.dataclass(frozen=True, slots=True)
class _NodeEnded:
    """A node subscription ended."""

    address: Address
    task: asyncio.Task[None]


@dataclasses.dataclass(eq=False)
class _NodeSubscription:
    """The subscription on one node, run by a task of its own."""

    address: Address
    task: asyncio.Task[None]
    # Whether the node confirmed all patterns.
    confirmed: bool = False

    async def stop(self) -> None:
        """Cancel the subscription and wait for it to end."""
        self.task.cancel()
        # Unlike awaiting the task, this neither raises its error nor swallows
        # a cancellation of the task that stops it.
        await asyncio.wait({self.task})


@dataclasses.dataclass(eq=False)
class TopologyPubSub:
    """A pattern subscription on the nodes that publish what it subscribes to.

    With a single server it is the client's own pub/sub. With the master of a
    Sentinel deployment it subscribes on the master the Sentinels name, and
    on the new master after a failover. With a cluster, it subscribes to
    keyspace notifications on every primary, as each publishes those of its
    own keys only, and to other channels on one node, as the cluster forwards
    published messages to every node; it follows failovers and nodes joining
    or leaving. It then retries until the nodes are reachable again instead of
    raising their connection errors.

    ``listen()`` yields a ``psubscribe`` message each time the subscription
    takes effect on every node it needs, and a ``punsubscribe`` message when
    it stopped receiving messages from one of them and subscribes again.
    """

    redis: Redis | RedisCluster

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
        if isinstance(self.redis, RedisCluster):
            topology = _Cluster(self.redis, self._patterns)
        elif isinstance(pool := self.redis.connection_pool, SentinelConnectionPool):
            topology = _Sentinel(pool)
        else:
            self._listener = self._subscribe(self.redis)
            return self._listener
        self._listener = self._listen_following(topology)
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

    async def _subscribe_node(
        self,
        client: Redis,
        address: Address,
        events: asyncio.Queue[dict[str, Any] | _NodeConfirmed | _NodeEnded],
    ) -> None:
        """Subscribe on one node and pass on what it sends until it fails.

        Args:
            client: The node's client, which this closes.
            address: The node's host and port.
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
                        events.put_nowait(_NodeConfirmed(address, task))
        finally:
            await client.aclose()

    async def _listen_following(
        self, topology: _Cluster | _Sentinel
    ) -> AsyncGenerator[dict[str, Any]]:
        """Follow subscription changes and forward messages between checks.

        Args:
            topology: The source of target addresses and clients.

        Yields:
            Messages from the active subscriptions and coverage changes.
        """
        active = _NodeSet(self, topology)
        loop = asyncio.get_running_loop()
        try:
            while True:
                if (timeout := active.next_check - loop.time()) > 0:
                    try:
                        async with asyncio.timeout(timeout):
                            event = await active.events.get()
                    except TimeoutError:
                        continue
                    if isinstance(event, dict):
                        yield event
                        continue
                    lapsed = active.handle(event)
                else:
                    if not await active.discover():
                        continue
                    stopped, lapsed = await active.stop_departed()
                    # Forward messages queued during discovery before reporting a lapse.
                    if stopped:
                        for message in active.drain():
                            yield message
                    active.start_missing()
                for message in active.coverage_changes(lapsed):
                    yield message
        finally:
            await asyncio.gather(*(node.stop() for node in active.nodes.values()))


@dataclasses.dataclass(slots=True)
class _Sentinel:
    """Discover the current master and connect with the Sentinel pool's options."""

    pool: SentinelConnectionPool

    async def find_nodes(self, _subscribed: frozenset[Address]) -> frozenset[Address]:
        """Look up the master independently of the existing subscription.

        Args:
            _subscribed: The nodes previously subscribed to.

        Returns:
            The current master's address.
        """
        return frozenset({await self.pool.get_master_address()})

    def node_client(self, host: str, port: int) -> Redis:
        """Create a client for one node with the options of the Sentinel client.

        It does not retry: its subscription fails when the node does, and is
        then made again on the node the Sentinels name.

        Args:
            host: The node's host.
            port: The node's port.

        Returns:
            The client.
        """
        kwargs = {
            name: value
            for name, value in self.pool.connection_kwargs.items()
            if name != "connection_pool"
        }
        connection_class = (
            SSLConnection
            if issubclass(self.pool.connection_class, SSLConnection)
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


@dataclasses.dataclass(slots=True)
class _Cluster:
    """Choose cluster nodes according to the subscribed patterns."""

    client: RedisCluster
    patterns: dict[str, PubSubHandler | None]

    def node_client(self, host: str, port: int) -> Redis:
        """Connect to one cluster node.

        Args:
            host: The node's host.
            port: The node's port.

        Returns:
            The subscription client.
        """
        return redis_cluster.node_client(self.client, host, port)

    def _keyspace_only(self) -> bool:
        """Whether every pattern is one of keyspace notifications.

        Returns:
            True if all patterns are on keyspace notification channels.

        Raises:
            ValueError: If the patterns mix keyspace notifications and other channels.
        """
        keyspace = {
            pattern.startswith(KEYSPACE_CHANNEL_PREFIXES) for pattern in self.patterns
        }
        if len(keyspace) > 1:
            msg = (
                "A cluster subscription cannot mix keyspace notifications, which "
                "each node publishes, with other channels, which one node does."
            )
            raise ValueError(msg)
        return keyspace == {True}

    async def find_nodes(self, subscribed: frozenset[Address]) -> frozenset[Address]:
        """Name the cluster nodes to subscribe on.

        Args:
            subscribed: The nodes subscribed on.

        Returns:
            Every primary for keyspace notifications; for other channels a
            node subscribed on while it is part of the cluster, else a random one.
        """
        keyspace_only = self._keyspace_only()
        topology = await redis_cluster.discover_topology(self.client, prefer=subscribed)
        if keyspace_only:
            return topology.primaries
        if subscribed and subscribed <= topology.nodes:
            return subscribed
        return frozenset({random.choice(sorted(topology.nodes))})


@dataclasses.dataclass(slots=True)
class _NodeSet:
    """Track subscription tasks, coverage and retry deadlines for one listener."""

    owner: TopologyPubSub
    topology: _Cluster | _Sentinel
    events: asyncio.Queue[dict[str, Any] | _NodeConfirmed | _NodeEnded] = (
        dataclasses.field(default_factory=asyncio.Queue)
    )
    nodes: dict[Address, _NodeSubscription] = dataclasses.field(default_factory=dict)
    wanted: frozenset[Address] = frozenset()
    subscribed: bool = False
    failures: int = 0
    next_check: float = 0

    def retry(self, reason: str) -> None:
        """Schedule another topology check after a node failure.

        The first failure in a row is info: a node that leaves, as in a rolling
        restart or a failover, ends the subscription on it, and the next check
        subscribes on the node that took over. A second one is a warning.

        Args:
            reason: What failed.
        """
        self.failures += 1
        if self.failures <= 2:
            logger.log(logging.INFO if self.failures == 1 else logging.WARNING, reason)
        self.next_check = min(
            self.next_check,
            asyncio.get_running_loop().time() + _resubscribe_delay(self.failures),
        )

    def handle(self, event: _NodeConfirmed | _NodeEnded) -> bool:
        """Update the state of one subscription.

        Args:
            event: Confirmation or termination from a node task.

        Returns:
            True if an active subscription lapsed.

        Raises:
            BaseException: A task error unrelated to node availability.
        """
        node = self.nodes.get(event.address)
        if node is None or event.task is not node.task:
            return False
        if isinstance(event, _NodeConfirmed):
            node.confirmed = True
            return False
        del self.nodes[node.address]
        error = _node_error(node.task)
        self.retry(
            f"Redis pub/sub lost its node {_describe([node.address])} and subscribes again: {error!r}"
        )
        return True

    def schedule_check(self) -> None:
        """Schedule the next topology check an interval after the one that just ended.

        A check waiting for a node that does not answer can outlast the
        interval; counting from its end, not its start, still leaves the events
        queued meanwhile an interval to be handled in.
        """
        self.next_check = asyncio.get_running_loop().time() + TOPOLOGY_CHECK_INTERVAL

    async def discover(self) -> bool:
        """Update wanted nodes, retaining existing subscriptions on failure.

        Returns:
            True if discovery succeeded.
        """
        try:
            found = await self.topology.find_nodes(frozenset(self.nodes))
        except (RedisConnectionError, RedisTimeoutError) as err:
            self.schedule_check()
            if not self.nodes:
                self.retry(
                    f"Redis pub/sub found no node to subscribe on and retries until it does: {err!r}"
                )
            return False
        self.schedule_check()
        if self.wanted and found != self.wanted:
            logger.info(f"Redis pub/sub moves to {_describe(found)}")
        self.wanted = found
        return True

    async def stop_departed(self) -> tuple[bool, bool]:
        """Stop obsolete tasks.

        Returns:
            Whether any nodes departed and whether a departed task already failed.

        Raises:
            BaseException: A departed task's error unrelated to node availability,
                which its end event would have raised but no longer will.
        """
        departed = self.nodes.keys() - self.wanted
        ended = [
            self.nodes[address].task
            for address in departed
            if self.nodes[address].task.done()
        ]
        for task in ended:
            _node_error(task)
        lapsed = bool(ended)
        for address in departed:
            await self.nodes.pop(address).stop()
        return bool(departed), lapsed

    def drain(self) -> Iterable[dict[str, Any]]:
        """Drain messages while retaining task notifications in order.

        Yields:
            Messages sent before the membership change.
        """
        changes = []
        while not self.events.empty():
            event = self.events.get_nowait()
            if isinstance(event, dict):
                yield event
            else:
                changes.append(event)
        for change in changes:
            self.events.put_nowait(change)

    def start_missing(self) -> None:
        """Subscribe to each newly required node."""
        for address in sorted(self.wanted - self.nodes.keys()):
            host, port = address
            task = asyncio.create_task(
                self.owner._subscribe_node(
                    self.topology.node_client(host, port), address, self.events
                ),
                name=f"reflex_redis_pubsub|{host}:{port}",
            )
            task.add_done_callback(functools.partial(_put_ended, self.events, address))
            self.nodes[address] = _NodeSubscription(address, task)

    def coverage_changes(self, lapsed: bool) -> Iterable[dict[str, Any]]:
        """Report subscription changes across all wanted nodes.

        Args:
            lapsed: Whether a subscription ended unexpectedly.

        Yields:
            Changes in coverage across all subscribed patterns.
        """
        covered = _covers(self.nodes, self.wanted)
        if self.subscribed and (lapsed or not covered):
            self.subscribed = False
            yield _subscription_change(PUNSUBSCRIBE)
        if not self.subscribed and covered:
            self.subscribed = True
            if self.failures:
                logger.info(
                    f"Redis pub/sub subscribed again on {_describe(self.wanted)}"
                )
                self.failures = 0
            yield _subscription_change(PSUBSCRIBE)


def _covers(
    nodes: dict[Address, _NodeSubscription], wanted: frozenset[Address]
) -> bool:
    """Whether every wanted node confirmed its subscription.

    Args:
        nodes: The node subscriptions.
        wanted: The nodes to subscribe on.

    Returns:
        True if there are wanted nodes and all of them are subscribed.
    """
    return bool(wanted) and all(
        (node := nodes.get(address)) is not None and node.confirmed
        for address in wanted
    )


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


def _describe(addresses: Iterable[Address]) -> str:
    """List node addresses for a log message.

    Args:
        addresses: The addresses.

    Returns:
        The addresses as host:port, separated by commas.
    """
    return ", ".join(f"{host}:{port}" for host, port in sorted(addresses))


def _put_ended(
    events: asyncio.Queue[dict[str, Any] | _NodeConfirmed | _NodeEnded],
    address: Address,
    task: asyncio.Task[None],
) -> None:
    """Report the end of a node subscription to its listener.

    Args:
        events: The listener's queue.
        address: The node's host and port.
        task: The ended subscription task.
    """
    events.put_nowait(_NodeEnded(address, task))


def _subscription_change(kind: str) -> dict[str, Any]:
    """Build the message announcing that a subscription took effect or lapsed.

    Args:
        kind: PSUBSCRIBE or PUNSUBSCRIBE.

    Returns:
        The message.
    """
    return {"type": kind, "pattern": None, "channel": b"", "data": 0}


def pubsub(
    redis: Redis | RedisCluster, keyspace_events: str | None = None
) -> TopologyPubSub:
    """Create a pattern subscription that follows the nodes of a client.

    Args:
        redis: The client.
        keyspace_events: The keyspace notification flags to set on the nodes
            subscribed on, or None to leave their configuration alone.

    Returns:
        The subscription.
    """
    return TopologyPubSub(redis, keyspace_events)
