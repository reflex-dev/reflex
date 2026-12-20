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
import time
import uuid
from collections import Counter
from typing import Any

import pytest
from redis import Redis as SyncRedis
from redis.crc import key_slot
from redis.exceptions import RedisClusterException

from reflex.istate.manager.redis import StateManagerRedis
from reflex.istate.manager.token import BaseStateToken
from reflex.utils import prerequisites
from reflex.utils._redis_retry import FailFastRetry
from reflex.utils.redis_cluster import (
    PRIMARY_CHECK_INTERVAL,
    check_cluster,
    close_client,
    create_cluster_client,
    hash_tag,
)
from tests.redis_ha.harness import (
    DATA_PASSWORD,
    LOCK_WAKE_LIMIT,
    REPLICATED_KEY,
    RETRY_WINDOW,
    SCENARIO_TIMEOUT,
    FailoverState,
    Load,
    _client,
    _is_valkey,
    _lock_wake_latency,
    _print_task_stacks,
    _report,
    _role,
    _stop_node,
    _wait_for_replicas,
    _wait_until_healthy,
)

PROJECT = os.environ.get("REFLEX_TEST_REDIS_CLUSTER_PROJECT")

pytestmark = pytest.mark.skipif(
    not PROJECT, reason="REFLEX_TEST_REDIS_CLUSTER_PROJECT names no cluster."
)

PORTS = (7400, 7401, 7402, 7403, 7404, 7405)
URL = f"redis+cluster://:{DATA_PASSWORD}@" + ",".join(
    f"127.0.0.1:{port}" for port in PORTS[:3]
)

# How many keys a reshard moves at a time, and how long it pauses in between,
# so that the load runs into slots in the middle of their migration.
MIGRATE_BATCH = 1
MIGRATE_PAUSE = 0.01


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
    _wait_for_replicas(shard.primary, 1, key)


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
                    DATA_PASSWORD,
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


@pytest.fixture
async def shards() -> list[Shard]:
    """Wait for a settled cluster.

    Returns:
        The shards.
    """
    return await asyncio.to_thread(_wait_until_healthy, _healthy_shards)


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
    kwargs = prerequisites._redis_client_kwargs(FailFastRetry)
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
                        restart = await _stop_node(
                            _container(shard.primary), kill=scenario == "kill-primary"
                        )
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
            lock_wake = await _lock_wake_latency(
                managers[0], managers[1], _tokens_in(shard.slots, 5)
            )

        verifier = StateManagerRedis(
            redis=create_cluster_client(
                URL, prerequisites._redis_client_kwargs(FailFastRetry)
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


async def test_cluster_check_follows_a_failover(shards: list[Shard]):
    """The health check fails while a primary is down and passes once its replica took over.

    Args:
        shards: The cluster's shards.
    """
    shard = shards[0]
    cluster = create_cluster_client(URL, {})
    restart = None
    try:
        await check_cluster(cluster)
        await asyncio.to_thread(_wait_for_replica, shard)
        restart = await _stop_node(_container(shard.primary), kill=True)
        with pytest.raises(RedisClusterException):
            await check_cluster(cluster)
        async with asyncio.timeout(30):
            while True:
                with contextlib.suppress(RedisClusterException):
                    await check_cluster(cluster)
                    break
                await asyncio.sleep(0.2)
        assert await asyncio.to_thread(_role, shard.replica) == "master"
    finally:
        if restart is not None:
            await restart()
        await close_client(cluster)
