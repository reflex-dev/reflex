"""Redis clients for a Redis Cluster or Valkey Cluster."""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import dataclasses
import functools
import ipaddress
import itertools
import logging
import random
import weakref
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import unquote, urlsplit

import redis
from redis._parsers import AsyncCommandsParser
from redis.asyncio import Connection, ConnectionPool, Redis
from redis.asyncio.cluster import (
    ClusterNode,
    ClusterPipeline,
    NodesManager,
    RedisCluster,
)
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.cluster import ClusterNode as SyncClusterNode
from redis.cluster import RedisCluster as SyncRedisCluster
from redis.connection import parse_url
from redis.crc import REDIS_CLUSTER_HASH_SLOTS
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import RedisClusterException, RedisError
from redis.utils import str_if_bytes

from reflex.utils.redis_client import _parse_host, _split_host_list

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable

logger = logging.getLogger(__name__)

CLUSTER_SCHEMES = ("redis+cluster", "rediss+cluster")

DEFAULT_CLUSTER_PORT = 6379

# How long a node may take to describe the cluster, or to answer whether it is
# alive, before the next one is asked. Without a limit, a node that hangs would
# hold every topology check.
TOPOLOGY_QUERY_TIMEOUT = 1.0

# How often a client in use checks that the nodes its commands wait on are
# still primaries. A topology query through a host name that is still
# unanswered at the next check is given up.
PRIMARY_CHECK_INTERVAL = 1.0

# How long a node may take to accept a connection, unless the URL sets
# socket_connect_timeout. Without a limit, connecting to an address that
# vanished, such as that of a replaced pod, waits until the operating system
# gives up, minutes later, while the client's discovery of the cluster waits
# with it. Each retry of a command that waits on such an address waits as long.
DEFAULT_CLUSTER_CONNECT_TIMEOUT = 2.0

# redis-py's asynchronous cluster client fails a command beyond 100 connections
# to a node by default (redis-py 7 and later). Unlike the blocking pools of the
# other clients Reflex builds, it cannot wait for a free connection.
_UNBOUNDED_CONNECTIONS = 2**31

# redis-py 8.2.1 and later ask the nodes they know when no startup node answers.
_REDIS_ASKS_KNOWN_NODES = hasattr(NodesManager, "_current_topology_nodes")

# redis-py 8.2.1 and later check an idle connection before reusing it. Earlier
# versions reuse a connection that a node a rolling restart replaced has closed,
# so a client that idled through the restart fails its next command.
_REDIS_FOLLOWS_DEPARTED_NODES = hasattr(ClusterNode, "_prepare_acquired_connection")

# redis-py 8.2 and later wait for the retry's backoff between the attempts of a
# command. Earlier versions retry it at once after a connection error.
_REDIS_WAITS_BETWEEN_ATTEMPTS = hasattr(RedisCluster, "_retry_backoff_delay")

# redis-py 8.2 and later fetch the command table once instead of at every refresh.
_REDIS_FETCHES_COMMANDS_ONCE = hasattr(RedisCluster, "_refresh_topology")

_CLUSTER_URL_EXAMPLE = "redis+cluster://node-0:6379,node-1:6379,node-2:6379"

Address = tuple[str, int]


@dataclasses.dataclass(slots=True)
class _CommandRetries:
    """The retries a command has left, and its failed attempts so far."""

    left: int
    failures: int = 0


# The retries of the command that runs in this context, where _RedisCluster
# waits between its attempts itself.
_command_retries: contextvars.ContextVar[_CommandRetries | None] = (
    contextvars.ContextVar("_command_retries", default=None)
)


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class ClusterUrl:
    """A parsed redis+cluster:// or rediss+cluster:// URL."""

    # The nodes to discover the cluster from, as (host, port) pairs.
    nodes: list[Address]

    # Connection options for every node, read the way redis-py reads a redis:// URL.
    connection_kwargs: dict[str, Any]


