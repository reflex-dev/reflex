"""Budgets: the limits of benchmark metrics, kept in ``budgets.json``.

A budget bounds one metric of one benchmark instance, in the metric's unit, and
records the value measured when it was set::

    {
      "schema": "reflex-bench-budgets/2",
      "budgets": {
        "size.export[app=blank]": {
          "js_gzip": {"max": 180000, "measured": 170812},
          "emotion_files": {"max": 0, "measured": 0}
        },
        "lighthouse.mobile[app=blank]": {
          "simulate_score": {"min": 0.95, "measured": 1, "enforce": false}
        }
      }
    }

``max`` caps a metric and ``min`` floors one (a score). ``note`` may say where
the limit comes from. ``enforce: false`` marks a budget that is reported and
never fails the check: a noisy measurement (a page load on a shared CI runner)
whose limit is a signal to read, not a gate.

``reflex-bench budgets check RESULT.json`` checks a result against them: exit 2
when an enforced budget is exceeded, 1 when a budget cannot be checked (the
benchmark is missing from the result, did not finish ``ok`` or lacks the
metric), else 0. ``--only GLOB`` checks the budgets of the instances it matches,
for a result that holds some benchmarks only. The value checked is the largest
timed sample of an exact metric (it has one) and the median of the others. A
metric without a budget is tracked, not gated. A budget is changed by editing
the file in the same pull request, so the review shows it.
"""

from __future__ import annotations

import fnmatch
import json
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import click
from rich.text import Text

from reflex_bench.report.format import CROSS, DOT, format_pct
from reflex_bench.report.table import Line, make_console, print_lines
from reflex_bench.schema import (
    BenchmarkDoc,
    ResultDoc,
    SchemaError,
    entry_name,
    timed_values,
)
from reflex_bench.schema import load as load_result

SCHEMA_ID = "reflex-bench-budgets/2"
# packages/reflex-bench/budgets.json: reflex-bench is never published, so it
# always runs from its source tree.
DEFAULT_PATH = Path(__file__).resolve().parents[2] / "budgets.json"
_COLUMNS = ("benchmark", "metric", "value", "budget", "delta", "verdict")
_RIGHT_ALIGNED = (2, 3, 4)
_KEYS = frozenset({"max", "min", "measured", "enforce", "note"})


@dataclass(frozen=True)
class Budget:
    """The limit of one metric.

    Attributes:
        limit: The largest (``max``) or smallest (``min``) allowed value.
        bound: ``max`` or ``min``.
        measured: The value measured when the limit was set.
        enforce: Whether exceeding it fails the check; else it is reported.
        note: Where the limit comes from.
    """

    limit: float
    bound: Literal["max", "min"]
    measured: float
    enforce: bool = True
    note: str | None = None

    def exceeded_by(self, value: float) -> bool:
        """Whether a value is beyond the limit.

        Args:
            value: The value.

        Returns:
            True above a ``max`` or below a ``min``.
        """
        return value > self.limit if self.bound == "max" else value < self.limit


# Instance name to metric name to budget.
Budgets = dict[str, dict[str, Budget]]


class BudgetsError(ValueError):
    """A budgets file is not valid."""


def _is_number(value: Any) -> bool:
    """Whether a JSON value is a number of at least 0.

    Args:
        value: The value.

    Returns:
        True for an int or float >= 0 (not a bool).
    """
    return type(value) in {int, float} and value >= 0


def _budget(path: Path, name: str, metric: str, raw: Any) -> Budget:
    """Validate one budget.

    Args:
        path: The file, for messages.
        name: The instance name.
        metric: The metric name.
        raw: The budget's JSON object.

    Returns:
        The budget.

    Raises:
        BudgetsError: When it is not an object with exactly one of ``max`` and
            ``min`` and a ``measured`` value, all numbers >= 0, an optional
            boolean ``enforce`` and an optional string ``note``.
    """
    where = f"{path}: budget {name} {metric}"
    if not isinstance(raw, dict):
        msg = f"{where} must be an object"
        raise BudgetsError(msg)
    if unknown := sorted(raw.keys() - _KEYS):
        msg = f"{where} has unknown keys {unknown}"
        raise BudgetsError(msg)
    if ("max" in raw) == ("min" in raw):
        msg = f"{where} needs exactly one of max and min"
        raise BudgetsError(msg)
    bound: Literal["max", "min"] = "max" if "max" in raw else "min"
    if not _is_number(raw[bound]) or not _is_number(raw.get("measured")):
        msg = f"{where}: {bound} and measured must be numbers >= 0"
        raise BudgetsError(msg)
    enforce, note = raw.get("enforce", True), raw.get("note")
    if type(enforce) is not bool or not isinstance(note, str | None):
        msg = f"{where}: enforce must be a boolean and note a string"
        raise BudgetsError(msg)
    return Budget(raw[bound], bound, raw["measured"], enforce, note)


