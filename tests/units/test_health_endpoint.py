import io
import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from pytest_mock import MockerFixture
from redis.exceptions import AuthenticationError, RedisError
from reflex_base.utils.log import DedupeFilter

from reflex.app import health
from reflex.model import get_db_status
from reflex.utils import prerequisites
from reflex.utils.prerequisites import close_health_redis, get_redis_status

pytest.importorskip("sqlalchemy")

import sqlalchemy.exc


@pytest.fixture(autouse=True)
def _reset_health_redis():
    """Drop the cached health-check client so each test sees its own mock."""
    prerequisites._health_redis = None
    yield
    prerequisites._health_redis = None


def _get_async_function(func):
    async def _async_func(*args, **kwargs):  # noqa: RUF029
        return func(*args, **kwargs)

    return _async_func


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mock_redis_client", "expected_status"),
    [
        # Case 1: Redis client is available and responds to ping
        (Mock(ping=_get_async_function(lambda: None)), {"redis": True}),
        # Case 2: Redis client raises RedisError
        (
            Mock(ping=_get_async_function(lambda: (_ for _ in ()).throw(RedisError))),
            {"redis": False},
        ),
        # Case 3: Redis client is not used
        (None, {"redis": None}),
    ],
)
async def test_get_redis_status(
    mock_redis_client, expected_status, mocker: MockerFixture
):
    # Mock the `get_redis` function to return the mock Redis client
    mock_get_redis = mocker.patch(
        "reflex.utils.prerequisites.get_redis", return_value=mock_redis_client
    )

    # Call the function
    status = await get_redis_status()

    # Verify the result
    assert status == expected_status
    mock_get_redis.assert_called_once()


@pytest.mark.asyncio
async def test_get_redis_status_logs_one_message(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture
):
    """Every failed check logs the same message, with the error attached."""
    errors = [RedisError("refused"), RedisError("timeout")]
    client = Mock(ping=AsyncMock(side_effect=errors))
    mocker.patch("reflex.utils.prerequisites.get_redis", return_value=client)

    with caplog.at_level(logging.ERROR, logger=prerequisites.logger.name):
        for _ in errors:
            assert await get_redis_status() == {"redis": False}

    assert [record.getMessage() for record in caplog.records] == [
        "Redis health check failed (repeated errors will not be logged)"
    ] * 2
    assert [record.exc_info and record.exc_info[1] for record in caplog.records] == (
        errors
    )


@pytest.mark.asyncio
async def test_redis_health_console_distinguishes_errors(mocker: MockerFixture):
    """Suppress repeat timeouts but show the next authentication failure."""
    client = Mock(
        ping=AsyncMock(
            side_effect=[
                TimeoutError("timeout"),
                TimeoutError("timeout"),
                True,
                AuthenticationError("invalid credentials"),
            ]
        )
    )
    mocker.patch("reflex.utils.prerequisites.get_redis", return_value=client)
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.addFilter(DedupeFilter())
    logger = logging.Logger("test.redis.health", logging.ERROR)
    mocker.patch.object(prerequisites, "logger", logger)
    logger.addHandler(handler)
    try:
        for expected in (False, False, True, False):
            assert await get_redis_status() == {"redis": expected}
    finally:
        logger.removeHandler(handler)
        handler.close()

    console = output.getvalue()
    assert console.count("Redis health check failed") == 2
    assert console.count("TimeoutError: timeout") == 1
    assert "AuthenticationError: invalid credentials" in console


@pytest.mark.asyncio
async def test_get_redis_status_reuses_client(mocker: MockerFixture):
    """Repeated health checks ping one long-lived client instead of dialing Redis each time."""
    client = Mock(ping=_get_async_function(lambda: None))
    mock_get_redis = mocker.patch(
        "reflex.utils.prerequisites.get_redis", return_value=client
    )

    for _ in range(3):
        assert await get_redis_status() == {"redis": True}

    mock_get_redis.assert_called_once()


@pytest.mark.asyncio
async def test_close_health_redis(mocker: MockerFixture):
    """Closing releases the cached client and the next probe builds a fresh one."""
    client = Mock(ping=_get_async_function(lambda: None), aclose=AsyncMock())
    mock_get_redis = mocker.patch(
        "reflex.utils.prerequisites.get_redis", return_value=client
    )

    await close_health_redis()
    client.aclose.assert_not_awaited()

    assert await get_redis_status() == {"redis": True}
    await close_health_redis()
    client.aclose.assert_awaited_once_with(close_connection_pool=True)

    assert await get_redis_status() == {"redis": True}
    assert mock_get_redis.call_count == 2


