"""Redis clients for a master monitored by Redis Sentinel."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
from typing import TYPE_CHECKING, Any, TypeVar
from urllib.parse import parse_qsl, unquote, urlsplit

from redis.asyncio.connection import BlockingConnectionPool, SSLConnection
from redis.asyncio.retry import Retry
from redis.asyncio.sentinel import (
    Sentinel,
    SentinelConnectionPool,
    SentinelManagedConnection,
)
from redis.backoff import NoBackoff
from redis.connection import SSLConnection as SyncSSLConnection
from redis.connection import parse_url
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError
from redis.retry import Retry as SyncRetry
from redis.sentinel import MasterNotFoundError
from redis.sentinel import Sentinel as SyncSentinel
from redis.sentinel import SentinelConnectionPool as SyncSentinelConnectionPool
from redis.sentinel import SentinelManagedConnection as SyncSentinelManagedConnection
from redis.utils import str_if_bytes

if TYPE_CHECKING:
    from redis import Redis as RedisSync
    from redis.asyncio import Redis

SENTINEL_SCHEMES = ("redis+sentinel", "rediss+sentinel")

DEFAULT_SENTINEL_PORT = 26379

# How often a client in use asks the Sentinels whether the master moved.
MASTER_CHECK_INTERVAL = 1.0

# How long a Sentinel may take to accept a connection or to answer. Without a
# limit, a Sentinel on a failed node would hold every master lookup until the
# operating system gives up on the connection, which can take minutes.
DEFAULT_SENTINEL_SOCKET_TIMEOUT = 1.0

_Number = TypeVar("_Number", int, float)

_SENTINEL_URL_EXAMPLE = "redis+sentinel://sentinel-1:26379,sentinel-2:26379/mymaster"


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class SentinelUrl:
    """A parsed redis+sentinel:// or rediss+sentinel:// URL."""

    # The Sentinels to ask for the master, as (host, port) pairs.
    sentinels: list[tuple[str, int]]

    # The name of the master set the Sentinels monitor.
    service_name: str

    # How many other Sentinels a Sentinel must see for its answer to count.
    min_other_sentinels: int

    # Connection options for the Sentinels.
    sentinel_kwargs: dict[str, Any]

    # Connection options for the master, read the way redis-py reads a redis:// URL.
    connection_kwargs: dict[str, Any]


def _parse_host(
    address: str, default_port: int = DEFAULT_SENTINEL_PORT, role: str = "Sentinel"
) -> tuple[str, int]:
    """Parse a host with an optional port, an IPv6 address in brackets.

    Args:
        address: The host and port, e.g. ``sentinel-1:26379`` or ``[::1]``.
        default_port: The port if none is given.
        role: What the host is, for the error messages.

    Returns:
        The host and the port.

    Raises:
        ValueError: If the host is empty or the port is not a valid number.
    """
    try:
        split = urlsplit(f"//{address}")
        host, port = split.hostname, split.port
    except ValueError as err:
        msg = f"REFLEX_REDIS_URL has an invalid {role} address {address!r}."
        raise ValueError(msg) from err
    if not host:
        msg = f"REFLEX_REDIS_URL has a {role} address without a host: {address!r}."
        raise ValueError(msg)
    if port == 0:
        msg = f"REFLEX_REDIS_URL has a {role} address with port 0: {address!r}."
        raise ValueError(msg)
    return unquote(host), default_port if port is None else port


def _split_host_list(rest: str) -> tuple[str, str, str]:
    """Split a URL after its scheme into the credentials, the host list and the rest.

    The host list is not a valid URL authority (urlsplit rejects an IPv6
    address in it), so it is split off by hand.

    Args:
        rest: The URL without its scheme and ``://``.

    Returns:
        The credentials, the comma-separated hosts, and the path with the query.
    """
    end = min((i for i in map(rest.find, "/?#") if i != -1), default=len(rest))
    netloc, remainder = rest[:end], rest[end:]
    userinfo, _, hosts = netloc.rpartition("@")
    return userinfo, hosts, remainder


def _parse_number(
    options: dict[str, str], name: str, kind: type[_Number], default: _Number
) -> _Number:
    """Take a non-negative number out of the URL options.

    Args:
        options: The options, which loses the number.
        name: The option's name.
        kind: The type of number.
        default: The number if the option is not given.

    Returns:
        The number.

    Raises:
        ValueError: If the option is not a non-negative number of that type.
    """
    if (value := options.pop(name, None)) is None:
        return default
    try:
        number = kind(value)
    except ValueError:
        number = kind(-1)
    if not number >= 0:
        msg = f"REFLEX_REDIS_URL must have a non-negative number as {name}, got {value!r}."
        raise ValueError(msg)
    return number


