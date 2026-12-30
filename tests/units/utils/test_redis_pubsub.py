"""Tests for the pub/sub subscriptions that follow a Sentinel-monitored master or a cluster."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator
from typing import Any
from unittest import mock

import pytest
from redis.asyncio import RedisCluster
from redis.asyncio.sentinel import MasterNotFoundError, Sentinel
from redis.exceptions import AuthenticationError
from redis.exceptions import ConnectionError as RedisConnectionError

from reflex.utils import redis_cluster, redis_pubsub
from reflex.utils.redis_cluster import ClusterTopology
from reflex.utils.redis_pubsub import NOTIFY_KEYSPACE_EVENTS
from tests.units.mock_redis import mock_redis


class FakeNode:
    """A Redis server whose subscriptions a test feeds and breaks."""

    def __init__(self, address: tuple[str, int]):
        """Create the node.

        Args:
            address: The node's host and port.
        """
        self.address = address
        self.config_set = mock.AsyncMock()
        self.patterns: list[str] = []
        self.handlers: dict[str, Any] = {}
        self.subscriptions = 0
        self.closed = 0
        self.queue: asyncio.Queue[dict[str, Any] | BaseException] = asyncio.Queue()
        # Confirmations beyond this many patterns are held back until a test sends them.
        self.confirm_up_to: int | None = None
        self.held: list[dict[str, Any]] = []

    def publish(self, channel: bytes, data: bytes) -> None:
        """Deliver a message to the node's subscription.

        Args:
            channel: The channel.
            data: The message.
        """
        self.queue.put_nowait({
            "type": "pmessage",
            "pattern": b"*",
            "channel": channel,
            "data": data,
        })

    def fail(self, error: BaseException) -> None:
        """Make the node's subscription fail.

        Args:
            error: The error the subscription raises.
        """
        self.queue.put_nowait(error)

    @contextlib.asynccontextmanager
    async def pubsub(self) -> AsyncGenerator[mock.Mock]:
        """Open a subscription on the node.

        Yields:
            The subscription.
        """

        async def psubscribe(*patterns: str, **handlers: Any) -> None:  # noqa: RUF029
            self.subscriptions += 1
            self.patterns = [*patterns, *handlers]
            self.handlers = handlers
            for count, pattern in enumerate(self.patterns, start=1):
                confirmation = {
                    "type": "psubscribe",
                    "pattern": None,
                    "channel": pattern.encode(),
                    "data": count,
                }
                if self.confirm_up_to is not None and count > self.confirm_up_to:
                    self.held.append(confirmation)
                else:
                    self.queue.put_nowait(confirmation)

        async def listen() -> AsyncGenerator[dict[str, Any]]:
            while True:
                message = await self.queue.get()
                if isinstance(message, BaseException):
                    raise message
                if message["type"] == "pmessage" and self.handlers:
                    for handler in self.handlers.values():
                        await handler(message)
                else:
                    yield message
                # Asking for the next message means this one was passed on.
                self.queue.task_done()

        yield mock.Mock(psubscribe=psubscribe, listen=listen)

    async def aclose(self) -> None:
        """Close the node's client."""
        self.closed += 1


