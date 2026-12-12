"""Failovers and resharding of the Redis Cluster in compose.yaml under event load.

They stop, start and reconfigure its nodes, so they only run when
REFLEX_TEST_REDIS_CLUSTER_PROJECT names the compose project running it:

    docker compose -p reflex-redis-cluster -f tests/redis_ha/compose.yaml --profile cluster up -d --wait
    REFLEX_TEST_REDIS_CLUSTER_PROJECT=reflex-redis-cluster uv run pytest tests/redis_ha -s

Each scenario prints what it cost; REFLEX_TEST_REDIS_HA_REPORT appends it as
JSON lines to a file as well.
"""

import asyncio
import contextlib
import dataclasses
import itertools
import os
import subprocess
import time
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from redis import Redis as SyncRedis
from redis.backoff import NoBackoff
from redis.crc import key_slot
from redis.exceptions import RedisError
from redis.retry import Retry as SyncRetry

from reflex.istate.manager.redis import StateManagerRedis
from reflex.istate.manager.token import BaseStateToken
from reflex.utils import prerequisites
from reflex.utils.redis_cluster import (
    PRIMARY_CHECK_INTERVAL,
    create_cluster_client,
    hash_tag,
)
from tests.redis_ha.test_sentinel_failover import (
    LOCK_WAKE_LIMIT,
    RETRY_WINDOW,
    SCENARIO_TIMEOUT,
    FailoverState,
    Load,
    _print_task_stacks,
    _report,
)

PROJECT = os.environ.get("REFLEX_TEST_REDIS_CLUSTER_PROJECT")

pytestmark = pytest.mark.skipif(
    not PROJECT, reason="REFLEX_TEST_REDIS_CLUSTER_PROJECT names no cluster."
)

PORTS = (7400, 7401, 7402, 7403, 7404, 7405)
PASSWORD = "datapass"
URL = f"redis+cluster://:{PASSWORD}@" + ",".join(
    f"127.0.0.1:{port}" for port in PORTS[:3]
)

# How many keys a reshard moves at a time, and how long it pauses in between,
# so that the load runs into slots in the middle of their migration.
MIGRATE_BATCH = 1
MIGRATE_PAUSE = 0.01

# Written on a primary to wait until its replica has everything before it.
REPLICATED_KEY = "reflex-test:replicated"


@dataclasses.dataclass(frozen=True)
class Shard:
    """A primary, its replica and its slots."""

    primary: int
    replica: int
    slots: frozenset[int]


def _container(port: int) -> str:
    """Get the container of a node.

    Args:
        port: The node's port.

    Returns:
        The container name.
    """
    return f"{PROJECT}-cluster-{PORTS.index(port)}-1"


def _docker(*args: str) -> None:
    """Run a docker command.

    Args:
        args: The command's arguments.
    """
    subprocess.run(["docker", *args], check=True, capture_output=True)


def _client(port: int) -> SyncRedis:
    """Create a client of one node.

    Args:
        port: The node's port.

    Returns:
        The client.
    """
    return SyncRedis(
        port=port,
        password=PASSWORD,
        socket_timeout=1,
        socket_connect_timeout=1,
        retry=SyncRetry(NoBackoff(), 0),
    )


def _command(client: SyncRedis, *args: Any) -> Any:
    """Run a command on a node.

    Args:
        client: The node's client.
        args: The command and its arguments.

    Returns:
        The reply.
    """
    reply = client.execute_command(*args)
    assert reply is not None
    return reply


