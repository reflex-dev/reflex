"""Measure warm counter updates with extra sibling classes (Reflex #8302).

Only the counter is persisted. Disk debounce is disabled. Oplock write-back
is timed separately. Set REFLEX_PERF_REDIS_URL to a disposable Redis instance
and run serially. The helper flushes its database after each scenario.
"""

import asyncio
import os
import time
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

import pytest
from reflex_base.environment import environment
from reflex_base.state.token import BaseStateToken

from reflex.istate.manager.disk import StateManagerDisk
from reflex.istate.manager.redis import StateManagerRedis
from tests.benchmarks.support import BenchmarkResult, PerformanceReport
from tests.benchmarks.support.redis import REDIS_URL_ENV, real_redis_state_manager
from tests.benchmarks.support.states import (
    PerformanceState,
    get_performance_state,
    isolated_performance_registry,
)


async def _command_counts(manager: StateManagerRedis) -> dict[str, int]:
    """Read both expiration counters in one server-wide snapshot.

    Args:
        manager: Manager on a dedicated Redis server.

    Returns:
        Command attempts, including missing keys, Lua calls and lock operations.
    """
    info = await manager.redis.info("commandstats")
    return {
        command: int(info.get(f"cmdstat_{command}", {}).get("calls", 0))
        for command in ("expire", "pexpire")
    }


async def _flush_lease(manager: StateManagerRedis, lease: asyncio.Task) -> float:
    """End the warm lease and check failures reported during cancellation.

    Args:
        manager: Redis manager for this scenario.
        lease: The active lease serving the counter.

    Returns:
        Elapsed milliseconds from cancellation through cleanup.
    """
    loop = asyncio.get_running_loop()
    previous = loop.get_exception_handler()
    errors: list[dict[str, Any]] = []

    def record(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        """Capture lease failures and dispatch unrelated errors normally."""
        if context.get("message") == "Exception in Redis State Manager lease breaker":
            errors.append(context)
        elif previous is not None:
            previous(loop, context)
        else:
            loop.default_exception_handler(context)

    loop.set_exception_handler(record)
    try:
        start = time.perf_counter_ns()
        lease.cancel()
        await asyncio.wait({lease})
        # A lease cancelled before its first step flushes in a separate task.
        await asyncio.gather(*manager._lease_cleanups)
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
    finally:
        loop.set_exception_handler(previous)
    assert not errors, f"Redis lease write-back failed: {errors[0].get('exception')!r}"
    return elapsed


@pytest.mark.performance
@pytest.mark.parametrize("backend", ["disk", "redis", "redis_oplock"])
@pytest.mark.parametrize("siblings", [10, 200])
async def test_session_renewal(
    backend: str,
    siblings: int,
    performance_output: Path,
    performance_scale: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """Time a warm modify_state with a fixed payload and varying tree width.

    Args:
        backend: Disk without debounce, Redis, or Redis with a warm lease.
        siblings: Number of additional classes beside the counter.
        performance_output: Directory for per-scenario JSON reports.
        performance_scale: Smoke or release sample size.
        tmp_path: Isolated directory for disk state.
        monkeypatch: Redirect the disk manager for this scenario.
    """
    iterations = {"smoke": 5, "release": 200}[performance_scale]
    warmups = 5
    if backend != "disk" and (
        not os.getenv(REDIS_URL_ENV) or os.getenv("PYTEST_XDIST_WORKER")
    ):
        pytest.skip(f"Run serially with {REDIS_URL_ENV} set to a dedicated server")
    token = BaseStateToken(ident="session-renewal", cls=PerformanceState)
    with isolated_performance_registry():
        root = PerformanceState.get_root_state()
        for index in range(siblings):
            type(f"Sibling{index}", (root,), {"__module__": __name__})
        assert len(root.get_substates()) == siblings + 1

        async with AsyncExitStack() as stack:
            if backend == "disk":
                monkeypatch.setenv(
                    environment.REFLEX_STATES_WORKDIR.name, str(tmp_path)
                )
                manager = StateManagerDisk(_write_debounce_seconds=0)
                stack.push_async_callback(manager.close)
            else:
                oplock = backend == "redis_oplock"
                monkeypatch.setenv(environment.REFLEX_OPLOCK_ENABLED.name, str(oplock))
                manager = await stack.enter_async_context(real_redis_state_manager())
                if oplock:
                    await manager._ensure_lock_task_subscribed()

            async def increment() -> None:
                """Change only the counter under the session lock."""
                async with manager.modify_state(token) as state:
                    get_performance_state(state).counter += 1

            for _ in range(warmups):
                await increment()
            before: dict[str, int] = {}
            lease = None
            if isinstance(manager, StateManagerRedis):
                before = await _command_counts(manager)
                await asyncio.sleep(0.05)
                assert await _command_counts(manager) == before, (
                    "Redis expiration counters changed during the idle check"
                )
                lease = await manager._get_local_lease(token.lock_key)
                assert (lease is not None) == (backend == "redis_oplock")

            observations = []
            for _ in range(iterations):
                start = time.perf_counter_ns()
                await increment()
                observations.append((time.perf_counter_ns() - start) / 1_000_000)

            metrics: dict[str, float | int] = {}
            if isinstance(manager, StateManagerRedis):
                after = await _command_counts(manager)
                for command, count in after.items():
                    assert count >= before[command], "Redis command statistics reset"
                    metrics[f"{command}_calls"] = count - before[command]
                if lease is not None:
                    # Verify the fast path, then flush outside the timed region.
                    assert await manager._get_local_lease(token.lock_key) is lease
                    metrics["lease_flush_ms"] = await _flush_lease(manager, lease)
                payload = await manager.redis.get(str(token))
                assert isinstance(payload, bytes), (
                    f"{backend}: expected saved counter bytes"
                )
                saved = token.deserialize(data=payload)
            else:
                saved = await manager.load_state(token)
            assert isinstance(saved, PerformanceState)
            assert saved.counter == warmups + iterations, (
                f"{backend}: expected {warmups + iterations} persisted updates, "
                f"found {saved.counter}"
            )

    report = PerformanceReport("session-renewal", metadata={"scale": performance_scale})
    report.add(
        BenchmarkResult(
            "modify_state",
            {"backend": backend, "siblings": siblings},
            observations,
            metrics,
            warmup_iterations=warmups,
            measurement_iterations=iterations,
        )
    )
    report.write(performance_output / f"session-renewal-{backend}-{siblings}.json")
