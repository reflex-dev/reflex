"""Tests for the Redis Cluster clients, their URL format and the key layout of a token."""

import asyncio
import logging
import time
from collections.abc import Callable, Iterator
from typing import Any
from unittest import mock

import pytest
import redis
from redis.asyncio import Redis, RedisCluster
from redis.asyncio.cluster import ClusterNode, ClusterPipeline, NodesManager
from redis.asyncio.connection import SSLConnection
from redis.asyncio.retry import Retry
from redis.backoff import ConstantBackoff, ExponentialBackoff
from redis.crc import key_slot
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import RedisClusterException
from redis.exceptions import TimeoutError as RedisTimeoutError
from reflex_base.state.token import BaseStateToken, StateToken

from reflex.istate.manager.redis import StateManagerRedis
from reflex.state import BaseState
from reflex.utils import redis_cluster
from reflex.utils.redis_cluster import (
    DEFAULT_CLUSTER_CONNECT_TIMEOUT,
    ClusterTopology,
    ClusterUrl,
    _RedisCluster,
    check_cluster,
    close_client,
    create_cluster_client,
    create_cluster_client_sync,
    discover_topology,
    hash_tag,
    ident_from_hash_tag,
    node_client,
    parse_cluster_url,
)

EXAMPLE = "redis+cluster://node-0:6379,node-1:6379,node-2:6379"


class ClusterRoot(BaseState):
    """A root state whose keys the tests lay out."""

    count: int = 0


class ClusterChild(ClusterRoot):
    """A substate of ClusterRoot."""

    value: str = ""


def test_parse_cluster_url_minimal():
    """A host without a port gets the default port, and there are no options."""
    assert parse_cluster_url("redis+cluster://node") == ClusterUrl(
        nodes=[("node", 6379)], connection_kwargs={}
    )


def test_parse_cluster_url_full():
    """Every node gets the credentials and the options, read as in a redis:// URL."""
    parsed = parse_cluster_url(
        "redis+cluster://app:s%40cret@n1:7000,10.0.0.2,[::1]:7001/0"
        "?client_name=app&health_check_interval=5&socket_connect_timeout=2"
    )

    assert parsed == ClusterUrl(
        nodes=[("n1", 7000), ("10.0.0.2", 6379), ("::1", 7001)],
        connection_kwargs={
            "username": "app",
            "password": "s@cret",
            "client_name": "app",
            "health_check_interval": 5,
            "socket_connect_timeout": 2.0,
        },
    )


def test_parse_cluster_url_password_only():
    """A password without a username authenticates as the default user."""
    parsed = parse_cluster_url("redis+cluster://:secret@n1/")

    assert parsed.connection_kwargs == {"password": "secret"}


def test_parse_cluster_url_tls():
    """rediss+cluster:// reaches every node over TLS."""
    parsed = parse_cluster_url(
        "rediss+cluster://n1?ssl_cert_reqs=none&ssl_check_hostname=false"
    )

    assert parsed.connection_kwargs == {
        "ssl": True,
        "ssl_cert_reqs": "none",
        "ssl_check_hostname": False,
    }


@pytest.mark.parametrize(
    ("url", "message"),
    [
        (
            "redis://n1",
            "REFLEX_REDIS_URL must start with redis+cluster:// or rediss+cluster://.",
        ),
        (
            "redis+cluster://",
            f"REFLEX_REDIS_URL must name at least one cluster node, e.g. {EXAMPLE}.",
        ),
        (
            "redis+cluster://user@/",
            f"REFLEX_REDIS_URL must name at least one cluster node, e.g. {EXAMPLE}.",
        ),
        (
            "redis+cluster://n1,,n2",
            "REFLEX_REDIS_URL has a cluster node address without a host: ''.",
        ),
        (
            "redis+cluster://n1:port",
            "REFLEX_REDIS_URL has an invalid cluster node address 'n1:port'.",
        ),
        (
            "redis+cluster://n1:0",
            "REFLEX_REDIS_URL has a cluster node address with port 0: 'n1:0'.",
        ),
        (
            "redis+cluster://n1/1",
            "REFLEX_REDIS_URL must not name a database other than 0: a cluster only has database 0.",
        ),
        (
            "redis+cluster://n1?db=2",
            "REFLEX_REDIS_URL must not name a database other than 0: a cluster only has database 0.",
        ),
        (
            "redis+cluster://n1?max_connections=4",
            (
                "REFLEX_REDIS_URL must not set max_connections for a cluster: the "
                "cluster client fails commands beyond it instead of waiting for a "
                "free connection."
            ),
        ),
    ],
)
def test_parse_cluster_url_rejects(url: str, message: str):
    """A URL that cannot name a cluster is rejected with what is wrong with it."""
    with pytest.raises(ValueError) as error:
        parse_cluster_url(url)

    assert str(error.value) == message


@pytest.mark.parametrize(
    ("ident", "tag"),
    [
        ("abc", "{abc}"),
        ("a{b}c", "{a%7Bb%7Dc}"),
        ("100%", "{100%25}"),
        ("a/b_lock", "{a/b_lock}"),
    ],
)
def test_hash_tag(ident: str, tag: str):
    """A token is wrapped in braces, its own braces and percent signs encoded."""
    assert hash_tag(ident) == tag
    assert ident_from_hash_tag(tag) == ident


def test_hash_tag_puts_keys_in_one_slot():
    """Keys that start with the same tag share a slot, whatever follows."""
    tag = hash_tag("token-1")

    assert (
        len({key_slot(f"{tag}{suffix}".encode()) for suffix in ("_a", "_lock", "/b.c")})
        == 1
    )


def test_hash_tag_rejects_an_empty_token():
    """An empty tag would not keep the keys of a token in one slot."""
    with pytest.raises(ValueError) as error:
        hash_tag("")

    assert (
        str(error.value)
        == "A token must not be empty to keep its keys in one cluster slot."
    )


