"""The page-weight table: one row per app of a ``pages`` run.

``reflex-bench run --suite pages`` measures each app twice over, its export
(``size.export``) and its first page in Lighthouse (``lighthouse.mobile``); this
table puts the numbers of an app side by side, each the median of its timed
samples (an exact metric has one).
"""

from __future__ import annotations

import statistics
from collections.abc import Callable

from reflex_bench.schema import BenchmarkDoc, ResultDoc, timed_values

SIZE = "size.export"
LIGHTHOUSE = "lighthouse.mobile"
_MISSING = "-"


def _bytes(value: float) -> str:
    """Write a byte count.

    Args:
        value: Bytes.

    Returns:
        E.g. ``163,934``.
    """
    return f"{value:,.0f}"


def _seconds(value: float) -> str:
    """Write a duration.

    Args:
        value: Seconds.

    Returns:
        E.g. ``1.29 s``.
    """
    return f"{value:.2f} s"


def _score(value: float) -> str:
    """Write a Lighthouse score as Lighthouse shows it.

    Args:
        value: The score, 0 to 1.

    Returns:
        E.g. ``98``.
    """
    return f"{100 * value:.0f}"


# Column title, benchmark, metric and format, in table order.
COLUMNS: tuple[tuple[str, str, str, Callable[[float], str]], ...] = (
    ("JS gzip (B)", SIZE, "js_gzip", _bytes),
    ("CSS gzip (B)", SIZE, "css_gzip", _bytes),
    ("JS files", SIZE, "js_files", _bytes),
    ("Emotion files", SIZE, "emotion_files", _bytes),
    ("build", SIZE, "build_time", _seconds),
    *(
        column
        for throttling, label in (("simulate", "simulated"), ("devtools", "real"))
        for column in (
            (f"{label} score", LIGHTHOUSE, f"{throttling}_score", _score),
            (f"{label} LCP", LIGHTHOUSE, f"{throttling}_lcp", _seconds),
            (f"{label} TBT", LIGHTHOUSE, f"{throttling}_tbt", _seconds),
            (f"{label} CLS", LIGHTHOUSE, f"{throttling}_cls", "{:.3f}".format),
        )
    ),
)


def _cell(entry: BenchmarkDoc | None, metric: str, fmt: Callable[[float], str]) -> str:
    """Format the median of one metric of one benchmark.

    Args:
        entry: The benchmark's entry, if the result has it.
        metric: The metric.
        fmt: How to write the value.

    Returns:
        The value, ``-`` when the entry or its samples are missing, or the
        entry's status when it did not finish ``ok``.
    """
    if entry is None:
        return _MISSING
    if entry["status"] != "ok":
        return entry["status"]
    values = timed_values(entry, metric) if metric in entry["metrics"] else []
    return fmt(statistics.median(values)) if values else _MISSING


def render(doc: ResultDoc) -> str:
    """Render the page-weight table of a result as markdown.

    Args:
        doc: A result holding ``size.export`` or ``lighthouse.mobile`` entries.

    Returns:
        A table with a row per ``app`` in the order the result first names it,
        and the column of each metric of :data:`COLUMNS`.
    """
    entries: dict[str, dict[str, BenchmarkDoc]] = {}
    for entry in doc["benchmarks"]:
        if entry["id"] in {SIZE, LIGHTHOUSE}:
            entries.setdefault(entry["params"]["app"], {})[entry["id"]] = entry
    lines = [
        "| app | " + " | ".join(title for title, *_ in COLUMNS) + " |",
        "| --- |" + " ---: |" * len(COLUMNS),
    ]
    lines.extend(
        f"| {app} | "
        + " | ".join(
            _cell(by_id.get(bench), metric, fmt) for _, bench, metric, fmt in COLUMNS
        )
        + " |"
        for app, by_id in entries.items()
    )
    return "\n".join(lines) + "\n"
