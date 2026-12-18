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
    assert report == (
        "## CodSpeed simulation on the same runner\n"
        "2 compared, 1 base only, 1 head only.\n"
        "\n"
        "Executed instructions in named Callgrind dumps. Lower is better. "
        "These counts exclude unnamed subprocess work and do not estimate elapsed time.\n"
        "\n"
        "| Benchmark | Base | Head | Change |\n"
        "| --- | ---: | ---: | ---: |\n"
        "| <code>a</code> | 100 | 120 | +20.00% |\n"
        "| <code>b</code> | 100 | 90 | -10.00% |"
    )
    with pytest.raises(ValueError) as error:
        compare({"a": 1}, {"b": 2})
    assert str(error.value) == "No matching CodSpeed benchmark profiles found"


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