def _cluster_manager() -> StateManagerRedis:
    """Create a state manager with a cluster client that never connects.

    Returns:
        The state manager.
    """
    return StateManagerRedis(redis=RedisCluster(host="node", port=7000))


@pytest.mark.parametrize("ident", ["client-token", "a/b", "{x}", "%7B", "_lock"])
def test_cluster_keys_of_a_token_share_a_slot(ident: str):
    """Every key of a token, the lock and its waiters included, is in one slot."""
    manager = _cluster_manager()
    token = BaseStateToken(ident=ident, cls=ClusterRoot)
    lock_key = manager._lock_key(token)

    keys = [
        manager._state_key(token, ClusterRoot).encode(),
        manager._state_key(token, ClusterChild).encode(),
        lock_key,
        lock_key + b"_waiters",
        manager._token_key(StateToken(ident=ident, cls=dict)).encode(),
    ]

    assert len({key_slot(key) for key in keys}) == 1
    assert manager._lock_ident(lock_key) == token.lock_key


def test_cluster_keys_differ_between_tokens():
    """Tokens that only differ in escaped characters keep apart keys."""
    manager = _cluster_manager()

    keys = {
        manager._lock_key(BaseStateToken(ident=ident, cls=ClusterRoot))
        for ident in ("{a}", "%7Ba%7D", "a")
    }

    assert len(keys) == 3


def test_keys_without_a_cluster_are_unchanged(mock_redis_client: Redis):
    """Without a cluster the keys keep their layout, so stored states stay readable."""
    manager = StateManagerRedis(redis=mock_redis_client)
    token = BaseStateToken(ident="client-token", cls=ClusterRoot)
    other = StateToken(ident="a/b", cls=dict)

    assert manager._state_key(token, ClusterChild) == token._state_key(ClusterChild)
    assert manager._token_key(other) == str(other)
    assert manager._lock_key(token) == b"client-token_lock"
    assert manager._lock_ident(b"client-token_lock") == "client-token"


@pytest.fixture
def mock_redis_client() -> Redis:
    """A client of a server the tests never reach.

    Returns:
        The client.
    """
    return Redis(host="localhost", port=1)


def test_create_cluster_client():
    """The asynchronous client starts from the URL's nodes with its options."""
    client = create_cluster_client(
        "redis+cluster://:pw@n1:7000,n2", {"socket_timeout": None}
    )

    assert isinstance(client, _RedisCluster)
    assert sorted(client.nodes_manager.startup_nodes) == ["n1:7000", "n2:6379"]
    kwargs = client.get_connection_kwargs()
    assert kwargs["password"] == "pw"
    assert kwargs["socket_timeout"] is None
    assert kwargs["socket_connect_timeout"] == DEFAULT_CLUSTER_CONNECT_TIMEOUT
    # redis-py's default of 100 per node fails commands beyond it.
    assert kwargs["max_connections"] == redis_cluster._UNBOUNDED_CONNECTIONS
    assert not client.nodes_manager.require_full_coverage


def test_create_cluster_client_url_options_win():
    """Options in the URL override those Reflex passes and the defaults."""
    client = create_cluster_client(
        "rediss+cluster://n1?socket_connect_timeout=1&socket_timeout=3",
        {"socket_timeout": None},
    )

    kwargs = client.get_connection_kwargs()
    assert {
        name: kwargs[name] for name in ("socket_connect_timeout", "socket_timeout")
    } == {"socket_connect_timeout": 1, "socket_timeout": 3}
    assert kwargs["connection_class"] is SSLConnection


def test_create_cluster_client_sync(monkeypatch: pytest.MonkeyPatch):
    """The synchronous client starts from the URL's nodes with its options."""
    cluster_class = mock.Mock()
    monkeypatch.setattr(redis_cluster, "SyncRedisCluster", cluster_class)

    assert (
        create_cluster_client_sync("rediss+cluster://:pw@n1:7000,n2", {"db": 0})
        is cluster_class.return_value
    )

    kwargs = dict(cluster_class.call_args.kwargs)
    assert [(node.host, node.port) for node in kwargs.pop("startup_nodes")] == [
        ("n1", 7000),
        ("n2", 6379),
    ]
    assert kwargs == {
        "db": 0,
        "password": "pw",
        "ssl": True,
        "socket_connect_timeout": DEFAULT_CLUSTER_CONNECT_TIMEOUT,
        "dynamic_startup_nodes": False,
        "require_full_coverage": False,
    }


async def test_close_client():
    """A cluster client closes its nodes, another client its pool."""
    cluster = mock.Mock(spec=RedisCluster)
    single = mock.Mock(spec=Redis)

    await close_client(cluster)
    await close_client(single)

    cluster.aclose.assert_awaited_once_with()
    single.aclose.assert_awaited_once_with(close_connection_pool=True)


def test_node_client():
    """A node's client has the cluster's options and does not retry."""
    cluster = create_cluster_client("rediss+cluster://:pw@n1", {})

    pool = node_client(cluster, "n2", 7002).connection_pool

    assert pool.connection_class is SSLConnection
    assert {
        name: pool.connection_kwargs[name] for name in ("host", "port", "password")
    } == {"host": "n2", "port": 7002, "password": "pw"}
    assert pool.connection_kwargs["retry"].get_retries() == 0


def _slots(*ranges: tuple[int, int, list[tuple[str, int]]]) -> list[Any]:
    """Build a CLUSTER SLOTS reply.

    Args:
        ranges: The first and last slot of each range and its nodes, primary first.

    Returns:
        The reply.
    """
    return [
        [first, last, *([host.encode(), port, b"id"] for host, port in nodes)]
        for first, last, nodes in ranges
    ]


