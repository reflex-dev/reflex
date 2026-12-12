"""Tests for the Redis Sentinel client factories and their URL format."""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Iterator
from typing import Any
from unittest import mock

import pytest
from redis.asyncio.connection import BlockingConnectionPool
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import NoPermissionError, ResponseError
from redis.sentinel import MasterNotFoundError

from reflex.utils import redis_client
from reflex.utils.redis_client import (
    DEFAULT_SENTINEL_SOCKET_TIMEOUT,
    SentinelUrl,
    _master_address,
    _Sentinel,
    _SentinelConnectionPool,
    _SentinelManagedConnection,
    _SentinelManagedSSLConnection,
    _SyncSentinel,
    _SyncSentinelConnectionPool,
    _SyncSentinelManagedConnection,
    create_sentinel_client,
    create_sentinel_client_sync,
    parse_sentinel_url,
)

URL = "redis+sentinel://:secret@s1,s2:26380/mymaster/1?sentinel_password=watch"
EXAMPLE = "redis+sentinel://sentinel-1:26379,sentinel-2:26379/mymaster"
POOL_LIMITS = (3, 5.0)


def test_parse_sentinel_url_minimal():
    """A host without a port gets the Sentinel port, and the database defaults to 0."""
    assert parse_sentinel_url("redis+sentinel://sentinel/mymaster") == SentinelUrl(
        sentinels=[("sentinel", 26379)],
        service_name="mymaster",
        min_other_sentinels=0,
        sentinel_kwargs={
            "socket_timeout": DEFAULT_SENTINEL_SOCKET_TIMEOUT,
            "socket_connect_timeout": DEFAULT_SENTINEL_SOCKET_TIMEOUT,
        },
        connection_kwargs={},
    )


def test_parse_sentinel_url_full():
    """Credentials, database and options go to the master, sentinel_* to the Sentinels."""
    parsed = parse_sentinel_url(
        "redis+sentinel://app:s%40cret@s1:26380,10.0.0.2,[::1]:26381/my%2Fmaster/2"
        "?client_name=app&health_check_interval=5&sentinel_username=watch"
        "&sentinel_password=p%26w&sentinel_socket_timeout=0.5&min_other_sentinels=1"
    )

    assert parsed == SentinelUrl(
        sentinels=[("s1", 26380), ("10.0.0.2", 26379), ("::1", 26381)],
        service_name="my/master",
        min_other_sentinels=1,
        sentinel_kwargs={
            "socket_timeout": 0.5,
            "socket_connect_timeout": 0.5,
            "username": "watch",
            "password": "p&w",
        },
        connection_kwargs={
            "username": "app",
            "password": "s@cret",
            "db": 2,
            "client_name": "app",
            "health_check_interval": 5,
        },
    )


def test_parse_sentinel_url_password_only():
    """A password without a username authenticates the master as the default user."""
    parsed = parse_sentinel_url("redis+sentinel://:secret@sentinel/mymaster")

    assert parsed.connection_kwargs == {"password": "secret"}


def test_parse_sentinel_url_tls():
    """rediss+sentinel:// reaches the Sentinels and the master over TLS alike."""
    parsed = parse_sentinel_url(
        "rediss+sentinel://sentinel/mymaster?ssl_cert_reqs=none&ssl_check_hostname=false"
    )

    assert parsed.connection_kwargs == {
        "ssl": True,
        "ssl_cert_reqs": "none",
        "ssl_check_hostname": False,
    }
    assert parsed.sentinel_kwargs == {
        "socket_timeout": DEFAULT_SENTINEL_SOCKET_TIMEOUT,
        "socket_connect_timeout": DEFAULT_SENTINEL_SOCKET_TIMEOUT,
        "ssl": True,
        "ssl_cert_reqs": "none",
        "ssl_check_hostname": False,
    }


