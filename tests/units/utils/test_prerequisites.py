"""Tests for reflex.utils.prerequisites."""

from collections.abc import Callable
from types import SimpleNamespace

import pytest

from reflex.utils import prerequisites


@pytest.mark.parametrize(
    "get_client",
    [prerequisites.get_redis, prerequisites.get_redis_sync],
    ids=["async", "sync"],
)
def test_redis_clients_pin_driver_version(monkeypatch, get_client: Callable):
    """Creating a redis connection must not look the library version up.

    redis-py 7.2 to 8.1 resolve their version through importlib.metadata for
    every new connection unless it is passed in, which scans sys.path on the
    event loop.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        get_client: The function that builds the redis client.
    """
    redis = pytest.importorskip("redis")

    monkeypatch.setattr(prerequisites, "parse_redis_url", lambda: "redis://localhost")
    # Pin the state lock lifetime that the default pool timeout must stay under.
    monkeypatch.setattr(
        prerequisites,
        "get_config",
        lambda: SimpleNamespace(redis_lock_expiration=10_000),
    )
    monkeypatch.delenv("REFLEX_REDIS_POOL_TIMEOUT", raising=False)
    monkeypatch.delenv("REFLEX_REDIS_MAX_CONNECTIONS", raising=False)

    def _lookup():
        pytest.fail("redis-py resolved its version while creating a connection")

    monkeypatch.setattr("redis.utils.get_lib_version", _lookup)

    client = get_client()
    assert client is not None
    connection = client.connection_pool.make_connection()
    driver_info = getattr(connection, "driver_info", None)
    lib_version = (
        driver_info.lib_version if driver_info is not None else connection.lib_version  # pyright: ignore[reportAttributeAccessIssue]
    )
    assert lib_version == redis.__version__