def _fake_cluster(
    monkeypatch: pytest.MonkeyPatch, replies: dict[str, Any], address_remap: Any = None
) -> RedisCluster:
    """Create a cluster client whose nodes reply to CLUSTER SLOTS as given.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
        replies: Each node's reply by host:port, or the error it raises, or None to hang.
        address_remap: The client's address remapping.

    Returns:
        The client.
    """

    async def execute_command(node: ClusterNode, *args: Any) -> Any:
        assert args == ("CLUSTER SLOTS",)
        reply = replies[node.name]
        if reply is None:
            await asyncio.Event().wait()
        if isinstance(reply, BaseException):
            raise reply
        return reply

    monkeypatch.setattr(ClusterNode, "execute_command", execute_command)
    return RedisCluster(
        startup_nodes=[ClusterNode(*name.split(":")) for name in replies],
        address_remap=address_remap,
    )


async def test_discover_topology(monkeypatch: pytest.MonkeyPatch):
    """The primaries come first in each range; an empty host is the node asked."""
    cluster = _fake_cluster(
        monkeypatch,
        {
            "a:1": _slots(
                (0, 99, [("", 1), ("b", 2)]), (100, 16383, [("c", 3), ("d", 4)])
            )
        },
    )

    assert await discover_topology(cluster) == ClusterTopology(
        primaries=frozenset({("a", 1), ("c", 3)}),
        nodes=frozenset({("a", 1), ("b", 2), ("c", 3), ("d", 4)}),
    )


async def test_discover_topology_remaps_addresses(monkeypatch: pytest.MonkeyPatch):
    """The client's address remapping applies to the nodes it is told about."""

    def remap(address: tuple[str, int]) -> tuple[str, int]:
        return ("proxy", address[1] + 1000)

    cluster = _fake_cluster(
        monkeypatch, {"a:1": _slots((0, 16383, [("10.0.0.1", 1)]))}, address_remap=remap
    )

    topology = await discover_topology(cluster)

    assert topology.primaries == frozenset({("proxy", 1001)})


async def test_discover_topology_skips_nodes_that_fail_or_hang(
    monkeypatch: pytest.MonkeyPatch,
):
    """A node that fails, hangs or has no slots is passed over for the next."""
    monkeypatch.setattr(redis_cluster, "TOPOLOGY_QUERY_TIMEOUT", 0.05)
    cluster = _fake_cluster(
        monkeypatch,
        {
            "a:1": RedisConnectionError("refused"),
            "b:2": None,
            "c:3": [],
            "d:4": _slots((0, 16383, [("d", 4)])),
        },
    )

    assert (await discover_topology(cluster)).primaries == frozenset({("d", 4)})


async def test_discover_topology_asks_preferred_nodes_first(
    monkeypatch: pytest.MonkeyPatch,
):
    """Preferred nodes are asked before the others."""
    cluster = _fake_cluster(
        monkeypatch,
        {f"n{i}:{i}": _slots((0, 16383, [(f"primary-of-n{i}", 1)])) for i in range(5)},
    )

    topology = await discover_topology(cluster, prefer=[("n3", 3)])

    assert topology.primaries == frozenset({("primary-of-n3", 1)})


async def test_discover_topology_raises_without_an_answer(
    monkeypatch: pytest.MonkeyPatch,
):
    """Without a node that describes the cluster, it raises a connection error."""
    monkeypatch.setattr(redis_cluster, "TOPOLOGY_QUERY_TIMEOUT", 0.05)
    # The nodes are asked in random order; in order of their names here.
    monkeypatch.setattr(
        redis_cluster.random, "shuffle", lambda nodes: nodes.sort(key=lambda n: n.name)
    )
    cluster = _fake_cluster(
        monkeypatch, {"a:1": RedisConnectionError("refused"), "b:2": []}
    )

    with pytest.raises(RedisConnectionError) as error:
        await discover_topology(cluster)

    assert str(error.value) == (
        "No cluster node described the cluster: a:1 - ConnectionError: refused, "
        "b:2 - no slots assigned"
    )


def _info(state: str = "ok", slots_ok: int = 16384) -> dict[str, str]:
    """Build a parsed CLUSTER INFO reply.

    Args:
        state: The cluster_state.
        slots_ok: The cluster_slots_ok.

    Returns:
        The reply.
    """
    return {"cluster_state": state, "cluster_slots_ok": str(slots_ok)}


def _checked_cluster(
    monkeypatch: pytest.MonkeyPatch,
    slots: list[Any],
    infos: dict[str, Any],
    known: list[str] | None = None,
) -> RedisCluster:
    """Create a cluster client for check_cluster.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
        slots: Every node's reply to CLUSTER SLOTS.
        infos: Each node's reply to CLUSTER INFO by host:port, or the error it
            raises, or None to hang.
        known: The nodes the client knows, by default those of infos.

    Returns:
        The client.
    """

    async def execute_command(node: ClusterNode, *args: Any) -> Any:
        if args == ("CLUSTER SLOTS",):
            return slots
        assert args == ("CLUSTER INFO",)
        reply = infos[node.name]
        if reply is None:
            await asyncio.Event().wait()
        if isinstance(reply, BaseException):
            raise reply
        return reply

    monkeypatch.setattr(ClusterNode, "execute_command", execute_command)
    nodes = [ClusterNode(*name.split(":")) for name in known or infos]
    cluster = RedisCluster(startup_nodes=nodes)
    cluster.nodes_manager.nodes_cache = {node.name: node for node in nodes}
    monkeypatch.setattr(cluster, "initialize", mock.AsyncMock())
    return cluster


async def test_check_cluster(monkeypatch: pytest.MonkeyPatch):
    """A cluster whose primaries all see every slot served passes."""
    cluster = _checked_cluster(
        monkeypatch,
        _slots((0, 8191, [("a", 1), ("b", 2)]), (8192, 16383, [("c", 3)])),
        {"a:1": _info(), "b:2": RedisConnectionError("refused"), "c:3": _info()},
    )

    initialize = mock.AsyncMock()
    monkeypatch.setattr(cluster, "initialize", initialize)

    await check_cluster(cluster)

    initialize.assert_awaited_once_with()


