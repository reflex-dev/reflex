"""A rolling restart that replaces every node of a cluster with one at a new address.

The Valkey operator rolls a cluster this way in Kubernetes: it replaces a
replica's pod, which comes back at a new address and syncs, fails the shard
over to it and replaces the old primary's pod the same way, shard after shard.
The clients reach the cluster through a headless Service's name, which
resolves to the pods that are ready.

The test runs a cluster of its own in Docker, on port 6411 of addresses in
127.0.0.0/8, and resolves a name to the nodes that are ready the way the
Service does. A replaced node's address stops answering connection attempts,
as a deleted pod's does. It runs with the failover and resharding tests, when
REFLEX_TEST_REDIS_CLUSTER_PROJECT is set, on the REDIS_HA_IMAGE server.
"""

import asyncio
import contextlib
import dataclasses
import gc
import logging
import os
import random
import socket
import subprocess
import time
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
import redis
from redis import Redis as SyncRedis
from redis.asyncio import RedisCluster
from redis.exceptions import RedisClusterException, RedisError

from reflex.istate.manager.redis import StateManagerRedis
from reflex.istate.manager.token import BaseStateToken
from reflex.utils import prerequisites, redis_cluster
from reflex.utils._redis_retry import FailFastRetry
from reflex.utils.redis_cluster import (
    DEFAULT_CLUSTER_CONNECT_TIMEOUT,
    close_client,
    create_cluster_client,
)
from tests.redis_ha.harness import (
    DATA_PASSWORD,
    FailoverState,
    Load,
    _docker,
    _print_task_stacks,
    _report,
    _wait_until_healthy,
)

pytestmark = [
    pytest.mark.skipif(
        not os.environ.get("REFLEX_TEST_REDIS_CLUSTER_PROJECT"),
        reason="REFLEX_TEST_REDIS_CLUSTER_PROJECT names no cluster.",
    ),
    pytest.mark.skipif(
        not redis_cluster._REDIS_FOLLOWS_DEPARTED_NODES,
        reason="Only redis-py 8.2.1 and later follow nodes that are replaced.",
    ),
]

IMAGE = os.environ.get("REDIS_HA_IMAGE", "valkey/valkey:9.0")
PORT = 6411
SERVICE = "reflex-roll.test"
URL = f"redis+cluster://:{DATA_PASSWORD}@{SERVICE}:{PORT}"

# How long the name still resolves to a node after it stopped being ready, as
# a cached DNS answer does.
DNS_LAG = 2.0

# How often the occasional writer writes, like a periodic task.
WRITE_INTERVAL = 2.0

ROLL_TIMEOUT = 240

# The loggers whose warnings would report the roll as a fault.
CLIENT_LOGGERS = ("reflex.utils.redis_cluster", "reflex.utils.redis_pubsub")