@pytest.mark.parametrize(
    ("url", "message"),
    [
        (
            "redis://sentinel/mymaster",
            "REFLEX_REDIS_URL must start with redis+sentinel:// or rediss+sentinel://.",
        ),
        (
            "redis+sentinel:///mymaster",
            f"REFLEX_REDIS_URL must name at least one Sentinel, e.g. {EXAMPLE}.",
        ),
        (
            "redis+sentinel://user@/mymaster",
            f"REFLEX_REDIS_URL must name at least one Sentinel, e.g. {EXAMPLE}.",
        ),
        (
            "redis+sentinel://s1,/mymaster",
            "REFLEX_REDIS_URL has a Sentinel address without a host: ''.",
        ),
        (
            "redis+sentinel://s1:port/mymaster",
            "REFLEX_REDIS_URL has an invalid Sentinel address 's1:port'.",
        ),
        (
            "redis+sentinel://s1:0/mymaster",
            "REFLEX_REDIS_URL has a Sentinel address with port 0: 's1:0'.",
        ),
        (
            "redis+sentinel://s1",
            f"REFLEX_REDIS_URL must name the master set in its path, e.g. {EXAMPLE}.",
        ),
        (
            "redis+sentinel://s1/?db=1",
            f"REFLEX_REDIS_URL must name the master set in its path, e.g. {EXAMPLE}.",
        ),
        (
            "redis+sentinel://s1/mymaster/zero",
            "REFLEX_REDIS_URL must have a database number after the master set, got 'zero'.",
        ),
        (
            "redis+sentinel://s1/mymaster?sentinel_db=1&sentinel_ssl=1",
            "REFLEX_REDIS_URL has unknown Sentinel options: sentinel_db, sentinel_ssl.",
        ),
        (
            "redis+sentinel://s1/mymaster?min_other_sentinels=1.5",
            "REFLEX_REDIS_URL must have a non-negative number as min_other_sentinels, got '1.5'.",
        ),
        (
            "redis+sentinel://s1/mymaster?sentinel_socket_timeout=-1",
            "REFLEX_REDIS_URL must have a non-negative number as sentinel_socket_timeout, got '-1'.",
        ),
        (
            "redis+sentinel://s1/mymaster?sentinel_socket_timeout=0",
            "REFLEX_REDIS_URL must have a sentinel_socket_timeout greater than 0, got 0.0.",
        ),
        (
            "redis+sentinel://s1/mymaster?timeout=0.5&max_connections=2",
            (
                "REFLEX_REDIS_URL must not set max_connections or timeout for Sentinel: "
                "REFLEX_REDIS_MAX_CONNECTIONS and REFLEX_REDIS_POOL_TIMEOUT set the "
                "pool's limits, which Reflex checks against its subscriptions and the "
                "state lock."
            ),
        ),
    ],
)
def test_parse_sentinel_url_rejects(url: str, message: str):
    """A URL that cannot name a master is rejected with what is wrong with it."""
    with pytest.raises(ValueError) as error:
        parse_sentinel_url(url)

    assert str(error.value) == message


def test_create_sentinel_client():
    """The asynchronous client follows the master with the options of the URL."""
    redis = create_sentinel_client(URL, {"socket_timeout": None, "db": 5}, POOL_LIMITS)

    pool = redis.connection_pool
    assert type(pool) is _SentinelConnectionPool
    assert isinstance(pool, BlockingConnectionPool)
    assert (pool.max_connections, pool.timeout) == POOL_LIMITS
    assert pool.service_name == "mymaster"
    assert pool.is_master
    assert redis.auto_close_connection_pool
    assert {
        name: pool.connection_kwargs[name]
        for name in ("db", "password", "socket_timeout")
    } == {"db": 1, "password": "secret", "socket_timeout": None}
    sentinels = [
        sentinel.connection_pool.connection_kwargs
        for sentinel in pool.sentinel_manager.sentinels
    ]
    assert [(kwargs["host"], kwargs["port"]) for kwargs in sentinels] == [
        ("s1", 26379),
        ("s2", 26380),
    ]
    for kwargs in sentinels:
        assert kwargs["password"] == "watch"
        assert kwargs["socket_timeout"] == DEFAULT_SENTINEL_SOCKET_TIMEOUT
        assert kwargs["retry"].get_retries() == 0