async def test_check_cluster_reports_the_primaries_that_fail(
    monkeypatch: pytest.MonkeyPatch,
):
    """A primary that fails, hangs, or sees slots unserved fails the check."""
    monkeypatch.setattr(redis_cluster, "TOPOLOGY_QUERY_TIMEOUT", 0.05)
    cluster = _checked_cluster(
        monkeypatch,
        _slots(
            (0, 3999, [("a", 1)]),
            (4000, 7999, [("b", 2)]),
            (8000, 11999, [("c", 3)]),
            (12000, 16383, [("d", 4)]),
        ),
        {
            "a:1": RedisConnectionError("refused"),
            "b:2": None,
            "c:3": _info(state="fail", slots_ok=12384),
            "d:4": _info(slots_ok=12000),
        },
    )

    with pytest.raises(RedisClusterException) as error:
        await check_cluster(cluster)

    assert str(error.value) == (
        "Not every cluster slot is served: a:1 - ConnectionError: refused, "
        "b:2 - no answer within 0.05s, c:3 - cluster_state fail, 12384 slots ok, "
        "d:4 - cluster_state ok, 12000 slots ok"
    )


async def test_check_cluster_asks_a_new_primary_over_its_own_connection(
    monkeypatch: pytest.MonkeyPatch,
):
    """A primary the client does not know yet is asked over a node of its own."""
    cluster = _checked_cluster(
        monkeypatch,
        _slots((0, 8191, [("a", 1)]), (8192, 16383, [("new", 9)])),
        {"a:1": _info(), "new:9": _info()},
        known=["a:1"],
    )
    cluster._initialize = False
    disconnected = []

    async def disconnect(node: ClusterNode) -> None:  # noqa: RUF029
        disconnected.append(node.name)

    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    await check_cluster(cluster)

    assert disconnected == ["new:9"]
    # The client's next refresh adds the new primary.
    assert cluster._initialize


DEMOTED = ("10.0.0.1", 1)
PRIMARY = ("10.0.0.2", 2)


def _node(client: RedisCluster, address: tuple[str, int]) -> ClusterNode:
    """Get the startup node at an address.

    Args:
        client: The cluster client.
        address: The node's host and port.

    Returns:
        The node.
    """
    return client.nodes_manager.startup_nodes[f"{address[0]}:{address[1]}"]


Hold = Callable[[ClusterNode], mock.Mock]


@pytest.fixture
def hold() -> Iterator[Hold]:
    """Give nodes open connections that commands hold, closed after the test.

    Yields:
        The function that gives a node such a connection and returns it.
    """
    connections: list[mock.Mock] = []

    def hold_connection(node: ClusterNode) -> mock.Mock:
        connection = mock.Mock(is_connected=True, disconnect=mock.AsyncMock())
        node._connections.append(connection)
        connections.append(connection)
        return connection

    yield hold_connection
    for connection in connections:
        connection.is_connected = False


@pytest.mark.parametrize(
    ("follows", "warnings"),
    [
        pytest.param(True, 0, id="redis-py-follows-departed-nodes"),
        pytest.param(False, 1, id="older-redis-py"),
    ],
)
@pytest.mark.parametrize(
    "factory",
    [
        pytest.param(create_cluster_client, id="async"),
        pytest.param(create_cluster_client_sync, id="sync"),
    ],
)
def test_cluster_client_warns_once_about_a_redis_py_that_misses_departed_nodes(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    factory: Callable[[str, dict[str, Any]], object],
    follows: bool,
    warnings: int,
):
    """A redis-py that does not follow replaced nodes is reported once per process."""
    monkeypatch.setattr(redis_cluster, "_REDIS_FOLLOWS_DEPARTED_NODES", follows)
    monkeypatch.setattr(redis_cluster, "SyncRedisCluster", mock.Mock())
    redis_cluster._warn_redis_version.cache_clear()

    with caplog.at_level(logging.WARNING, logger=redis_cluster.logger.name):
        factory(EXAMPLE, {})
        factory(EXAMPLE, {})

    assert [
        record.getMessage()
        for record in caplog.records
        if record.name == redis_cluster.logger.name
    ] == [
        (
            f"redis-py {redis.__version__} does not follow Redis Cluster nodes "
            "that are replaced, as in a rolling restart: a client that was idle "
            "meanwhile fails its next command. Use redis-py 8.2.1 or later."
        )
    ][:warnings]


@pytest.fixture
def watched(monkeypatch: pytest.MonkeyPatch) -> tuple[_RedisCluster, mock.Mock]:
    """A cluster client whose topology names PRIMARY a primary and DEMOTED not.

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        The client, and the mock of whether a node answers.
    """
    client = create_cluster_client("redis+cluster://10.0.0.1:1,10.0.0.2:2", {})
    assert isinstance(client, _RedisCluster)
    monkeypatch.setattr(
        redis_cluster,
        "discover_topology",
        mock.AsyncMock(
            return_value=ClusterTopology(
                primaries=frozenset({PRIMARY}),
                nodes=frozenset({DEMOTED, PRIMARY}),
            )
        ),
    )
    answers = mock.AsyncMock(return_value=False)
    monkeypatch.setattr(redis_cluster, "_answers", answers)
    return client, answers


async def test_cluster_client_frees_commands_from_a_demoted_node_that_hangs(
    watched: tuple[_RedisCluster, mock.Mock],
    monkeypatch: pytest.MonkeyPatch,
    hold: Hold,
):
    """Commands waiting on a node that is no primary and does not answer fail."""
    client, answers = watched
    client._in_flight = 1
    hold(_node(client, DEMOTED))
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    await client._check_primaries()

    answers.assert_awaited_once_with(client, DEMOTED)
    disconnect.assert_awaited_once_with()


async def test_cluster_client_keeps_commands_on_a_node_that_answers(
    watched: tuple[_RedisCluster, mock.Mock],
    monkeypatch: pytest.MonkeyPatch,
    hold: Hold,
):
    """A demoted node that answers redirects its commands itself."""
    client, answers = watched
    answers.return_value = True
    client._in_flight = 1
    hold(_node(client, DEMOTED))
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    await client._check_primaries()

    disconnect.assert_not_awaited()