def parse_cluster_url(url: str) -> ClusterUrl:
    """Parse a cluster URL.

    The format is
    ``redis+cluster://[[username][:password]@]host[:port][,host[:port]...][/0][?option=value...]``,
    or ``rediss+cluster://`` for TLS. Any of the hosts is enough to discover
    the cluster; listing several lets the client start while one is down. The
    credentials and the options apply to every node, with the meaning they
    have in a redis:// URL.

    Args:
        url: The URL.

    Returns:
        The nodes and the connection options.

    Raises:
        ValueError: If the URL is not a valid cluster URL.
    """
    scheme, _, rest = url.partition("://")
    if scheme not in CLUSTER_SCHEMES:
        msg = f"REFLEX_REDIS_URL must start with {' or '.join(f'{s}://' for s in CLUSTER_SCHEMES)}."
        raise ValueError(msg)
    tls = scheme == "rediss+cluster"
    userinfo, hosts, remainder = _split_host_list(rest)
    if not hosts:
        msg = f"REFLEX_REDIS_URL must name at least one cluster node, e.g. {_CLUSTER_URL_EXAMPLE}."
        raise ValueError(msg)
    nodes = [
        _parse_host(address, DEFAULT_CLUSTER_PORT, "cluster node")
        for address in hosts.split(",")
    ]

    split = urlsplit(remainder)
    # redis-py reads the options, so they mean what they mean in a redis://
    # URL. The host is a placeholder: the nodes are the hosts above.
    connection_kwargs = parse_url(
        f"{'rediss' if tls else 'redis'}://{userinfo + '@' if userinfo else ''}"
        f"cluster{split.path}{'?' + split.query if split.query else ''}"
    )
    del connection_kwargs["host"]
    if connection_kwargs.pop("db", 0) != 0 or split.path.strip("/") not in ("", "0"):
        msg = "REFLEX_REDIS_URL must not name a database other than 0: a cluster only has database 0."
        raise ValueError(msg)
    if "max_connections" in connection_kwargs:
        msg = (
            "REFLEX_REDIS_URL must not set max_connections for a cluster: the "
            "cluster client fails commands beyond it instead of waiting for a "
            "free connection."
        )
        raise ValueError(msg)
    if connection_kwargs.pop("connection_class", None) is not None:
        connection_kwargs["ssl"] = True
    return ClusterUrl(nodes=nodes, connection_kwargs=connection_kwargs)


def hash_tag(ident: str) -> str:
    """Wrap a token in a hash tag, so that the keys starting with it share a slot.

    Braces and percent signs in the token are percent-encoded: the first
    closing brace ends the tag, and the encoding must be reversible.

    Args:
        ident: The token.

    Returns:
        The hash tag, ``{token}``.

    Raises:
        ValueError: If the token is empty, which an empty tag would not keep in one slot.
    """
    if not ident:
        msg = "A token must not be empty to keep its keys in one cluster slot."
        raise ValueError(msg)
    escaped = ident.replace("%", "%25").replace("{", "%7B").replace("}", "%7D")
    return f"{{{escaped}}}"


def ident_from_hash_tag(tag: str) -> str:
    """Get the token back from its hash tag.

    Args:
        tag: The hash tag, as ``hash_tag`` made it.

    Returns:
        The token.
    """
    return unquote(tag[1:-1])


class _CommandsParser(AsyncCommandsParser):
    """A commands parser that fetches the command table once, as redis-py 8.2 does.

    Before redis-py 8.2, every refresh of the topology fetched it again from
    the first primary, and a refresh that failed failed its command at once,
    outside the command's retries. While that primary was down, every command
    that refreshed failed, on every node.
    """

    async def initialize(self, node: ClusterNode | None = None) -> None:
        """Point the parser at a node, fetching the command table from it unless it has one.

        Args:
            node: The node to ask about the keys of a command.
        """
        if not self.commands:
            await super().initialize(node)
        elif node is not None:
            self.node = node


