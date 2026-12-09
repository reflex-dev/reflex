"""Print the median of the benchmark rounds as markdown tables.

uv run python spikes/rust-transport/summarize.py spikes/rust-transport/results/raw
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

LABELS = {
    "python": "python-socketio, granian",
    "uvicorn": "python-socketio, uvicorn",
    "rust": "Rust transport",
}


def label(variant: str) -> str:
    """Name a variant of `bench.py` for a table.

    Args:
        variant: The variant as in the name of its result file, such as
            `rust+json,state`.

    Returns:
        The transport, and the native parts of the Rust transport.
    """
    transport, _, parts = variant.partition("+")
    name = LABELS[transport]
    return f"{name}, native {parts.replace(',', ', ')}" if parts else name


def load(directory: Path) -> dict[str, dict[str, list[dict]]]:
    """Read every round of a results directory.

    Args:
        directory: The directory `bench.py` wrote to.

    Returns:
        The results of each scenario, by transport, one per round.
    """
    runs: dict[str, dict[str, list[dict]]] = {}
    for path in sorted(directory.glob("round*-*.json")):
        transport = path.stem.split("-", 1)[1]
        for scenario, result in json.loads(path.read_text()).items():
            runs.setdefault(scenario, {}).setdefault(transport, []).append(result)
    order = list(LABELS)
    return {
        scenario: dict(
            sorted(
                by_variant.items(),
                key=lambda item: (order.index(item[0].partition("+")[0]), item[0]),
            )
        )
        for scenario, by_variant in runs.items()
    }


def median(results: list[dict], key: str) -> float:
    """Get the median of one metric over the rounds.

    Args:
        results: The results of the rounds.
        key: The metric.

    Returns:
        The median.
    """
    return statistics.median(result[key] for result in results)


def main() -> None:
    """Print one table for the event scenarios and one for the idle sockets."""
    runs = load(Path(sys.argv[1]))
    print(
        "| Scenario | Transport | Events/s | vs. granian | p50 ms | p99 ms "
        "| Server CPU us/event | Rounds (events/s) |"
    )
    print("|---|---|--:|--:|--:|--:|--:|---|")
    for scenario, by_transport in runs.items():
        if scenario.startswith("idle"):
            continue
        base = median(by_transport["python"], "events_per_s")
        for transport, results in by_transport.items():
            rate = median(results, "events_per_s")
            rounds = ", ".join(f"{result['events_per_s']:.0f}" for result in results)
            print(
                f"| {scenario} | {label(transport)} | {rate:,.0f} | {rate / base:.2f}x "
                f"| {median(results, 'p50_us') / 1000:.2f} "
                f"| {median(results, 'p99_us') / 1000:.2f} "
                f"| {median(results, 'server_cpu_us_per_event'):,.0f} | {rounds} |"
            )
    idle = {name: runs[name] for name in runs if name.startswith("idle")}
    if not idle:
        return
    print()
    print(
        "| Scenario | Transport | Server CPU s | Slowest connect ms "
        "| Memory growth MB | Errors |"
    )
    print("|---|---|--:|--:|--:|--:|")
    for scenario, by_transport in idle.items():
        for transport, results in by_transport.items():
            print(
                f"| {scenario} | {label(transport)} "
                f"| {median(results, 'server_cpu_total_s'):.1f} "
                f"| {median(results, 'connect_max_ms'):.0f} "
                f"| {median(results, 'server_rss_delta_mb'):.0f} "
                f"| {sum(result['errors'] for result in results)} |"
            )


if __name__ == "__main__":
    main()