class FakeTopology:
    """A Sentinel client whose master a test moves between fake nodes."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch):
        """Create the topology with its first master at node:1.

        Args:
            monkeypatch: Pytest monkeypatch fixture.
        """
        self.redis = Sentinel([("sentinel", 26379)]).master_for("mymaster")
        self.nodes: dict[tuple[str, int], FakeNode] = {}
        self.master: tuple[str, int] | BaseException = ("node", 1)
        monkeypatch.setattr(
            self.redis.connection_pool, "get_master_address", self.get_master_address
        )
        monkeypatch.setattr(redis_pubsub._Sentinel, "node_client", self.node_client)
        monkeypatch.setattr(redis_pubsub, "TOPOLOGY_CHECK_INTERVAL", 0.01)
        monkeypatch.setattr(redis_pubsub, "RESUBSCRIBE_DELAY_MAX", 0.01)

    async def get_master_address(self) -> tuple[str, int]:
        """Name the current master, as the Sentinels would.

        Returns:
            The master's host and port.

        Raises:
            BaseException: The error set as the master.
        """
        if isinstance(self.master, BaseException):
            raise self.master
        return self.master

    def node(self, address: tuple[str, int]) -> FakeNode:
        """Get the node at an address, creating it on first use.

        Args:
            address: The node's host and port.

        Returns:
            The node.
        """
        return self.nodes.setdefault(address, FakeNode(address))

    def node_client(self, host: str, port: int) -> FakeNode:
        """Stand in for the client of one node.

        Args:
            host: The node's host.
            port: The node's port.

        Returns:
            The fake node.
        """
        return self.node((host, port))


async def _next(messages: AsyncGenerator[dict[str, Any]]) -> dict[str, Any]:
    """Get the next message within a second.

    Args:
        messages: The listener.

    Returns:
        The message.
    """
    return await asyncio.wait_for(anext(messages), timeout=1)


def _change(kind: str) -> dict[str, Any]:
    """Build the message the listener yields when its subscription changes.

    Args:
        kind: psubscribe or punsubscribe.

    Returns:
        The message.
    """
    return {"type": kind, "pattern": None, "channel": b"", "data": 0}


async def test_single_server_subscribes_once():
    """With a single server the client's own pub/sub listens, after setting the config."""
    redis = mock_redis()
    async with redis_pubsub.pubsub(redis, keyspace_events="Kg") as pubsub:
        await pubsub.psubscribe("__keyspace@1__:*")
        messages = pubsub.listen()

        assert (await _next(messages))["type"] == "psubscribe"
        await redis.set("key", "value")
        assert await _next(messages) == {
            "type": "pmessage",
            "pattern": b"__keyspace@1__:*",
            "channel": b"__keyspace@1__:key",
            "data": b"set",
        }
    config_set = redis.config_set
    assert isinstance(config_set, mock.AsyncMock)
    config_set.assert_awaited_once_with("notify-keyspace-events", "Kg")


async def test_follows_the_master(monkeypatch: pytest.MonkeyPatch):
    """The subscription moves to the master the Sentinels name, configuring each."""
    topology = FakeTopology(monkeypatch)
    async with redis_pubsub.pubsub(
        topology.redis, keyspace_events=NOTIFY_KEYSPACE_EVENTS
    ) as pubsub:
        await pubsub.psubscribe("a*", "b*")
        messages = pubsub.listen()

        assert await _next(messages) == _change("psubscribe")
        first = topology.node(("node", 1))
        first.publish(b"a1", b"one")
        assert (await _next(messages))["data"] == b"one"

        topology.master = ("node", 2)
        assert await _next(messages) == _change("punsubscribe")
        assert await _next(messages) == _change("psubscribe")
        second = topology.node(("node", 2))
        second.publish(b"b2", b"two")
        assert (await _next(messages))["data"] == b"two"

        assert first.closed == 1
        assert second.patterns == ["a*", "b*"]
        for node in (first, second):
            node.config_set.assert_awaited_once_with(
                "notify-keyspace-events", NOTIFY_KEYSPACE_EVENTS
            )
    assert second.closed == 1


async def test_passes_on_the_old_masters_messages_before_moving(
    monkeypatch: pytest.MonkeyPatch,
):
    """Messages the old master sent while the Sentinels were asked come before the lapse."""
    topology = FakeTopology(monkeypatch)
    first = topology.node(("node", 1))
    lookups_after_the_move = 0

    async def get_master_address() -> tuple[str, int]:
        nonlocal lookups_after_the_move
        if topology.master == ("node", 2):
            lookups_after_the_move += 1
            if lookups_after_the_move == 1:
                first.publish(b"a1", b"late")
                await first.queue.join()
        return await topology.get_master_address()

    monkeypatch.setattr(
        topology.redis.connection_pool, "get_master_address", get_master_address
    )
    async with redis_pubsub.pubsub(topology.redis) as pubsub:
        await pubsub.psubscribe("a*")
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        topology.master = ("node", 2)
        assert (await _next(messages))["data"] == b"late"
        assert await _next(messages) == _change("punsubscribe")
        assert await _next(messages) == _change("psubscribe")


