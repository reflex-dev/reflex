"""Failovers of the Redis Sentinel deployment in compose.yaml under event load.

They stop and start its containers, so they only run when
REFLEX_TEST_REDIS_HA_PROJECT names the compose project running it:

    docker compose -p reflex-redis-ha -f tests/redis_ha/compose.yaml --profile sentinel up -d --wait
    REFLEX_TEST_REDIS_HA_PROJECT=reflex-redis-ha uv run pytest tests/redis_ha -s

Each failover prints what it cost; REFLEX_TEST_REDIS_HA_REPORT appends it as
JSON lines to a file as well.
"""

import asyncio
import contextlib
import dataclasses
import itertools
import json
import os
import subprocess
import sys
import time
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from redis import Redis as SyncRedis
from redis.asyncio.retry import Retry
from redis.asyncio.sentinel import SentinelConnectionPool
from redis.backoff import ExponentialBackoff, NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry as SyncRetry

from reflex.istate.manager.redis import StateManagerRedis
from reflex.istate.manager.token import BaseStateToken
from reflex.state import BaseState
from reflex.utils import prerequisites
from reflex.utils._redis_retry import FailFastRetry
from reflex.utils.redis_client import MASTER_CHECK_INTERVAL, create_sentinel_client

PROJECT = os.environ.get("REFLEX_TEST_REDIS_HA_PROJECT")

pytestmark = pytest.mark.skipif(
    not PROJECT, reason="REFLEX_TEST_REDIS_HA_PROJECT names no Sentinel deployment."
)

SERVICE = "mymaster"
SENTINEL_PORTS = (26400, 26401, 26402)
DATA_PORTS = (6400, 6401, 6402)
DATA_PASSWORD = "datapass"
SENTINEL_PASSWORD = "sentinelpass"
URL = (
    f"redis+sentinel://:{DATA_PASSWORD}@"
    + ",".join(f"127.0.0.1:{port}" for port in SENTINEL_PORTS)
    + f"/{SERVICE}/2?sentinel_password={SENTINEL_PASSWORD}"
)

# compose.yaml's failover-timeout: a Sentinel starts no failover of a master
# within twice that of the last one.
FAILOVER_TIMEOUT = 4.0

# A retry policy like the one REFLEX_REDIS_URL clients get with retries
# configured: it outlasts a failover, which takes the Sentinels a few seconds.
RETRY_WINDOW = Retry(ExponentialBackoff(cap=0.5, base=0.05), 40)

# Far longer than a scenario takes: a scenario that hangs fails with the stacks
# of its tasks instead of running into the CI job's timeout.
SCENARIO_TIMEOUT = 150

# Within this a waiter for a lock must be woken by the release notification,
# well before it would look at the lock again on its own (after a second).
LOCK_WAKE_LIMIT = 0.5

# Written on the master to wait until the replicas have everything before it.
REPLICATED_KEY = "reflex-test:replicated"


class FailoverState(BaseState):
    """A counter that the load increments."""

    count: int = 0


def _docker(*args: str) -> None:
    """Run a docker command.

    Args:
        args: The command's arguments.
    """
    subprocess.run(["docker", *args], check=True)


def _container(port: int) -> str:
    """Get the container of a data node.

    Args:
        port: The node's port.

    Returns:
        The container name.
    """
    return f"{PROJECT}-data-{DATA_PORTS.index(port)}-1"


def _client(port: int, password: str = DATA_PASSWORD) -> SyncRedis:
    """Create a client of one node.

    Args:
        port: The node's port.
        password: The node's password.

    Returns:
        The client.
    """
    return SyncRedis(
        port=port,
        password=password,
        socket_timeout=1,
        socket_connect_timeout=1,
        retry=SyncRetry(NoBackoff(), 0),
    )


