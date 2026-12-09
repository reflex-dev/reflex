"""Measure the bench app on the Python and on the Rust transport.

Each round starts the backend once per variant, in alternation, and runs
every scenario through the same load generator. The server's CPU time is read
from /proc, per thread, around each scenario.

A variant is a transport (`python`, `uvicorn` or `rust`), and for `rust` the
native parts to turn on after a colon: `rust:json`, `rust:json,state`,
`rust:all`.

    uv run python spikes/rust-transport/bench.py --rounds 3 --out results/raw
    uv run python spikes/rust-transport/bench.py --variants rust rust:all --only c=64
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).parent
TICK = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")

TRANSPORTS = ("python", "uvicorn", "rust")

# name, loadgen mode, connections, extra loadgen options
SCENARIOS = [
    ("increment c=1", "increment", 1, []),
    ("increment c=64", "increment", 64, []),
    ("increment c=512", "increment", 512, []),
    ("fill 200 rows c=64", "fill", 64, ["--rows", "200"]),
    ("fill 2000 rows c=16", "fill", 16, ["--rows", "2000"]),
    ("idle c=3000", "idle", 3000, []),
]


def server_pids() -> list[int]:
    """Find the processes of the running backend.

    Returns:
        The pids whose command line is the backend's.
    """
    pids = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes().replace(b"\0", b" ")
        except OSError:
            continue
        if b"uv run" not in cmdline and (
            b"reflex run --backend-only" in cmdline
            or b"uvicorn --factory reflex" in cmdline
        ):
            pids.append(int(entry.name))
    return pids


def cpu_by_thread(pids: list[int]) -> dict[str, float]:
    """Read the CPU seconds the server used so far, by thread name.

    Args:
        pids: The server's processes.

    Returns:
        The user plus system CPU seconds of each thread name.
    """
    seconds: dict[str, float] = {}
    for pid in pids:
        try:
            tasks = list(Path(f"/proc/{pid}/task").iterdir())
        except OSError:
            continue
        for task in tasks:
            try:
                stat = (task / "stat").read_text()
            except OSError:
                continue
            name = stat[stat.index("(") + 1 : stat.rindex(")")]
            fields = stat[stat.rindex(")") + 2 :].split()
            seconds[name] = (
                seconds.get(name, 0.0) + (int(fields[11]) + int(fields[12])) / TICK
            )
    return seconds


def rss(pids: list[int]) -> int:
    """Read the resident memory of the server.

    Args:
        pids: The server's processes.

    Returns:
        The resident set size in bytes, summed over the processes.
    """
    total = 0
    for pid in pids:
        with contextlib.suppress(OSError):
            total += int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * PAGE
    return total


def run_scenario(mode: str, conns: int, extra: list[str], duration: float) -> dict:
    """Run one scenario against the running backend.

    Args:
        mode: The load generator mode.
        conns: The number of connections.
        extra: More load generator options.
        duration: The measured seconds.

    Returns:
        The load generator's result with the server's CPU and memory.
    """
    pids = server_pids()
    rss_before = rss(pids)
    cpu_before = cpu_by_thread(pids)
    started = time.monotonic()
    out = subprocess.run(
        [
            str(HERE / "target/release/loadgen"),
            "--mode",
            mode,
            "--conns",
            str(conns),
            "--duration",
            str(duration),
            "--warmup",
            "2",
            *extra,
        ],
        capture_output=True,
        text=True,
        timeout=duration + 120,
        check=True,
    )
    wall = time.monotonic() - started
    result = json.loads(out.stdout)
    cpu_after = cpu_by_thread(pids)
    result["server_rss_mb"] = round(rss(pids) / 1e6, 1)
    result["server_rss_delta_mb"] = round((rss(pids) - rss_before) / 1e6, 1)
    result["server_cpu_s"] = {
        name: round(cpu_after[name] - cpu_before.get(name, 0.0), 2)
        for name in cpu_after
        if cpu_after[name] - cpu_before.get(name, 0.0) >= 0.01
    }
    total = sum(result["server_cpu_s"].values())
    result["server_cpu_total_s"] = round(total, 2)
    result["server_cpu_cores"] = round(total / wall, 2)
    if result.get("events_total"):
        result["server_cpu_us_per_event"] = round(total / result["events_total"] * 1e6)
    return result


def main() -> None:
    """Run the rounds and write one JSON file per round and transport."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--duration", type=float, default=8)
    parser.add_argument("--idle-duration", type=float, default=40)
    parser.add_argument("--out", type=Path, default=HERE / "results/raw")
    parser.add_argument("--only", default="")
    parser.add_argument("--first-round", type=int, default=0)
    parser.add_argument("--variants", nargs="+", default=list(TRANSPORTS))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for round_ in range(args.first_round, args.rounds):
        order = args.variants if round_ % 2 == 0 else args.variants[::-1]
        for variant in order:
            transport, _, parts = variant.partition(":")
            subprocess.run(
                [str(HERE / "run_backend.sh"), transport],
                check=True,
                env={**os.environ, "REFLEX_RS_NATIVE": parts},
            )
            results = {}
            for name, mode, conns, extra in SCENARIOS:
                if args.only and not any(only in name for only in args.only.split("|")):
                    continue
                duration = args.idle_duration if mode == "idle" else args.duration
                results[name] = run_scenario(mode, conns, extra, duration)
                print(round_, variant, name, json.dumps(results[name]), flush=True)
            (args.out / f"round{round_}-{variant.replace(':', '+')}.json").write_text(
                json.dumps(results, indent=1)
            )
    subprocess.run(["pkill", "-f", "reflex run --backend-only"], check=False)
    subprocess.run(["pkill", "-f", "uvicorn --factory reflex"], check=False)


if __name__ == "__main__":
    main()