class Service:
    """A headless Service's name, which resolves to the nodes that are ready."""

    def __init__(self) -> None:
        """Create the name, resolving to no node."""
        self._ready: dict[str, float | None] = {}
        self._getaddrinfo = socket.getaddrinfo

    def add(self, host: str) -> None:
        """Resolve the name to a node.

        Args:
            host: The node's address.
        """
        self._ready[host] = None

    def remove(self, host: str) -> None:
        """Stop resolving the name to a node, once a cached answer would expire.

        Args:
            host: The node's address.
        """
        self._ready[host] = time.monotonic() + DNS_LAG

    def getaddrinfo(self, host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        """Resolve the name to the ready nodes in random order, and other hosts as usual.

        Args:
            host: The host to resolve.
            port: The port.
            args: The other arguments of socket.getaddrinfo.
            kwargs: The options of socket.getaddrinfo.

        Returns:
            The addresses.
        """
        if host != SERVICE:
            return self._getaddrinfo(host, port, *args, **kwargs)
        now = time.monotonic()
        hosts = [
            ready
            for ready, until in self._ready.items()
            if until is None or until > now
        ]
        random.shuffle(hosts)
        return [
            info
            for ready in hosts
            for info in self._getaddrinfo(ready, port, *args, **kwargs)
        ]


class Vanished:
    """The address of a deleted pod: connection attempts to it get no answer."""

    def __init__(self, host: str) -> None:
        """Take the address, filling its accept queue so that the kernel drops new connections.

        Args:
            host: The address.
        """
        self._listener = socket.socket()
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind((host, PORT))
        self._listener.listen(0)
        self._queued = []
        for _ in range(2):
            queued = socket.socket()
            queued.setblocking(False)
            with contextlib.suppress(BlockingIOError):
                queued.connect((host, PORT))
            self._queued.append(queued)

    def close(self) -> None:
        """Release the address."""
        for queued in self._queued:
            queued.close()
        self._listener.close()


@dataclasses.dataclass
class Node:
    """A node in a container of its own, at an address its generation picks."""

    index: int
    generation: int = 1
    id: str = ""

    @property
    def host(self) -> str:
        """The node's address."""
        return f"127.0.{self.generation}.{20 + self.index}"

    @property
    def container(self) -> str:
        """The node's container."""
        return f"reflex-roll-{self.index}-{self.generation}"

    def client(self) -> SyncRedis:
        """Create a client of the node.

        Returns:
            The client.
        """
        return SyncRedis(
            host=self.host,
            port=PORT,
            password=DATA_PASSWORD,
            socket_timeout=2,
            socket_connect_timeout=1,
        )

    def query(self, *args: str) -> str:
        """Run a command whose reply is text on the node.

        Args:
            args: The command and its arguments.

        Returns:
            The reply.
        """
        with self.client() as client:
            reply = client.execute_command(*args)
        assert isinstance(reply, bytes)
        return reply.decode()

    def start(self) -> None:
        """Start the node and wait until it answers."""
        _docker(
            "run", "-d", "--rm", "--name", self.container, "--network", "host",
            IMAGE, "redis-server", "--bind", self.host, "--port", str(PORT),
            "--cluster-enabled", "yes", "--cluster-config-file", "/tmp/nodes.conf",
            "--cluster-node-timeout", "2000", "--cluster-announce-ip", self.host,
            "--save", "", "--appendonly", "no",
            "--requirepass", DATA_PASSWORD, "--masterauth", DATA_PASSWORD,
        )  # fmt: skip
        self.id = _wait_until_healthy(self._my_id)

    def _my_id(self) -> str:
        """Get the node's id.

        Returns:
            The id.
        """
        return self.query("CLUSTER", "MYID")

    def stop(self) -> None:
        """Stop the node the way a deleted pod stops."""
        _docker("stop", "-t", "2", self.container)


@dataclasses.dataclass
class Cluster:
    """Three shards of a primary and a replica, rolled like the Valkey operator does."""

    service: Service
    nodes: dict[int, Node] = dataclasses.field(default_factory=dict)
    vanished: list[Vanished] = dataclasses.field(default_factory=list)

    def create(self) -> None:
        """Start the nodes and create the cluster."""
        for index in range(6):
            self.nodes[index] = node = Node(index)
            node.start()
        _docker(
            "exec", self.nodes[0].container, "redis-cli", "-a", DATA_PASSWORD,
            "--no-auth-warning", "--cluster", "create",
            *(f"{node.host}:{PORT}" for node in self.nodes.values()),
            "--cluster-replicas", "1", "--cluster-yes",
        )  # fmt: skip
        _wait_until_healthy(self._settled)
        for node in self.nodes.values():
            self.service.add(node.host)

    def _settled(self) -> bool | None:
        """Whether every node sees all slots served and every other node healthy.

        Returns:
            True once settled, None before.
        """
        for node in self.nodes.values():
            info = node.query("CLUSTER", "INFO")
            nodes = node.query("CLUSTER", "NODES")
            if "cluster_state:ok" not in info or any(
                flag in nodes for flag in ("fail", "handshake", "noaddr")
            ):
                return None
        return True

    def shards(self) -> list[tuple[Node, Node]]:
        """Get each shard's primary and replica.

        Returns:
            The shards.
        """
        by_id = {node.id: node for node in self.nodes.values()}
        lines = self.nodes[0].query("CLUSTER", "NODES").splitlines()
        primaries, replicas = {}, {}
        for line in lines:
            node_id, _, flags, primary_id = line.split()[:4]
            if "master" in flags:
                primaries[node_id] = by_id[node_id]
            else:
                replicas[primary_id] = by_id[node_id]
        return [(primary, replicas[node_id]) for node_id, primary in primaries.items()]

    def replace(self, replica: Node, primary: Node) -> Node:
        """Replace a replica with a node at a new address, which syncs before it is ready.

        Args:
            replica: The replica.
            primary: Its primary.

        Returns:
            The new replica.
        """
        self.service.remove(replica.host)
        replica.stop()
        self.vanished.append(Vanished(replica.host))
        new = Node(replica.index, replica.generation + 1)
        new.start()
        with new.client() as client:
            client.execute_command("CLUSTER", "MEET", primary.host, PORT)

        def met() -> bool | None:
            nodes = new.query("CLUSTER", "NODES")
            return (primary.id in nodes and "handshake" not in nodes) or None

        def replicates() -> bool:
            with new.client() as client:
                client.execute_command("CLUSTER", "REPLICATE", primary.id)
            return True

        def synced() -> bool | None:
            with new.client() as client:
                return client.info("replication")["master_link_status"] == "up" or None

        _wait_until_healthy(met)
        _wait_until_healthy(replicates)
        _wait_until_healthy(synced)
        self.nodes[replica.index] = new
        for node in self.nodes.values():
            with contextlib.suppress(RedisError), node.client() as client:
                client.execute_command("CLUSTER", "FORGET", replica.id)
        self.service.add(new.host)
        return new

    def fail_over(self, replica: Node) -> None:
        """Make a replica the primary of its shard, as the operator does before replacing the primary.

        Args:
            replica: The replica.
        """
        with replica.client() as client:
            client.execute_command("CLUSTER", "FAILOVER")

        def promoted() -> bool | None:
            with replica.client() as client:
                return client.info("replication")["role"] == "master" or None

        _wait_until_healthy(promoted)

    def roll(self) -> None:
        """Replace every node, a shard at a time, replicas before primaries."""
        for primary, replica in self.shards():
            new_replica = self.replace(replica, primary)
            self.fail_over(new_replica)
            self.replace(primary, new_replica)
        _wait_until_healthy(self._settled)

    def remove(self) -> None:
        """Remove the containers and release the replaced nodes' addresses."""
        containers = subprocess.run(
            ["docker", "ps", "-aq", "--filter", "name=^reflex-roll-"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        if containers:
            _docker("rm", "-f", *containers)
        for vanished in self.vanished:
            vanished.close()


@pytest.fixture
def cluster(monkeypatch: pytest.MonkeyPatch) -> Iterator[Cluster]:
    """Run a cluster that the test may roll, reachable through the Service's name.

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    Yields:
        The cluster.
    """
    service = Service()
    monkeypatch.setattr(socket, "getaddrinfo", service.getaddrinfo)
    cluster = Cluster(service)
    cluster.remove()
    try:
        cluster.create()
        yield cluster
    finally:
        cluster.remove()


async def test_rolling_restart_replaces_every_node(
    cluster: Cluster, caplog: pytest.LogCaptureFixture
):
    """The clients follow every node to its replacement without a failed command, a leaked node or a warning.

    Args:
        cluster: The cluster.
        caplog: Pytest log capture fixture.
    """
    dump = asyncio.get_running_loop().call_later(ROLL_TIMEOUT, _print_task_stacks)
    try:
        async with asyncio.timeout(ROLL_TIMEOUT + 1):
            await _roll_under_load(cluster, caplog)
    finally:
        dump.cancel()


async def _roll_under_load(cluster: Cluster, caplog: pytest.LogCaptureFixture) -> None:
    """Roll the cluster under event load, with an idle client and an occasional writer.

    Args:
        cluster: The cluster.
        caplog: Pytest log capture fixture.
    """
    loop = asyncio.get_running_loop()
    unclosed: list[str] = []
    default_handler = loop.get_exception_handler()

    def record_unclosed(
        loop: asyncio.AbstractEventLoop, context: dict[str, Any]
    ) -> None:
        if str(context.get("message", "")).startswith("Unclosed"):
            unclosed.append(f"{context['message']} {context.get('client')!r}")
        else:
            loop.default_exception_handler(context)

    loop.set_exception_handler(record_unclosed)
    kwargs = prerequisites._redis_client_kwargs(FailFastRetry)
    idle = create_cluster_client(URL, kwargs)
    writer = create_cluster_client(URL, kwargs)
    writes: list[tuple[float, BaseException | None]] = []
    try:
        await idle.set("reflex-roll:idle", 1)
        async with contextlib.AsyncExitStack() as stack:
            managers = []
            for _ in range(3):
                manager = StateManagerRedis(redis=create_cluster_client(URL, kwargs))
                stack.push_async_callback(manager.close)
                await manager._ensure_lock_task_subscribed()
                managers.append(manager)
            tokens = [
                BaseStateToken(ident=str(uuid.uuid4()), cls=FailoverState)
                for _ in range(12)
            ]
            load = Load(managers, tokens)
            stop_writing = asyncio.Event()
            writing = asyncio.create_task(
                _write_now_and_then(writer, writes, stop_writing)
            )

            async def stop_writer() -> None:
                stop_writing.set()
                await writing

            stack.push_async_callback(stop_writer)
            async with load.running():
                await asyncio.sleep(2)
                started = time.monotonic()
                with caplog.at_level(logging.INFO):
                    await asyncio.to_thread(cluster.roll)
                    rolled = time.monotonic()
                    await asyncio.sleep(WRITE_INTERVAL * 2)
                    idle_started = time.monotonic()
                    idle_error = None
                    try:
                        await idle.set("reflex-roll:idle", 2)
                    except (RedisError, RedisClusterException) as err:
                        idle_error = repr(err)
                    idle_took = time.monotonic() - idle_started
        for _ in range(3):
            gc.collect()
            await asyncio.sleep(0.1)
    finally:
        await close_client(idle)
        await close_client(writer)
        loop.set_exception_handler(default_handler)

    warnings = [
        record.getMessage()
        for record in caplog.records
        if record.name in CLIENT_LOGGERS and record.levelno >= logging.WARNING
    ]
    failed_writes = [repr(error) for _, error in writes if error is not None]
    _report({
        "scenario": "rolling-restart",
        "redis": redis.__version__,
        "roll_seconds": round(rolled - started, 1),
        "handlers_completed": load.completed_between(started, time.monotonic()),
        "handler_errors": [name for t, _, name in load.errors if t >= started],
        "longest_unavailable": round(load.unavailable(started), 2),
        "writes": len(writes),
        "failed_writes": failed_writes,
        "idle_client_first_command": round(idle_took, 2),
        "idle_client_error": idle_error,
        "unclosed": len(unclosed),
        "warnings": warnings,
    })
    assert not load.errors
    assert not failed_writes
    assert idle_error is None
    assert not unclosed, unclosed
    assert not warnings
    # A command may wait for a connection attempt to a replaced node's address
    # before the client asks the cluster where its slot went, and a handler for
    # the lock of a state whose command waits.
    assert load.unavailable(started) < 2 * DEFAULT_CLUSTER_CONNECT_TIMEOUT + 1
    assert idle_took < DEFAULT_CLUSTER_CONNECT_TIMEOUT + 1


async def _write_now_and_then(
    client: RedisCluster,
    writes: list[tuple[float, BaseException | None]],
    stop: asyncio.Event,
) -> None:
    """Write a key every WRITE_INTERVAL, recording each outcome, until stopped.

    Args:
        client: The client.
        writes: The outcomes, appended to.
        stop: Set to stop.
    """
    while not stop.is_set():
        try:
            await client.set("reflex-roll:writer", time.time(), ex=60)
        except (RedisError, RedisClusterException) as err:
            writes.append((time.monotonic(), err))
        else:
            writes.append((time.monotonic(), None))
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), WRITE_INTERVAL)