class _RedisCluster(RedisCluster):
    """A cluster client that frees its commands from nodes that stopped answering.

    redis-py's cluster client learns of a failover from the errors of its
    commands. Without a socket timeout, a command on a node that hangs, or
    that went away without closing its connections, waits forever, and so do
    the ones after it. While commands or pipelines are in flight, this client
    checks the nodes they wait on once per PRIMARY_CHECK_INTERVAL, in the
    background. It closes the connections of a node that is no longer a
    primary and does not answer, and those of a topology query through a
    startup host name that got no answer, so that redis-py retries what
    waited on them.

    Before redis-py 8.2, it also waits for the retry's backoff between the
    attempts of a command and fetches the command table only once, as later
    versions do.
    """

    _in_flight: int = 0
    _seed_fallbacks: int = 0
    _primary_watch: asyncio.Task[None] | None = None
    _primary_checked_at: float = float("-inf")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Create the client.

        Args:
            *args: Positional arguments for RedisCluster.
            **kwargs: Keyword arguments for RedisCluster.
        """
        super().__init__(*args, **kwargs)
        if not _REDIS_FETCHES_COMMANDS_ONCE:
            self.commands_parser = _CommandsParser()
        self._seed_names = frozenset(self.nodes_manager.startup_nodes)
        # Host names stay the startup nodes. Before redis-py 8.2.1 a refresh that
        # none of them answers fails, though the nodes the client knows may.
        self._seeds: dict[str, ClusterNode] | None = (
            None
            if _REDIS_ASKS_KNOWN_NODES or kwargs.get("dynamic_startup_nodes", True)
            else dict(self.nodes_manager.startup_nodes)
        )
        # The nodes of the last check, by identity. redis-py 8.2 drops a node
        # that left the cluster from its caches, but a command that holds one
        # of the node's connections keeps waiting on it.
        self._watched_nodes: dict[int, ClusterNode] = {}
        self._reported_nodes: set[int] = set()
        self._busy_seed_connections: weakref.WeakSet[Connection] = weakref.WeakSet()

    async def initialize(self, *args: Any, **kwargs: Any) -> RedisCluster:
        """Discover the cluster, watching the nodes it asks in the background.

        A multi-key command whose keys span several slots discovers the
        cluster outside its command and pipeline, too. When no startup node
        answers, the nodes of the last topology are asked, as redis-py 8.2.1 does.

        Args:
            args: The arguments of the cluster client's initialize.
            kwargs: The options of the cluster client's initialize.

        Returns:
            The client.
        """
        with self._watching():
            try:
                return await super().initialize(*args, **kwargs)
            except RedisClusterException:
                if not (known := self._known_nodes()):
                    raise
            manager = self.nodes_manager
            self._seed_fallbacks += 1
            manager.startup_nodes = known
            try:
                return await super().initialize(*args, **kwargs)
            finally:
                self._seed_fallbacks -= 1
                if not self._seed_fallbacks and self._seeds is not None:
                    manager.startup_nodes = self._seeds

    def _known_nodes(self) -> dict[str, ClusterNode]:
        """Get the nodes of the last topology to ask when the seeds fail.

        Returns:
            The nodes that are not seeds, in random order, or none if redis-py
            asks them itself or the seeds are the discovered nodes.
        """
        if self._seeds is None:
            return {}
        nodes = [
            node
            for name, node in self.nodes_manager.nodes_cache.items()
            if name not in self._seeds
        ]
        random.shuffle(nodes)
        return {node.name: node for node in nodes}

    async def execute_command(self, *args: Any, **kwargs: Any) -> Any:
        """Run a command, watching the nodes it waits on in the background.

        Args:
            args: The command and its arguments.
            kwargs: The options of the cluster client's execute_command.

        Returns:
            The command's reply.
        """
        with self._watching():
            if _REDIS_WAITS_BETWEEN_ATTEMPTS:
                return await super().execute_command(*args, **kwargs)
            targets = kwargs.get("target_nodes")
            # redis-py does not retry a command sent to the nodes it was given.
            retries = (
                0
                if targets and not self._is_node_flag(targets)
                else self.retry.get_retries()
            )
            token = _command_retries.set(_CommandRetries(left=retries))
            try:
                return await super().execute_command(*args, **kwargs)
            finally:
                _command_retries.reset(token)

    async def _execute_command(
        self, target_node: ClusterNode, *args: Any, **kwargs: Any
    ) -> Any:
        """Run an attempt of a command on a node.

        An attempt that redis-py retries waits for the retry's backoff before
        the error reaches redis-py, which then discovers the cluster again and
        makes the next attempt, as redis-py 8.2 and later do themselves.

        Args:
            target_node: The node.
            args: The command and its arguments.
            kwargs: The options of the command.

        Returns:
            The command's reply.
        """
        try:
            return await super()._execute_command(target_node, *args, **kwargs)
        except Exception as err:
            retries = _command_retries.get()
            if (
                retries is not None
                and retries.left > 0
                and type(err) in self.ERRORS_ALLOW_RETRY
            ):
                retries.left -= 1
                retries.failures += 1
                await asyncio.sleep(_backoff_delay(self.retry, retries.failures))
            raise

    def pipeline(
        self, transaction: Any | None = None, shard_hint: Any | None = None
    ) -> ClusterPipeline:
        """Create a pipeline whose execution is watched like a command.

        redis-py runs a command whose keys span several slots as such a
        pipeline too.

        Args:
            transaction: Whether the pipeline runs as a transaction.
            shard_hint: Not supported in cluster mode.

        Returns:
            The pipeline.
        """
        if shard_hint:
            # redis-py rejects it.
            return super().pipeline(transaction, shard_hint)
        # redis-py's typing declares CommandsProtocol._event_dispatcher, which
        # ClusterPipeline never sets.
        return _WatchedPipeline(self, transaction)  # pyright: ignore[reportAbstractUsage]

    @contextlib.contextmanager
    def _watching(self) -> Generator[None, None, None]:
        """Count a command or pipeline as in flight while it runs.

        Yields:
            Nothing.
        """
        self._ensure_primary_watch()
        self._in_flight += 1
        try:
            yield
        finally:
            self._in_flight -= 1

    def _ensure_primary_watch(self) -> None:
        """Start watching the nodes unless that is under way."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if (
            self._primary_watch is None
            or self._primary_watch.done()
            or self._primary_watch.get_loop() is not loop
        ):
            # Before the command picks its node, so that the first check knows
            # the node even if a refresh drops it in between.
            self._remember_nodes()
            self._primary_watch = loop.create_task(self._watch_primaries())

    async def _watch_primaries(self) -> None:
        """Check the nodes once per PRIMARY_CHECK_INTERVAL while commands are in flight.

        A command that hangs starts no further checks itself. A watch started
        within an interval of the previous one's last check waits out the rest.
        """
        loop = asyncio.get_running_loop()
        # A connection that was busy in an earlier watch may run another query by now.
        self._busy_seed_connections.clear()
        while True:
            await asyncio.sleep(
                self._primary_checked_at + PRIMARY_CHECK_INTERVAL - loop.time()
            )
            self._primary_checked_at = loop.time()
            await self._check_primaries()
            if not self._in_flight:
                return

    def _remember_nodes(self) -> list[ClusterNode]:
        """Remember the nodes the client knows of and the dropped ones commands still hold.

        Returns:
            The nodes.
        """
        manager = self.nodes_manager
        nodes = {
            id(node): node
            for node in itertools.chain(
                manager.nodes_cache.values(), manager.startup_nodes.values()
            )
        }
        for key, node in self._watched_nodes.items():
            if key not in nodes and _busy_connections(node):
                nodes[key] = node
        self._watched_nodes = nodes
        self._reported_nodes.intersection_update(nodes)
        return list(nodes.values())

    async def _check_primaries(self) -> None:
        """Close the connections that wait on a node that stopped answering.

        A node is left alone while the cluster names it a primary or it
        answers a PING. Otherwise the cluster serves its slots elsewhere, as
        after a failover or once a rolling restart replaced it, and its
        commands are retried there, so it is reported as info. A startup host
        name that names no node of the cluster, such as a headless Service's,
        resolves to any of the nodes, so a PING through it says nothing about
        the one a connection reached: a topology query through it, which takes
        a moment, is given up when it is still unanswered at the next check.
        """
        manager = self.nodes_manager
        waited_on: dict[Address, list[ClusterNode]] = {}
        busy_seed_connections: weakref.WeakSet[Connection] = weakref.WeakSet()
        stalled: list[tuple[ClusterNode, Connection]] = []
        for node in self._remember_nodes():
            busy = _busy_connections(node)
            if not busy:
                continue
            if (
                _is_ip_address(node.host)
                or node.name not in self._seed_names
                or node.name in manager.nodes_cache
            ):
                waited_on.setdefault((node.host, int(node.port)), []).append(node)
                continue
            for connection in busy:
                if connection in self._busy_seed_connections:
                    stalled.append((node, connection))
                else:
                    busy_seed_connections.add(connection)
        self._busy_seed_connections = busy_seed_connections
        for name in {node.name for node, _ in stalled}:
            logger.warning(
                f"Redis cluster node {name} did not answer a query for the "
                "cluster's topology; the client asks again."
            )
        await asyncio.gather(
            *(connection.disconnect() for _, connection in stalled),
            return_exceptions=True,
        )
        if not waited_on or not self._in_flight:
            return
        try:
            topology = await discover_topology(self)
        except RedisConnectionError:
            # Without an answer the connections stay; their own errors still count.
            return
        for address, nodes in waited_on.items():
            keys = {id(node) for node in nodes}
            if address in topology.primaries or await _answers(self, address):
                self._reported_nodes.difference_update(keys)
                continue
            if not keys <= self._reported_nodes:
                self._reported_nodes.update(keys)
                logger.info(
                    f"Redis cluster node {address[0]}:{address[1]} is no longer a "
                    "primary and does not answer; its commands are retried on the "
                    "node that serves their slots now."
                )
            await asyncio.gather(
                *(node.disconnect() for node in nodes),
                return_exceptions=True,
            )

    async def aclose(self) -> None:
        """Close the client and stop watching the nodes."""
        if (
            watch := self._primary_watch
        ) is not None and watch is not asyncio.current_task():
            watch.cancel()
            self._primary_watch = None
        manager = self.nodes_manager
        # redis-py annotates default_node without None, its value until the
        # client has a topology. It closes only a client that has one, but a
        # topology query (discover_topology) connects to the nodes before, and
        # a node collected with open connections reports to the event loop.
        if cast("ClusterNode | None", manager.default_node) is None:
            # The startup nodes close even when a node fails to. The first
            # error is raised: a later one must not replace it, or turn a
            # cancellation into an error.
            try:
                await manager.aclose()
            except BaseException:
                with contextlib.suppress(Exception):
                    await manager.aclose("startup_nodes")
                raise
            await manager.aclose("startup_nodes")
        await super().aclose()