async def test_cluster_client_keeps_commands_on_a_primary(
    watched: tuple[_RedisCluster, mock.Mock],
    monkeypatch: pytest.MonkeyPatch,
    hold: Hold,
):
    """Commands on a primary wait for it, as the cluster has not given up on it."""
    client, answers = watched
    client._in_flight = 1
    hold(_node(client, PRIMARY))
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    await client._check_primaries()

    answers.assert_not_awaited()
    disconnect.assert_not_awaited()


async def test_cluster_client_keeps_commands_without_a_topology(
    watched: tuple[_RedisCluster, mock.Mock],
    monkeypatch: pytest.MonkeyPatch,
    hold: Hold,
):
    """Without an answer from the cluster, the connections stay."""
    client, answers = watched
    monkeypatch.setattr(
        redis_cluster,
        "discover_topology",
        mock.AsyncMock(side_effect=RedisConnectionError("no node")),
    )
    client._in_flight = 1
    hold(_node(client, DEMOTED))
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    await client._check_primaries()

    answers.assert_not_awaited()
    disconnect.assert_not_awaited()


async def test_cluster_client_leaves_idle_nodes_alone(
    watched: tuple[_RedisCluster, mock.Mock],
    hold: Hold,
):
    """Without a connection that a command holds, no node is checked."""
    client, answers = watched
    client._in_flight = 1
    idle = hold(_node(client, DEMOTED))
    _node(client, DEMOTED)._free.append(idle)

    await client._check_primaries()

    assert isinstance(redis_cluster.discover_topology, mock.AsyncMock)
    redis_cluster.discover_topology.assert_not_awaited()
    answers.assert_not_awaited()


async def test_cluster_client_frees_commands_from_a_node_a_refresh_dropped(
    watched: tuple[_RedisCluster, mock.Mock],
    monkeypatch: pytest.MonkeyPatch,
    hold: Hold,
):
    """A node the client no longer knows of is checked while a command holds its connections."""
    client, answers = watched
    client._in_flight = 1
    node = _node(client, DEMOTED)
    hold(node)
    client._remember_nodes()
    del client.nodes_manager.startup_nodes[node.name]
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    await client._check_primaries()

    answers.assert_awaited_once_with(client, DEMOTED)
    disconnect.assert_awaited_once_with()


def test_cluster_client_forgets_a_dropped_node_once_idle(
    watched: tuple[_RedisCluster, mock.Mock],
    hold: Hold,
):
    """A dropped node is forgotten once no command holds its connections."""
    client, _ = watched
    node = _node(client, DEMOTED)
    connection = hold(node)
    client._remember_nodes()
    del client.nodes_manager.startup_nodes[node.name]
    assert any(known is node for known in client._remember_nodes())

    connection.is_connected = False

    assert all(known is not node for known in client._remember_nodes())


async def test_cluster_client_reports_a_hanging_node_once_as_info(
    watched: tuple[_RedisCluster, mock.Mock],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    hold: Hold,
):
    """A node that keeps hanging is reported once, as info since its commands are retried, and freed at every check."""
    client, _ = watched
    client._in_flight = 1
    hold(_node(client, DEMOTED))
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    with caplog.at_level(logging.INFO, logger=redis_cluster.logger.name):
        await client._check_primaries()
        await client._check_primaries()

    assert [
        (record.levelno, record.getMessage())
        for record in caplog.records
        if record.name == redis_cluster.logger.name
    ] == [
        (
            logging.INFO,
            (
                "Redis cluster node 10.0.0.1:1 is no longer a primary and does "
                "not answer; its commands are retried on the node that serves "
                "their slots now."
            ),
        )
    ]
    assert disconnect.await_count == 2


async def test_cluster_client_gives_up_a_topology_query_through_a_host_name_that_hangs(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    hold: Hold,
):
    """A host name's connection still held at the next check is closed, without a PING through the name."""
    client = create_cluster_client("redis+cluster://valkey", {})
    assert isinstance(client, _RedisCluster)
    answers = mock.AsyncMock()
    monkeypatch.setattr(redis_cluster, "_answers", answers)
    client._in_flight = 1
    connection = hold(client.nodes_manager.startup_nodes["valkey:6379"])

    await client._check_primaries()
    connection.disconnect.assert_not_awaited()
    with caplog.at_level(logging.WARNING, logger=redis_cluster.logger.name):
        await client._check_primaries()

    connection.disconnect.assert_awaited_once_with()
    answers.assert_not_awaited()
    assert [
        record.getMessage()
        for record in caplog.records
        if record.name == redis_cluster.logger.name
    ] == [
        (
            "Redis cluster node valkey:6379 did not answer a query for the "
            "cluster's topology; the client asks again."
        )
    ]


async def test_cluster_client_keeps_a_new_topology_query_through_a_host_name(
    hold: Hold,
):
    """A host name's connection that is idle or new at a check is left alone."""
    client = create_cluster_client("redis+cluster://valkey", {})
    assert isinstance(client, _RedisCluster)
    client._in_flight = 1
    seed = client.nodes_manager.startup_nodes["valkey:6379"]
    first = hold(seed)
    await client._check_primaries()
    seed._free.append(first)
    second = hold(seed)

    await client._check_primaries()

    first.disconnect.assert_not_awaited()
    second.disconnect.assert_not_awaited()


async def test_cluster_client_keeps_a_query_that_a_later_watch_finds(
    monkeypatch: pytest.MonkeyPatch, hold: Hold
):
    """A host name's connection busy at the end of a watch may run another query in the next one."""
    monkeypatch.setattr(redis_cluster, "PRIMARY_CHECK_INTERVAL", 0)
    client = create_cluster_client("redis+cluster://valkey", {})
    assert isinstance(client, _RedisCluster)
    connection = hold(client.nodes_manager.startup_nodes["valkey:6379"])

    await client._watch_primaries()
    await client._watch_primaries()

    connection.disconnect.assert_not_awaited()


