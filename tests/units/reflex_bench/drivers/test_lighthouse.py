"""Tests for reflex_bench.drivers.lighthouse."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from reflex_bench.drivers import lighthouse


def _report(score: float | None, warnings: list[str] | None = None) -> dict[str, Any]:
    return {
        "categories": {"performance": {"score": score}},
        "audits": {
            "largest-contentful-paint": {"numericValue": 1254.5},
            "total-blocking-time": {"numericValue": 30.0},
            "cumulative-layout-shift": {"numericValue": 0.012},
            "first-contentful-paint": {"numericValue": 900.0},
        },
        "runWarnings": warnings or [],
    }


def test_read_takes_seconds_and_the_score():
    assert lighthouse.read(_report(0.98)) == {
        "score": 0.98,
        "lcp": 1.2545,
        "tbt": 0.03,
        "cls": 0.012,
        "fcp": 0.9,
    }


def test_a_report_without_a_score_fails_with_its_warnings():
    with pytest.raises(RuntimeError) as error:
        lighthouse.read(_report(None, ["The page did not paint", "Timed out"]))
    assert str(error.value) == (
        "Lighthouse gave no performance score: The page did not paint; Timed out"
    )


def test_command_prefers_the_variable_then_lighthouse_then_npx(
    monkeypatch: pytest.MonkeyPatch,
):
    found: set[str] = set()
    monkeypatch.setattr(lighthouse.shutil, "which", lambda name: name in found or None)
    monkeypatch.delenv(lighthouse.COMMAND_ENV, raising=False)
    with pytest.raises(FileNotFoundError) as error:
        lighthouse.command()
    assert str(error.value) == (
        "Lighthouse is unavailable: install `lighthouse`, Node's `npx`, or set"
        " REFLEX_LIGHTHOUSE_COMMAND"
    )
    found.add("npx")
    assert lighthouse.command() == ["npx", "--yes", "lighthouse@13.1.0"]
    found.add("lighthouse")
    assert lighthouse.command() == ["lighthouse"]
    monkeypatch.setenv(lighthouse.COMMAND_ENV, "node '/opt/my lh/cli.js'")
    assert lighthouse.command() == ["node", "/opt/my lh/cli.js"]


def test_run_audits_a_mobile_page(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    calls = []
    out = tmp_path / "report.json"

    def run(args, **kwargs):
        calls.append(args)
        out.write_text(json.dumps(_report(1.0)), encoding="utf-8")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(lighthouse.subprocess, "run", run)
    values = lighthouse.run(
        ["lighthouse"],
        "http://localhost:3000/",
        throttling="devtools",
        chrome="/bin/chrome",
        out=out,
        env={},
    )
    assert values == lighthouse.read(_report(1.0))
    assert calls == [
        [
            "lighthouse",
            "http://localhost:3000/",
            "--only-categories=performance",
            "--form-factor=mobile",
            "--throttling-method=devtools",
            "--output=json",
            f"--output-path={out}",
            "--chrome-path=/bin/chrome",
            "--chrome-flags=--headless=new --no-sandbox --disable-dev-shm-usage",
            "--quiet",
        ]
    ]


def test_a_failed_run_says_how_it_ended(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    output = "\n".join(f"line {n}" for n in range(30))
    monkeypatch.setattr(
        lighthouse.subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(args, 1, output, "boom\n"),
    )
    with pytest.raises(RuntimeError) as error:
        lighthouse.run(
            ["lighthouse"],
            "http://localhost:3000/",
            throttling="simulate",
            chrome="/bin/chrome",
            out=tmp_path / "report.json",
            env={},
        )
    tail = "\n".join(f"line {n}" for n in range(11, 30))
    assert str(error.value) == f"lighthouse exited with code 1:\n{tail}\nboom"