def parse_sentinel_url(url: str) -> SentinelUrl:
    """Parse a Sentinel URL.

    The format is
    ``redis+sentinel://[[username][:password]@]host[:port][,host[:port]...]/service_name[/db][?option=value...]``,
    or ``rediss+sentinel://`` for TLS to the Sentinels and the master. The
    credentials, the database and every option but the Sentinel ones below
    apply to the master, with the meaning they have in a redis:// URL, except
    the pool's ``max_connections`` and ``timeout``, which the environment sets.
    ``sentinel_username``, ``sentinel_password``, ``sentinel_socket_timeout``
    and ``min_other_sentinels`` configure the connections to the Sentinels.

    Args:
        url: The URL.

    Returns:
        The Sentinels, the master set name and the connection options.

    Raises:
        ValueError: If the URL is not a valid Sentinel URL.
    """
    scheme, _, rest = url.partition("://")
    if scheme not in SENTINEL_SCHEMES:
        msg = f"REFLEX_REDIS_URL must start with {' or '.join(f'{s}://' for s in SENTINEL_SCHEMES)}."
        raise ValueError(msg)
    tls = scheme == "rediss+sentinel"
    userinfo, hosts, remainder = _split_host_list(rest)
    if not hosts:
        msg = f"REFLEX_REDIS_URL must name at least one Sentinel, e.g. {_SENTINEL_URL_EXAMPLE}."
        raise ValueError(msg)
    sentinels = [_parse_host(address) for address in hosts.split(",")]

    split = urlsplit(remainder)
    service_name, _, db = split.path.strip("/").partition("/")
    service_name = unquote(service_name)
    if not service_name:
        msg = f"REFLEX_REDIS_URL must name the master set in its path, e.g. {_SENTINEL_URL_EXAMPLE}."
        raise ValueError(msg)
    if db and not db.isdigit():
        msg = f"REFLEX_REDIS_URL must have a database number after the master set, got {db!r}."
        raise ValueError(msg)

    sentinel_options: dict[str, str] = {}
    master_query: list[str] = []
    for pair in split.query.split("&") if split.query else ():
        name, value = next(iter(parse_qsl(pair, keep_blank_values=True)), (pair, ""))
        if name.startswith("sentinel_") or name == "min_other_sentinels":
            sentinel_options[name] = value
        else:
            master_query.append(pair)

    # redis-py reads the master's options, so they mean what they mean in a
    # redis:// URL. The host is a placeholder: the Sentinels name the master.
    connection_kwargs = parse_url(
        f"{'rediss' if tls else 'redis'}://{userinfo + '@' if userinfo else ''}"
        f"sentinel/{db}{'?' + '&'.join(master_query) if master_query else ''}"
    )
    del connection_kwargs["host"]
    if connection_kwargs.pop("connection_class", None) is not None:
        connection_kwargs["ssl"] = True
    if pool_options := sorted(
        {"max_connections", "timeout"} & connection_kwargs.keys()
    ):
        msg = (
            f"REFLEX_REDIS_URL must not set {' or '.join(pool_options)} for Sentinel: "
            "REFLEX_REDIS_MAX_CONNECTIONS and REFLEX_REDIS_POOL_TIMEOUT set the "
            "pool's limits, which Reflex checks against its subscriptions and the "
            "state lock."
        )
        raise ValueError(msg)

    timeout = _parse_number(
        sentinel_options,
        "sentinel_socket_timeout",
        float,
        DEFAULT_SENTINEL_SOCKET_TIMEOUT,
    )
    min_other_sentinels = _parse_number(sentinel_options, "min_other_sentinels", int, 0)
    if timeout <= 0:
        msg = f"REFLEX_REDIS_URL must have a sentinel_socket_timeout greater than 0, got {timeout}."
        raise ValueError(msg)
    sentinel_kwargs: dict[str, Any] = {
        "socket_timeout": timeout,
        "socket_connect_timeout": timeout,
    }
    if (username := sentinel_options.pop("sentinel_username", None)) is not None:
        sentinel_kwargs["username"] = username
    if (password := sentinel_options.pop("sentinel_password", None)) is not None:
        sentinel_kwargs["password"] = password
    if sentinel_options:
        msg = f"REFLEX_REDIS_URL has unknown Sentinel options: {', '.join(sorted(sentinel_options))}."
        raise ValueError(msg)
    if tls:
        # The Sentinels are reached over TLS too, with the master's TLS options.
        sentinel_kwargs["ssl"] = True
        sentinel_kwargs.update(
            (name, value)
            for name, value in connection_kwargs.items()
            if name.startswith("ssl_")
        )
    return SentinelUrl(
        sentinels=sentinels,
        service_name=service_name,
        min_other_sentinels=min_other_sentinels,
        sentinel_kwargs=sentinel_kwargs,
        connection_kwargs=connection_kwargs,
    )


