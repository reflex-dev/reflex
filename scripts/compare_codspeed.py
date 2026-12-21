"""Compare the named Callgrind dumps produced by two CodSpeed simulations."""

import html
import sys
from collections import Counter
from pathlib import Path

_TRIGGER = "desc: Trigger: Client Request: tests/benchmarks/"


def instructions(folder: Path) -> Counter[str]:
    """Sum executed instructions across named dumps, ignoring process teardown.

    Args:
        folder: CodSpeed profile directory for one revision.

    Returns:
        Instruction totals by pytest node ID.
    """
    counts: Counter[str] = Counter()
    for profile in folder.glob("*.out*"):
        name = ""
        events: list[str] = []
        with profile.open(errors="replace") as lines:
            for line in lines:
                if line.startswith("desc: Trigger:"):
                    name = (
                        line.removeprefix(_TRIGGER).strip()
                        if line.startswith(_TRIGGER)
                        else ""
                    )
                elif name and line.startswith("events:"):
                    events = line.split()
                elif name and line.startswith("totals:"):
                    counts[name] += int(line.split()[events.index("Ir")])
                    name = ""
    return counts


def compare(base: dict[str, int], head: dict[str, int]) -> str:
    """Build the advisory GitHub Actions summary.

    Args:
        base: Base instruction counts.
        head: Head instruction counts.

    Returns:
        A Markdown report sorted by relative increase.

    Raises:
        ValueError: No comparable profiles were found.
    """
    changes = {
        name: head[name] / base[name] - 1
        for name in base.keys() & head.keys()
        if base[name] > 0
    }
    if not changes:
        msg = "No matching CodSpeed benchmark profiles found"
        raise ValueError(msg)
    rows = [
        "## CodSpeed simulation on the same runner",
        (
            f"{len(changes)} compared, {len(base.keys() - head.keys())} base only, "
            f"{len(head.keys() - base.keys())} head only."
        ),
        "",
        (
            "Executed instructions in named Callgrind dumps. Lower is better. "
            "These counts exclude unnamed subprocess work and do not estimate elapsed time."
        ),
        "",
        "| Benchmark | Base | Head | Change |",
        "| --- | ---: | ---: | ---: |",
    ]
    for name in sorted(changes, key=lambda key: (-changes[key], key)):
        label = html.escape(name).replace("|", "&#124;")
        rows.append(
            f"| <code>{label}</code> | {base[name]:,} | {head[name]:,} | {changes[name]:+.2%} |"
        )
    return "\n".join(rows)


if __name__ == "__main__":
    sys.stdout.write(
        compare(instructions(Path(sys.argv[1])), instructions(Path(sys.argv[2]))) + "\n"
    )
