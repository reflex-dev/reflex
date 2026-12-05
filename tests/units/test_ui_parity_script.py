"""Tests for scripts/ui_parity.py, the one command of the rx.ui parity harness."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from ui_parity import allowlist, report, shards

from scripts import ui_parity

TESTS = "tests/integration/tests_playwright/test_ui_parity.py"


def test_pytest_command_runs_everything_in_one_engine_by_default():
    assert ui_parity.pytest_command([], ["chromium"], []) == [
        sys.executable,
        "-m",
        "pytest",
        TESTS,
        "-rs",
        "--browser",
        "chromium",
    ]


def test_pytest_command_selects_components_and_engines():
    assert ui_parity.pytest_command(
        ["box", "button"], ["chromium", "firefox", "webkit"], ["-x"]
    ) == [
        sys.executable,
        "-m",
        "pytest",
        TESTS,
        "-rs",
        "--browser",
        "chromium",
        "--browser",
        "firefox",
        "--browser",
        "webkit",
        "-k",
        "test_run_time or -box] or -box- or -button] or -button-",
        "-x",
    ]


def test_differences_prints_the_allowlist(capsys: pytest.CaptureFixture[str]):
    assert ui_parity.main(["differences"]) == 0
    assert capsys.readouterr().out == (
        allowlist.differences_markdown(allowlist.load()) + "\n"
    )


def test_fonts_reach_the_tests_through_the_environment(
    monkeypatch: pytest.MonkeyPatch,
):
    """``--fonts`` names the two families in the variable the tests read."""
    runs = []

    def run(command, *, cwd, env, check):
        runs.append((command, cwd, env.get("UI_PARITY_FONTS"), check))
        return subprocess.CompletedProcess(command, 3)

    monkeypatch.delenv("UI_PARITY_FONTS", raising=False)
    monkeypatch.setattr(ui_parity.subprocess, "run", run)
    assert ui_parity.main(["link", "--fonts", "DejaVu Sans", "Liberation Mono"]) == 3
    assert ui_parity.main(["link"]) == 3
    command = ui_parity.pytest_command(["link"], ["chromium"], [])
    assert runs == [
        (command, ui_parity.REPO_ROOT, "DejaVu Sans|Liberation Mono", False),
        (command, ui_parity.REPO_ROOT, None, False),
    ]


def _runs(monkeypatch: pytest.MonkeyPatch, code: int = 0) -> list[tuple]:
    """Record the pytest commands main runs instead of running them.

    Args:
        monkeypatch: The monkeypatch fixture.
        code: The exit code of each run.

    Returns:
        The command and the shard of each run.
    """
    runs = []

    def run(command, *, cwd, env, check):
        runs.append((command, env.get(shards.ENV)))
        return subprocess.CompletedProcess(command, code)

    monkeypatch.delenv(shards.ENV, raising=False)
    monkeypatch.setattr(ui_parity.subprocess, "run", run)
    return runs


def test_a_shard_reaches_the_tests_through_the_environment(
    monkeypatch: pytest.MonkeyPatch,
):
    runs = _runs(monkeypatch)
    assert ui_parity.main(["--shard", "2/3"]) == 0
    assert ui_parity.main([]) == 0
    command = ui_parity.pytest_command([], ["chromium"], [])
    assert runs == [(command, "2/3"), (command, None)]


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (
            ["box", "--shard", "1/3"],
            "--shard checks a shard of every component: name none",
        ),
        (
            ["--shard", "4/3"],
            "a shard is <index>/<count> with 1 <= index <= count, not '4/3'",
        ),
        (
            ["--save-seconds", "--shard", "1/3"],
            "--save-seconds records a run of every component in Chromium alone",
        ),
        (
            ["--save-seconds", "--all-engines"],
            "--save-seconds records a run of every component in Chromium alone",
        ),
    ],
)
def test_options_that_do_not_go_together(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    error: str,
):
    runs = _runs(monkeypatch)
    with pytest.raises(SystemExit) as exited:
        ui_parity.main(argv)
    assert exited.value.code == 2
    assert capsys.readouterr().err.splitlines()[-1] == f"ui_parity.py: error: {error}"
    assert runs == []


def test_save_seconds_records_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture
):
    runs = _runs(monkeypatch, code=1)
    report_dir = tmp_path / "report"
    report_dir.mkdir()
    (report_dir / report.TIMINGS).write_text(
        json.dumps({"seconds": {"build": 100.0, "chromium/box": 1.04}})
    )
    seconds = tmp_path / "seconds.json"
    monkeypatch.setattr(shards, "SECONDS", seconds)
    assert ui_parity.main(["--save-seconds", "--report", str(report_dir)]) == 1
    assert len(runs) == 1
    assert shards.load(seconds) == shards.Recorded(build=100.0, matrices={"box": 1.0})
    assert capsys.readouterr().out == f"recorded the seconds of the run in {seconds}\n"


def test_merge_runs_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture
):
    runs = _runs(monkeypatch)
    shard = tmp_path / "shard"
    shard.mkdir()
    out = tmp_path / "out"
    assert ui_parity.main(["--merge", str(shard), "--report", str(out)]) == 0
    assert runs == []
    assert capsys.readouterr().out == f"{out / report.INDEX}\n"
    assert json.loads((out / report.RESULTS).read_text()) == []