def test_create_sentinel_client_tls():
    """A rediss+sentinel:// URL connects to the master over TLS."""
    redis = create_sentinel_client("rediss+sentinel://s1/mymaster", {}, POOL_LIMITS)

    assert redis.connection_pool.connection_class is _SentinelManagedSSLConnection


async def test_blocking_sentinel_pool_waits_for_release(
    monkeypatch: pytest.MonkeyPatch,
):
    """At the cap, a caller waits for a free connection to the master."""
    pool = create_sentinel_client(URL, {}, POOL_LIMITS).connection_pool
    monkeypatch.setattr(pool, "ensure_connection", mock.AsyncMock())
    monkeypatch.setattr(pool, "_watch_master", mock.AsyncMock())

    connections = [await pool.get_connection() for _ in range(3)]
    waiter = asyncio.create_task(pool.get_connection())
    await asyncio.sleep(0.05)
    assert not waiter.done()

    await pool.release(connections[0])
    assert await asyncio.wait_for(waiter, timeout=1) is connections[0]
    for connection in connections[1:]:
        await pool.release(connection)
    await pool.disconnect()


async def test_sentinel_client_close_disconnects_sentinels():
    """Closing the client closes its connections to the Sentinels as well."""
    redis = create_sentinel_client(URL, {}, POOL_LIMITS)
    pool = redis.connection_pool
    assert isinstance(pool, _SentinelConnectionPool)
    patchers = [
        mock.patch.object(sentinel.connection_pool, "disconnect", mock.AsyncMock())
        for sentinel in pool.sentinel_manager.sentinels
    ]
    disconnects = [patcher.start() for patcher in patchers]
    try:
        # A master lookup that found a new master closes the idle connections only.
        await pool.disconnect(inuse_connections=False)
        for disconnect in disconnects:
            disconnect.assert_not_awaited()

        await redis.aclose()
        for disconnect in disconnects:
            disconnect.assert_awaited_once_with()
    finally:
        for patcher in patchers:
            patcher.stop()


def test_create_sentinel_client_sync():
    """The synchronous client follows the master and closes the Sentinels with it."""
    redis = create_sentinel_client_sync(URL, {"socket_timeout": None})

    pool = redis.connection_pool
    assert type(pool) is _SyncSentinelConnectionPool
    assert (pool.service_name, pool.connection_kwargs["db"]) == ("mymaster", 1)
    assert pool.connection_kwargs["socket_timeout"] is None
    patchers = [
        mock.patch.object(sentinel.connection_pool, "disconnect")
        for sentinel in pool.sentinel_manager.sentinels
    ]
    disconnects = [patcher.start() for patcher in patchers]
    try:
        redis.close()
        for disconnect in disconnects:
            disconnect.assert_called_once_with()
    finally:
        for patcher in patchers:
            patcher.stop()


def _sentinel_state(**flags: bool) -> dict[str, Any]:
    """Build a SENTINEL MASTER reply for a master at 10.0.0.1:6379.

    Args:
        flags: Flags that differ from a healthy master's.

    Returns:
        The reply, as redis-py parses it.
    """
    return {
        "ip": "10.0.0.1",
        "port": 6379,
        "num-other-sentinels": 2,
        "is_master": True,
        "is_sdown": False,
        "is_odown": False,
        **flags,
    }


@pytest.mark.parametrize(
    ("state", "address", "min_other_sentinels", "master"),
    [
        (_sentinel_state(), ("10.0.0.1", "6379"), 0, ("10.0.0.1", 6379)),
        (_sentinel_state(), (b"10.0.0.1", b"6379"), 2, ("10.0.0.1", 6379)),
        (_sentinel_state(), None, 0, None),
        (_sentinel_state(), ("10.0.0.1", "6379"), 3, None),
        (_sentinel_state(is_sdown=True), ("10.0.0.1", "6379"), 0, None),
        (_sentinel_state(is_odown=True), ("10.0.0.1", "6379"), 0, None),
        (_sentinel_state(is_master=False), ("10.0.0.1", "6379"), 0, None),
        (_sentinel_state(is_odown=True), ("10.0.0.2", "6379"), 0, ("10.0.0.2", 6379)),
    ],
    ids=[
        "master",
        "bytes",
        "unknown",
        "too-few-sentinels",
        "sdown",
        "odown",
        "not-a-master",
        "promoted-replica",
    ],
)
def test_master_address(
    state: dict[str, Any],
    address: Any,
    min_other_sentinels: int,
    master: tuple[str, int] | None,
):
    """A Sentinel names the master it sees up, or the replica it just promoted."""
    assert _master_address(state, address, min_other_sentinels) == master