async def test_follows_the_master_while_the_old_one_keeps_sending(
    monkeypatch: pytest.MonkeyPatch,
):
    """A backlog of messages does not keep the subscription from checking the master.

    A demoted master still passes on what its new master publishes, so its
    messages can keep coming faster than they are handled.
    """
    topology = FakeTopology(monkeypatch)
    async with redis_pubsub.pubsub(topology.redis) as pubsub:
        await pubsub.psubscribe("a*")
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        first = topology.node(("node", 1))
        first.publish(b"a1", b"backlog")
        first.publish(b"a1", b"backlog")
        topology.master = ("node", 2)
        deadline = asyncio.get_running_loop().time() + 1
        while (message := await _next(messages))["type"] == "pmessage":
            assert asyncio.get_running_loop().time() < deadline, (
                "the subscription never moved while messages kept coming"
            )
            first.publish(b"a1", b"backlog")
            # Lets the node subscription queue the message before the next one is asked for.
            await asyncio.sleep(0)
        assert message == _change("punsubscribe")
        assert await _next(messages) == _change("psubscribe")


async def test_confirms_once_every_pattern_is(monkeypatch: pytest.MonkeyPatch):
    """The subscription takes effect only when the node confirmed all patterns."""
    topology = FakeTopology(monkeypatch)
    node = topology.node(("node", 1))
    node.confirm_up_to = 1
    async with redis_pubsub.pubsub(topology.redis) as pubsub:
        await pubsub.psubscribe("a*", "b*")
        messages = pubsub.listen()
        pending = asyncio.ensure_future(anext(messages))
        await asyncio.sleep(0.05)
        assert not pending.done()

        node.queue.put_nowait(node.held.pop())
        assert await asyncio.wait_for(pending, timeout=1) == _change("psubscribe")


async def test_resubscribes_after_node_failure(monkeypatch: pytest.MonkeyPatch):
    """A failed node subscription lapses and is made again, without raising."""
    topology = FakeTopology(monkeypatch)
    async with redis_pubsub.pubsub(topology.redis) as pubsub:
        await pubsub.psubscribe("*")
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        node = topology.node(("node", 1))
        node.fail(RedisConnectionError("Connection closed by server."))
        assert await _next(messages) == _change("punsubscribe")
        assert await _next(messages) == _change("psubscribe")
        assert node.subscriptions == 2

        node.publish(b"channel", b"after")
        assert (await _next(messages))["data"] == b"after"


async def test_logs_a_node_loss_as_info_and_warns_if_resubscribing_fails(  # noqa: RUF029 - retry schedules on the running loop
    caplog: pytest.LogCaptureFixture,
):
    """A node that leaves, as in a rolling restart, is info; a failure in a row after it a warning, once."""
    nodes = redis_pubsub._NodeSet(owner=mock.Mock(), topology=mock.Mock())

    with caplog.at_level(logging.INFO, logger=redis_pubsub.logger.name):
        for failure in range(3):
            nodes.retry(f"failure {failure}")

    assert [
        (record.levelno, record.getMessage())
        for record in caplog.records
        if record.name == redis_pubsub.logger.name
    ] == [(logging.INFO, "failure 0"), (logging.WARNING, "failure 1")]