@pytest.mark.parametrize(
    ("mock_engine", "execute_side_effect", "expected_status"),
    [
        # Case 1: Database is accessible
        (MagicMock(), None, {"db": True}),
        # Case 2: Database connection error (OperationalError)
        (
            MagicMock(),
            sqlalchemy.exc.OperationalError("error", "error", "error"),  # pyright: ignore[reportArgumentType]
            {"db": False},
        ),
    ],
)
def test_get_db_status(
    mock_engine, execute_side_effect, expected_status, mocker: MockerFixture
):
    # Mock get_engine to return the mock_engine
    mock_get_engine = mocker.patch("reflex.model.get_engine", return_value=mock_engine)

    # Mock the connection and its execute method
    if mock_engine:
        mock_connection = mock_engine.connect.return_value.__enter__.return_value
        if execute_side_effect:
            # Simulate execute method raising an exception
            mock_connection.execute.side_effect = execute_side_effect
        else:
            # Simulate successful execute call
            mock_connection.execute.return_value = None

    # Call the function
    status = get_db_status()

    # Verify the result
    assert status == expected_status
    mock_get_engine.assert_called_once()


_GET_DB_STATUS_SCRIPT = """
import sys

# None in sys.modules makes find_spec report the module as not installed.
sys.modules[sys.argv[1]] = None

from reflex.model import get_db_status

try:
    print(get_db_status())
except ImportError as exc:
    print(f"ImportError: {exc}")
"""


@pytest.mark.parametrize(
    ("missing_module", "expected_output"),
    [
        pytest.param("sqlmodel", "{'db': True}\n", id="without_sqlmodel"),
        pytest.param(
            "sqlalchemy",
            "ImportError: Database is not available. Please install the required"
            " packages: `pip install reflex[db]`.\n",
            id="without_sqlalchemy",
        ),
    ],
)
def test_get_db_status_detection(
    tmp_path: Path, missing_module: str, expected_output: str
):
    """The database health check needs sqlalchemy, but not sqlmodel.

    Args:
        tmp_path: Working directory for the subprocess.
        missing_module: The module the subprocess hides.
        expected_output: What the subprocess prints.
    """
    result = subprocess.run(
        [sys.executable, "-c", _GET_DB_STATUS_SCRIPT, missing_module],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={**os.environ, "REFLEX_DB_URL": "sqlite:///reflex.db"},
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == expected_output


@pytest.mark.asyncio
@pytest.mark.parametrize(
    (
        "db_enabled",
        "redis_enabled",
        "db_status",
        "redis_status",
        "expected_status",
        "expected_code",
    ),
    [
        # Case 1: Both services are connected
        (True, True, True, True, {"status": True, "db": True, "redis": True}, 200),
        # Case 2: Database not connected, Redis connected
        (True, True, False, True, {"status": False, "db": False, "redis": True}, 503),
        # Case 3: Database connected, Redis not connected
        (True, True, True, False, {"status": False, "db": True, "redis": False}, 503),
        # Case 4: Both services not connected
        (True, True, False, False, {"status": False, "db": False, "redis": False}, 503),
        # Case 5: Database Connected, Redis not used
        (True, False, True, None, {"status": True, "db": True}, 200),
        # Case 6: Database not used, Redis Connected
        (False, True, None, True, {"status": True, "redis": True}, 200),
        # Case 7: Both services not used
        (False, False, None, None, {"status": True}, 200),
    ],
)
async def test_health(
    db_enabled,
    redis_enabled,
    db_status,
    redis_status,
    expected_status,
    expected_code,
    mocker: MockerFixture,
):
    # Mock get_db_status and get_redis_status
    mocker.patch(
        "reflex.utils.prerequisites.check_db_used",
        return_value=db_enabled,
    )
    mocker.patch(
        "reflex.utils.prerequisites.check_redis_used",
        return_value=redis_enabled,
    )
    mocker.patch(
        "reflex.model.get_db_status",
        return_value={"db": db_status},
    )
    mocker.patch(
        "reflex.utils.prerequisites.get_redis_status",
        return_value={"redis": redis_status},
    )

    request = Mock()

    # Call the async health function
    response = await health(request)

    # Verify the response content and status code
    assert response.status_code == expected_code
    assert isinstance(response.body, bytes)
    assert json.loads(response.body) == expected_status