class FakeSentinelClient:
    """A Sentinel that answers master lookups with a set reply or error."""

    def __init__(self, name: str, reply: tuple[dict[str, Any], Any] | Exception):
        """Create the Sentinel.

        Args:
            name: The Sentinel's host.
            reply: The SENTINEL MASTER and GET-MASTER-ADDR-BY-NAME replies, or
                the error that the lookup raises.
        """
        self.connection_pool = mock.Mock(
            connection_kwargs={"host": name, "port": 26379}
        )
        self.reply = reply
        self.commands: list[tuple[str, str]] = []

    def sentinel_master(self, service_name: str) -> None:
        """Queue SENTINEL MASTER.

        Args:
            service_name: The master set.
        """
        self.commands.append(("SENTINEL MASTER", service_name))

    def sentinel_get_master_addr_by_name(self, service_name: str) -> None:
        """Queue SENTINEL GET-MASTER-ADDR-BY-NAME.

        Args:
            service_name: The master set.
        """
        self.commands.append(("SENTINEL GET-MASTER-ADDR-BY-NAME", service_name))

    def execute_sync(self) -> list[Any]:
        """Run the queued commands.

        Returns:
            Their replies.

        Raises:
            Exception: The error set as the reply.
        """
        if isinstance(self.reply, Exception):
            raise self.reply
        return list(self.reply)

    async def execute(self) -> list[Any]:
        """Run the queued commands.

        Returns:
            Their replies.
        """
        return self.execute_sync()


class FakeAsyncSentinelClient(FakeSentinelClient):
    """An asynchronous Sentinel client whose pipeline is the Sentinel itself."""

    @contextlib.asynccontextmanager
    async def pipeline(self, transaction: bool) -> AsyncIterator[Any]:
        """Open a pipeline without a transaction.

        Args:
            transaction: Whether to wrap the commands in MULTI/EXEC.

        Yields:
            The pipeline.
        """
        assert not transaction
        yield self


class FakeSyncSentinelClient(FakeSentinelClient):
    """A synchronous Sentinel client whose pipeline is the Sentinel itself."""

    @contextlib.contextmanager
    def pipeline(self, transaction: bool) -> Iterator[Any]:
        """Open a pipeline without a transaction.

        Args:
            transaction: Whether to wrap the commands in MULTI/EXEC.

        Yields:
            The pipeline.
        """
        assert not transaction
        yield mock.Mock(
            sentinel_master=self.sentinel_master,
            sentinel_get_master_addr_by_name=self.sentinel_get_master_addr_by_name,
            execute=self.execute_sync,
        )


async def _discover(sentinel: _Sentinel | _SyncSentinel) -> tuple[str, int]:
    """Ask a Sentinel client of either kind for the master of mymaster.

    Args:
        sentinel: The Sentinel client.

    Returns:
        The master's host and port.
    """
    if isinstance(sentinel, _Sentinel):
        return await sentinel.discover_master("mymaster")
    return sentinel.discover_master("mymaster")


@pytest.mark.parametrize(
    ("sentinel_class", "fake_class"),
    [(_Sentinel, FakeAsyncSentinelClient), (_SyncSentinel, FakeSyncSentinelClient)],
    ids=["async", "sync"],
)
async def test_discover_master(
    monkeypatch: pytest.MonkeyPatch,
    sentinel_class: type[_Sentinel | _SyncSentinel],
    fake_class: type[FakeSentinelClient],
):
    """The first Sentinel that names a master is asked first from then on."""
    sentinel = sentinel_class([("s1", 26379)])
    down = fake_class("s1", RedisConnectionError("Connection refused"))
    unaware = fake_class("s2", ResponseError("No such master with that name"))
    stale = fake_class("s3", (_sentinel_state(is_sdown=True), ("10.0.0.1", "6379")))
    answering = fake_class("s4", (_sentinel_state(), ("10.0.0.2", "6380")))
    monkeypatch.setattr(sentinel, "sentinels", [down, unaware, stale, answering])

    assert await _discover(sentinel) == ("10.0.0.2", 6380)
    assert sentinel.sentinels == [answering, unaware, stale, down]
    assert answering.commands == [
        ("SENTINEL MASTER", "mymaster"),
        ("SENTINEL GET-MASTER-ADDR-BY-NAME", "mymaster"),
    ]