ANNOUNCED = ("valkey-0.valkey", 6379)


@pytest.mark.parametrize(
    ("primary", "freed"),
    [
        pytest.param(True, False, id="primary"),
        pytest.param(False, True, id="demoted_and_silent"),
    ],
)
async def test_cluster_client_checks_a_node_announced_by_host_name_like_an_address(
    monkeypatch: pytest.MonkeyPatch, hold: Hold, primary: bool, freed: bool
):
    """A node the cluster announces by host name keeps its slow commands while it is a primary."""
    client = create_cluster_client("redis+cluster://valkey", {})
    assert isinstance(client, _RedisCluster)
    node = ClusterNode(*ANNOUNCED)
    client.nodes_manager.nodes_cache[node.name] = node
    monkeypatch.setattr(
        redis_cluster,
        "discover_topology",
        mock.AsyncMock(
            return_value=ClusterTopology(
                primaries=frozenset({ANNOUNCED} if primary else ()),
                nodes=frozenset({ANNOUNCED}),
            )
        ),
    )
    answers = mock.AsyncMock(return_value=False)
    monkeypatch.setattr(redis_cluster, "_answers", answers)
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)
    client._in_flight = 1
    connection = hold(node)

    await client._check_primaries()
    await client._check_primaries()

    connection.disconnect.assert_not_awaited()
    assert disconnect.await_count == (2 if freed else 0)
    if primary:
        answers.assert_not_awaited()
    else:
        answers.assert_awaited_with(client, ANNOUNCED)


async def test_cluster_client_watches_while_commands_are_in_flight(
    watched: tuple[_RedisCluster, mock.Mock], monkeypatch: pytest.MonkeyPatch
):
    """A command starts the watch, which checks until no command is in flight."""
    client, _ = watched
    monkeypatch.setattr(redis_cluster, "PRIMARY_CHECK_INTERVAL", 0.01)
    monkeypatch.setattr(RedisCluster, "execute_command", mock.AsyncMock())
    client._in_flight = 1
    checks = mock.AsyncMock()
    monkeypatch.setattr(client, "_check_primaries", checks)

    await client.execute_command("GET", "key")
    await client.execute_command("GET", "key")
    watch = client._primary_watch
    assert watch is not None
    await asyncio.sleep(0.05)
    assert not watch.done()
    client._in_flight = 0
    await asyncio.wait_for(watch, timeout=1)

    assert checks.await_count >= 2
    assert client._primary_watch is watch


async def test_cluster_client_watches_a_command_right_after_a_watch_ended(
    watched: tuple[_RedisCluster, mock.Mock], monkeypatch: pytest.MonkeyPatch
):
    """A command within an interval of the last check gets a watch, which checks once the interval is over."""
    client, _ = watched
    monkeypatch.setattr(redis_cluster, "PRIMARY_CHECK_INTERVAL", 0.2)
    monkeypatch.setattr(RedisCluster, "execute_command", mock.AsyncMock())
    checked_at: list[float] = []
    checks = mock.AsyncMock(
        side_effect=lambda: checked_at.append(client._primary_checked_at)
    )
    monkeypatch.setattr(client, "_check_primaries", checks)
    await client.execute_command("GET", "key")
    ended = client._primary_watch
    assert ended is not None
    await asyncio.wait_for(ended, timeout=1)

    client._in_flight = 1
    await client.execute_command("GET", "key")
    watch = client._primary_watch

    assert watch is not None
    assert watch is not ended
    assert checks.await_count == 1
    async with asyncio.timeout(1):
        while checks.await_count < 2:  # noqa: ASYNC110
            await asyncio.sleep(0.01)
    # asyncio may run a timer up to its clock resolution early.
    assert (
        checked_at[1] - checked_at[0]
        >= 0.2 - time.get_clock_info("monotonic").resolution
    )
    client._in_flight = 0
    await asyncio.wait_for(watch, timeout=1)


async def test_cluster_client_watches_pipelines(monkeypatch: pytest.MonkeyPatch):
    """A pipeline counts as in flight while it runs, a transaction too."""
    client = create_cluster_client("redis+cluster://10.0.0.1:1", {})
    assert isinstance(client, _RedisCluster)
    monkeypatch.setattr(client, "_check_primaries", mock.AsyncMock())
    in_flight = []

    async def execute(_pipe: ClusterPipeline, *_args: Any, **_kwargs: Any) -> list:  # noqa: RUF029
        in_flight.append(client._in_flight)
        return ["OK"]

    monkeypatch.setattr(ClusterPipeline, "execute", execute)

    assert await client.pipeline().execute() == ["OK"]
    assert await client.pipeline(transaction=True).execute() == ["OK"]

    assert in_flight == [1, 1]
    assert client._in_flight == 0
    assert client._primary_watch is not None


async def test_cluster_client_watches_commands_split_across_slots(
    monkeypatch: pytest.MonkeyPatch,
):
    """A command whose keys span slots is watched, the discovery redis-py runs before it too."""
    client = create_cluster_client("redis+cluster://10.0.0.1:1", {})
    assert isinstance(client, _RedisCluster)
    monkeypatch.setattr(client, "_check_primaries", mock.AsyncMock())
    node = _node(client, ("10.0.0.1", 1))
    client.nodes_manager.nodes_cache = {node.name: node}
    client.nodes_manager.slots_cache = {slot: [node] for slot in range(16384)}
    in_flight = []

    async def initialize(  # noqa: RUF029
        cluster: RedisCluster, *_args: Any, **_kwargs: Any
    ) -> RedisCluster:
        in_flight.append(("initialize", client._in_flight))
        cluster._initialize = False
        return cluster

    async def execute(_pipe: ClusterPipeline, *_args: Any, **_kwargs: Any) -> list:  # noqa: RUF029
        in_flight.append(("pipeline", client._in_flight))
        return [1, 0]

    monkeypatch.setattr(RedisCluster, "initialize", initialize)
    monkeypatch.setattr(ClusterPipeline, "execute", execute)

    assert key_slot(b"{a}x") != key_slot(b"{b}y")
    assert await client.exists("{a}x", "{b}y") == 1
    assert in_flight == [("initialize", 1), ("pipeline", 1)]


