"""Run the Lighthouse CLI against a page and read the numbers of its report.

The CLI is the one ``tests/integration/test_lighthouse.py`` runs:
``REFLEX_LIGHTHOUSE_COMMAND`` when set, else ``lighthouse`` on ``PATH``, else
``npx --yes lighthouse@13.1.0``. It drives Playwright's Chromium, or
``REFLEX_LIGHTHOUSE_CHROME_PATH``.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

PACKAGE = "lighthouse@13.1.0"
COMMAND_ENV = "REFLEX_LIGHTHOUSE_COMMAND"
CHROME_ENV = "REFLEX_LIGHTHOUSE_CHROME_PATH"
# A first npx run downloads the package.
PREPARE_TIMEOUT_S = 300.0
RUN_TIMEOUT_S = 300.0
CHROME_FLAGS = "--headless=new --no-sandbox --disable-dev-shm-usage"
# Lighthouse's own model of a slow 4G phone, or the same throttling applied to
# the browser while the page loads.
Throttling = Literal["simulate", "devtools"]
# The audits read from a report, in their units: milliseconds, or none for CLS.
AUDITS = {
    "lcp": "largest-contentful-paint",
    "tbt": "total-blocking-time",
    "cls": "cumulative-layout-shift",
    "fcp": "first-contentful-paint",
}


def command() -> list[str]:
    """Resolve the Lighthouse command.

    Returns:
        The command prefix.

    Raises:
        FileNotFoundError: When neither the variable, ``lighthouse`` nor ``npx``
            is there.
    """
    if configured := os.environ.get(COMMAND_ENV):
        return shlex.split(configured)
    if shutil.which("lighthouse"):
        return ["lighthouse"]
    if shutil.which("npx"):
        return ["npx", "--yes", PACKAGE]
    msg = f"Lighthouse is unavailable: install `lighthouse`, Node's `npx`, or set {COMMAND_ENV}"
    raise FileNotFoundError(msg)


def chrome_path() -> str:
    """Find the Chromium that Lighthouse drives.

    Returns:
        ``REFLEX_LIGHTHOUSE_CHROME_PATH``, else Playwright's Chromium, else its
        headless shell (CI installs the shell alone).

    Raises:
        FileNotFoundError: When there is none.
    """
    if configured := os.environ.get(CHROME_ENV):
        return configured
    # Imported here: `reflex-bench list` imports every suite.
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = Path(playwright.chromium.executable_path)
    if browser.is_file():
        return str(browser)
    # <browsers>/chromium-<n>/chrome-linux/chrome: the shell sits beside it.
    for shell in sorted(
        browser.parents[2].glob("chromium_headless_shell-*/*/chrome-headless-shell*"),
        reverse=True,
    ):
        if shell.is_file():
            return str(shell)
    msg = f"no Chromium for Lighthouse at {browser}: run `playwright install chromium`, or set {CHROME_ENV}"
    raise FileNotFoundError(msg)


def prepare(prefix: list[str], env: Mapping[str, str]) -> None:
    """Have the command ready, so no run times a download.

    Args:
        prefix: The command prefix.
        env: The environment.
    """
    subprocess.run(
        [*prefix, "--version"],
        check=True,
        capture_output=True,
        env=dict(env),
        timeout=PREPARE_TIMEOUT_S,
    )


def read(report: Mapping[str, Any]) -> dict[str, float]:
    """Read the numbers of a report.

    Args:
        report: A Lighthouse JSON report.

    Returns:
        ``score`` (0 to 1), ``lcp``, ``tbt`` and ``fcp`` in seconds, and ``cls``.

    Raises:
        RuntimeError: When the report has no performance score, as when the
            page did not load.
    """
    score = report["categories"]["performance"]["score"]
    if score is None:
        warnings = "; ".join(report.get("runWarnings", [])) or "no warning"
        msg = f"Lighthouse gave no performance score: {warnings}"
        raise RuntimeError(msg)
    values = {"score": float(score)}
    for name, audit in AUDITS.items():
        value = float(report["audits"][audit]["numericValue"])
        values[name] = value if name == "cls" else value / 1000
    return values


def run(
    prefix: list[str],
    url: str,
    *,
    throttling: Throttling,
    chrome: str,
    out: Path,
    env: Mapping[str, str],
) -> dict[str, float]:
    """Audit the performance of a page on a mobile device.

    Args:
        prefix: The command prefix.
        url: The page.
        throttling: ``simulate`` or ``devtools``.
        chrome: The browser.
        out: Where the JSON report goes.
        env: The environment.

    Returns:
        The numbers of :func:`read`.

    Raises:
        RuntimeError: When Lighthouse fails, with the end of its output.
    """
    args = [
        *prefix,
        url,
        "--only-categories=performance",
        "--form-factor=mobile",
        f"--throttling-method={throttling}",
        "--output=json",
        f"--output-path={out}",
        f"--chrome-path={chrome}",
        f"--chrome-flags={CHROME_FLAGS}",
        "--quiet",
    ]
    done = subprocess.run(
        args,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=dict(env),
        timeout=RUN_TIMEOUT_S,
        check=False,
    )
    if done.returncode != 0:
        lines = [*done.stdout.splitlines(), *done.stderr.splitlines()]
        tail = "\n".join(lines[-20:])
        msg = f"lighthouse exited with code {done.returncode}:\n{tail}"
        raise RuntimeError(msg)
    return read(json.loads(out.read_text(encoding="utf-8")))