def load(path: Path) -> Budgets:
    """Read and validate a budgets file.

    Args:
        path: The JSON file.

    Returns:
        Instance name to metric name to budget, in file order.

    Raises:
        BudgetsError: When the file is not JSON, has another schema, or a
            budget is not valid.
    """
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        msg = f"{path} is not valid JSON: {exc}"
        raise BudgetsError(msg) from exc
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA_ID:
        msg = f"{path}: schema must be {SCHEMA_ID!r}"
        raise BudgetsError(msg)
    budgets = doc.get("budgets")
    if not isinstance(budgets, dict) or not all(
        isinstance(limits, dict) for limits in budgets.values()
    ):
        msg = f"{path}: budgets must map instance names to objects of metric budgets"
        raise BudgetsError(msg)
    return {
        name: {
            metric: _budget(path, name, metric, raw) for metric, raw in limits.items()
        }
        for name, limits in budgets.items()
    }


@dataclass(frozen=True)
class BudgetRow:
    """One budget checked against a result.

    Attributes:
        benchmark: The instance name, e.g. ``size.export[app=playground]``.
        metric: The metric name.
        budget: The budget.
        value: The value checked; ``None`` when it could not be read.
        unit: The metric's unit, when the result has the metric.
        error: Why the value could not be read.
        detail: The benchmark's own error, when it did not finish ``ok``.
    """

    benchmark: str
    metric: str
    budget: Budget
    value: float | None = None
    unit: str | None = None
    error: str | None = None
    detail: str | None = None

    @property
    def exceeded(self) -> bool:
        """Whether the value is beyond the budget.

        Returns:
            True when a value was read and exceeds the budget.
        """
        return self.value is not None and self.budget.exceeded_by(self.value)

    @property
    def failed(self) -> bool:
        """Whether the row fails the check.

        Returns:
            True when an enforced budget is exceeded.
        """
        return self.exceeded and self.budget.enforce


def _check_one(
    name: str, entry: BenchmarkDoc | None, metric: str, budget: Budget
) -> BudgetRow:
    """Check one budget.

    Args:
        name: The instance name.
        entry: The instance's entry in the result, if any.
        metric: The metric name.
        budget: The budget.

    Returns:
        The row, with the value or the reason it could not be read.
    """
    if entry is None:
        return BudgetRow(name, metric, budget, error="not in the result")
    if entry["status"] != "ok":
        return BudgetRow(
            name, metric, budget, error=entry["status"], detail=entry["error"]
        )
    found = entry["metrics"].get(metric)
    if found is None:
        return BudgetRow(name, metric, budget, error="metric not in the result")
    # An ok entry has at least one timed sample in every arm.
    values = [
        value for arm in found["samples"] for value in timed_values(entry, metric, arm)
    ]
    value = max(values) if found["assume"] == "exact" else statistics.median(values)
    return BudgetRow(name, metric, budget, value=value, unit=found["unit"])


def check(
    doc: ResultDoc, budgets: Budgets, only: Sequence[str] = ()
) -> list[BudgetRow]:
    """Check a result against budgets.

    Args:
        doc: A result, normally of ``reflex-bench run``.
        budgets: The budgets, as :func:`load` returns them.
        only: Globs of the instance names to check; every instance when empty.

    Returns:
        One row per budget checked, in the budgets' order.
    """
    entries = {entry_name(entry): entry for entry in doc["benchmarks"]}
    return [
        _check_one(name, entries.get(name), metric, budget)
        for name, limits in budgets.items()
        if not only or any(fnmatch.fnmatchcase(name, glob) for glob in only)
        for metric, budget in limits.items()
    ]


def _quantity(value: float, unit: str | None) -> str:
    """Write a value with its unit, as a failure names it.

    Args:
        value: The value.
        unit: Its unit; ``1`` and ``None`` have none.

    Returns:
        E.g. ``182,345 B``, ``1.254 s`` or ``0.9``.
    """
    text = f"{value:,.0f}" if float(value).is_integer() else f"{value:,.3f}"
    return text if unit in {None, "1"} else f"{text} {unit}"


def failure_line(row: BudgetRow) -> str:
    """Say how a row exceeded its budget.

    Args:
        row: A row whose value exceeds its budget.

    Returns:
        E.g. ``size.export[app=blank] js_gzip is 182,345 B, over its limit of
        180,000 B``, prefixed ``reported, not enforced:`` for a budget that is
        not enforced.
    """
    assert row.value is not None
    side = "over" if row.budget.bound == "max" else "under"
    line = (
        f"{row.benchmark} {row.metric} is {_quantity(row.value, row.unit)}, {side}"
        f" its limit of {_quantity(row.budget.limit, row.unit)}"
    )
    return line if row.budget.enforce else f"reported, not enforced: {line}"


