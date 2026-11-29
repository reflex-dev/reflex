"""Split the matrices of a parity run into shards of about equal run time.

A shard is a set of components: it runs their matrices, and their contracts, on
a build of their pages alone, so each CI job builds and checks a part and every
matrix runs in exactly one of them. The split is balanced by the seconds each
matrix took in Chromium, recorded in ``parity/seconds.json`` by
``scripts/ui_parity.py --save-seconds``: the longest matrix goes first, each to
the shard that has the least so far. A component with no recorded time counts
as the mean of the others until the next recording.
"""

from __future__ import annotations

import json
import os
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

SECONDS = Path(__file__).resolve().parents[1] / "seconds.json"
# The shard a run checks, "<index>/<count>", from 1; every matrix when unset.
ENV = "UI_PARITY_SHARD"
# The shards CI runs. Each builds the app and runs a third of the matrices.
COUNT = 3
# The page every shard builds: the harness's own tests drive the box's.
ALWAYS = ("box",)


@dataclass(frozen=True)
class Recorded:
    """The seconds of a run, in Chromium.

    Attributes:
        build: The production build of the whole app.
        matrices: Each matrix, by component.
    """

    build: float
    matrices: dict[str, float]


def load(path: Path | None = None) -> Recorded:
    """Read the recorded seconds.

    Args:
        path: The file; :data:`SECONDS` by default.

    Returns:
        The seconds.
    """
    data = json.loads((path or SECONDS).read_text(encoding="utf-8"))
    return Recorded(build=data["build"], matrices=data["matrices"])


def from_timings(timings: Mapping[str, float], engine: str = "chromium") -> Recorded:
    """Take the seconds of a run from the timings its report recorded.

    Args:
        timings: The ``seconds`` of ``timings.json``: ``build`` and
            ``<engine>/<component>``.
        engine: The engine whose matrices count.

    Returns:
        The seconds.
    """
    prefix = f"{engine}/"
    return Recorded(
        build=timings["build"],
        matrices={
            name.removeprefix(prefix): seconds
            for name, seconds in sorted(timings.items())
            if name.startswith(prefix)
        },
    )


def save(recorded: Recorded, path: Path | None = None) -> Path:
    """Write the recorded seconds.

    Args:
        recorded: The seconds.
        path: The file; :data:`SECONDS` by default.

    Returns:
        The file.
    """
    data = {
        "build": round(recorded.build, 1),
        "matrices": {
            name: round(seconds, 1)
            for name, seconds in sorted(recorded.matrices.items())
        },
    }
    path = path or SECONDS
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def plan(
    components: Sequence[str], seconds: Mapping[str, float], count: int
) -> list[list[str]]:
    """Split components into shards of about equal run time.

    Args:
        components: Every component with a matrix, in their order.
        seconds: The recorded seconds of each matrix.
        count: How many shards.

    Returns:
        The components of each shard, in the order of ``components``. Each
        component is in exactly one shard.

    Raises:
        ValueError: When ``count`` is below 1.
    """
    if count < 1:
        msg = f"a run splits into at least 1 shard, not {count}"
        raise ValueError(msg)
    known = [seconds[name] for name in components if name in seconds]
    default = sum(known) / len(known) if known else 1.0
    loads = [0.0] * count
    shards: list[list[str]] = [[] for _ in range(count)]
    for name in sorted(
        components, key=lambda name: (-seconds.get(name, default), name)
    ):
        index = min(range(count), key=lambda index: (loads[index], index))
        loads[index] += seconds.get(name, default)
        shards[index].append(name)
    order = {name: position for position, name in enumerate(components)}
    return [sorted(shard, key=order.__getitem__) for shard in shards]


def parse(value: str) -> tuple[int, int]:
    """Read a shard as ``<index>/<count>``.

    Args:
        value: E.g. ``2/3``.

    Returns:
        The index, from 1, and the count.

    Raises:
        ValueError: When it is not two whole numbers with ``1 <= index <= count``.
    """
    index, _, count = value.partition("/")
    if not (index.isdigit() and count.isdigit() and 1 <= int(index) <= int(count)):
        msg = f"a shard is <index>/<count> with 1 <= index <= count, not {value!r}"
        raise ValueError(msg)
    return int(index), int(count)


def selected(components: Sequence[str]) -> list[str]:
    """Get the components the run checks.

    Args:
        components: Every component with a matrix, in their order.

    Returns:
        Those of the shard ``UI_PARITY_SHARD`` names, or all of them.
    """
    value = os.environ.get(ENV)
    if not value:
        return list(components)
    index, count = parse(value)
    return plan(components, load().matrices, count)[index - 1]


def built(components: Collection[str], every: Sequence[str]) -> list[str]:
    """Get the components whose pages a run builds.

    Args:
        components: The components the run checks.
        every: Every component with a matrix or a contract, in their order.

    Returns:
        Those, and those of :data:`ALWAYS`, in the order of ``every``.
    """
    return [name for name in every if name in components or name in ALWAYS]
