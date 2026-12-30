"""Check the safety and error handling of the session renewal benchmark.

The write-back failure case requires a dedicated, disposable Redis server.
"""

import asyncio
import os
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from tests.performance import test_session_renewal as bench


@pytest.mark.parametrize("worker", [False, True])
async def test_unsafe_redis_setup_skips_before_connecting(
    worker: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Reject a missing URL or a parallel worker without touching Redis.

    Args:
        worker: Simulate a parallel worker with a configured URL.
        tmp_path: Isolated output directory.
        monkeypatch: Control the environment and intercept connection attempts.
    """
    monkeypatch.delenv(bench.REDIS_URL_ENV, raising=False)
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
    if worker:
        monkeypatch.setenv(bench.REDIS_URL_ENV, "redis://127.0.0.1:1/15")
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
    connection = Mock(side_effect=AssertionError("unexpected Redis access"))
    monkeypatch.setattr(bench, "real_redis_state_manager", connection)
    with pytest.raises(pytest.skip.Exception) as skipped:
        await bench.test_session_renewal(
            "redis", 10, tmp_path, "smoke", tmp_path, monkeypatch
        )
    assert str(skipped.value) == (
        f"Run serially with {bench.REDIS_URL_ENV} set to a dedicated server"
    )
    connection.assert_not_called()


@pytest.mark.parametrize("custom", [False, True])
async def test_unrelated_loop_error_is_forwarded(
    custom: bool, monkeypatch: pytest.MonkeyPatch
):
    """Keep unrelated exceptions visible to the loop's normal handler.

    Args:
        custom: Install a custom handler before starting the flush.
        monkeypatch: Observe calls to the loop's default handler.
    """
    loop = asyncio.get_running_loop()
    original = loop.get_exception_handler()
    previous = Mock() if custom else None
    default = Mock()
    monkeypatch.setattr(loop, "default_exception_handler", default)
    context = {"message": "unrelated task", "exception": RuntimeError("other")}
    manager = Mock(spec=bench.StateManagerRedis)
    manager._lease_cleanups = set()
    started = asyncio.Event()

    async def lease_task() -> None:
        """Simulate another event arriving while a lease is being cancelled."""
        try:
            started.set()
            await asyncio.Event().wait()
        finally:
            loop.call_exception_handler(context)

    loop.set_exception_handler(previous)
    try:
        task = asyncio.create_task(lease_task())
        await started.wait()
        await bench._flush_lease(manager, task)
        assert task.cancelled()
        assert loop.get_exception_handler() is previous
        if previous is None:
            default.assert_called_once_with(context)
        else:
            previous.assert_called_once_with(loop, context)
            default.assert_not_called()
    finally:
        loop.set_exception_handler(original)


@pytest.mark.performance
async def test_failed_write_back_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Force a real lease flush to fail and verify the original diagnostic.

    Args:
        tmp_path: Directory where a successful run would write a report.
        monkeypatch: Inject the failure into the manager's write-back.
    """
    if not os.getenv(bench.REDIS_URL_ENV) or os.getenv("PYTEST_XDIST_WORKER"):
        pytest.skip("Requires serial execution and disposable Redis")
    loop = asyncio.get_running_loop()
    original = loop.get_exception_handler()
    failure = AsyncMock(side_effect=RuntimeError("simulated write-back failure"))
    monkeypatch.setattr(bench.StateManagerRedis, "set_state", failure)
    with pytest.raises(AssertionError) as error:
        await bench.test_session_renewal(
            "redis_oplock", 10, tmp_path, "smoke", tmp_path, monkeypatch
        )
    assert str(error.value).splitlines()[0] == (
        "Redis lease write-back failed: RuntimeError('simulated write-back failure')"
    )
    failure.assert_awaited_once()
    assert loop.get_exception_handler() is original
    assert (
        await asyncio.to_thread(lambda: list(tmp_path.glob("session-renewal-*.json")))
        == []
    )
