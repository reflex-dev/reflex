"""Tests for the Redis Cluster clients, their URL format and the key layout of a token."""

import asyncio
import time
from typing import Any
from unittest import mock

import pytest
import redis.asyncio.retry
from redis.asyncio import Redis, RedisCluster
from redis.asyncio.cluster import ClusterNode
from redis.asyncio.connection import SSLConnection
from redis.asyncio.retry import Retry
from redis.backoff import ConstantBackoff
from redis.crc import key_slot
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import RedisError, ResponseError
from reflex_base.state.token import BaseStateToken, StateToken

from reflex.istate.manager.redis import StateManagerRedis
from reflex.state import BaseState
from reflex.utils import redis_cluster
from reflex.utils.redis_cluster import (
    DEFAULT_CLUSTER_CONNECT_TIMEOUT,
    ClusterTopology,
    ClusterUrl,
    _RedisCluster,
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


@pytest.fixture
def watched(monkeypatch: pytest.MonkeyPatch) -> tuple[_RedisCluster, mock.Mock]:
    """A cluster client whose topology and node probes the test sets.

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        The client, and the mock of whether a node answers.
    """
    client = create_cluster_client("redis+cluster://a:1,b:2", {})
    assert isinstance(client, _RedisCluster)
    monkeypatch.setattr(
        redis_cluster,
        "discover_topology",
        mock.AsyncMock(
            return_value=ClusterTopology(
                primaries=frozenset({("b", 2)}),
                nodes=frozenset({("a", 1), ("b", 2)}),
            )
        ),
    )
    answers = mock.AsyncMock(return_value=False)
    monkeypatch.setattr(redis_cluster, "_answers", answers)
    return client, answers


async def test_cluster_client_frees_commands_from_a_demoted_node_that_hangs(
    watched: tuple[_RedisCluster, mock.Mock],
    monkeypatch: pytest.MonkeyPatch,
):
    """Commands waiting on a node that is no primary and does not answer fail."""
    client, answers = watched
    client._in_flight = 1
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    await client._check_primaries()

    answers.assert_awaited_once_with(client, ("a", 1))
    disconnect.assert_awaited_once_with()


async def test_cluster_client_keeps_commands_on_a_node_that_answers(
    watched: tuple[_RedisCluster, mock.Mock],
    monkeypatch: pytest.MonkeyPatch,
):
    """A demoted node that answers redirects its commands itself."""
    client, answers = watched
    answers.return_value = True
    client._in_flight = 1
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    await client._check_primaries()

    disconnect.assert_not_awaited()


async def test_cluster_client_keeps_commands_on_a_primary(
    watched: tuple[_RedisCluster, mock.Mock],
    monkeypatch: pytest.MonkeyPatch,
):
    """Commands on a primary wait for it, as the cluster has not given up on it."""
    client, answers = watched
    client._in_flight = 1
    del client.nodes_manager.startup_nodes["a:1"]
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    await client._check_primaries()

    answers.assert_not_awaited()
    disconnect.assert_not_awaited()


async def test_cluster_client_keeps_commands_without_a_topology(
    watched: tuple[_RedisCluster, mock.Mock], monkeypatch: pytest.MonkeyPatch
):
    """Without an answer from the cluster, the connections stay."""
    client, answers = watched
    monkeypatch.setattr(
        redis_cluster,
        "discover_topology",
        mock.AsyncMock(side_effect=RedisConnectionError("no node")),
    )
    client._in_flight = 1
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(ClusterNode, "disconnect", disconnect)

    await client._check_primaries()

    answers.assert_not_awaited()
    disconnect.assert_not_awaited()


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


async def test_cluster_client_retries_with_backoff(monkeypatch: pytest.MonkeyPatch):
    """Connection errors are retried with the backoff of the client's policy."""
    sleeps = []

    async def sleep(seconds: float) -> None:  # noqa: RUF029
        sleeps.append(seconds)

    monkeypatch.setattr(redis.asyncio.retry, "sleep", sleep)
    command = mock.AsyncMock(
        side_effect=[RedisConnectionError("down"), RedisConnectionError("down"), "OK"]
    )
    monkeypatch.setattr(RedisCluster, "execute_command", command)
    client = create_cluster_client(
        "redis+cluster://a:1", {"retry": Retry(ConstantBackoff(0.5), 3)}
    )

    assert await client.execute_command("GET", "key") == "OK"
    assert command.await_count == 3
    assert sleeps == [0.5, 0.5]
    assert client.retry.get_retries() == 0


async def test_cluster_client_watches_a_retry_after_the_watch_ended(
    watched: tuple[_RedisCluster, mock.Mock], monkeypatch: pytest.MonkeyPatch
):
    """A retry gets a watch of its own when the last one ended during the backoff."""
    client, _ = watched
    monkeypatch.setattr(redis_cluster, "PRIMARY_CHECK_INTERVAL", 0.01)
    monkeypatch.setattr(client, "_check_primaries", mock.AsyncMock())
    watches: list[asyncio.Task[None] | None] = []

    async def command(*_args: Any, **_kwargs: Any) -> str:  # noqa: RUF029
        watches.append(client._primary_watch)
        if len(watches) == 1:
            msg = "down"
            raise RedisConnectionError(msg)
        return "OK"

    async def sleep(_seconds: float) -> None:
        # No command holds a connection during the backoff, so the watch ends.
        assert watches[0] is not None
        await asyncio.wait_for(watches[0], timeout=1)

    monkeypatch.setattr(RedisCluster, "execute_command", command)
    monkeypatch.setattr(redis.asyncio.retry, "sleep", sleep)

    assert await client.execute_command("GET", "key") == "OK"
    retried = watches[1]
    assert retried is not None
    assert retried is not watches[0]
    assert not retried.done()
    await asyncio.wait_for(retried, timeout=1)


async def test_cluster_client_raises_other_errors_at_once(
    monkeypatch: pytest.MonkeyPatch,
):
    """Errors that redis-py's cluster client does not retry are raised at once."""
    command = mock.AsyncMock(side_effect=ResponseError("WRONGTYPE"))
    monkeypatch.setattr(RedisCluster, "execute_command", command)
    client = create_cluster_client(
        "redis+cluster://a:1",
        {"retry": Retry(ConstantBackoff(0), 3), "retry_on_error": [RedisError]},
    )

    with pytest.raises(ResponseError):
        await client.execute_command("GET", "key")
    assert command.await_count == 1


async def test_cluster_pipeline_rebuilds_after_failure(monkeypatch: pytest.MonkeyPatch):
    """One retry budget covers the whole pipeline, which redis-py resets on error."""
    client = create_cluster_client(
        "redis+cluster://a:1", {"retry": Retry(ConstantBackoff(0), 2)}
    )
    pipelines = [mock.Mock() for _ in range(3)]
    for pipe in pipelines:
        pipe.execute = mock.AsyncMock(side_effect=RedisConnectionError("down"))
    monkeypatch.setattr(client, "pipeline", mock.Mock(side_effect=pipelines))
    with pytest.raises(RedisConnectionError):
        await redis_cluster.execute_pipeline(client, lambda pipe: pipe.get("key"))
    for pipe in pipelines:
        pipe.get.assert_called_once_with("key")
        pipe.execute.assert_awaited_once_with()