def _healthy_master() -> int | None:
    """Get the master if the deployment is whole and settled.

    Returns:
        The master's port, or None while a node is down, out of sync, or a
        Sentinel has not settled on the master.
    """
    masters = set()
    for port in SENTINEL_PORTS:
        with _client(port, SENTINEL_PASSWORD) as sentinel:
            state = sentinel.sentinel_master(SERVICE)
            replicas = sentinel.sentinel_slaves(SERVICE)
            assert isinstance(state, dict)
            assert isinstance(replicas, list)
            if state["flags"] != "master" or state["num-slaves"] != 2:
                return None
            # A Sentinel that has not seen a replica as one since the last
            # failover demotes it again when the next failover promotes it,
            # leaving no primary (valkey-io/valkey#5557).
            if any(replica["role-reported"] != "slave" for replica in replicas):
                return None
            masters.add(state["port"])
    if len(masters) != 1:
        return None
    (master,) = masters
    with _client(master) as client:
        info = client.info("replication")
    if info["role"] != "master" or info["connected_slaves"] != 2:
        return None
    replicas = [info[f"slave{i}"] for i in range(2)]
    if any(r["state"] != "online" or r["lag"] > 1 for r in replicas):
        return None
    return master


def _wait_until_healthy(timeout: float = 60) -> int:
    """Wait until the deployment is whole and settled.

    Args:
        timeout: How long to wait.

    Returns:
        The master's port.

    Raises:
        TimeoutError: If it does not settle in time.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with contextlib.suppress(RedisError, OSError, KeyError):
            if (master := _healthy_master()) is not None:
                return master
        time.sleep(0.2)
    msg = "The Sentinel deployment did not settle."
    raise TimeoutError(msg)


def _role(port: int) -> str | None:
    """Get the role a node reports.

    Args:
        port: The node's port.

    Returns:
        master or slave, or None if it does not answer.
    """
    with contextlib.suppress(RedisError, OSError), _client(port) as client:
        return client.info("replication")["role"]
    return None


@dataclasses.dataclass
class FailoverTimeline:
    """When the steps of a failover happened, in seconds after it started."""

    old_master: int
    started: float
    # Whether the old master keeps running, so that it can be seen to turn
    # into a replica; a killed or paused one does not answer until restarted.
    old_master_runs: bool = True
    promoted: float | None = None
    discovered: float | None = None
    demoted: float | None = None
    new_master: int | None = None

    async def observe(self) -> None:
        """Poll the deployment until the failover has completed."""
        await asyncio.gather(
            self._observe_promotion(),
            self._observe_discovery(),
            *([self._observe_demotion()] if self.old_master_runs else []),
        )

    def _now(self) -> float:
        return time.monotonic() - self.started

    async def _observe_promotion(self) -> None:
        replicas = [port for port in DATA_PORTS if port != self.old_master]
        while self.promoted is None:
            roles = await asyncio.gather(
                *(asyncio.to_thread(_role, port) for port in replicas)
            )
            if "master" in roles:
                self.promoted = self._now()
            await asyncio.sleep(0.02)

    async def _observe_discovery(self) -> None:
        # Observe the same early promotion signal as the application clients.
        async with create_sentinel_client(
            URL,
            prerequisites._redis_client_kwargs(FailFastRetry),
            prerequisites._redis_pool_limits(),
        ) as client:
            pool = client.connection_pool
            assert isinstance(pool, SentinelConnectionPool)
            while self.discovered is None:
                with contextlib.suppress(RedisError):
                    _, port = await pool.get_master_address()
                    if port != self.old_master:
                        self.discovered = self._now()
                        self.new_master = port
                        return
                await asyncio.sleep(0.02)

    async def _observe_demotion(self) -> None:
        while self.demoted is None:
            if await asyncio.to_thread(_role, self.old_master) == "slave":
                self.demoted = self._now()
            await asyncio.sleep(0.02)


def _wait_for_replicas(master: int) -> None:
    """Wait until both replicas have every write the master took so far.

    Args:
        master: The master's port.
    """
    deadline = time.monotonic() + 10
    with _client(master) as client:
        # WAIT counts the replicas that have this client's last write, which
        # the replication stream carries after every earlier write.
        client.set(REPLICATED_KEY, 1)
        while (replicas := client.wait(2, 500)) != 2:
            assert time.monotonic() < deadline, f"Only {replicas} replicas caught up."


def _is_valkey(port: int) -> bool:
    """Whether a node runs Valkey.

    Args:
        port: The node's port.

    Returns:
        True for Valkey, False for Redis.
    """
    with _client(port) as client:
        return "valkey_version" in client.info("server")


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
    first: StateManagerRedis, second: StateManagerRedis
) -> float:
    """Measure how soon an instance waiting for a lock gets it after its release.

    Args:
        first: The instance holding the lock.
        second: The instance waiting for it.

    Returns:
        The longest of a few delays between release and acquisition, in seconds.
    """
    latencies = []
    for _ in range(5):
        token = BaseStateToken(ident=str(uuid.uuid4()), cls=FailoverState)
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


async def _stop_master(master: int, scenario: str) -> Callable[[], Awaitable[None]]:
    """Kill the master's container outright, or freeze it.

    A frozen master keeps its connections open without answering, like a
    server that hangs or a node that drops off the network.

    Args:
        master: The master's port.
        scenario: kill-master or pause-master.

    Returns:
        A function that starts it again.
    """
    stop, start = (
        ("kill", "start") if scenario == "kill-master" else ("pause", "unpause")
    )
    await asyncio.to_thread(_docker, stop, _container(master))

    async def restart() -> None:
        await asyncio.to_thread(_docker, start, _container(master))

    return restart


async def _sentinel_failover(*args: str) -> None:
    """Ask a Sentinel to fail the master over.

    Args:
        args: Further arguments, e.g. COORDINATED.
    """

    def failover() -> None:
        with _client(SENTINEL_PORTS[0], SENTINEL_PASSWORD) as sentinel:
            sentinel.execute_command("SENTINEL", "FAILOVER", SERVICE, *args)

    await asyncio.to_thread(failover)


_last_failover = 0.0


@pytest.fixture
async def master() -> int:
    """Wait for a settled deployment that may fail over again.

    Returns:
        The master's port.
    """
    master = await asyncio.to_thread(_wait_until_healthy)
    await asyncio.sleep(
        max(0, _last_failover + 2 * FAILOVER_TIMEOUT - time.monotonic())
    )
    return master


@pytest.mark.parametrize(
    "scenario", ["sentinel-failover", "coordinated", "kill-master", "pause-master"]
)
@pytest.mark.parametrize(
    ("retry_window", "oplock"),
    [(False, False), (True, False), (True, True)],
    ids=["default-retry", "retry-window", "retry-window-oplock"],
)
async def test_failover_under_load(
    master: int, scenario: str, retry_window: bool, oplock: bool
):
    """Event handlers carry on through a failover, and only lose what it implies.

    Args:
        master: The master's port.
        scenario: How the master goes away.
        retry_window: Whether the clients retry for longer than a failover takes.
        oplock: Whether the instances hold opportunistic locks.
    """
    # The stacks are printed before the timeout cancels the tasks and unwinds them.
    dump = asyncio.get_running_loop().call_later(SCENARIO_TIMEOUT, _print_task_stacks)
    try:
        async with asyncio.timeout(SCENARIO_TIMEOUT + 1):
            await _failover_under_load(master, scenario, retry_window, oplock)
    finally:
        dump.cancel()


def _print_task_stacks() -> None:
    """Print where every task of the event loop waits."""
    for task in asyncio.all_tasks():
        print(f"\n{task!r}")
        task.print_stack(file=sys.stdout)


async def _failover_under_load(
    master: int, scenario: str, retry_window: bool, oplock: bool
) -> None:
    """Run a failover scenario under event load and check what it cost.

    Args:
        master: The master's port.
        scenario: How the master goes away.
        retry_window: Whether the clients retry for longer than a failover takes.
        oplock: Whether the instances hold opportunistic locks.
    """
    global _last_failover
    valkey = await asyncio.to_thread(_is_valkey, master)
    if scenario == "coordinated" and not valkey:
        pytest.skip("Only Valkey coordinates a Sentinel failover.")
    kwargs = prerequisites._redis_client_kwargs(FailFastRetry)
    if retry_window:
        kwargs["retry"] = RETRY_WINDOW
    restart = None
    try:
        async with contextlib.AsyncExitStack() as open_managers:
            managers = []
            for _ in range(3):
                manager = StateManagerRedis(
                    redis=create_sentinel_client(
                        URL, kwargs, prerequisites._redis_pool_limits()
                    )
                )
                open_managers.push_async_callback(manager.close)
                manager._oplock_enabled = oplock
                await manager._ensure_lock_task_subscribed()
                managers.append(manager)
            load = Load(
                managers,
                [
                    BaseStateToken(ident=str(uuid.uuid4()), cls=FailoverState)
                    for _ in range(4)
                ],
            )
            async with load.running():
                await asyncio.sleep(2)
                before = Counter(load.increments)
                replicated = time.monotonic()
                await asyncio.to_thread(_wait_for_replicas, master)
                triggered = time.monotonic()
                _last_failover = triggered
                stops_master = scenario in ("kill-master", "pause-master")
                timeline = FailoverTimeline(
                    master, triggered, old_master_runs=not stops_master
                )
                if stops_master:
                    restart = await _stop_master(master, scenario)
                else:
                    await _sentinel_failover(
                        *(["COORDINATED"] if scenario == "coordinated" else [])
                    )
                await asyncio.wait_for(timeline.observe(), timeout=60)
                assert timeline.discovered is not None
                assert stops_master or timeline.demoted is not None
                assert timeline.new_master is not None
                # Carry on until the clients had their chance to reach the new master.
                while time.monotonic() - triggered < timeline.discovered + 3 or (
                    load.errors and time.monotonic() - load.errors[-1][0] < 2
                ):
                    assert time.monotonic() - triggered < 60, (
                        "The load did not recover."
                    )
                    await asyncio.sleep(0.1)
            errors_after_failover = [
                name for t, _, name in load.errors if t >= triggered
            ]
            lock_wake = await _lock_wake_latency(managers[0], managers[1])

        verifier = StateManagerRedis(
            redis=create_sentinel_client(
                URL,
                prerequisites._redis_client_kwargs(FailFastRetry),
                prerequisites._redis_pool_limits(),
            )
        )
        try:
            counts = {}
            for token in load.tokens:
                state = await verifier.get_state(token)
                assert isinstance(state, FailoverState)
                counts[token.ident] = state.count
        finally:
            await verifier.close()
        with _client(timeline.new_master) as client:
            config = client.config_get("notify-keyspace-events")
        assert isinstance(config, dict)
        keyspace_events = config["notify-keyspace-events"]
        assert isinstance(keyspace_events, str)
    finally:
        if restart is not None:
            await restart()

    lost = sum(
        max(0, load.increments[ident] - count) for ident, count in counts.items()
    )
    _report({
        "server": "valkey" if valkey else "redis",
        "scenario": scenario,
        "retry_window": retry_window,
        "oplock": oplock,
        "promoted_s": timeline.promoted and round(timeline.promoted, 3),
        "clients_told_s": round(timeline.discovered, 3),
        "old_master_demoted_s": timeline.demoted and round(timeline.demoted, 3),
        "unavailable_s": round(load.unavailable(triggered), 3),
        "failed_handlers": len(errors_after_failover),
        "error_types": sorted(Counter(errors_after_failover).items()),
        "handlers_completed": sum(load.increments.values()),
        "lost_increments": lost,
        "lock_wake_s": round(lock_wake, 3),
    })

    # Nothing the replicas had before the failover is lost, and nothing is counted
    # twice: a handler that failed may still have saved its state, but only once.
    failures = Counter(ident for _, ident, _ in load.errors)
    for token in load.tokens:
        assert (
            before[token.ident]
            <= counts[token.ident]
            <= load.increments[token.ident] + failures[token.ident]
        )
    assert load.successes[-1][0] > triggered + timeline.discovered
    # Lost are at most the writes after the replicas caught up and those that
    # went to an old master still running until the clients moved.
    assert lost <= load.completed_between(
        replicated, triggered + timeline.discovered + MASTER_CHECK_INTERVAL + 1
    )
    # The subscriptions followed the master: releases still wake the waiters,
    # and the new master was configured for the notifications.
    assert lock_wake < LOCK_WAKE_LIMIT
    assert set(keyspace_events) >= set("K$sgxe")
    if scenario == "coordinated":
        assert lost == 0
    if not retry_window:
        return
    if scenario == "sentinel-failover":
        # A handler loses its lock when it took it on the old master after the
        # promotion; each one in flight at most once.
        assert set(errors_after_failover) <= {"LockExpiredError"}
        assert len(errors_after_failover) <= len(managers) * len(load.tokens)
    else:
        assert errors_after_failover == []
