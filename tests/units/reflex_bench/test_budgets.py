"""Tests for reflex_bench.budgets."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner, Result
from reflex_bench import budgets, cli
from reflex_bench.registry import Metric, discover
from reflex_bench.scheduler import plan
from reflex_bench.schema import ResultDoc, dump

from .factories import make_doc, make_entry

SIZE = Metric(unit="B", direction="lower", assume="exact")
COUNT = Metric(unit="1", direction="lower", assume="exact")
SECONDS = Metric(unit="s", direction="lower")
SCORE = Metric(unit="1", direction="higher")
NAME = "size.export[app=blank]"
AUDIT = "lighthouse.mobile[app=blank]"
LIMITS = {
    NAME: {
        "js_gzip": {"max": 260_000, "measured": 250_000},
        "js_files": {"max": 40, "measured": 30},
    }
}
HEADER = "benchmark                metric      value      budget                delta   verdict"


def _doc(status: str = "ok", error: str | None = None) -> ResultDoc:
    entry = make_entry(
        "size.export",
        {
            "js_gzip": (SIZE, [250_000]),
            "total_gzip": (SIZE, [900_000]),
            "js_files": (COUNT, [30]),
        },
        params={"app": "blank"},
        status=status,
        error=error,
    )
    return make_doc([entry])


def _audit(lcp: list[float], score: list[float]) -> Any:
    return make_entry(
        "lighthouse.mobile",
        {"simulate_lcp": (SECONDS, lcp), "simulate_score": (SCORE, score)},
        params={"app": "blank"},
    )


def _check(
    tmp_path: Path, doc: ResultDoc, limits: dict[str, Any], *args: str
) -> Result:
    """Check a result against budgets through the command line.

    Args:
        tmp_path: Where to write the files.
        doc: The result.
        limits: The budgets of the file.
        *args: More arguments of ``budgets check``.

    Returns:
        The run, from the directory of the files, so paths print relative.
    """
    dump(doc, tmp_path / "result.json")
    (tmp_path / "budgets.json").write_text(
        json.dumps({"schema": budgets.SCHEMA_ID, "budgets": limits})
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(tmp_path)
        return CliRunner().invoke(
            cli.cli,
            ["budgets", "check", "result.json", "--budgets", "budgets.json", *args],
        )


def test_within_budget_exits_0_and_shows_the_headroom(tmp_path: Path):
    result = _check(tmp_path, _doc(), LIMITS)
    assert result.exit_code == 0, result.output
    assert result.output == (
        f"{HEADER}\n"
        f"{NAME}   js_gzip    250000   <= 260000   -10,000 B (-3.8 %)   ok\n"
        f"{NAME}   js_files       30       <= 40          -10 (-25 %)   ok\n"
        "\n"
        "2 within budget · 0 over budget · 0 over budget, reported only · 0 not checked\n"
    )


def test_a_metric_over_budget_fails_naming_it_its_value_and_its_limit(
    tmp_path: Path,
):
    limits = {NAME: {"js_gzip": {"max": 240_000, "measured": 230_000}}}
    result = _check(tmp_path, _doc(), limits)
    assert result.exit_code == 2, result.output
    assert result.output == (
        "benchmark                metric     value      budget                delta   verdict\n"
        f"{NAME}   js_gzip   250000   <= 240000   +10,000 B (+4.2 %)   over budget\n"
        "\n"
        f"{NAME} js_gzip is 250,000 B, over its limit of 240,000 B\n"
        "0 within budget · 1 over budget · 0 over budget, reported only · 0 not checked\n"
        "to accept a new value, change its budget in budgets.json in the same pull request\n"
    )


def test_a_reported_budget_never_fails(tmp_path: Path):
    limits = {
        AUDIT: {
            "simulate_lcp": {"max": 1.5, "measured": 1.2, "enforce": False},
            "simulate_score": {"min": 0.95, "measured": 1, "enforce": False},
        }
    }
    doc = make_doc([_audit(lcp=[1.4, 2.0, 1.8], score=[0.9, 0.97, 0.92])])
    result = _check(tmp_path, doc, limits)
    assert result.exit_code == 0, result.output
    # A noisy metric is checked at its median.
    assert result.output.splitlines()[1:] == [
        (
            f"{AUDIT}   simulate_lcp     1.800   <= 1.500   +0.300 s (+20 %)"
            "   over budget (reported)"
        ),
        (
            f"{AUDIT}   simulate_score   0.920   >= 0.950    -0.030 (-3.2 %)"
            "   under budget (reported)"
        ),
        "",
        f"reported, not enforced: {AUDIT} simulate_lcp is 1.800 s, over its limit of 1.500 s",
        f"reported, not enforced: {AUDIT} simulate_score is 0.920, under its limit of 0.950",
        "0 within budget · 0 over budget · 2 over budget, reported only · 0 not checked",
    ]


def test_an_enforced_minimum_fails_below_it(tmp_path: Path):
    limits = {AUDIT: {"simulate_score": {"min": 0.95, "measured": 1}}}
    result = _check(tmp_path, make_doc([_audit([1.0], [0.9])]), limits)
    assert result.exit_code == 2, result.output
    assert result.output.splitlines()[3] == (
        f"{AUDIT} simulate_score is 0.900, under its limit of 0.950"
    )


@pytest.mark.parametrize(
    ("doc", "limits", "row"),
    [
        (
            _doc(),
            {"size.export[app=other]": {"js_files": {"max": 40, "measured": 30}}},
            "size.export[app=other]   js_files       -    <= 40           error: not in the result",
        ),
        (
            _doc(),
            {NAME: {"node_modules": {"max": 1, "measured": 1}}},
            f"{NAME}   node_modules       -     <= 1           error: metric not in the result",
        ),
    ],
)
def test_a_missing_benchmark_or_metric_exits_1(
    tmp_path: Path, doc: ResultDoc, limits: dict[str, Any], row: str
):
    result = _check(tmp_path, doc, limits)
    assert result.exit_code == 1, result.output
    assert result.output.splitlines()[1:] == [
        row,
        "",
        "0 within budget · 0 over budget · 0 over budget, reported only · 1 not checked",
    ]


def test_a_failed_benchmark_prints_its_error_once(tmp_path: Path):
    error = "RuntimeError: reflex export exited with 1"
    result = _check(tmp_path, _doc(status="failed", error=error), LIMITS)
    assert result.exit_code == 1, result.output
    assert result.output.splitlines()[1:4] == [
        f"{NAME}   js_gzip        -   <= 260000           error: failed",
        f"✗ {NAME}: failed: {error}",
        f"{NAME}   js_files       -       <= 40           error: failed",
    ]


def test_an_unchecked_budget_wins_over_one_exceeded(tmp_path: Path):
    limits = {
        NAME: {
            "js_gzip": {"max": 1, "measured": 1},
            "node_modules": {"max": 1, "measured": 1},
        }
    }
    assert _check(tmp_path, _doc(), limits).exit_code == 1


def test_only_checks_the_instances_it_matches(tmp_path: Path):
    limits = {
        **LIMITS,
        AUDIT: {"simulate_lcp": {"max": 1.5, "measured": 1.2, "enforce": False}},
    }
    result = _check(tmp_path, _doc(), limits, "--only", "size.*")
    assert result.exit_code == 0, result.output
    assert [line.split()[0] for line in result.output.splitlines()[1:3]] == [NAME] * 2


def test_only_that_matches_nothing_is_a_usage_error(tmp_path: Path):
    result = _check(tmp_path, _doc(), LIMITS, "--only", "memory.*")
    assert result.exit_code == 1
    assert result.output.splitlines()[-1] == (
        "Error: --only memory.* matches no budget of budgets.json"
    )


def test_check_reads_exact_metrics_at_their_largest_sample():
    entry = make_entry(
        "size.export",
        {"js_files": (COUNT, [99, 30, 41])},
        params={"app": "blank"},
        warmup=1,
    )
    budget = budgets.Budget(limit=40, bound="max", measured=30)
    (row,) = budgets.check(make_doc([entry]), {NAME: {"js_files": budget}})
    assert row == budgets.BudgetRow(NAME, "js_files", budget, value=41, unit="1")
    assert row.exceeded
    assert row.failed


def test_load_reads_every_field(tmp_path: Path):
    path = tmp_path / "budgets.json"
    path.write_text(
        json.dumps({
            "schema": budgets.SCHEMA_ID,
            "budgets": {
                NAME: {
                    "js_gzip": {"max": 180000, "measured": 170812, "note": "step 1"}
                },
                AUDIT: {
                    "simulate_score": {"min": 0.9, "measured": 1, "enforce": False}
                },
            },
        })
    )
    assert budgets.load(path) == {
        NAME: {"js_gzip": budgets.Budget(180000, "max", 170812, True, "step 1")},
        AUDIT: {"simulate_score": budgets.Budget(0.9, "min", 1, False, None)},
    }


@pytest.mark.parametrize(
    ("budgets_doc", "message"),
    [
        (
            "not json",
            "{path} is not valid JSON: Expecting value: line 1 column 1 (char 0)",
        ),
        (
            {"schema": "other/1", "budgets": {}},
            "{path}: schema must be 'reflex-bench-budgets/2'",
        ),
        (
            {"schema": "reflex-bench-budgets/2"},
            "{path}: budgets must map instance names to objects of metric budgets",
        ),
        (
            {"schema": "reflex-bench-budgets/2", "budgets": {"x": 1}},
            "{path}: budgets must map instance names to objects of metric budgets",
        ),
        (
            {"schema": "reflex-bench-budgets/2", "budgets": {"x": {"m": 1}}},
            "{path}: budget x m must be an object",
        ),
        (
            {"schema": "reflex-bench-budgets/2", "budgets": {"x": {"m": {"max": 1}}}},
            "{path}: budget x m: max and measured must be numbers >= 0",
        ),
        (
            {
                "schema": "reflex-bench-budgets/2",
                "budgets": {"x": {"m": {"max": 1, "min": 0, "measured": 1}}},
            },
            "{path}: budget x m needs exactly one of max and min",
        ),
        (
            {
                "schema": "reflex-bench-budgets/2",
                "budgets": {"x": {"m": {"max": -1, "measured": 1}}},
            },
            "{path}: budget x m: max and measured must be numbers >= 0",
        ),
        (
            {
                "schema": "reflex-bench-budgets/2",
                "budgets": {"x": {"m": {"max": True, "measured": 1}}},
            },
            "{path}: budget x m: max and measured must be numbers >= 0",
        ),
        (
            {
                "schema": "reflex-bench-budgets/2",
                "budgets": {"x": {"m": {"max": 1, "measured": 1, "enforce": "no"}}},
            },
            "{path}: budget x m: enforce must be a boolean and note a string",
        ),
        (
            {
                "schema": "reflex-bench-budgets/2",
                "budgets": {"x": {"m": {"max": 1, "measured": 1, "limit": 2}}},
            },
            "{path}: budget x m has unknown keys ['limit']",
        ),
    ],
)
def test_invalid_budget_files(tmp_path: Path, budgets_doc: Any, message: str):
    path = tmp_path / "budgets.json"
    path.write_text(
        budgets_doc if isinstance(budgets_doc, str) else json.dumps(budgets_doc)
    )
    with pytest.raises(budgets.BudgetsError) as error:
        budgets.load(path)
    assert str(error.value) == message.format(path=path)


def test_an_invalid_result_exits_1(tmp_path: Path):
    (tmp_path / "budgets.json").write_text(
        json.dumps({"schema": budgets.SCHEMA_ID, "budgets": LIMITS})
    )
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    result = CliRunner().invoke(
        cli.cli,
        ["budgets", "check", str(bad), "--budgets", str(tmp_path / "budgets.json")],
    )
    assert result.exit_code == 1
    assert "is not a valid reflex-bench/1 document" in result.output


def test_the_repo_budgets_name_declared_metrics():
    loaded = budgets.load(budgets.DEFAULT_PATH)
    assert loaded
    instances = {item.name: item.benchmark for item in plan(list(discover().values()))}
    for name, limits in loaded.items():
        assert name in instances
        assert limits.keys() <= instances[name].metrics.keys()
        for metric, budget in limits.items():
            # A limit bounds a metric on the side it gets worse.
            direction = instances[name].metrics[metric].direction
            assert budget.bound == ("max" if direction == "lower" else "min"), metric