def _healthy_shards() -> list[Shard] | None:
    """Get the shards if the cluster is whole and settled.

    Returns:
        The shards, or None while a node is down, failed in another's view,
        out of sync, migrating slots, or the nodes disagree on the slots.
    """
    ids: dict[str, int] = {}
    views = []
    for port in PORTS:
        with _client(port) as client:
            if _command(client, "CLUSTER INFO")["cluster_state"] != "ok":
                return None
            ids[_command(client, "CLUSTER MYID").decode()] = port
            nodes = _command(client, "CLUSTER NODES")
        if any(
            "fail" in node["flags"] or not node["connected"] or node["migrations"]
            for node in nodes.values()
        ):
            return None
        views.append({
            node["node_id"]: (
                "master" in node["flags"],
                node["master_id"],
                node["slots"],
            )
            for node in nodes.values()
        })
    if any(view != views[0] for view in views):
        return None
    shards = []
    for node_id, (is_primary, _, slot_ranges) in views[0].items():
        if not is_primary:
            continue
        primary = ids[node_id]
        replicas = [
            ids[other]
            for other, (_, primary_id, _) in views[0].items()
            if primary_id == node_id
        ]
        with _client(primary) as client:
            info = client.info("replication")
        if (
            len(replicas) != 1
            or info["connected_slaves"] != 1
            or info["slave0"]["state"] != "online"
            or info["slave0"]["lag"] > 1
        ):
            return None
        slots = frozenset(
            slot
            for slot_range in slot_ranges
            for slot in range(int(slot_range[0]), int(slot_range[-1]) + 1)
        )
        shards.append(Shard(primary=primary, replica=replicas[0], slots=slots))
    if len(shards) != 3:
        return None
    return sorted(shards, key=lambda shard: shard.primary)