def test_cluster_client_rejects_a_shard_hint():
    """A shard hint is refused as redis-py refuses it."""
    client = create_cluster_client("redis+cluster://10.0.0.1:1", {})

    with pytest.raises(RedisClusterException):
        client.pipeline(shard_hint="node")


async def test_cluster_client_close_stops_the_watch(
    watched: tuple[_RedisCluster, mock.Mock], monkeypatch: pytest.MonkeyPatch
):
    """Closing the client cancels its watch."""
    client, _ = watched
    monkeypatch.setattr(RedisCluster, "execute_command", mock.AsyncMock())
    monkeypatch.setattr(client, "_check_primaries", mock.AsyncMock())
    await client.execute_command("GET", "key")
    watch = client._primary_watch
    assert watch is not None

    await client.aclose()
    await asyncio.wait({watch}, timeout=1)

    assert watch.cancelled()


@pytest.mark.parametrize("discovered", [False, True], ids=["no-topology", "topology"])
async def test_cluster_client_close_disconnects_every_node_once(
    monkeypatch: pytest.MonkeyPatch, discovered: bool
):
    """Closing the client disconnects its nodes, whether or not it has a topology.

    A subscription asks the startup nodes for the topology before the client's
    first command, which is what makes redis-py discover one.
    """
    client = create_cluster_client("redis+cluster://10.0.0.1:1,10.0.0.2:2", {})
    if discovered:
        primary = ClusterNode("10.0.0.3", 3)
        client.nodes_manager.nodes_cache = {primary.name: primary}
        client.nodes_manager.default_node = primary
    disconnected: list[str] = []

    async def disconnect(node: ClusterNode) -> None:  # noqa: RUF029
        disconnected.append(node.name)

    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    await client.aclose()

    assert sorted(disconnected) == [
        "10.0.0.1:1",
        "10.0.0.2:2",
        *(["10.0.0.3:3"] if discovered else []),
    ]


async def test_cluster_client_close_without_topology_closes_startup_nodes_after_a_failure(
    monkeypatch: pytest.MonkeyPatch,
):
    """A node that fails to disconnect leaves no startup node open, and its error is raised.

    A closed client keeps the nodes it knew but no topology. The first failure
    is raised, not a later one of a startup node.
    """
    client = create_cluster_client("redis+cluster://10.0.0.1:1,10.0.0.2:2", {})
    known = ClusterNode("10.0.0.3", 3)
    client.nodes_manager.nodes_cache = {known.name: known}
    errors = {
        name: RedisTimeoutError("Timed out closing connection after 5")
        for name in ("10.0.0.3:3", "10.0.0.1:1")
    }
    disconnected: list[str] = []

    async def disconnect(node: ClusterNode) -> None:  # noqa: RUF029
        disconnected.append(node.name)
        if (error := errors.get(node.name)) is not None:
            raise error

    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    with pytest.raises(RedisTimeoutError) as raised:
        await client.aclose()

    assert raised.value is errors["10.0.0.3:3"]
    assert sorted(disconnected) == ["10.0.0.1:1", "10.0.0.2:2", "10.0.0.3:3"]


async def test_answers(monkeypatch: pytest.MonkeyPatch):
    """A node answers if it replies to a PING in time, over a client it then closes."""
    monkeypatch.setattr(redis_cluster, "TOPOLOGY_QUERY_TIMEOUT", 0.05)
    clients = []

    def fake_node_client(_cluster: RedisCluster, host: str, port: int) -> mock.Mock:
        async def ping() -> bool:
            if host == "hung":
                await asyncio.Event().wait()
            if host == "down":
                msg = "refused"
                raise RedisConnectionError(msg)
            return True

        client = mock.Mock(ping=ping, aclose=mock.AsyncMock())
        clients.append(client)
        return client

    monkeypatch.setattr(redis_cluster, "node_client", fake_node_client)
    cluster = RedisCluster(host="a", port=1)

    assert await redis_cluster._answers(cluster, ("up", 1))
    assert not await redis_cluster._answers(cluster, ("hung", 1))
    assert not await redis_cluster._answers(cluster, ("down", 1))
    for client in clients:
        client.aclose.assert_awaited_once_with()


def _failing_seeds(
    monkeypatch: pytest.MonkeyPatch, client: RedisCluster, known: list[str]
) -> list[list[str]]:
    """Make the seeds of a client fail a refresh that the nodes it knows answer.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
        client: The client.
        known: The nodes of its last topology, as host:port.

    Returns:
        The startup nodes of each refresh, recorded as it runs.
    """
    seeds = set(client.nodes_manager.startup_nodes)
    client.nodes_manager.nodes_cache = {
        name: ClusterNode(*name.split(":")) for name in known
    }
    asked: list[list[str]] = []

    async def initialize(  # noqa: RUF029
        self: RedisCluster, *_args: Any, **_kwargs: Any
    ) -> RedisCluster:
        startup = sorted(self.nodes_manager.startup_nodes)
        asked.append(startup)
        if seeds & set(startup):
            msg = "Redis Cluster cannot be connected."
            raise RedisClusterException(msg)
        return self

    monkeypatch.setattr(RedisCluster, "initialize", initialize)
    return asked