class _WatchedPipeline(ClusterPipeline):
    """A pipeline whose execution its _RedisCluster watches like a command."""

    async def execute(
        self, raise_on_error: bool = True, allow_redirections: bool = True
    ) -> list[Any]:
        """Run the queued commands, watching the nodes they wait on.

        Args:
            raise_on_error: Raise the first error of a command.
            allow_redirections: Follow MOVED and ASK replies.

        Returns:
            The replies in command order.
        """
        client = self.cluster_client
        assert isinstance(client, _RedisCluster)
        with client._watching():
            return await super().execute(raise_on_error, allow_redirections)


def _busy_connections(node: ClusterNode) -> list[Connection]:
    """Get the open connections of a node that a command holds.

    Args:
        node: The node.

    Returns:
        The connections.
    """
    # Every redis-py version Reflex supports keeps a node's connections in
    # _connections and the idle ones among them in _free.
    free = {id(connection) for connection in node._free}
    return [
        connection
        for connection in node._connections
        if connection.is_connected and id(connection) not in free
    ]


def _backoff_delay(retry: object, failures: int) -> float:
    """Get the wait before a command's next attempt, as redis-py 8.2 computes it.

    Args:
        retry: The cluster client's retry policy.
        failures: The command's failed attempts so far.

    Returns:
        The wait in seconds, none for a retry policy without a backoff.
    """
    # Retry keeps its backoff private; redis-py 8.2 reads it the same way.
    backoff = getattr(retry, "_backoff", None)
    if backoff is None:
        return 0
    if failures == 1:
        backoff.reset()
    return backoff.compute(failures)


