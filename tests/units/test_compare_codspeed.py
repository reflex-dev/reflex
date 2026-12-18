"""Tests for the same-runner CodSpeed report."""

from pathlib import Path

import pytest
import yaml

from scripts.compare_codspeed import compare, instructions


def test_combined_profile(tmp_path: Path):
    """Read Ir totals only for named benchmark dumps."""
    (tmp_path / "123.out").write_text(
        "desc: Trigger: Client Request: Metadata: pytest-codspeed 5.1.0\n"
        "events: Ir Dr\ntotals: 0\n"
        "desc: Trigger: Client Request: tests/benchmarks/a.py::test_a\n"
        "events: Ir Dr\nsummary: 0\ntotals: 100 20\n"
        "desc: Trigger: Client Request: tests/benchmarks/a.py::test_b\n"
        "events: Ir Dr\ntotals: 80 10\n"
        "desc: Trigger: Program termination\nevents: Ir Dr\ntotals: 1 0\n"
    )
    assert instructions(tmp_path) == {"a.py::test_a": 100, "a.py::test_b": 80}


def test_comparison():
    """Report increases, decreases and changes to coverage separately."""
    report = compare({"a": 100, "b": 100, "c": 50}, {"b": 90, "a": 120, "d": 90})
    assert "+20.00%" in report
    assert "-10.00%" in report
    assert "1 base only" in report
    assert "1 head only" in report
    with pytest.raises(ValueError, match="No matching"):
        compare({"a": 1}, {"b": 2})


def test_pr_simulations_share_one_job():
    """Run identical simulations in sequence and keep historical uploads off PRs."""
    workflow = Path(__file__).parents[2] / ".github/workflows/performance.yml"
    steps = yaml.safe_load(workflow.read_text())["jobs"]["benchmarks"]["steps"]
    base, head = (
        step for step in steps if step.get("uses", "").startswith("CodSpeedHQ/action@")
    )
    assert base["if"] == "github.event_name == 'pull_request'"
    assert base["env"]["CODSPEED_SKIP_UPLOAD"] == "true"
    assert (
        head["env"]["CODSPEED_SKIP_UPLOAD"]
        == "${{ github.event_name == 'pull_request' }}"
    )
    assert base["with"] == head["with"]
    assert [
        step["with"]["ref"]
        for step in steps
        if step.get("uses", "").startswith("actions/checkout@")
    ] == [
        "${{ github.event.pull_request.base.sha || github.sha }}",
        "${{ github.event.pull_request.head.sha }}",
    ]