def _number(value: float, signed: bool = False) -> str:
    """Format a value or a delta, keeping the fraction of a fractional one.

    Args:
        value: The value.
        signed: Whether to write the sign and thousands separators, as a delta.

    Returns:
        E.g. ``248193`` (a whole value, as budgets.json writes it) or
        ``+1,024.500``.
    """
    digits = "0" if float(value).is_integer() else "3"
    return format(value, f"{'+,' if signed else ''}.{digits}f")


def _delta(row: BudgetRow, value: float) -> str:
    """Format how far a value is from its budget.

    Args:
        row: The checked budget.
        value: Its value.

    Returns:
        E.g. ``-11,807 B (-4.5 %)``: negative is headroom under a ``max``.
    """
    limit = row.budget.limit
    delta = value - limit
    text = _number(delta, signed=True)
    if row.unit not in {None, "1"}:
        text += f" {row.unit}"
    return text + (f" ({format_pct(delta / limit)})" if limit else "")


def table_lines(rows: Sequence[BudgetRow]) -> list[Line]:
    """Lay out checked budgets for :func:`print_lines`.

    Args:
        rows: The checked budgets.

    Returns:
        The header and one row per budget: benchmark, metric, value (a whole
        value as budgets.json writes it, ready to paste), budget (``<=`` a
        ``max``, ``>=`` a ``min``), delta in the metric's unit and in percent of
        the budget, and verdict, ``(reported)`` for a budget not enforced. A
        benchmark that did not finish ``ok`` gets its error printed once, after
        its rows.
    """
    lines: list[Line] = [[Text(column, style="bold") for column in _COLUMNS]]
    detailed: set[str] = set()
    for row in rows:
        budget = (
            f"{'<=' if row.budget.bound == 'max' else '>='} {_number(row.budget.limit)}"
        )
        if row.value is None:
            cells = ["-", budget, "", f"error: {row.error}"]
        else:
            verdict = "ok"
            if row.exceeded:
                verdict = "over budget" if row.budget.bound == "max" else "under budget"
            if not row.budget.enforce:
                verdict += " (reported)"
            cells = [_number(row.value), budget, _delta(row, row.value), verdict]
        style = "bold red" if row.value is None or row.failed else ""
        lines.append([row.benchmark, row.metric, *cells[:-1], Text(cells[-1], style)])
        if row.detail and row.benchmark not in detailed:
            detailed.add(row.benchmark)
            lines.append(
                Text(f"{CROSS} {row.benchmark}: {row.error}: {row.detail}", style)
            )
    return lines


@click.group("budgets")
def budgets_command() -> None:
    """Check results against the metric limits of budgets.json."""


@budgets_command.command("check")
@click.argument("result", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--budgets",
    "budgets_path",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=DEFAULT_PATH,
    show_default="packages/reflex-bench/budgets.json",
    help="The budgets file.",
)
@click.option(
    "--only",
    multiple=True,
    metavar="GLOB",
    help="Check only the instances this glob matches, e.g. 'size.*'; may be repeated.",
)
def check_command(result: Path, budgets_path: Path, only: tuple[str, ...]) -> int:
    """Check RESULT against the budgets; exit 2 when an enforced one is exceeded.

    Exit 1 when a budgeted benchmark is missing from RESULT, did not finish ok
    or lacks a budgeted metric. Metrics without a budget are not checked, and a
    budget with "enforce": false is reported without failing.

    Args:
        result: The result JSON file.
        budgets_path: The budgets file.
        only: Globs of the instances to check.

    Returns:
        The exit code.

    Raises:
        UsageError: When a file is not valid or ``--only`` matches no budget.
    """
    # cli imports this module to register the group, so import it late.
    from reflex_bench.cli import EXIT_ERROR, EXIT_OK, EXIT_REGRESSION, _relative, in_ci

    try:
        rows = check(load_result(result), load(budgets_path), only)
    except (SchemaError, BudgetsError) as exc:
        raise click.UsageError(str(exc)) from exc
    if not rows:
        msg = f"--only {' '.join(only)} matches no budget of {_relative(budgets_path)}"
        raise click.UsageError(msg)
    console = make_console(plain=in_ci())
    print_lines(console, table_lines(rows), right=_RIGHT_ALIGNED)
    failed = sum(row.failed for row in rows)
    reported = sum(row.exceeded and not row.budget.enforce for row in rows)
    unchecked = sum(row.value is None for row in rows)
    console.print()
    for row in rows:
        if row.exceeded:
            console.print(Text(failure_line(row), "bold red" if row.failed else ""))
    console.print(
        Text(
            f"{len(rows) - failed - reported - unchecked} within budget {DOT}"
            f" {failed} over budget {DOT} {reported} over budget, reported only"
            f" {DOT} {unchecked} not checked"
        )
    )
    if failed:
        console.print(
            Text(
                "to accept a new value, change its budget in"
                f" {_relative(budgets_path)} in the same pull request"
            )
        )
    if unchecked:
        return EXIT_ERROR
    return EXIT_REGRESSION if failed else EXIT_OK