@pytest.mark.parametrize(
    ("sentinel_class", "fake_class"),
    [(_Sentinel, FakeAsyncSentinelClient), (_SyncSentinel, FakeSyncSentinelClient)],
    ids=["async", "sync"],
)
async def test_discover_master_not_found(
    monkeypatch: pytest.MonkeyPatch,
    sentinel_class: type[_Sentinel | _SyncSentinel],
    fake_class: type[FakeSentinelClient],
):
    """Without a Sentinel naming a master, the error says which ones failed and why."""
    sentinel = sentinel_class([("s1", 26379)])
    monkeypatch.setattr(
        sentinel,
        "sentinels",
        [
            fake_class("s1", RedisConnectionError("Connection refused")),
            fake_class("s2", ResponseError("No such master with that name")),
            fake_class("s3", (_sentinel_state(is_odown=True), ("10.0.0.1", "6379"))),
            fake_class(
                "s4", NoPermissionError("no permissions to run 'sentinel|master'")
            ),
        ],
    )

    with pytest.raises(MasterNotFoundError) as error:
        await _discover(sentinel)

    assert str(error.value) == (
        "No master found for 'mymaster' : "
        "s1:26379 - ConnectionError: Connection refused, "
        "s2:26379 - ResponseError: No such master with that name, "
        "s4:26379 - NoPermissionError: no permissions to run 'sentinel|master'"
    )


async def test_sentinel_connection_reconnects_to_the_current_master(
    monkeypatch: pytest.MonkeyPatch,
):
    """A command sent on a closed connection goes to the master the Sentinels name now."""
    pool = create_sentinel_client(URL, {}, POOL_LIMITS).connection_pool
    monkeypatch.setattr(
        pool, "get_master_address", mock.AsyncMock(return_value=("new-master", 6380))
    )
    connection = pool.make_connection()
    assert isinstance(connection, _SentinelManagedConnection)
    connection.host, connection.port = "old-master", 6379
    writer = mock.Mock(drain=mock.AsyncMock())

    async def connect_check_health(**kwargs: Any) -> None:  # noqa: RUF029
        connection._reader, connection._writer = mock.Mock(), writer

    monkeypatch.setattr(connection, "connect_check_health", connect_check_health)

    await connection.send_packed_command(b"PING", check_health=False)

    assert (connection.host, connection.port) == ("new-master", 6380)
    writer.writelines.assert_called_once_with([b"PING"])


def test_sync_sentinel_connection_reconnects_to_the_current_master(
    monkeypatch: pytest.MonkeyPatch,
):
    """A synchronous command on a closed connection goes to the current master too."""
    pool = create_sentinel_client_sync(URL, {}).connection_pool
    assert isinstance(pool, _SyncSentinelConnectionPool)
    # The connections ask the pool through a proxy, which asks the Sentinels.
    monkeypatch.setattr(
        pool.sentinel_manager,
        "discover_master",
        mock.Mock(return_value=("new-master", 6380)),
    )
    connection = pool.make_connection()
    assert isinstance(connection, _SyncSentinelManagedConnection)
    connection.host, connection.port = "old-master", 6379
    sock = mock.Mock()

    def connect_check_health(**kwargs: Any) -> None:
        connection._sock = sock

    monkeypatch.setattr(connection, "connect_check_health", connect_check_health)

    connection.send_packed_command([b"PING"], check_health=False)

    assert (connection.host, connection.port) == ("new-master", 6380)
    sock.sendall.assert_called_once_with(b"PING")


