"""Redis clients for a Redis Cluster or Valkey Cluster."""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import functools
import itertools
import logging
import random
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urlsplit

from redis.asyncio import ConnectionPool, Redis
from redis.asyncio.cluster import ClusterNode, RedisCluster
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.cluster import ClusterNode as SyncClusterNode
from redis.cluster import RedisCluster as SyncRedisCluster
from redis.connection import parse_url
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import RedisError
from redis.utils import str_if_bytes

from reflex.utils.redis_client import _parse_host, _split_host_list

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable

logger = logging.getLogger(__name__)

CLUSTER_SCHEMES = ("redis+cluster", "rediss+cluster")

DEFAULT_CLUSTER_PORT = 6379

# How long a node may take to describe the cluster, or to answer whether it is
# alive, before the next one is asked. Without a limit, a node that hangs would
# hold every topology check.
TOPOLOGY_QUERY_TIMEOUT = 1.0

# How often a client in use checks that the nodes its commands wait on are
# still primaries.
PRIMARY_CHECK_INTERVAL = 1.0

# How long a node may take to accept a connection, unless the URL sets
# socket_connect_timeout. Without a limit, connecting to an address that
# vanished, such as that of a replaced pod, waits until the operating system
# gives up, minutes later, while the client's discovery of the cluster waits
# with it.
DEFAULT_CLUSTER_CONNECT_TIMEOUT = 5.0

# redis-py's asynchronous cluster client fails a command beyond 100 connections
# to a node by default (redis-py 7 and later). Unlike the blocking pools of the
# other clients Reflex builds, it cannot wait for a free connection.
_UNBOUNDED_CONNECTIONS = 2**31

_CLUSTER_URL_EXAMPLE = "redis+cluster://node-0:6379,node-1:6379,node-2:6379"

Address = tuple[str, int]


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