def _master_address(
    state: dict[str, Any], address: Any, min_other_sentinels: int
) -> tuple[str, int] | None:
    """Pick the master's address from a Sentinel's answers.

    Args:
        state: The Sentinel's SENTINEL MASTER reply.
        address: The Sentinel's SENTINEL GET-MASTER-ADDR-BY-NAME reply.
        min_other_sentinels: How many other Sentinels it must see.

    Returns:
        The master's host and port, or None if the Sentinel cannot name one.
    """
    if address is None or state["num-other-sentinels"] < min_other_sentinels:
        return None
    host, port = str_if_bytes(address[0]), int(address[1])
    if (host, port) == (state["ip"], state["port"]) and (
        not state["is_master"] or state["is_sdown"] or state["is_odown"]
    ):
        return None
    # A different address is the replica that the Sentinel leading a failover
    # promoted, while its SENTINEL MASTER still names the old master.
    return host, port


def _sentinel_error(pool: Any, error: Exception) -> str:
    """Describe the error a Sentinel gave instead of the master.

    Args:
        pool: The connection pool of the Sentinel's client.
        error: The error.

    Returns:
        The Sentinel's address and the error.
    """
    kwargs = pool.connection_kwargs
    return f"{kwargs['host']}:{kwargs['port']} - {type(error).__name__}: {error}"


def _master_not_found(service_name: str, errors: list[str]) -> MasterNotFoundError:
    """Build the error for no Sentinel naming a master.

    Args:
        service_name: The name of the master set.
        errors: The errors the Sentinels gave instead of the master.

    Returns:
        The error.
    """
    details = f" : {', '.join(errors)}" if errors else ""
    return MasterNotFoundError(f"No master found for {service_name!r}{details}")


class _Sentinel(Sentinel):
    """A Sentinel client that learns of a promoted replica before the failover ends.

    redis-py reads the master from SENTINEL MASTERS, which on the Sentinel
    leading a failover names the old master until every replica follows the
    new one; a master that is still running keeps taking writes meanwhile,
    which the failover then discards. SENTINEL GET-MASTER-ADDR-BY-NAME, which
    the Sentinel client guidelines ask clients to use, names the new master as
    soon as it was promoted.
    """

    async def discover_master(self, service_name: str) -> tuple[str, int]:
        """Ask the Sentinels for the master's address.

        Args:
            service_name: The name of the master set.

        Returns:
            The master's host and port.

        Raises:
            MasterNotFoundError: If no Sentinel names a master.
        """
        errors = []
        for index, sentinel in enumerate(self.sentinels):
            try:
                async with sentinel.pipeline(transaction=False) as pipeline:
                    pipeline.sentinel_master(service_name)
                    pipeline.sentinel_get_master_addr_by_name(service_name)
                    state, address = await pipeline.execute()
            except (RedisConnectionError, RedisTimeoutError, ResponseError) as err:
                errors.append(_sentinel_error(sentinel.connection_pool, err))
                continue
            master = _master_address(state, address, self.min_other_sentinels)
            if master is not None:
                # The Sentinel that answered is asked first from now on.
                self.sentinels[0], self.sentinels[index] = sentinel, self.sentinels[0]
                return master
        raise _master_not_found(service_name, errors)


class _SyncSentinel(SyncSentinel):
    """A synchronous Sentinel client that learns of a promoted replica early."""

    def discover_master(self, service_name: str) -> tuple[str, int]:
        """Ask the Sentinels for the master's address.

        Args:
            service_name: The name of the master set.

        Returns:
            The master's host and port.

        Raises:
            MasterNotFoundError: If no Sentinel names a master.
        """
        errors = []
        for index, sentinel in enumerate(self.sentinels):
            try:
                with sentinel.pipeline(transaction=False) as pipeline:
                    pipeline.sentinel_master(service_name)
                    pipeline.sentinel_get_master_addr_by_name(service_name)
                    state, address = pipeline.execute()
            except (RedisConnectionError, RedisTimeoutError, ResponseError) as err:
                errors.append(_sentinel_error(sentinel.connection_pool, err))
                continue
            master = _master_address(state, address, self.min_other_sentinels)
            if master is not None:
                self.sentinels[0], self.sentinels[index] = sentinel, self.sentinels[0]
                return master
        raise _master_not_found(service_name, errors)