def _is_ip_address(host: str) -> bool:
    """Whether a host is an IP address rather than a name.

    Args:
        host: The host.

    Returns:
        True for an IPv4 or IPv6 address.
    """
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


async def _answers(cluster: RedisCluster, address: Address) -> bool:
    """Whether a node answers within TOPOLOGY_QUERY_TIMEOUT, over a connection of its own.

    Args:
        cluster: The cluster client, whose connection options apply.
        address: The node's host and port.

    Returns:
        True if the node answered a PING.
    """
    client = node_client(cluster, *address)
    try:
        async with asyncio.timeout(TOPOLOGY_QUERY_TIMEOUT):
            await client.ping()
    except (RedisError, OSError, TimeoutError):
        return False
    finally:
        await client.aclose()
    return True


async def execute_pipeline(
    client: Redis | RedisCluster,
    enqueue: Callable[[Any], None],
    *,
    transaction: bool | None = False,
) -> list[Any]:
    """Queue a batch on a fresh pipeline and execute it.

    redis-py retries a cluster pipeline as a whole after a connection error,
    so the batch may run again after a lost reply.

    Args:
        client: The state or token manager's client.
        enqueue: Queue operations safe to repeat after a lost reply.
        transaction: Pass None to keep the client's default transaction mode.

    Returns:
        Replies in the order the commands were queued.
    """
    pipe = (
        client.pipeline()
        if transaction is None
        else client.pipeline(transaction=transaction)
    )
    enqueue(pipe)
    return await pipe.execute()