async def test_sentinel_pool_release_closes_connections_to_an_old_master(
    monkeypatch: pytest.MonkeyPatch,
):
    """A connection returned after the master moved is closed, so it reconnects."""
    pool = create_sentinel_client(URL, {}, POOL_LIMITS).connection_pool
    assert isinstance(pool, _SentinelConnectionPool)
    monkeypatch.setattr(pool, "ensure_connection", mock.AsyncMock())
    monkeypatch.setattr(pool, "_watch_master", mock.AsyncMock())
    old, current = await pool.get_connection(), await pool.get_connection()
    assert isinstance(old, _SentinelManagedConnection)
    assert isinstance(current, _SentinelManagedConnection)
    old.host, old.port = "old-master", 6379
    current.host, current.port = "new-master", 6380
    disconnects = {}
    for connection in (old, current):
        disconnects[connection] = mock.AsyncMock()
        monkeypatch.setattr(connection, "disconnect", disconnects[connection])
    pool.master_address = ("new-master", 6380)

    await pool.release(old)
    await pool.release(current)

    disconnects[old].assert_awaited_once_with()
    disconnects[current].assert_not_awaited()
    assert pool._available_connections == [old, current]


async def _awaited(awaitable_mock: mock.AsyncMock, count: int) -> None:
    """Wait until a mock has been awaited a number of times.

    Args:
        awaitable_mock: The mock.
        count: The number of awaits.
    """
    while awaitable_mock.await_count < count:  # noqa: ASYNC110
        await asyncio.sleep(0.01)


async def test_sentinel_pool_checks_the_master_in_the_background(
    monkeypatch: pytest.MonkeyPatch,
):
    """The Sentinels are asked once per interval while a connection is in use, and not after."""
    monkeypatch.setattr(redis_client, "MASTER_CHECK_INTERVAL", 0.01)
    pool = create_sentinel_client(URL, {}, POOL_LIMITS).connection_pool
    assert isinstance(pool, _SentinelConnectionPool)
    monkeypatch.setattr(pool, "ensure_connection", mock.AsyncMock())
    discover = mock.AsyncMock(return_value=("master", 6379))
    monkeypatch.setattr(pool.sentinel_manager, "discover_master", discover)

    connections = [await pool.get_connection() for _ in range(3)]
    await asyncio.sleep(0)
    assert discover.await_count == 1
    await asyncio.wait_for(_awaited(discover, 3), timeout=1)

    for connection in connections:
        await pool.release(connection)
    check = pool._master_check
    assert check is not None
    await asyncio.wait_for(check, timeout=1)
    checks = discover.await_count
    await asyncio.sleep(0.05)
    assert discover.await_count == checks


async def test_sentinel_pool_check_counts_other_lookups(
    monkeypatch: pytest.MonkeyPatch,
):
    """A lookup made for another reason, such as a subscription's, puts off the next check."""
    pool = create_sentinel_client(URL, {}, POOL_LIMITS).connection_pool
    assert isinstance(pool, _SentinelConnectionPool)
    monkeypatch.setattr(pool, "ensure_connection", mock.AsyncMock())
    discover = mock.AsyncMock(return_value=("master", 6379))
    monkeypatch.setattr(pool.sentinel_manager, "discover_master", discover)

    await pool.get_master_address()
    connection = await pool.get_connection()
    for _ in range(10):
        await asyncio.sleep(0)

    assert discover.await_count == 1
    await pool.release(connection)
    await pool.disconnect()


async def test_sentinel_pool_releases_a_command_waiting_on_an_old_master(
    monkeypatch: pytest.MonkeyPatch,
):
    """A command waiting on an old master is failed over once the Sentinels name a new one.

    No other connection is taken meanwhile, as with the health check client.
    """
    monkeypatch.setattr(redis_client, "MASTER_CHECK_INTERVAL", 0.01)
    pool = create_sentinel_client(URL, {}, POOL_LIMITS).connection_pool
    assert isinstance(pool, _SentinelConnectionPool)
    monkeypatch.setattr(pool, "ensure_connection", mock.AsyncMock())
    discover = mock.AsyncMock(return_value=("old-master", 6379))
    monkeypatch.setattr(pool.sentinel_manager, "discover_master", discover)
    waiting = await pool.get_connection()
    assert isinstance(waiting, _SentinelManagedConnection)
    waiting.host, waiting.port = "old-master", 6379
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(waiting, "disconnect", disconnect)
    await asyncio.wait_for(_awaited(discover, 2), timeout=1)
    disconnect.assert_not_awaited()

    discover.return_value = ("new-master", 6380)
    await asyncio.wait_for(_awaited(disconnect, 1), timeout=1)
    disconnect.assert_awaited_once_with(nowait=True)

    await pool.release(waiting)
    await pool.disconnect()