class _SentinelManagedConnection(SentinelManagedConnection):
    """A connection to the master that reconnects to the master the Sentinels name.

    redis-py's connection reconnects a command it retries to the address it
    had, which after a failover is the old master: every retry then fails on
    the demoted replica (https://github.com/redis/redis-py/issues/3874). Here
    the reconnect asks the Sentinels.
    """

    async def send_packed_command(
        self, command: Any, check_health: bool = True
    ) -> None:
        """Send a command, connecting to the current master first if disconnected.

        Args:
            command: The packed command.
            check_health: Whether to check the connection's health first.
        """
        if not self.is_connected:
            await self.connect()
        await super().send_packed_command(command, check_health)


class _SentinelManagedSSLConnection(_SentinelManagedConnection, SSLConnection):
    """A TLS connection to the master that reconnects to the master the Sentinels name."""


class _SyncSentinelManagedConnection(SyncSentinelManagedConnection):
    """A synchronous connection to the master that reconnects through the Sentinels."""

    def send_packed_command(self, command: Any, check_health: bool = True) -> None:
        """Send a command, connecting to the current master first if disconnected.

        Args:
            command: The packed command.
            check_health: Whether to check the connection's health first.
        """
        if not self._sock:
            self.connect()
        super().send_packed_command(command, check_health)


class _SyncSentinelManagedSSLConnection(
    _SyncSentinelManagedConnection, SyncSSLConnection
):
    """A synchronous TLS connection to the master that reconnects through the Sentinels."""


class _SentinelConnectionPool(SentinelConnectionPool, BlockingConnectionPool):
    """A Sentinel connection pool that keeps track of the master while in use.

    redis-py's pool asks the Sentinels only when it opens a connection, so its
    open connections stay with an old master that still takes writes until
    the failover demotes it, which can take many seconds. While a connection
    is in use, this pool asks the Sentinels in the background once per
    MASTER_CHECK_INTERVAL, unless another lookup just did, and moves its
    connections when they name a new master.

    At its cap it waits for a free connection: redis-py has a blocking pool and
    a Sentinel pool but no pool that is both, and the blocking pool only adds
    waiting to taking and returning a connection.
    """

    _master_check: asyncio.Task[None] | None = None
    _master_checked_at: float = float("-inf")

    async def get_connection(self, *args: Any, **kwargs: Any) -> Any:
        """Take a connection, keeping track of the master while it is in use.

        Args:
            args: The arguments of the pool's get_connection.
            kwargs: The keyword arguments of the pool's get_connection.

        Returns:
            The connection.
        """
        loop = asyncio.get_running_loop()
        if (
            self._master_check is None
            or self._master_check.done()
            or self._master_check.get_loop() is not loop
        ):
            self._master_check = loop.create_task(self._watch_master())
        return await super().get_connection(*args, **kwargs)

    async def release(self, connection: Any) -> None:
        """Return a connection, closing it if it is still with an old master.

        Args:
            connection: The connection.
        """
        # Not owns_connection, which raises AttributeError in redis-py's
        # asynchronous Sentinel pool until https://github.com/redis/redis-py/pull/4652,
        # which also has the pool close these connections on release.
        if self.master_address not in (None, (connection.host, connection.port)):
            await connection.disconnect()
        await super().release(connection)

    async def get_master_address(self) -> tuple[str, int]:
        """Ask the Sentinels for the master, moving the connections if it changed.

        redis-py closes the idle connections to an old master. This closes the
        ones in use as well: their commands fail and are retried on the new
        master, instead of waiting without a socket timeout for an old master
        that hangs or went away without closing them.

        Returns:
            The master's host and port.
        """
        self._master_checked_at = asyncio.get_running_loop().time()
        old = self.master_address
        address = await super().get_master_address()
        if old is not None and address != old:
            await asyncio.gather(
                *(
                    connection.disconnect(nowait=True)
                    for connection in list(self._in_use_connections)
                    if isinstance(connection, SentinelManagedConnection)
                    and (connection.host, connection.port) == old
                )
            )
        return address

    async def _check_master(self) -> None:
        """Ask the Sentinels for the master, which moves the connections if it changed."""
        # Without an answer the connections stay; the next one opened finds out.
        with contextlib.suppress(RedisConnectionError, RedisTimeoutError):
            await self.get_master_address()

    async def _watch_master(self) -> None:
        """Check on the master once per MASTER_CHECK_INTERVAL while a connection is in use.

        Commands have no socket timeout, so a command waiting on an old master
        that hangs is released only by a check that finds the new master.
        """
        loop = asyncio.get_running_loop()
        while self._in_use_connections:
            if (
                wait := self._master_checked_at + MASTER_CHECK_INTERVAL - loop.time()
            ) <= 0:
                await self._check_master()
                wait = MASTER_CHECK_INTERVAL
            await asyncio.sleep(wait)

    async def disconnect(self, inuse_connections: bool = True) -> None:
        """Disconnect the pool's connections, and the Sentinels' when closing all of them.

        A master lookup that finds a new master disconnects the idle connections
        only, which leaves the Sentinels connected.

        Args:
            inuse_connections: Whether to disconnect the connections in use too.
        """
        await super().disconnect(inuse_connections)
        if not inuse_connections:
            return
        if (
            check := self._master_check
        ) is not None and check is not asyncio.current_task():
            check.cancel()
            self._master_check = None
        await asyncio.gather(
            *(
                sentinel.connection_pool.disconnect()
                for sentinel in self.sentinel_manager.sentinels
            )
        )