def _cluster_options(parsed: ClusterUrl, kwargs: dict[str, Any]) -> dict[str, Any]:
    """Get the options of a cluster client, which kwargs and then the URL override.

    Args:
        parsed: The cluster URL.
        kwargs: Connection options.

    Returns:
        The options.
    """
    return {
        "socket_connect_timeout": DEFAULT_CLUSTER_CONNECT_TIMEOUT,
        # redis-py replaces the startup nodes with the nodes it discovers. A
        # host name, such as a headless Service's, still names the cluster
        # once every node it resolved to is replaced, so it stays. Addresses
        # are replaced: the discovered nodes outlast them.
        "dynamic_startup_nodes": all(_is_ip_address(host) for host, _ in parsed.nodes),
        # A topology with slots that no node serves, as while a lost shard is
        # replaced, still routes the other slots. A session's keys share one
        # hash tag, so the other sessions keep working if the servers serve
        # the slots they still have (cluster-require-full-coverage no).
        "require_full_coverage": False,
        **kwargs,
        **parsed.connection_kwargs,
    }


def create_cluster_client(url: str, kwargs: dict[str, Any]) -> RedisCluster:
    """Create an asynchronous client for the cluster a cluster URL names.

    Args:
        url: The cluster URL.
        kwargs: Connection options, which options in the URL override.

    Returns:
        The client.
    """
    parsed = parse_cluster_url(url)
    _warn_redis_version()
    return _RedisCluster(
        startup_nodes=[ClusterNode(host, port) for host, port in parsed.nodes],
        max_connections=_UNBOUNDED_CONNECTIONS,
        **_cluster_options(parsed, kwargs),
    )


@functools.cache
def _warn_redis_version() -> None:
    """Warn once if the installed redis-py does not follow replaced cluster nodes."""
    if _REDIS_FOLLOWS_DEPARTED_NODES:
        return
    logger.warning(
        f"redis-py {redis.__version__} does not follow Redis Cluster nodes that "
        "are replaced, as in a rolling restart: a client that was idle meanwhile "
        "fails its next command. Use redis-py 8.2.1 or later."
    )


def create_cluster_client_sync(url: str, kwargs: dict[str, Any]) -> SyncRedisCluster:
    """Create a synchronous client for the cluster a cluster URL names.

    It connects to the cluster as it is created.

    Args:
        url: The cluster URL.
        kwargs: Connection options, which options in the URL override.

    Returns:
        The client.
    """
    parsed = parse_cluster_url(url)
    _warn_redis_version()
    return SyncRedisCluster(
        startup_nodes=[SyncClusterNode(host, port) for host, port in parsed.nodes],
        **_cluster_options(parsed, kwargs),
    )


async def close_client(redis: Redis | RedisCluster) -> None:
    """Close a client and its connections.

    Args:
        redis: The client.
    """
    if isinstance(redis, RedisCluster):
        await redis.aclose()
    else:
        await redis.aclose(close_connection_pool=True)


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class ClusterTopology:
    """The nodes of a cluster, as one of them sees it."""

    # The primaries, which own the slots.
    primaries: frozenset[Address]

    # The primaries and their replicas.
    nodes: frozenset[Address]


def _parse_cluster_slots(
    cluster: RedisCluster, reply: list[Any], asked: ClusterNode
) -> ClusterTopology:
    """Read the nodes from a CLUSTER SLOTS reply, as redis-py does.

    Args:
        cluster: The cluster client, whose address remapping applies.
        reply: The reply.
        asked: The node that replied, whose host stands in for an empty one.

    Returns:
        The topology.
    """
    primaries: set[Address] = set()
    nodes: set[Address] = set()
    for slot_range in reply:
        for position, node in enumerate(slot_range[2:]):
            host = str_if_bytes(node[0]) or asked.host
            address = cluster.nodes_manager.remap_host_port(host, int(node[1]))
            nodes.add(address)
            if position == 0:
                primaries.add(address)
    return ClusterTopology(primaries=frozenset(primaries), nodes=frozenset(nodes))


