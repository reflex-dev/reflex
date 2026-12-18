"""Measure a single counter update as the number of unrelated state classes grows.

Use a dedicated Redis server. Command counts span all databases and the
performance helper flushes its selected database after each scenario.
"""

import asyncio
import time
from contextlib import AsyncExitStack
from pathlib import Path

import pytest
from reflex_base.environment import environment
from reflex_base.state.token import BaseStateToken

from reflex.istate.manager.disk import StateManagerDisk
from reflex.istate.manager.redis import StateManagerRedis
from tests.benchmarks.support import BenchmarkResult, PerformanceReport
from tests.benchmarks.support.redis import real_redis_state_manager
from tests.benchmarks.support.states import (
    PerformanceState,
    get_performance_state,
    isolated_performance_registry,
)


async def _expire_calls(manager: StateManagerRedis) -> int:
    """Read the server-wide EXPIRE count, including calls from Lua.

    Args:
        manager: Manager on a dedicated Redis server.

    Returns:
        Number of EXPIRE calls since Redis last reset its statistics.
    """
    info = await manager.redis.info("commandstats")
    return info.get("cmdstat_expire", {}).get("calls", 0)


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
                manager = await stack.enter_async_context(real_redis_state_manager())
                manager._oplock_enabled = backend == "redis_oplock"
                if manager._oplock_enabled:
                    await manager._ensure_lock_task_subscribed()

            async def increment() -> None:
                """Change only the counter under the session lock."""
                async with manager.modify_state(token) as state:
                    get_performance_state(state).counter += 1

            for _ in range(warmups):
                await increment()
            before = 0
            lease = None
            if isinstance(manager, StateManagerRedis):
                before = await _expire_calls(manager)
                lease = await manager._get_local_lease(token.lock_key)
                assert (lease is not None) == manager._oplock_enabled

            observations = []
            for _ in range(iterations):
                start = time.perf_counter_ns()
                await increment()
                observations.append((time.perf_counter_ns() - start) / 1_000_000)

            metrics = {}
            if isinstance(manager, StateManagerRedis):
                metrics["expire_calls"] = await _expire_calls(manager) - before
                if lease is not None:
                    # Verify the fast path, then flush outside the timed region.
                    assert await manager._get_local_lease(token.lock_key) is lease
                    lease.cancel()
                    await asyncio.wait({lease})
                saved = await manager.get_state(token, top_level=False)
            else:
                saved = await manager.load_state(token)
            assert isinstance(saved, PerformanceState)
            assert saved.counter == warmups + iterations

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