class _SyncSentinelConnectionPool(SyncSentinelConnectionPool):
    """A Sentinel connection pool that closes the connections to the Sentinels with its own."""

    def disconnect(self, inuse_connections: bool = True) -> None:
        """Disconnect the pool's connections, and the Sentinels' when closing all of them.

        Args:
            inuse_connections: Whether to disconnect the connections in use too.
        """
        super().disconnect(inuse_connections)
        if inuse_connections:
            for sentinel in self.sentinel_manager.sentinels:
                sentinel.connection_pool.disconnect()


def create_sentinel_client(
    url: str, kwargs: dict[str, Any], pool_limits: tuple[int, float]
) -> Redis:
    """Create an asynchronous client for the master a Sentinel URL names.

    The client asks the Sentinels for the master whenever it opens a
    connection, so it reaches the new master after a failover.

    Args:
        url: The Sentinel URL.
        kwargs: Connection options, which options in the URL override.
        pool_limits: The max connections and the time to wait for a free one.

    Returns:
        The client.
    """
    parsed = parse_sentinel_url(url)
    # A master lookup moves on to the next Sentinel when one fails, so retrying
    # a Sentinel that is down would only delay it.
    sentinel = _Sentinel(
        parsed.sentinels,
        min_other_sentinels=parsed.min_other_sentinels,
        sentinel_kwargs={**parsed.sentinel_kwargs, "retry": Retry(NoBackoff(), 0)},
    )
    connection_kwargs = {**kwargs, **parsed.connection_kwargs}
    connection_kwargs["connection_class"] = (
        _SentinelManagedSSLConnection
        if connection_kwargs.pop("ssl", False)
        else _SentinelManagedConnection
    )
    max_connections, timeout = pool_limits
    return sentinel.master_for(
        parsed.service_name,
        connection_pool_class=_SentinelConnectionPool,
        max_connections=max_connections,
        timeout=timeout,
        **connection_kwargs,
    )


def create_sentinel_client_sync(url: str, kwargs: dict[str, Any]) -> RedisSync:
    """Create a synchronous client for the master a Sentinel URL names.

    Args:
        url: The Sentinel URL.
        kwargs: Connection options, which options in the URL override.

    Returns:
        The client.
    """
    parsed = parse_sentinel_url(url)
    sentinel = _SyncSentinel(
        parsed.sentinels,
        min_other_sentinels=parsed.min_other_sentinels,
        sentinel_kwargs={**parsed.sentinel_kwargs, "retry": SyncRetry(NoBackoff(), 0)},
    )
    connection_kwargs = {**kwargs, **parsed.connection_kwargs}
    connection_kwargs["connection_class"] = (
        _SyncSentinelManagedSSLConnection
        if connection_kwargs.pop("ssl", False)
        else _SyncSentinelManagedConnection
    )
    return sentinel.master_for(
        parsed.service_name,
        connection_pool_class=_SyncSentinelConnectionPool,
        **connection_kwargs,
    )