def _wait_until_healthy(timeout: float = 60) -> list[Shard]:
    """Wait until the cluster is whole and settled.

    Args:
        timeout: How long to wait.

    Returns:
        The shards.

    Raises:
        TimeoutError: If it does not settle in time.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with contextlib.suppress(RedisError, OSError, KeyError):
            if (shards := _healthy_shards()) is not None:
                return shards
        time.sleep(0.2)
    msg = "The cluster did not settle."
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


def _is_valkey(port: int) -> bool:
    """Whether a node runs Valkey.

    Args:
        port: The node's port.

    Returns:
        True for Valkey, False for Redis.
    """
    with _client(port) as client:
        return "valkey_version" in client.info("server")


def _tokens_in(slots: frozenset[int], count: int) -> list[BaseStateToken]:
    """Create tokens whose keys hash to some of the given slots.

    Args:
        slots: The slots.
        count: How many tokens.

    Returns:
        The tokens.
    """
    tokens = []
    while len(tokens) < count:
        ident = str(uuid.uuid4())
        if key_slot(hash_tag(ident).encode()) in slots:
            tokens.append(BaseStateToken(ident=ident, cls=FailoverState))
    return tokens


def _slot(token: BaseStateToken) -> int:
    """Get the slot of a token's keys.

    Args:
        token: The token.

    Returns:
        The slot.
    """
    return key_slot(hash_tag(token.ident).encode())


def _wait_for_replica(shard: Shard) -> None:
    """Wait until the shard's replica has every write its primary took so far.

    Args:
        shard: The shard.
    """
    key = next(
        key
        for key in (f"{REPLICATED_KEY}:{i}" for i in itertools.count())
        if key_slot(key.encode()) in shard.slots
    )
    deadline = time.monotonic() + 10
    with _client(shard.primary) as client:
        # WAIT counts the replicas that have this client's last write, which
        # the replication stream carries after every earlier write.
        client.set(key, 1)
        while client.wait(1, 500) != 1:
            assert time.monotonic() < deadline, "The replica did not catch up."


def _move_slots(slots: list[int], source: int, target: int) -> None:
    """Move slots between primaries with their keys, as a reshard does.

    Args:
        slots: The slots.
        source: The port of the primary that has them.
        target: The port of the primary to move them to.
    """
    with _client(source) as src, _client(target) as dst:
        source_id = _command(src, "CLUSTER MYID").decode()
        target_id = _command(dst, "CLUSTER MYID").decode()
        for slot in slots:
            dst.execute_command("CLUSTER SETSLOT", slot, "IMPORTING", source_id)
            src.execute_command("CLUSTER SETSLOT", slot, "MIGRATING", target_id)
            while keys := src.execute_command(
                "CLUSTER GETKEYSINSLOT", slot, MIGRATE_BATCH
            ):
                src.execute_command(
                    "MIGRATE",
                    "127.0.0.1",
                    target,
                    "",
                    0,
                    5000,
                    "AUTH",
                    PASSWORD,
                    "KEYS",
                    *keys,
                )
                time.sleep(MIGRATE_PAUSE)
            # The target first, so that it serves the slot before the source
            # redirects there for good.
            for port in (target, source):
                with _client(port) as client:
                    client.execute_command("CLUSTER SETSLOT", slot, "NODE", target_id)


@dataclasses.dataclass
class Timeline:
    """When the steps of a scenario happened, in seconds after it started."""

    started: float
    stopped: float | None = None
    promoted: float | None = None
    new_primary: int | None = None

    def now(self) -> float:
        """Get the time since the scenario started.

        Returns:
            The seconds since it started.
        """
        return time.monotonic() - self.started

    async def observe_promotion(self, replica: int) -> None:
        """Poll the replica until it is a primary.

        Args:
            replica: The replica's port.
        """
        while self.promoted is None:
            if await asyncio.to_thread(_role, replica) == "master":
                self.promoted = self.now()
                self.new_primary = replica
            await asyncio.sleep(0.02)


def _longest_gap_start(load: Load, since: float) -> float:
    """Find when the longest time a state went without a completed event handler began.

    Args:
        load: The load.
        since: The moment from which on to look.

    Returns:
        The start of the longest gap between completions on a token.
    """
    gaps = (
        (b - a, a)
        for token in load.tokens
        for a, b in itertools.pairwise([
            since,
            *(t for t, ident in load.successes if ident == token.ident and t >= since),
        ])
    )
    return max(gaps)[1]


async def _lock_wake_latency(
    first: StateManagerRedis, second: StateManagerRedis, slots: frozenset[int]
) -> float:
    """Measure how soon an instance waiting for a lock gets it after its release.

    Args:
        first: The instance holding the lock.
        second: The instance waiting for it.
        slots: The slots to put the locks in.

    Returns:
        The longest of a few delays between release and acquisition, in seconds.
    """
    latencies = []
    for token in _tokens_in(slots, 5):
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


async def _stop_primary(primary: int, scenario: str) -> Callable[[], Awaitable[None]]:
    """Kill the primary's container outright, or freeze it.

    A frozen primary keeps its connections open without answering, like a
    server that hangs or a node that drops off the network.

    Args:
        primary: The primary's port.
        scenario: kill-primary or pause-primary.

    Returns:
        A function that starts it again.
    """
    stop, start = (
        ("kill", "start") if scenario == "kill-primary" else ("pause", "unpause")
    )
    await asyncio.to_thread(_docker, stop, _container(primary))

    async def restart() -> None:
        await asyncio.to_thread(_docker, start, _container(primary))

    return restart


@pytest.fixture
async def shards() -> list[Shard]:
    """Wait for a settled cluster.

    Returns:
        The shards.
    """
    return await asyncio.to_thread(_wait_until_healthy)


@pytest.mark.parametrize(
    "scenario", ["cluster-failover", "kill-primary", "pause-primary", "reshard"]
)
@pytest.mark.parametrize(
    ("retry_window", "oplock"),
    [(False, False), (True, False), (True, True)],
    ids=["default-retry", "retry-window", "retry-window-oplock"],
)
async def test_cluster_change_under_load(
    shards: list[Shard], scenario: str, retry_window: bool, oplock: bool
):
    """Event handlers carry on through a failover or reshard, and only lose what it implies.

    Args:
        shards: The cluster's shards.
        scenario: How the tokens' primary changes.
        retry_window: Whether the clients retry for longer than a failover takes.
        oplock: Whether the instances hold opportunistic locks.
    """
    # The stacks are printed before the timeout cancels the tasks and unwinds them.
    dump = asyncio.get_running_loop().call_later(SCENARIO_TIMEOUT, _print_task_stacks)
    try:
        async with asyncio.timeout(SCENARIO_TIMEOUT + 1):
            await _change_under_load(shards, scenario, retry_window, oplock)
    finally:
        dump.cancel()


async def _change_under_load(
    shards: list[Shard], scenario: str, retry_window: bool, oplock: bool
) -> None:
    """Run a scenario under event load and check what it cost.

    Args:
        shards: The cluster's shards.
        scenario: How the tokens' primary changes.
        retry_window: Whether the clients retry for longer than a failover takes.
        oplock: Whether the instances hold opportunistic locks.
    """
    shard, other = shards[0], shards[1]
    valkey = await asyncio.to_thread(_is_valkey, shard.primary)
    kwargs = prerequisites._redis_client_kwargs()
    if retry_window:
        kwargs["retry"] = RETRY_WINDOW
    # Every token is on the shard that changes, each in a slot of its own.
    tokens = []
    while len(tokens) < 4:
        token = _tokens_in(shard.slots, 1)[0]
        if _slot(token) not in {_slot(t) for t in tokens}:
            tokens.append(token)
    restart = None
    timeline = Timeline(started=0)
    try:
        async with contextlib.AsyncExitStack() as open_managers:
            managers = []
            for _ in range(3):
                manager = StateManagerRedis(redis=create_cluster_client(URL, kwargs))
                open_managers.push_async_callback(manager.close)
                manager._oplock_enabled = oplock
                await manager._ensure_lock_task_subscribed()
                managers.append(manager)
            load = Load(managers, tokens)
            async with load.running():
                await asyncio.sleep(2)
                before = Counter(load.increments)
                replicated = time.monotonic()
                await asyncio.to_thread(_wait_for_replica, shard)
                triggered = time.monotonic()
                timeline = Timeline(started=triggered)
                if scenario == "reshard":
                    await asyncio.to_thread(
                        _move_slots,
                        [_slot(token) for token in tokens],
                        shard.primary,
                        other.primary,
                    )
                    timeline.stopped = timeline.now()
                else:
                    if scenario == "cluster-failover":
                        with _client(shard.replica) as client:
                            await asyncio.to_thread(
                                client.execute_command, "CLUSTER FAILOVER"
                            )
                    else:
                        restart = await _stop_primary(shard.primary, scenario)
                    timeline.stopped = timeline.now()
                    await asyncio.wait_for(
                        timeline.observe_promotion(shard.replica), timeout=60
                    )
                changed = timeline.promoted or timeline.stopped
                # Carry on until the clients had their chance to reach the new primary.
                while time.monotonic() - triggered < changed + 3 or (
                    load.errors and time.monotonic() - load.errors[-1][0] < 2
                ):
                    assert time.monotonic() - triggered < 60, (
                        "The load did not recover."
                    )
                    await asyncio.sleep(0.1)
            errors_after_change = [name for t, _, name in load.errors if t >= triggered]
            lock_wake = await _lock_wake_latency(managers[0], managers[1], shard.slots)

        verifier = StateManagerRedis(
            redis=create_cluster_client(URL, prerequisites._redis_client_kwargs())
        )
        try:
            counts = {}
            for token in load.tokens:
                state = await verifier.get_state(token)
                assert isinstance(state, FailoverState)
                counts[token.ident] = state.count
        finally:
            await verifier.close()
        keyspace_events = None
        if timeline.new_primary is not None:
            with _client(timeline.new_primary) as client:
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
    assert timeline.stopped is not None
    _report({
        "server": "valkey" if valkey else "redis",
        "topology": "cluster",
        "scenario": scenario,
        "retry_window": retry_window,
        "oplock": oplock,
        "triggered_s": round(timeline.stopped, 3),
        "promoted_s": timeline.promoted and round(timeline.promoted, 3),
        "unavailable_s": round(load.unavailable(triggered), 3),
        "unavailable_from_s": round(_longest_gap_start(load, triggered) - triggered, 3),
        "failed_handlers": len(errors_after_change),
        "error_types": sorted(Counter(errors_after_change).items()),
        "handlers_completed": sum(load.increments.values()),
        "lost_increments": lost,
        "lock_wake_s": round(lock_wake, 3),
    })

    # Nothing the replica had before the change is lost, and nothing is counted
    # twice: a handler that failed may still have saved its state, but only once.
    failures = Counter(ident for _, ident, _ in load.errors)
    for token in load.tokens:
        assert (
            before[token.ident]
            <= counts[token.ident]
            <= load.increments[token.ident] + failures[token.ident]
        )
    assert load.successes[-1][0] > triggered + (timeline.promoted or timeline.stopped)
    if scenario in ("kill-primary", "pause-primary"):
        # Lost are at most the writes after the replica caught up.
        assert lost <= load.completed_between(
            replicated, triggered + timeline.stopped + PRIMARY_CHECK_INTERVAL
        )
    else:
        # A manual failover waits for the replica to catch up, and a reshard
        # moves the keys with MIGRATE, which only deletes what the target took.
        assert lost == 0
    # The subscriptions followed the primaries: releases still wake the
    # waiters, and a new primary was configured for the notifications.
    assert lock_wake < LOCK_WAKE_LIMIT
    if keyspace_events is not None:
        assert set(keyspace_events) >= set("K$sgxe")