async def test_resubscribing_at_once_after_a_node_loss_logs_no_warning(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """A subscription made again on the first try after its node failed reports no warning."""
    topology = FakeTopology(monkeypatch)
    with caplog.at_level(logging.INFO, logger=redis_pubsub.logger.name):
        async with redis_pubsub.pubsub(topology.redis) as pubsub:
            await pubsub.psubscribe("*")
            messages = pubsub.listen()
            assert await _next(messages) == _change("psubscribe")

            topology.node(("node", 1)).fail(
                RedisConnectionError("Connection closed by server.")
            )
            assert await _next(messages) == _change("punsubscribe")
            assert await _next(messages) == _change("psubscribe")

    levels = [
        record.levelno
        for record in caplog.records
        if record.name == redis_pubsub.logger.name
    ]
    assert levels
    assert logging.WARNING not in levels


async def test_retries_until_a_master_is_found(monkeypatch: pytest.MonkeyPatch):
    """Without a master the subscription waits for one instead of raising."""
    topology = FakeTopology(monkeypatch)
    topology.master = MasterNotFoundError("No master found for 'mymaster'")
    async with redis_pubsub.pubsub(topology.redis) as pubsub:
        await pubsub.psubscribe("*")
        messages = pubsub.listen()
        pending = asyncio.ensure_future(anext(messages))
        await asyncio.sleep(0.05)
        assert not pending.done()
        assert not topology.nodes

        topology.master = ("node", 3)
        assert await asyncio.wait_for(pending, timeout=1) == _change("psubscribe")


async def test_keeps_the_subscription_without_sentinels(
    monkeypatch: pytest.MonkeyPatch,
):
    """Unreachable Sentinels leave a working subscription alone."""
    topology = FakeTopology(monkeypatch)
    async with redis_pubsub.pubsub(topology.redis) as pubsub:
        await pubsub.psubscribe("*")
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        topology.master = MasterNotFoundError("No master found for 'mymaster'")
        await asyncio.sleep(0.05)
        node = topology.node(("node", 1))
        node.publish(b"channel", b"still")
        assert (await _next(messages))["data"] == b"still"
        assert node.subscriptions == 1
        assert node.closed == 0


async def test_listens_between_slow_failing_master_lookups(
    monkeypatch: pytest.MonkeyPatch,
):
    """Messages and lapses get through while each failing master lookup outlasts the check interval."""
    topology = FakeTopology(monkeypatch)
    node = topology.node(("node", 1))
    lookups = 0

    async def slow_failing_lookup() -> tuple[str, int]:
        nonlocal lookups
        lookups += 1
        if lookups == 1:
            node.publish(b"channel", b"during")
            node.fail(RedisConnectionError("Connection closed by server."))
        await asyncio.sleep(2 * redis_pubsub.TOPOLOGY_CHECK_INTERVAL)
        msg = "No master found for 'mymaster'"
        raise MasterNotFoundError(msg)

    async with redis_pubsub.pubsub(topology.redis) as pubsub:
        await pubsub.psubscribe("*")
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        monkeypatch.setattr(
            topology.redis.connection_pool, "get_master_address", slow_failing_lookup
        )
        assert (await _next(messages))["data"] == b"during"
        assert await _next(messages) == _change("punsubscribe")


async def test_raises_errors_other_than_node_failures(
    monkeypatch: pytest.MonkeyPatch,
):
    """Refused credentials are a fault to report, not a failover to wait out."""
    topology = FakeTopology(monkeypatch)
    async with redis_pubsub.pubsub(topology.redis) as pubsub:
        await pubsub.psubscribe("*")
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        topology.node(("node", 1)).fail(AuthenticationError("invalid password"))
        with pytest.raises(AuthenticationError):
            await _next(messages)


async def test_calls_handlers(monkeypatch: pytest.MonkeyPatch):
    """Patterns subscribed with a handler pass their messages to it."""
    topology = FakeTopology(monkeypatch)
    received = asyncio.Queue()

    async def handler(message: Any) -> None:  # noqa: RUF029
        received.put_nowait(message["data"])

    async with redis_pubsub.pubsub(topology.redis) as pubsub:
        await pubsub.psubscribe(**{"lock*": handler})
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        topology.node(("node", 1)).publish(b"lock1", b"del")
        assert await asyncio.wait_for(received.get(), timeout=1) == b"del"


async def test_close_stops_the_node_subscription(monkeypatch: pytest.MonkeyPatch):
    """Closing the subscription cancels and closes the node's."""
    topology = FakeTopology(monkeypatch)
    pubsub = redis_pubsub.pubsub(topology.redis)
    await pubsub.psubscribe("*")
    messages = pubsub.listen()
    assert await _next(messages) == _change("psubscribe")
    node_tasks = [
        task
        for task in asyncio.all_tasks()
        if task.get_name() == "reflex_redis_pubsub|node:1"
    ]

    await pubsub.aclose()

    assert len(node_tasks) == 1
    assert node_tasks[0].cancelled()
    assert topology.node(("node", 1)).closed == 1


class FakeCluster:
    """A cluster client whose primaries and replicas a test moves between fake nodes."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch):
        """Create the cluster with primaries node:1 to node:3 and replicas node:4 to node:6.

        Args:
            monkeypatch: Pytest monkeypatch fixture.
        """
        self.redis = RedisCluster(host="node", port=1)
        self.nodes: dict[tuple[str, int], FakeNode] = {}
        self.primaries: list[tuple[str, int]] | BaseException = [
            ("node", port) for port in (1, 2, 3)
        ]
        self.replicas = [("node", port) for port in (4, 5, 6)]
        monkeypatch.setattr(redis_cluster, "discover_topology", self.discover_topology)
        monkeypatch.setattr(redis_cluster, "node_client", self.node_client)
        monkeypatch.setattr(redis_pubsub, "TOPOLOGY_CHECK_INTERVAL", 0.01)
        monkeypatch.setattr(redis_pubsub, "RESUBSCRIBE_DELAY_MAX", 0.01)

    async def discover_topology(
        self, _cluster: RedisCluster, prefer: Any = ()
    ) -> ClusterTopology:
        """Describe the cluster, as one of its nodes would.

        Args:
            _cluster: The cluster client.
            prefer: The nodes to ask first.

        Returns:
            The topology.

        Raises:
            BaseException: The error set as the primaries.
        """
        if isinstance(self.primaries, BaseException):
            raise self.primaries
        return ClusterTopology(
            primaries=frozenset(self.primaries),
            nodes=frozenset([*self.primaries, *self.replicas]),
        )

    def node(self, address: tuple[str, int]) -> FakeNode:
        """Get the node at an address, creating it on first use.

        Args:
            address: The node's host and port.

        Returns:
            The node.
        """
        return self.nodes.setdefault(address, FakeNode(address))

    def node_client(self, _cluster: RedisCluster, host: str, port: int) -> FakeNode:
        """Stand in for the client of one node.

        Args:
            _cluster: The cluster client.
            host: The node's host.
            port: The node's port.

        Returns:
            The fake node.
        """
        return self.node((host, port))


KEYSPACE = "__keyspace@0__:*"


async def test_cluster_keyspace_subscribes_on_every_primary(
    monkeypatch: pytest.MonkeyPatch,
):
    """Keyspace notifications are received from every primary, each configured for them."""
    cluster = FakeCluster(monkeypatch)
    async with redis_pubsub.pubsub(
        cluster.redis, keyspace_events=NOTIFY_KEYSPACE_EVENTS
    ) as pubsub:
        await pubsub.psubscribe(KEYSPACE)
        messages = pubsub.listen()

        assert await _next(messages) == _change("psubscribe")
        assert sorted(cluster.nodes) == [("node", 1), ("node", 2), ("node", 3)]
        cluster.node(("node", 2)).publish(b"__keyspace@0__:key", b"set")
        assert (await _next(messages))["data"] == b"set"
        for node in cluster.nodes.values():
            assert node.patterns == [KEYSPACE]
            node.config_set.assert_awaited_once_with(
                "notify-keyspace-events", NOTIFY_KEYSPACE_EVENTS
            )


async def test_cluster_keyspace_waits_for_every_primary(
    monkeypatch: pytest.MonkeyPatch,
):
    """The subscription takes effect only once every primary confirmed it."""
    cluster = FakeCluster(monkeypatch)
    late = cluster.node(("node", 3))
    late.confirm_up_to = 0
    async with redis_pubsub.pubsub(cluster.redis) as pubsub:
        await pubsub.psubscribe(KEYSPACE)
        messages = pubsub.listen()
        pending = asyncio.ensure_future(anext(messages))
        await asyncio.sleep(0.05)
        assert not pending.done()

        late.queue.put_nowait(late.held.pop())
        assert await asyncio.wait_for(pending, timeout=1) == _change("psubscribe")


async def test_cluster_keyspace_follows_a_failover(monkeypatch: pytest.MonkeyPatch):
    """A promoted replica replaces its primary, with a lapse in between."""
    cluster = FakeCluster(monkeypatch)
    async with redis_pubsub.pubsub(
        cluster.redis, keyspace_events=NOTIFY_KEYSPACE_EVENTS
    ) as pubsub:
        await pubsub.psubscribe(KEYSPACE)
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        cluster.primaries = [("node", 4), ("node", 2), ("node", 3)]
        cluster.replicas = [("node", 1), ("node", 5), ("node", 6)]
        assert await _next(messages) == _change("punsubscribe")
        assert await _next(messages) == _change("psubscribe")
        promoted = cluster.node(("node", 4))
        promoted.publish(b"__keyspace@0__:key", b"del")
        assert (await _next(messages))["data"] == b"del"

        assert cluster.node(("node", 1)).closed == 1
        promoted.config_set.assert_awaited_once_with(
            "notify-keyspace-events", NOTIFY_KEYSPACE_EVENTS
        )
        assert [cluster.node(("node", port)).subscriptions for port in (2, 3)] == [
            1,
            1,
        ]


async def test_cluster_keyspace_lapses_for_a_new_primary(
    monkeypatch: pytest.MonkeyPatch,
):
    """A primary that joins may take over keys, so the subscription lapses until it is subscribed."""
    cluster = FakeCluster(monkeypatch)
    async with redis_pubsub.pubsub(cluster.redis) as pubsub:
        await pubsub.psubscribe(KEYSPACE)
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        assert isinstance(cluster.primaries, list)
        cluster.primaries = [*cluster.primaries, ("node", 7)]
        assert await _next(messages) == _change("punsubscribe")
        assert await _next(messages) == _change("psubscribe")

        assert cluster.node(("node", 7)).subscriptions == 1
        assert [cluster.node(("node", port)).subscriptions for port in (1, 2, 3)] == [
            1,
            1,
            1,
        ]


async def test_cluster_keyspace_resubscribes_after_node_failure(
    monkeypatch: pytest.MonkeyPatch,
):
    """A primary's failed subscription lapses and is made again on it."""
    cluster = FakeCluster(monkeypatch)
    async with redis_pubsub.pubsub(cluster.redis) as pubsub:
        await pubsub.psubscribe(KEYSPACE)
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        node = cluster.node(("node", 2))
        node.fail(RedisConnectionError("Connection closed by server."))
        assert await _next(messages) == _change("punsubscribe")
        assert await _next(messages) == _change("psubscribe")

        assert node.subscriptions == 2
        assert cluster.node(("node", 1)).subscriptions == 1


async def test_cluster_keyspace_returns_when_a_failed_primary_leaves(
    monkeypatch: pytest.MonkeyPatch,
):
    """A primary that failed and then left takes its lapse along, once the others are subscribed."""
    cluster = FakeCluster(monkeypatch)
    async with redis_pubsub.pubsub(cluster.redis) as pubsub:
        await pubsub.psubscribe(KEYSPACE)
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        leaving = cluster.node(("node", 3))
        leaving.fail(RedisConnectionError("Connection closed by server."))
        assert await _next(messages) == _change("punsubscribe")
        cluster.primaries = [("node", 1), ("node", 2)]
        assert await _next(messages) == _change("psubscribe")

        assert leaving.subscriptions == 1
        assert [cluster.node(("node", port)).subscriptions for port in (1, 2)] == [
            1,
            1,
        ]


async def test_cluster_keyspace_lapses_for_a_primary_failed_as_it_left(
    monkeypatch: pytest.MonkeyPatch,
):
    """A primary whose subscription ended before the topology check dropped it may have lost notifications."""
    cluster = FakeCluster(monkeypatch)
    discover_topology = cluster.discover_topology
    leaving = cluster.node(("node", 3))

    async def fail_and_leave(
        _cluster: RedisCluster, prefer: Any = ()
    ) -> ClusterTopology:
        monkeypatch.setattr(redis_cluster, "discover_topology", discover_topology)
        leaving.fail(RedisConnectionError("Connection closed by server."))
        while not leaving.closed:  # noqa: ASYNC110
            await asyncio.sleep(0)
        # Let the subscription report its end before the topology is described.
        await asyncio.sleep(0)
        cluster.primaries = [("node", 1), ("node", 2)]
        return await discover_topology(_cluster, prefer)

    async with redis_pubsub.pubsub(cluster.redis) as pubsub:
        await pubsub.psubscribe(KEYSPACE)
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        monkeypatch.setattr(redis_cluster, "discover_topology", fail_and_leave)
        assert await _next(messages) == _change("punsubscribe")
        assert await _next(messages) == _change("psubscribe")

        assert leaving.subscriptions == 1
        assert [cluster.node(("node", port)).subscriptions for port in (1, 2)] == [
            1,
            1,
        ]


async def test_cluster_keyspace_raises_a_fault_of_a_primary_that_left(
    monkeypatch: pytest.MonkeyPatch,
):
    """A fault that ended a primary's subscription is raised even when the topology check drops that primary first."""
    cluster = FakeCluster(monkeypatch)
    discover_topology = cluster.discover_topology
    leaving = cluster.node(("node", 3))

    async def fail_and_leave(
        _cluster: RedisCluster, prefer: Any = ()
    ) -> ClusterTopology:
        monkeypatch.setattr(redis_cluster, "discover_topology", discover_topology)
        leaving.fail(AuthenticationError("invalid password"))
        while not leaving.closed:  # noqa: ASYNC110
            await asyncio.sleep(0)
        await asyncio.sleep(0)
        cluster.primaries = [("node", 1), ("node", 2)]
        return await discover_topology(_cluster, prefer)

    async with redis_pubsub.pubsub(cluster.redis) as pubsub:
        await pubsub.psubscribe(KEYSPACE)
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        monkeypatch.setattr(redis_cluster, "discover_topology", fail_and_leave)
        with pytest.raises(AuthenticationError):
            await _next(messages)


async def test_cluster_channels_subscribe_on_one_node(monkeypatch: pytest.MonkeyPatch):
    """Other channels are subscribed on one node, which stays until it leaves the cluster."""
    cluster = FakeCluster(monkeypatch)
    async with redis_pubsub.pubsub(cluster.redis) as pubsub:
        await pubsub.psubscribe("channel*")
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")
        ((address, node),) = cluster.nodes.items()
        node.publish(b"channel1", b"one")
        assert (await _next(messages))["data"] == b"one"

        cluster.replicas = [*cluster.replicas, ("node", 8)]
        await asyncio.sleep(0.05)
        assert len(cluster.nodes) == 1

        assert isinstance(cluster.primaries, list)
        cluster.primaries = [a for a in cluster.primaries if a != address]
        cluster.replicas = [a for a in cluster.replicas if a != address]
        assert await _next(messages) == _change("punsubscribe")
        assert await _next(messages) == _change("psubscribe")
        assert node.closed == 1
        assert len(cluster.nodes) == 2
        assert node.subscriptions == 1


async def test_cluster_rejects_mixed_patterns(monkeypatch: pytest.MonkeyPatch):
    """Keyspace notifications come from every primary, other channels from one node."""
    cluster = FakeCluster(monkeypatch)
    async with redis_pubsub.pubsub(cluster.redis) as pubsub:
        await pubsub.psubscribe(KEYSPACE, "channel*")
        messages = pubsub.listen()

        with pytest.raises(ValueError) as error:
            await _next(messages)

    assert str(error.value) == (
        "A cluster subscription cannot mix keyspace notifications, which "
        "each node publishes, with other channels, which one node does."
    )


async def test_cluster_waits_for_a_topology(monkeypatch: pytest.MonkeyPatch):
    """Without a node describing the cluster, the subscription waits instead of raising."""
    cluster = FakeCluster(monkeypatch)
    cluster.primaries = RedisConnectionError("No cluster node described the cluster")
    async with redis_pubsub.pubsub(cluster.redis) as pubsub:
        await pubsub.psubscribe(KEYSPACE)
        messages = pubsub.listen()
        pending = asyncio.ensure_future(anext(messages))
        await asyncio.sleep(0.05)
        assert not pending.done()
        assert not cluster.nodes

        cluster.primaries = [("node", 1)]
        assert await asyncio.wait_for(pending, timeout=1) == _change("psubscribe")


async def test_cluster_keyspace_listens_between_slow_topology_checks(
    monkeypatch: pytest.MonkeyPatch,
):
    """Confirmations, lapses and messages get through while each topology check outlasts its interval.

    A node that does not answer, as in a failover, holds a check up for its query timeout.
    """
    cluster = FakeCluster(monkeypatch)
    discover_topology = cluster.discover_topology

    async def slow_discover_topology(
        _cluster: RedisCluster, prefer: Any = ()
    ) -> ClusterTopology:
        await asyncio.sleep(2 * redis_pubsub.TOPOLOGY_CHECK_INTERVAL)
        return await discover_topology(_cluster, prefer)

    monkeypatch.setattr(redis_cluster, "discover_topology", slow_discover_topology)
    async with redis_pubsub.pubsub(cluster.redis) as pubsub:
        await pubsub.psubscribe(KEYSPACE)
        messages = pubsub.listen()
        assert await _next(messages) == _change("psubscribe")

        node = cluster.node(("node", 2))
        node.publish(b"__keyspace@0__:key", b"del")
        assert (await _next(messages))["data"] == b"del"

        node.fail(RedisConnectionError("Connection closed by server."))
        assert await _next(messages) == _change("punsubscribe")
        assert await _next(messages) == _change("psubscribe")
        assert node.subscriptions == 2


@pytest.mark.parametrize(
    ("failures", "delay"),
    [(1, 0.05), (2, 0.1), (5, 0.8), (6, 1.0), (1025, 1.0), (10**6, 1.0)],
)
def test_resubscribe_delay_doubles_up_to_its_cap(failures: int, delay: float):
    """The pause doubles per failure and stays at its cap, however long the outage."""
    assert redis_pubsub._resubscribe_delay(failures) == delay