class _RedisCluster(RedisCluster):
    """A cluster client that frees its commands from nodes that stopped answering.

    redis-py's cluster client learns of a failover from the errors of its
    commands. Without a socket timeout, a command on a primary that hangs, or
    that went away without closing its connections, waits forever, and so do
    the ones after it. While commands are in flight, this client asks the
    cluster for its primaries once per PRIMARY_CHECK_INTERVAL, in the
    background. When a node with commands in flight is no longer one of them
    and does not answer, it closes the node's connections, so that the
    commands fail and are retried on the new primary.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Reserve the configured retry policy for complete cluster operations.

        Args:
            *args: Positional arguments for RedisCluster.
            **kwargs: Keyword arguments for RedisCluster.
        """
        super().__init__(*args, **kwargs)
        self._operation_retry = self.retry
        self.set_retry(Retry(NoBackoff(), 0))

    _in_flight: int = 0
    _primary_watch: asyncio.Task[None] | None = None
    _primary_checked_at: float = float("-inf")

    async def execute_command(self, *args: Any, **kwargs: Any) -> Any:
        """Run a command, watching the primaries in the background.

        A single retry budget covers the operation. redis-py's internal
        command and pipeline retries are disabled to avoid multiplying it.

        Args:
            args: The command and its arguments.
            kwargs: The options of the cluster client's execute_command.

        Returns:
            The command's reply.
        """
        return await self.run_with_retry(
            functools.partial(super().execute_command, *args, **kwargs)
        )

    async def run_with_retry(self, attempt: Callable[[], Awaitable[Any]]) -> Any:
        """Apply one retry budget to a command or a replayable batch.

        Args:
            attempt: One complete attempt, including pipeline setup.

        Returns:
            The successful attempt's result.
        """
        retry = copy.copy(self._operation_retry)
        # SlotNotCoveredError, which redis-py retries too, is no RedisError.
        retry.update_supported_errors(self.ERRORS_ALLOW_RETRY)  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]

        async def watched() -> Any:
            """Watch for failover while one attempt holds connections.

            Returns:
                The result of this attempt.
            """
            # A retry may outlive the previous watch while it backs off.
            self._ensure_primary_watch()
            self._in_flight += 1
            try:
                return await attempt()
            finally:
                self._in_flight -= 1

        return await retry.call_with_retry(watched, self._after_failure)

    async def _after_failure(self, error: Exception) -> None:
        """Raise an error that redis-py's cluster client does not retry.

        Args:
            error: The error of a command.

        Raises:
            Exception: The error, unless redis-py's cluster client retries it.
        """
        if type(error) not in self.ERRORS_ALLOW_RETRY:
            raise error

    def _ensure_primary_watch(self) -> None:
        """Start watching the primaries unless that is under way."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if (
            self._primary_watch is None
            or self._primary_watch.done()
            or self._primary_watch.get_loop() is not loop
        ):
            self._primary_watch = loop.create_task(self._watch_primaries())

    async def _watch_primaries(self) -> None:
        """Check the primaries once per PRIMARY_CHECK_INTERVAL while commands are in flight.

        A command that hangs starts no further checks itself. A watch started
        within an interval of the previous one's last check waits out the rest.
        """
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(
                self._primary_checked_at + PRIMARY_CHECK_INTERVAL - loop.time()
            )
            self._primary_checked_at = loop.time()
            await self._check_primaries()
            if not self._in_flight:
                return

    def _primary_candidates(self) -> dict[Address, list[ClusterNode]]:
        """Get known primaries and discovery nodes that could hold a pending command.

        Returns:
            The nodes by address. The startup nodes are objects of their own,
            which the client asks for the slots while it rediscovers them.
        """
        waited_on: dict[Address, list[ClusterNode]] = {}
        nodes = itertools.chain(
            self.nodes_manager.nodes_cache.values(),
            self.nodes_manager.startup_nodes.values(),
        )
        for node in {id(node): node for node in nodes}.values():
            if node.server_type != "replica":
                waited_on.setdefault((node.host, int(node.port)), []).append(node)
        return waited_on

    async def _check_primaries(self) -> None:
        """Close the connections of the nodes waited on that are no longer primaries and do not answer."""
        waited_on = self._primary_candidates()
        if not self._in_flight:
            return
        try:
            topology = await discover_topology(self)
        except RedisConnectionError:
            # Without an answer the connections stay; their own errors still count.
            return
        for address, nodes in waited_on.items():
            if address in topology.primaries or await _answers(self, address):
                continue
            logger.warning(
                f"Redis cluster node {address[0]}:{address[1]} is no longer a primary "
                "and does not answer; its commands are retried on the new primary."
            )
            await asyncio.gather(
                *(node.disconnect() for node in nodes),
                return_exceptions=True,
            )

    async def aclose(self) -> None:
        """Close the client and stop watching the primaries."""
        if (
            watch := self._primary_watch
        ) is not None and watch is not asyncio.current_task():
            watch.cancel()
            self._primary_watch = None
        await super().aclose()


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
    """Rebuild a replayable pipeline on each cluster retry.

    Args:
        client: The state or token manager's client.
        enqueue: Queue operations safe to repeat after a lost reply.
        transaction: Pass None to keep the client's default transaction mode.

    Returns:
        Replies in the order the commands were queued.
    """

    async def attempt() -> list[Any]:
        """Queue the batch on a fresh pipeline and execute it.

        Returns:
            The replies in command order.
        """
        pipe = (
            client.pipeline()
            if transaction is None
            else client.pipeline(transaction=transaction)
        )
        enqueue(pipe)
        return await pipe.execute()

    if isinstance(client, _RedisCluster):
        return await client.run_with_retry(attempt)
    return await attempt()


def create_cluster_client(url: str, kwargs: dict[str, Any]) -> RedisCluster:
    """Create an asynchronous client for the cluster a cluster URL names.

    Args:
        url: The cluster URL.
        kwargs: Connection options, which options in the URL override.

    Returns:
        The client.
    """
    parsed = parse_cluster_url(url)
    options: dict[str, Any] = {
        "socket_connect_timeout": DEFAULT_CLUSTER_CONNECT_TIMEOUT,
        **kwargs,
        **parsed.connection_kwargs,
    }
    return _RedisCluster(
        startup_nodes=[ClusterNode(host, port) for host, port in parsed.nodes],
        max_connections=_UNBOUNDED_CONNECTIONS,
        **options,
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
    options: dict[str, Any] = {
        "socket_connect_timeout": DEFAULT_CLUSTER_CONNECT_TIMEOUT,
        **kwargs,
        **parsed.connection_kwargs,
    }
    return SyncRedisCluster(
        startup_nodes=[SyncClusterNode(host, port) for host, port in parsed.nodes],
        **options,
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