async def discover_topology(
    cluster: RedisCluster, prefer: Iterable[Address] = ()
) -> ClusterTopology:
    """Ask the nodes of a cluster for its primaries and replicas until one answers.

    The client keeps the nodes it knows of and the ones it started from;
    preferred nodes are asked first and the others in random order, each for
    at most TOPOLOGY_QUERY_TIMEOUT. A node's own view of the cluster can lag
    behind a failover for a moment, which the next check corrects.

    Args:
        cluster: The cluster client.
        prefer: The addresses of nodes to ask first.

    Returns:
        The topology.

    Raises:
        RedisConnectionError: If no node answers.
    """
    known = {node.name: node for node in cluster.get_nodes()}
    for node in cluster.nodes_manager.startup_nodes.values():
        known.setdefault(node.name, node)
    candidates = list(known.values())
    random.shuffle(candidates)
    preferred = set(prefer)
    candidates.sort(key=lambda node: (node.host, int(node.port)) not in preferred)
    errors = []
    for node in candidates:
        try:
            async with asyncio.timeout(TOPOLOGY_QUERY_TIMEOUT):
                reply = await node.execute_command("CLUSTER SLOTS")
        except (RedisError, OSError, TimeoutError) as err:
            errors.append(f"{node.name} - {type(err).__name__}: {err}")
            continue
        topology = _parse_cluster_slots(cluster, reply, node)
        if topology.primaries:
            return topology
        errors.append(f"{node.name} - no slots assigned")
    details = f": {', '.join(errors)}" if errors else ""
    msg = f"No cluster node described the cluster{details}"
    raise RedisConnectionError(msg)


async def check_cluster(cluster: RedisCluster) -> None:
    """Check that every primary of a cluster answers and sees all slots served.

    The primaries are the ones a node names now, so a failover the client has
    not noticed yet does not fail the check. Each node gets
    TOPOLOGY_QUERY_TIMEOUT to answer, and nothing is retried.

    Args:
        cluster: The cluster client.

    Raises:
        RedisClusterException: If a primary did not answer or sees a slot unserved.
    """
    await cluster.initialize()
    topology = await discover_topology(cluster)
    problems = [
        problem
        for problem in await asyncio.gather(
            *(
                _primary_problem(cluster, address)
                for address in sorted(topology.primaries)
            )
        )
        if problem is not None
    ]
    if problems:
        msg = f"Not every cluster slot is served: {', '.join(problems)}"
        raise RedisClusterException(msg)


async def _primary_problem(cluster: RedisCluster, address: Address) -> str | None:
    """Ask a primary whether it sees every slot of the cluster served.

    Args:
        cluster: The cluster client.
        address: The primary's host and port.

    Returns:
        What is wrong, or None if the primary sees every slot served.
    """
    host, port = address
    node = cluster.get_node(host=host, port=port)
    known = node is not None
    if node is None:
        # A primary the client does not know yet is asked over a connection of
        # its own; the client's next refresh adds it, with connections to reuse.
        cluster._initialize = True
        kwargs: dict[str, Any] = dict(cluster.get_connection_kwargs())
        node = ClusterNode(host, port, **kwargs)
    try:
        async with asyncio.timeout(TOPOLOGY_QUERY_TIMEOUT):
            info = await node.execute_command("CLUSTER INFO")
    except TimeoutError:
        return f"{host}:{port} - no answer within {TOPOLOGY_QUERY_TIMEOUT}s"
    except (RedisError, OSError) as err:
        return f"{host}:{port} - {type(err).__name__}: {err}"
    finally:
        if not known:
            await node.disconnect()
    state = info.get("cluster_state")
    served = int(info.get("cluster_slots_ok", 0))
    if state == "ok" and served == REDIS_CLUSTER_HASH_SLOTS:
        return None
    return f"{host}:{port} - cluster_state {state}, {served} slots ok"


def node_client(cluster: RedisCluster, host: str, port: int) -> Redis:
    """Create a client for one node with the connection options of a cluster client.

    It does not retry: a subscription on it fails when the node does, and is
    then made again on the nodes the cluster names.

    Args:
        cluster: The cluster client.
        host: The node's host.
        port: The node's port.

    Returns:
        The client.
    """
    # A cluster node sorts the cluster client's options into those of its
    # connections and its own, which differ between redis-py versions.
    kwargs: dict[str, Any] = dict(cluster.get_connection_kwargs())
    node = ClusterNode(host, port, **kwargs)
    options: dict[str, Any] = {**node.connection_kwargs, "retry": Retry(NoBackoff(), 0)}
    return Redis.from_pool(
        ConnectionPool(connection_class=node.connection_class, **options)
    )
