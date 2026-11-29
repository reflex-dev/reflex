"""Run the rx.ui parity harness: one command for the look and the behaviour.

    uv run python scripts/ui_parity.py box            one component, in Chromium
    uv run python scripts/ui_parity.py                every component, in Chromium
    uv run python scripts/ui_parity.py --all-engines  and in Firefox and WebKit
    uv run python scripts/ui_parity.py differences    the intended differences, as markdown
    uv run python scripts/ui_parity.py --fonts "Liberation Sans" "Liberation Mono"
                                                      the look in other fonts than the theme's
    uv run python scripts/ui_parity.py --shard 2/3    one of three shards, as a CI job runs it
    uv run python scripts/ui_parity.py --save-seconds every component, then record the
                                                      seconds the shards are balanced by
    uv run python scripts/ui_parity.py --merge A B C --report OUT
                                                      one report from the shards' reports

The checks are the tests of tests/integration/tests_playwright/test_ui_parity.py;
this builds the pytest command for them.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parents[1]
PARITY = REPO_ROOT / "packages" / "reflex-components-ui" / "parity"
DEFAULT_REPORT = PARITY / "report"
TESTS = "tests/integration/tests_playwright/test_ui_parity.py"
ENGINES = ("chromium", "firefox", "webkit")
DIFFERENCES = "differences"


def pytest_command(
    components: list[str], engines: list[str], extra: list[str]
) -> list[str]:
    """Build the pytest command of a run.

    Args:
        components: The components to check: every one when empty.
        engines: The browser engines to run in.
        extra: Arguments passed on to pytest.

    Returns:
        The command.
    """
    command = [sys.executable, "-m", "pytest", TESTS, "-rs"]
    for engine in engines:
        command += ["--browser", engine]
    if components:
        # A test id holds its component after the engine: "chromium-box]" for
        # a matrix, "chromium-box-rx.ui-..." for a step. The run time is
        # recorded whatever ran, and is named first: an expression that starts
        # with "-center" would be read as the option "-c".
        selected = [f"-{name}] or -{name}-" for name in components]
        command += ["-k", " or ".join(["test_run_time", *selected])]
    return command + extra


def main(argv: list[str] | None = None) -> int:
    """Run the harness, print the intended differences, or merge shards' reports.

    Args:
        argv: The command line, without the program name.

    Returns:
        The exit code: that of pytest, or 0 when nothing ran.
    """
    parser = argparse.ArgumentParser(
        prog=Path(__file__).name, description=(__doc__ or "").partition("\n")[0]
    )
    parser.add_argument(
        "components",
        nargs="*",
        help=f'components to check (default: all), or "{DIFFERENCES}"',
    )
    parser.add_argument(
        "--engine",
        action="append",
        choices=ENGINES,
        help="a browser engine to run in; may be repeated (default: chromium)",
    )
    parser.add_argument(
        "--all-engines", action="store_true", help="run in every browser engine"
    )
    parser.add_argument(
        "--report",
        type=Path,
        help=f"where the report goes (default: {DEFAULT_REPORT})",
    )
    parser.add_argument(
        "--fonts",
        nargs=2,
        metavar=("TEXT", "CODE"),
        help="installed font families both systems render text and code in",
    )
    parser.add_argument(
        "--shard",
        metavar="INDEX/COUNT",
        help="check one shard of the components, e.g. 2/3 (default: all of them)",
    )
    parser.add_argument(
        "--save-seconds",
        action="store_true",
        help="after a run of every component in Chromium, record its seconds for the shards",
    )
    parser.add_argument(
        "--merge",
        nargs="+",
        type=Path,
        metavar="DIR",
        help="assemble the report from the reports of shards, and run nothing",
    )
    args, extra = parser.parse_known_args(argv)
    sys.path.insert(0, str(PARITY))
    from ui_parity import allowlist, report, shards

    report_dir = (args.report or DEFAULT_REPORT).resolve()
    if args.merge:
        print(report.merge(args.merge, report_dir))
        return 0
    if args.components == [DIFFERENCES]:
        print(allowlist.differences_markdown(allowlist.load()))
        return 0
    engines: list[str] = (
        list(ENGINES) if args.all_engines else args.engine or [ENGINES[0]]
    )
    if args.shard is not None:
        if args.components:
            parser.error("--shard checks a shard of every component: name none")
        try:
            shards.parse(args.shard)
        except ValueError as exc:
            parser.error(str(exc))
    if args.save_seconds and (args.components or args.shard or engines != ["chromium"]):
        parser.error(
            "--save-seconds records a run of every component in Chromium alone"
        )
    env = dict(os.environ)
    if args.report is not None:
        env["UI_PARITY_REPORT"] = str(report_dir)
    if args.fonts is not None:
        env["UI_PARITY_FONTS"] = "|".join(args.fonts)
    env.pop(shards.ENV, None)
    if args.shard is not None:
        env[shards.ENV] = args.shard
    code = subprocess.run(
        pytest_command(args.components, engines, extra),
        cwd=REPO_ROOT,
        env=env,
        check=False,
    ).returncode
    timings = report_dir / report.TIMINGS
    if args.save_seconds and timings.exists():
        seconds = json.loads(timings.read_text())["seconds"]
        print(
            f"recorded the seconds of the run in {shards.save(shards.from_timings(seconds))}"
        )
    return code


if __name__ == "__main__":
    sys.exit(main())
