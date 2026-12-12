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

# Names the nodes to subscribe on, given the ones subscribed on. Raises a
# connection error or timeout when it cannot tell.
FindNodes = Callable[[frozenset[Address]], Awaitable[frozenset[Address]]]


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
            self._listener = self._listen_following(
                functools.partial(self._find_cluster_nodes, self.redis),
                functools.partial(redis_cluster.node_client, self.redis),
            )
        elif isinstance(pool := self.redis.connection_pool, SentinelConnectionPool):
            self._listener = self._listen_following(
                functools.partial(_find_master, pool),
                functools.partial(self._node_client, pool),
            )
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

    def _keyspace_only(self) -> bool:
        """Whether every pattern is one of keyspace notifications.

        Returns:
            True if all patterns are on keyspace notification channels.

        Raises:
            ValueError: If the patterns mix keyspace notifications and other channels.
        """
        keyspace = {
            pattern.startswith(KEYSPACE_CHANNEL_PREFIXES) for pattern in self._patterns
        }
        if len(keyspace) > 1:
            msg = (
                "A cluster subscription cannot mix keyspace notifications, which "
                "each node publishes, with other channels, which one node does."
            )
            raise ValueError(msg)
        return keyspace == {True}

    async def _find_cluster_nodes(
        self, cluster: RedisCluster, subscribed: frozenset[Address]
    ) -> frozenset[Address]:
        """Name the cluster nodes to subscribe on.

        Args:
            cluster: The cluster client.
            subscribed: The nodes subscribed on.

        Returns:
            Every primary for keyspace notifications; for other channels a
            node subscribed on while it is part of the cluster, else a random one.
        """
        keyspace_only = self._keyspace_only()
        topology = await redis_cluster.discover_topology(cluster, prefer=subscribed)
        if keyspace_only:
            return topology.primaries
        if subscribed and subscribed <= topology.nodes:
            return subscribed
        return frozenset({random.choice(sorted(topology.nodes))})

    async def _listen_following(
        self, find_nodes: FindNodes, node_client: Callable[[str, int], Redis]
    ) -> AsyncGenerator[dict[str, Any]]:
        """Subscribe on the nodes a topology names and follow them as it changes.

        Args:
            find_nodes: Names the nodes to subscribe on.
            node_client: Creates the client of a node from its host and port.

        Yields:
            The messages of patterns without a handler and the subscription changes.

        Raises:
            BaseException: The error of a node subscription other than a node failure.
        """
        loop = asyncio.get_running_loop()
        events: asyncio.Queue[dict[str, Any] | _NodeConfirmed | _NodeEnded] = (
            asyncio.Queue()
        )
        nodes: dict[Address, _NodeSubscription] = {}
        wanted: frozenset[Address] = frozenset()
        subscribed = False
        failures = 0
        next_check = loop.time()
        try:
            while True:
                # Whether a node subscription ended, so its messages may be lost.
                lapsed = False
                if (timeout := next_check - loop.time()) > 0:
                    try:
                        async with asyncio.timeout(timeout):
                            event = await events.get()
                    except TimeoutError:
                        continue
                    if not isinstance(event, (_NodeConfirmed, _NodeEnded)):
                        yield event
                        continue
                    node = nodes.get(event.address)
                    if node is None or node.task is not event.task:
                        # From a subscription already stopped.
                        continue
                    if isinstance(event, _NodeConfirmed):
                        node.confirmed = True
                    else:
                        del nodes[node.address]
                        error = None if node.task.cancelled() else node.task.exception()
                        if error is not None and not _is_node_failure(error):
                            raise error
                        lapsed = True
                        failures += 1
                        if failures == 1:
                            logger.warning(
                                f"Redis pub/sub lost its node {_describe([node.address])} and subscribes again: {error!r}"
                            )
                        next_check = min(
                            next_check, loop.time() + _resubscribe_delay(failures)
                        )
                else:
                    next_check = loop.time() + TOPOLOGY_CHECK_INTERVAL
                    try:
                        # For Sentinel, this also points the client's own
                        # connections at a new master.
                        found = await find_nodes(frozenset(nodes))
                    except (RedisConnectionError, RedisTimeoutError) as err:
                        # Without an answer, the subscriptions stay where they
                        # are: the nodes may well be fine.
                        if not nodes:
                            failures += 1
                            if failures == 1:
                                logger.warning(
                                    f"Redis pub/sub found no node to subscribe on and retries until it does: {err!r}"
                                )
                            next_check = loop.time() + _resubscribe_delay(failures)
                        continue
                    moved = wanted and found != wanted
                    wanted = found
                    if stopped := [
                        address for address in nodes if address not in wanted
                    ]:
                        # A subscription that ended before it was stopped lapsed
                        # even though its node is no longer wanted.
                        lapsed = any(nodes[address].task.done() for address in stopped)
                        for address in stopped:
                            await nodes.pop(address).stop()
                        # What the stopped nodes sent while the topology was
                        # asked happened before the subscription lapsed.
                        changes = []
                        while not events.empty():
                            event = events.get_nowait()
                            if isinstance(event, (_NodeConfirmed, _NodeEnded)):
                                changes.append(event)
                            else:
                                yield event
                        for event in changes:
                            events.put_nowait(event)
                    for address in sorted(wanted - nodes.keys()):
                        host, port = address
                        task = asyncio.create_task(
                            self._subscribe_node(
                                node_client(host, port), address, events
                            ),
                            name=f"reflex_redis_pubsub|{host}:{port}",
                        )
                        task.add_done_callback(
                            functools.partial(_put_ended, events, address)
                        )
                        nodes[address] = _NodeSubscription(address, task)
                    if moved:
                        logger.info(f"Redis pub/sub moves to {_describe(wanted)}")
                if subscribed and (lapsed or not _covers(nodes, wanted)):
                    subscribed = False
                    yield _subscription_change(PUNSUBSCRIBE)
                # Not only on a confirmation: a lapsed node may leave instead.
                if not subscribed and _covers(nodes, wanted):
                    subscribed = True
                    if failures:
                        logger.info(
                            f"Redis pub/sub subscribed again on {_describe(wanted)}"
                        )
                        failures = 0
                    yield _subscription_change(PSUBSCRIBE)
        finally:
            await asyncio.gather(*(node.stop() for node in nodes.values()))


async def _find_master(
    pool: SentinelConnectionPool, _subscribed: frozenset[Address]
) -> frozenset[Address]:
    """Name the master the Sentinels name.

    Args:
        pool: The Sentinel client's connection pool.
        _subscribed: The nodes subscribed on.

    Returns:
        The master's address.
    """
    return frozenset({await pool.get_master_address()})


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
