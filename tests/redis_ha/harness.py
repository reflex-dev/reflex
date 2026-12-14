"""Shared failover workload, measurements and reporting."""

import asyncio
import contextlib
import dataclasses
import itertools
import json
import os
import sys
import time
import uuid
from collections import Counter
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from redis.asyncio.retry import Retry
from redis.backoff import ExponentialBackoff

from reflex.istate.manager.redis import StateManagerRedis
from reflex.istate.manager.token import BaseStateToken
from reflex.state import BaseState

# A retry policy like the one REFLEX_REDIS_URL clients get with retries
# configured: it outlasts a failover, which takes the Sentinels a few seconds.
RETRY_WINDOW = Retry(ExponentialBackoff(cap=0.5, base=0.05), 40)

# Far longer than a scenario takes: a scenario that hangs fails with the stacks
# of its tasks instead of running into the CI job's timeout.
SCENARIO_TIMEOUT = 150

# Within this a waiter for a lock must be woken by the release notification,
# well before it would look at the lock again on its own (after a second).
LOCK_WAKE_LIMIT = 0.5


class FailoverState(BaseState):
    """A counter that the load increments."""

    count: int = 0


@dataclasses.dataclass
class Load:
    """Event handlers on several app instances, contending for the same states."""

    managers: list[StateManagerRedis]
    tokens: list[BaseStateToken]
    stop: asyncio.Event = dataclasses.field(default_factory=asyncio.Event)
    increments: Counter[str] = dataclasses.field(default_factory=Counter)
    successes: list[tuple[float, str]] = dataclasses.field(default_factory=list)
    errors: list[tuple[float, str, str]] = dataclasses.field(default_factory=list)

    async def worker(self, manager: StateManagerRedis, token: BaseStateToken) -> None:
        """Increment a counter until stopped, recording each outcome.

        Args:
            manager: The app instance's state manager.
            token: The counter's token.
        """
        while not self.stop.is_set():
            try:
                async with manager.modify_state(token) as state:
                    assert isinstance(state, FailoverState)
                    state.count += 1
            except Exception as err:
                self.errors.append((time.monotonic(), token.ident, type(err).__name__))
                await asyncio.sleep(0.05)
            else:
                self.increments[token.ident] += 1
                self.successes.append((time.monotonic(), token.ident))
                # An oplock lease serves the state from memory without
                # suspending, so back-to-back handlers on a leased token would
                # starve the event loop, the lease's own end included. Real
                # handlers wait for their next event in between.
                await asyncio.sleep(0)

    @contextlib.asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        """Run a worker per instance and token while in the block.

        Yields:
            Nothing.
        """
        tasks = [
            asyncio.create_task(self.worker(manager, token))
            for manager in self.managers
            for token in self.tokens
        ]
        try:
            yield
        finally:
            self.stop.set()
            await asyncio.gather(*tasks)

    def unavailable(self, since: float) -> float:
        """The longest time a state went without a completed event handler.

        Args:
            since: The moment from which on to look.

        Returns:
            The longest gap between successive completions on a token, in seconds.
        """
        return max(
            b - a
            for token in self.tokens
            for a, b in itertools.pairwise([
                since,
                *(
                    t
                    for t, ident in self.successes
                    if ident == token.ident and t >= since
                ),
            ])
        )

    def completed_between(self, start: float, end: float) -> int:
        """Count the event handlers completed in a period.

        Args:
            start: The start of the period.
            end: The end of the period.

        Returns:
            The number of completions.
        """
        return sum(start <= t <= end for t, _ in self.successes)


async def _lock_wake_latency(
    first: StateManagerRedis,
    second: StateManagerRedis,
    tokens: list[BaseStateToken] | None = None,
) -> float:
    """Measure how soon an instance waiting for a lock gets it after its release.

    Args:
        first: The instance holding the lock.
        second: The instance waiting for it.
        tokens: Locks to probe, optionally restricted to a cluster shard.

    Returns:
        The longest of a few delays between release and acquisition, in seconds.
    """
    latencies = []
    if tokens is None:
        tokens = [
            BaseStateToken(ident=str(uuid.uuid4()), cls=FailoverState) for _ in range(5)
        ]
    for token in tokens:
        acquired = asyncio.Event()

        async def wait(
            token: BaseStateToken = token, acquired: asyncio.Event = acquired
        ) -> float:
            async with second.modify_state(token):
                acquired.set()
                return time.monotonic()

        async with first.modify_state(token):
            waiter = asyncio.create_task(wait())
            await asyncio.sleep(0.2)
            assert not acquired.is_set()
        released = time.monotonic()
        latencies.append(await waiter - released)
    return max(latencies)


def _report(measurement: dict[str, Any]) -> None:
    """Print a measurement and append it to the report file, if one is named.

    Args:
        measurement: The measurement.
    """
    print(f"\nFAILOVER {json.dumps(measurement)}")
    if report := os.environ.get("REFLEX_TEST_REDIS_HA_REPORT"):
        with Path(report).open("a") as file:
            file.write(json.dumps(measurement) + "\n")


def _print_task_stacks() -> None:
    """Print where every task of the event loop waits."""
    for task in asyncio.all_tasks():
        print(f"\n{task!r}")
        task.print_stack(file=sys.stdout)