async def test_sentinel_pool_check_moves_idle_connections(
    monkeypatch: pytest.MonkeyPatch,
):
    """A check that finds a new master closes the idle connections; one without an answer keeps them."""
    pool = create_sentinel_client(URL, {}, POOL_LIMITS).connection_pool
    assert isinstance(pool, _SentinelConnectionPool)
    discover = mock.AsyncMock(side_effect=RedisConnectionError("Sentinels down"))
    monkeypatch.setattr(pool.sentinel_manager, "discover_master", discover)
    idle = pool.make_connection()
    disconnect = mock.AsyncMock()
    monkeypatch.setattr(idle, "disconnect", disconnect)
    pool._available_connections.append(idle)

    await pool._check_master()
    assert pool.master_address is None
    disconnect.assert_not_awaited()

    discover.side_effect = None
    discover.return_value = ("new-master", 6380)
    await pool._check_master()
    assert pool.master_address == ("new-master", 6380)
    disconnect.assert_awaited_once_with()


async def test_sentinel_pool_close_cancels_the_master_check(
    monkeypatch: pytest.MonkeyPatch,
):
    """Closing the client stops a master check still waiting for the Sentinels."""
    pool = create_sentinel_client(URL, {}, POOL_LIMITS).connection_pool
    assert isinstance(pool, _SentinelConnectionPool)
    monkeypatch.setattr(pool, "ensure_connection", mock.AsyncMock())
    never = asyncio.Event()

    async def discover_master(service_name: str) -> tuple[str, int]:
        await never.wait()
        return ("new-master", 6380)

    monkeypatch.setattr(pool.sentinel_manager, "discover_master", discover_master)
    connection = await pool.get_connection()
    await asyncio.sleep(0)
    check = pool._master_check
    assert check is not None
    assert not check.done()

    await pool.release(connection)
    await pool.disconnect()
    await asyncio.sleep(0)

    assert check.cancelled()
    assert pool._master_check is None


async def test_sentinel_pool_new_master_closes_connections_in_use(
    monkeypatch: pytest.MonkeyPatch,
):
    """A new master closes the connections in use to the old one, failing their commands over."""
    pool = create_sentinel_client(URL, {}, POOL_LIMITS).connection_pool
    assert isinstance(pool, _SentinelConnectionPool)
    monkeypatch.setattr(pool, "ensure_connection", mock.AsyncMock())
    monkeypatch.setattr(pool, "_watch_master", mock.AsyncMock())
    discover = mock.AsyncMock(return_value=("old-master", 6379))
    monkeypatch.setattr(pool.sentinel_manager, "discover_master", discover)
    on_old, on_new = await pool.get_connection(), await pool.get_connection()
    assert isinstance(on_old, _SentinelManagedConnection)
    assert isinstance(on_new, _SentinelManagedConnection)
    on_old.host, on_old.port = "old-master", 6379
    on_new.host, on_new.port = "new-master", 6380
    disconnects = {}
    for connection in (on_old, on_new):
        disconnects[connection] = mock.AsyncMock()
        monkeypatch.setattr(connection, "disconnect", disconnects[connection])

    assert await pool.get_master_address() == ("old-master", 6379)
    disconnects[on_old].assert_not_awaited()

    discover.return_value = ("new-master", 6380)
    assert await pool.get_master_address() == ("new-master", 6380)
    disconnects[on_old].assert_awaited_once_with(nowait=True)
    disconnects[on_new].assert_not_awaited()
