"""Measure the native parts without a socket, where a small effect is visible.

`bench.py` measures the whole server, and its results move by a tenth or more
from one run to the next. This measures the same code in one process.

`functions` times each native function against its Python original, in
alternation, on objects of the bench app.

`pipeline` runs the bench app with everything but the socket: the app's
lifespan, the shim, the event namespace, the event processor, the state
manager and the JSON of each frame. A stand-in for the Rust server gives each
socket its next event when its delta is out. One process measures one part: it
turns the part off and on between segments of events, and reports the CPU time
of the loop thread for each event of each segment. Two processes of the same
code differ by a tenth here, two neighbouring segments of one process by much
less.

    uv run python spikes/rust-transport/micro.py functions
    uv run python spikes/rust-transport/micro.py pipeline --processes 3
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import itertools
import json
import os
import statistics
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent

# name, handler, payload, sockets, events in a segment
SCENARIOS = {
    "increment": ("increment", {}, 64, 6000),
    "fill 200 rows": ("fill", {"n": 200}, 64, 2000),
    "fill 2000 rows": ("fill", {"n": 2000}, 16, 300),
}

# The parts a process can turn off and on.
PARTS = ("txid", "events", "state", "json")

# Segments with the part off and on, in alternation, off first and last: each
# segment with the part on has one without it on either side.
SEGMENTS = 13

# Longer than the delay of the disk state manager's first writes.
WARMUP_SECONDS = 3.0


def child_env(parts: str | None) -> dict[str, str]:
    """Make the environment of a process that loads the bench app.

    Args:
        parts: The native parts of the Rust transport, or None for the app on
            python-socketio.

    Returns:
        The environment.
    """
    env = {
        **os.environ,
        "PYTHONPATH": f"{HERE / 'python'}:{HERE / 'bench_app'}",
        "PYTHONHASHSEED": "0",
        "REFLEX_ENV_MODE": "prod",
        "REFLEX_BACKEND_ONLY": "true",
        "REFLEX_SKIP_COMPILE": "true",
        "REFLEX_SECRET_KEY": "spike-spike-spike-spike-spike-spike-spike",
    }
    if parts is not None:
        env.update(BENCH_TRANSPORT="rust", BENCH_SOCKET_PORT="0")
        env["REFLEX_RS_NATIVE"] = parts
    return env


def run_child(arguments: list[str], parts: str | None) -> Any:
    """Run this script in a new process, in the bench app's directory.

    Args:
        arguments: The arguments of the child.
        parts: The native parts, as for `child_env`.

    Returns:
        The JSON the child printed on its last line.
    """
    out = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), *arguments],
        cwd=HERE / "bench_app",
        env=child_env(parts),
        capture_output=True,
        text=True,
        check=False,
    )
    if out.returncode:
        sys.stderr.write(out.stdout + out.stderr)
        out.check_returncode()
    return json.loads(out.stdout.splitlines()[-1])


class NullServer:
    """A stand-in for the Rust `Server` that has no sockets.

    It has the methods the shim calls. A frame for a socket is counted and
    dropped, and the socket's next event is queued, so every socket always has
    one event on its way, as with the load generator.
    """

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        wake: Any,
        frame: str,
        segment: int,
        toggle: Any,
    ):
        """Set up the stand-in.

        Args:
            loop: The loop of the app.
            wake: The shim's callback for queued messages.
            frame: The JSON of the event every socket sends.
            segment: The number of events between two readings of the clock.
            toggle: A function that turns the measured part on or off.
        """
        from reflex_rs_transport import _native

        self._native = _native
        self._loop = loop
        self._wake = wake
        self._frame = frame
        self._segment = segment
        self._toggle = toggle
        # Whether to decode each frame natively, as `Server.drain` does for
        # the `json` part.
        self.decode = False
        self._inbox: list[tuple[int, str, Any, Any]] = []
        self._woken = False
        self._in_flight: set[str] = set()
        self._warm_at = time.perf_counter() + WARMUP_SECONDS
        self._next_mark: int | None = None
        self._stopped = False
        self.completed = 0
        self.size = 0
        self.marks: list[float] = []
        self.finished: asyncio.Future[None] = loop.create_future()

    def push(self, message: tuple[int, str, Any, Any]) -> None:
        """Queue a message for the shim, with one wake for a batch.

        Args:
            message: A message as `Server.drain` returns it.
        """
        self._inbox.append(message)
        if not self._woken:
            self._woken = True
            self._loop.call_soon(self._wake)

    def drain(self) -> list[tuple[int, str, Any, Any]]:
        """Take the queued messages, as `Server.drain`.

        Returns:
            The messages.
        """
        messages, self._inbox = self._inbox, []
        self._woken = False
        return messages

    def accept(self, sid: str) -> None:
        """Send the first event of a socket that is now connected.

        Args:
            sid: The socket's id.
        """
        self._send_event(sid)

    def refuse(self, sid: str, payload: str) -> None:
        """Fail: the bench app refuses no socket.

        Args:
            sid: The socket's id.
            payload: The reason.

        Raises:
            RuntimeError: Always.
        """
        msg = f"Socket {sid} was refused: {payload}"
        raise RuntimeError(msg)

    def disconnect(self, sid: str) -> None:
        """Do nothing: there is no connection to close.

        Args:
            sid: The socket's id.
        """

    def emit(self, sid: str, event: str, payload: str | None = None) -> None:
        """Count a frame whose JSON Python made.

        Args:
            sid: The socket's id.
            event: The event name.
            payload: The JSON of the event's argument.
        """
        self._sent(sid, len(payload or ""))

    def emit_object(self, sid: str, event: str, obj: Any, default: Any) -> bool | None:
        """Encode and count a frame, as `Server.emit_object`.

        Args:
            sid: The socket's id.
            event: The event name.
            obj: The event's argument.
            default: The serializer of objects that are not JSON types.

        Returns:
            True, or None when Python's encoder must handle the object.
        """
        text = self._native.dumps(obj, default, ",", ":")
        if text is None:
            return None
        self._sent(sid, len(text))
        return True

    def _send_event(self, sid: str) -> None:
        """Queue the next event of a socket.

        Args:
            sid: The socket's id.
        """
        self._in_flight.add(sid)
        frame = self._frame
        decoded = self._native.loads(frame)[1] if self.decode else None
        self.push((self._native.EVENT, sid, frame, decoded))

    def _sent(self, sid: str, size: int) -> None:
        """Count the answer to a socket's event and send its next one.

        Args:
            sid: The socket's id.
            size: The length of the answer's JSON.
        """
        if self._stopped or sid not in self._in_flight:
            return
        self._in_flight.discard(sid)
        self.size = size
        self.completed += 1
        if self._next_mark is None:
            if time.perf_counter() < self._warm_at:
                self._send_event(sid)
                return
            self._next_mark = self.completed
        if self.completed == self._next_mark:
            self.marks.append(time.thread_time())
            self._next_mark += self._segment
            if len(self.marks) == SEGMENTS + 1:
                self._stopped = True
                self.finished.set_result(None)
                return
            # The events on their way end in the next segment: 64 of thousands.
            self._toggle(len(self.marks) % 2 == 0)
        self._send_event(sid)


async def drive(scenario: str, part: str) -> dict[str, list[float]]:
    """Run one scenario in this process, with one part off and on in turns.

    Args:
        scenario: The name of the scenario.
        part: The part to measure, or `all` for every part of `PARTS`.

    Returns:
        The CPU microseconds of the loop thread for an event, for each segment
        with the part off and for each segment with it on.
    """
    from reflex.utils.exec import _backend_app
    from reflex_rs_transport import _native, accel

    handler, payload, sockets, segment = SCENARIOS[scenario]
    asgi = _backend_app()
    module = importlib.import_module("bench_app.bench_app")
    sio = module.sio

    # The app's own lifespan starts the event processor and the state manager.
    received: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    sent: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    lifespan = asyncio.create_task(
        asgi({"type": "lifespan", "asgi": {"version": "3.0"}}, received.get, sent.put)
    )
    await received.put({"type": "lifespan.startup"})
    if (message := await sent.get())["type"] != "lifespan.startup.complete":
        msg = f"The app did not start: {message}"
        raise RuntimeError(msg)

    frame = json.dumps(
        [
            "event",
            {
                "name": f"{module.State.get_full_name()}.{handler}",
                "payload": payload,
                "router_data": {"pathname": "/", "query": {}},
            },
        ],
        separators=(",", ":"),
    )
    measured = frozenset(PARTS if part == "all" else [part])

    def toggle(on: bool) -> None:
        parts = measured if on else frozenset()
        accel.install(parts)
        sio._native_json = null.decode = "json" in parts

    null = NullServer(asyncio.get_running_loop(), sio._on_wake, frame, segment, toggle)
    toggle(False)
    # The real server listens on a free port and stays idle.
    sio._native = null
    for index in range(sockets):
        handshake = (
            [(b"host", b"127.0.0.1:8000"), (b"user-agent", b"micro")],
            "127.0.0.1",
            40000 + index,
            "/_event/",
            "EIO=4&transport=websocket",
            [],
        )
        auth = json.dumps({"token": str(uuid.uuid4())})
        null.push((_native.CONNECT, f"socket-{index}", auth, handshake))
    await null.finished

    await received.put({"type": "lifespan.shutdown"})
    await sent.get()
    await lifespan
    costs = [
        (after - before) / segment * 1e6
        for before, after in itertools.pairwise(null.marks)
    ]
    return {"off": costs[0::2], "on": costs[1::2]}


def time_pair(python: Any, native: Any, samples: int = 15) -> tuple[float, float]:
    """Time two functions in alternation.

    Args:
        python: The Python original, without arguments.
        native: The native function, without arguments.
        samples: The number of samples of each.

    Returns:
        The least nanoseconds of a call of each function.
    """
    loops = 1
    while True:
        started = time.perf_counter()
        for _ in range(loops):
            python()
        if time.perf_counter() - started > 0.02:
            break
        loops *= 2
    best = [float("inf"), float("inf")]
    for _ in range(samples):
        for index, function in enumerate((python, native)):
            started = time.perf_counter_ns()
            for _ in range(loops):
                function()
            best[index] = min(best[index], (time.perf_counter_ns() - started) / loops)
    return best[0], best[1]


def functions() -> dict[str, tuple[float, float]]:
    """Time each native function against its original, in this process.

    Returns:
        The nanoseconds of a call of the original and of the native function,
        by the name of what they do.
    """
    from reflex.state import State as RootState
    from reflex.state import StateUpdate
    from reflex.utils.exec import _backend_app
    from reflex_base.constants.state import FIELD_MARKER
    from reflex_base.event import context as context_module
    from reflex_base.state import delta as delta_module
    from reflex_base.utils import format as format_module
    from reflex_rs_transport import _native, accel

    _backend_app()
    module = importlib.import_module("bench_app.bench_app")
    compact = (",", ":")
    results: dict[str, tuple[float, float]] = {}

    def update_after(handler: str, *arguments: Any) -> tuple[Any, StateUpdate]:
        root = RootState(_reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
        root._clean()
        state = root.substates[module.State.get_name()]
        getattr(module.State, handler).fn(state, *arguments)
        return state, StateUpdate(delta=root.get_delta())

    for name, handler, arguments in (
        ("the delta of increment", "increment", ()),
        ("the delta of 200 rows", "fill", (200,)),
        ("the delta of 2000 rows", "fill", (2000,)),
    ):
        _, update = update_after(handler, *arguments)
        text = format_module.json_dumps(update, separators=compact)
        if accel.dumps(update, compact) != text:
            msg = f"The encoders differ on {name}."
            raise RuntimeError(msg)
        results[f"encode {name} ({len(text):,} bytes)"] = time_pair(
            lambda update=update: format_module.json_dumps(update, separators=compact),
            lambda update=update: accel.dumps(update, compact),
        )
        results[f"decode {name}"] = time_pair(
            lambda text=text: json.loads(text), lambda text=text: accel.loads(text)
        )

    frame = json.dumps(
        [
            "event",
            {
                "name": f"{module.State.get_full_name()}.increment",
                "payload": {},
                "router_data": {"pathname": "/", "query": {}},
            },
        ],
        separators=compact,
    )
    results[f"decode an event frame ({len(frame)} bytes)"] = time_pair(
        lambda: json.loads(frame), lambda: accel.loads(frame)
    )

    builder = _native.DeltaBuilder(
        delta_module._replay_client_storage, delta_module.build_delta, FIELD_MARKER
    )
    for name, handler, arguments in (
        ("one dirty var", "increment", ()),
        ("two dirty vars", "fill", (3,)),
    ):
        state, _ = update_after(handler, *arguments)
        if builder(state) != delta_module.build_delta(state):
            msg = f"The delta builders differ on {name}."
            raise RuntimeError(msg)
        dirty = set(state.dirty_vars)

        def cycle(build: Any, clean: Any, state: Any = state, dirty: Any = dirty):
            state.dirty_vars = set(dirty)
            build(state)
            clean(state)

        results[f"build_delta and clean_state, {name}"] = time_pair(
            lambda cycle=cycle: cycle(
                delta_module.build_delta, delta_module.clean_state
            ),
            lambda cycle=cycle: cycle(builder, _native.clean_state),
        )

    results["transaction id"] = time_pair(context_module._new_txid, _native.txid)
    return results


def report_functions() -> None:
    """Print the function timings as a table."""
    results = run_child(["--child-functions"], None)
    print("| Function | Python | Rust | Python / Rust |")
    print("| --- | ---: | ---: | ---: |")
    for name, (python, native) in results.items():
        print(
            f"| {name} | {python / 1000:,.2f} us | {native / 1000:,.2f} us "
            f"| {python / native:.2f}x |"
        )


def report_pipeline(
    processes: int, parts: list[str], scenarios: list[str], out: Path | None
) -> None:
    """Measure each part in the pipeline and print what it changes.

    Args:
        processes: The number of processes for each part and scenario.
        parts: The parts to measure, `all` for all of them together.
        scenarios: The names of the scenarios.
        out: A file for the raw results.
    """
    raw: dict[str, dict[str, list[dict[str, list[float]]]]] = {
        scenario: {part: [] for part in parts} for scenario in scenarios
    }
    for process in range(processes):
        for scenario in scenarios:
            for part in parts:
                result = run_child(["--child-pipeline", scenario, "--part", part], "")
                raw[scenario][part].append(result)
                print(
                    process,
                    scenario,
                    part,
                    [round(cost) for cost in result["off"]],
                    [round(cost) for cost in result["on"]],
                    file=sys.stderr,
                    flush=True,
                )
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(raw, indent=1))
    print(
        "Loop thread CPU for each event, in microseconds, with the part off and "
        "on, and the change. In brackets, the least and the greatest change of "
        "a process."
    )
    print()
    print("| Native part | " + " | ".join(scenarios) + " |")
    print("| --- | " + " | ".join("---:" for _ in scenarios) + " |")
    for part in parts:
        cells = []
        for scenario in scenarios:
            results = raw[scenario][part]
            off = statistics.median(
                cost for result in results for cost in result["off"]
            )
            on = statistics.median(cost for result in results for cost in result["on"])
            # A segment with the part on, against the mean of its neighbours:
            # a cost that drifts during a run then cancels out.
            changes = [
                statistics.median(
                    with_part / ((before + after) / 2) - 1
                    for (before, after), with_part in zip(
                        itertools.pairwise(result["off"]), result["on"], strict=True
                    )
                )
                for result in results
            ]
            cells.append(
                f"{off:,.0f} to {on:,.0f}, {statistics.median(changes):+.1%} "
                f"({min(changes):+.1%} to {max(changes):+.1%})"
            )
        print(f"| {part} | " + " | ".join(cells) + " |")


def main() -> None:
    """Run the command of the command line."""
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", choices=["functions", "pipeline"])
    parser.add_argument("--processes", type=int, default=3)
    parser.add_argument("--parts", nargs="+", default=[*PARTS, "all"])
    parser.add_argument("--part", default="all")
    parser.add_argument("--scenarios", nargs="+", default=list(SCENARIOS))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--child-functions", action="store_true")
    parser.add_argument("--child-pipeline")
    args = parser.parse_args()
    if args.child_functions:
        print(json.dumps(functions()))
    elif args.child_pipeline:
        print(json.dumps(asyncio.run(drive(args.child_pipeline, args.part))))
    elif args.command == "functions":
        report_functions()
    elif args.command == "pipeline":
        report_pipeline(args.processes, args.parts, args.scenarios, args.out)
    else:
        parser.error("Give a command.")


if __name__ == "__main__":
    main()