async def test_cluster_client_asks_known_nodes_when_the_seeds_fail(
    monkeypatch: pytest.MonkeyPatch,
):
    """Before redis-py 8.2, a refresh that the host name fails asks the known nodes."""
    monkeypatch.setattr(redis_cluster, "_REDIS_ASKS_KNOWN_NODES", False)
    client = create_cluster_client("redis+cluster://valkey:6379", {})
    asked = _failing_seeds(monkeypatch, client, ["10.0.0.1:6379", "valkey:6379"])

    try:
        assert await client.initialize() is client
    finally:
        await client.aclose()

    assert asked == [["valkey:6379"], ["10.0.0.1:6379"]]
    assert list(client.nodes_manager.startup_nodes) == ["valkey:6379"]


@pytest.mark.parametrize(
    ("url", "known", "redis_asks"),
    [
        pytest.param(
            "redis+cluster://valkey", ["10.0.0.1:6379"], True, id="redis_asks"
        ),
        pytest.param("redis+cluster://valkey", [], False, id="no_known_nodes"),
        pytest.param(
            "redis+cluster://10.0.0.2", ["10.0.0.1:6379"], False, id="addresses"
        ),
    ],
)
async def test_cluster_client_raises_when_the_seeds_fail(
    monkeypatch: pytest.MonkeyPatch, url: str, known: list[str], redis_asks: bool
):
    """No known node is asked where redis-py does it or the seeds are the known nodes."""
    monkeypatch.setattr(redis_cluster, "_REDIS_ASKS_KNOWN_NODES", redis_asks)
    client = create_cluster_client(url, {})
    asked = _failing_seeds(monkeypatch, client, known)

    try:
        with pytest.raises(RedisClusterException):
            await client.initialize()
    finally:
        await client.aclose()

    assert len(asked) == 1


@pytest.mark.parametrize(
    ("failures", "waits"),
    [
        pytest.param(2, [2, 4], id="answered_by_a_retry"),
        pytest.param(4, [2, 4, 8], id="failed_after_the_last_retry"),
    ],
)
async def test_cluster_client_waits_between_attempts(
    monkeypatch: pytest.MonkeyPatch, failures: int, waits: list[float]
):
    """A command waits for the retry's backoff between its attempts, whichever redis-py runs it."""
    client = create_cluster_client(
        "redis+cluster://10.0.0.1:1",
        {"retry": Retry(ExponentialBackoff(cap=10, base=1), 3)},
    )
    assert isinstance(client, _RedisCluster)
    monkeypatch.setattr(client, "_ensure_primary_watch", mock.Mock())
    monkeypatch.setattr(RedisCluster, "initialize", mock.AsyncMock())
    monkeypatch.setattr(
        RedisCluster,
        "_determine_nodes",
        mock.AsyncMock(return_value=[_node(client, ("10.0.0.1", 1))]),
    )
    monkeypatch.setattr(
        RedisCluster,
        "_execute_command",
        mock.AsyncMock(
            side_effect=[RedisConnectionError("refused")] * failures + [b"value"]
        ),
    )
    sleep = mock.AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep)

    if failures > 3:
        with pytest.raises(RedisConnectionError):
            await client.execute_command("GET", "key")
    else:
        assert await client.execute_command("GET", "key") == b"value"

    assert [call.args[0] for call in sleep.await_args_list] == waits


async def test_cluster_client_fetches_the_command_table_once(
    monkeypatch: pytest.MonkeyPatch,
):
    """A refresh points the commands parser at the new default node without asking it for the command table.

    Before redis-py 8.2, a refresh that asked a primary that had gone down
    failed its command at once.
    """
    client = create_cluster_client("redis+cluster://10.0.0.1:1", {})
    assert isinstance(client, _RedisCluster)
    monkeypatch.setattr(client, "_ensure_primary_watch", mock.Mock())
    table = {
        "get": {
            "name": "get",
            "arity": 2,
            "flags": ["readonly"],
            "first_key_pos": 1,
            "last_key_pos": 1,
            "step_count": 1,
        }
    }
    first = mock.Mock(execute_command=mock.AsyncMock(return_value=table))
    down = mock.Mock(
        execute_command=mock.AsyncMock(side_effect=RedisConnectionError("refused"))
    )
    defaults = [first, down]

    async def refresh(  # noqa: RUF029
        self: NodesManager, *_args: Any, **_kwargs: Any
    ) -> None:
        self.default_node = defaults.pop(0)

    monkeypatch.setattr(NodesManager, "initialize", refresh)

    for _ in range(2):
        client._initialize = True
        await client.initialize()

    assert client.commands_parser.node is down
    assert client.commands_parser.commands == table
    first.execute_command.assert_awaited_once_with("COMMAND")
    down.execute_command.assert_not_awaited()


def test_cluster_client_retry():
    """Commands and pipelines retry as the passed retry policy says."""
    passed = Retry(ConstantBackoff(0.5), 3)

    assert (
        create_cluster_client("redis+cluster://a:1", {"retry": passed}).retry is passed
    )


@pytest.mark.parametrize(
    ("url", "dynamic"),
    [
        pytest.param("redis+cluster://valkey:6379", False, id="host_name"),
        pytest.param("redis+cluster://valkey,10.0.0.2", False, id="mixed"),
        pytest.param("redis+cluster://10.0.0.1,[::1]:7000", True, id="addresses"),
    ],
)
def test_cluster_client_keeps_a_host_name_as_startup_node(url: str, dynamic: bool):
    """A host name stays a startup node; addresses give way to the discovered nodes."""
    client = create_cluster_client(url, {})

    assert client.nodes_manager._dynamic_startup_nodes is dynamic


async def test_execute_pipeline():
    """The batch is queued on a fresh pipeline in the transaction mode asked for."""
    client = mock.Mock()
    pipe = client.pipeline.return_value
    pipe.execute = mock.AsyncMock(return_value=[b"value"])

    assert await redis_cluster.execute_pipeline(client, lambda p: p.get("key")) == [
        b"value"
    ]
    client.pipeline.assert_called_once_with(transaction=False)
    pipe.get.assert_called_once_with("key")
    await redis_cluster.execute_pipeline(client, lambda p: None, transaction=None)
    client.pipeline.assert_called_with()
