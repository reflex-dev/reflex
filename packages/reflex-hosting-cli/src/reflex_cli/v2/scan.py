"""The `reflex cloud scan` command: a Reflex-aware security review."""

from __future__ import annotations

import dataclasses
import io
import logging
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import click

from reflex_cli import constants
from reflex_cli.utils import console, log
from reflex_cli.utils.output import interactive_option, json_option, print_json

logger = logging.getLogger(__name__)

_DATABASE_FILE_SUFFIXES = tuple(
    f"{extension}{sidecar}"
    for extension in (".db", ".sqlite", ".sqlite3")
    for sidecar in ("", "-wal", "-shm", "-journal")
)


def _is_database_file(filename: str) -> bool:
    """Check whether a filename is a SQLite database or sidecar.

    Args:
        filename: The filename to check.

    Returns:
        Whether the filename has a database or sidecar suffix.
    """
    return filename.lower().endswith(_DATABASE_FILE_SUFFIXES)


# Directory names whose contents are dependencies or build artifacts, never
# app source, so the upload stays small instead of shipping bytes the reviewer
# will discard. Hidden directories such as .git, .venv and .web are skipped by
# the dotfile rule in _zip_app_source.
_SKIP_DIRS = frozenset({
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "venv",
})

# The reviewer skips files larger than this, so there is no point uploading
# them. Matches the server's per-file cap.
_MAX_FILE_BYTES = 1_000_000
# The submission endpoint rejects archives above this size.
_MAX_ZIP_BYTES = 50 * 1024 * 1024

_POLL_INTERVAL_SECONDS = 3.0
_POLL_TIMEOUT_SECONDS = 600.0

# Severities ordered from most to least serious, for sorting and gating.
_SEVERITY_ORDER = ("critical", "high", "medium", "low")
_SEVERITY_RANK = {severity: rank for rank, severity in enumerate(_SEVERITY_ORDER)}
# Rich styles for the severity badge — a bold, padded, reverse-video label so
# findings stand out at a glance.
_SEVERITY_STYLE = {
    "critical": "bold white on red",
    "high": "bold red",
    "medium": "bold yellow",
    "low": "bold cyan",
}


def _zip_app_source(directory: Path) -> bytes:
    """Zip the app source under ``directory`` for security review.

    Args:
        directory: The app root to scan.

    Returns:
        The zipped source as bytes.

    Raises:
        Exit: If no reviewable files are found or the archive is too large.

    """
    buffer = io.BytesIO()
    file_count = 0
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for root, dirs, files in os.walk(directory):
            # Prune skip and hidden dirs in place so os.walk never descends into
            # them — node_modules/.web alone hold tens of thousands of files.
            dirs[:] = [
                name
                for name in dirs
                if name not in _SKIP_DIRS and not name.startswith(".")
            ]
            root_path = Path(root)
            for name in files:
                # Hidden files such as .env hold secrets, and SQLite database
                # files hold app data; build._zip skips both too.
                if name.startswith(".") or _is_database_file(name):
                    continue
                path = root_path / name
                if not path.is_file():
                    continue
                if path.stat().st_size > _MAX_FILE_BYTES:
                    continue
                archive.write(path, path.relative_to(directory).as_posix())
                file_count += 1

    if not file_count:
        logger.error(f"No reviewable source files found in {directory}.")
        raise click.exceptions.Exit(1)

    data = buffer.getvalue()
    if len(data) > _MAX_ZIP_BYTES:
        logger.error(
            f"Project source is too large to scan (over {_MAX_ZIP_BYTES // (1024 * 1024)} MB). "
            "Remove large files or move them into an ignored directory."
        )
        raise click.exceptions.Exit(1)
    return data


def _print_violations(result: dict[str, Any]) -> None:
    """Render a security review result to the console.

    Args:
        result: The ``SecurityReviewResult`` payload from the server.

    """
    from rich.markup import escape

    # Disable Rich's auto-highlighter throughout so only the explicit styles
    # below apply — otherwise it recolours line numbers, paths and punctuation.
    violations = result.get("violations", [])
    summary = result.get("summary")
    if summary:
        console.print(f"[bold]Summary:[/bold] {escape(summary)}", highlight=False)

    if not violations:
        logger.log(log.SUCCESS, "No issues found.")
        return

    console.rule("[bold]Security review findings[/bold]")
    for violation in sorted(
        violations,
        key=lambda item: _SEVERITY_RANK.get(
            item.get("severity", "low"), len(_SEVERITY_ORDER)
        ),
    ):
        severity = violation.get("severity", "low")
        style = _SEVERITY_STYLE.get(severity, "bold")
        location = violation.get("file_path", "?")
        if violation.get("line") is not None:
            location = f"{location}:{violation['line']}"
        console.print(
            f"[{style}] {escape(severity.upper())} [/] "
            f"[bold cyan]{escape(violation.get('rule_id', ''))}[/bold cyan] "
            f"[dim]({escape(violation.get('category', ''))})[/dim]  "
            f"[dim underline]{escape(location)}[/dim underline]",
            highlight=False,
        )
        console.print(f"  {escape(violation.get('message', ''))}", highlight=False)
        if recommendation := violation.get("recommendation"):
            console.print(
                f"  [green]Fix:[/green] {escape(recommendation)}", highlight=False
            )
        console.print("")

    # Colour the tally by the worst severity present (there is at least one).
    worst = min(
        _SEVERITY_RANK.get(v.get("severity", "low"), len(_SEVERITY_ORDER) - 1)
        for v in violations
    )
    count_style = _SEVERITY_STYLE[_SEVERITY_ORDER[worst]]
    console.print(
        f"[{count_style}] Found {len(violations)} issue(s). [/]", highlight=False
    )


@click.command(name="scan")
@click.argument(
    "directory",
    required=False,
    default=".",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
)
@click.option("--token", help="The authentication token.")
@click.option(
    "--fail-on",
    type=click.Choice([*_SEVERITY_ORDER, "none"]),
    default="low",
    help="Exit non-zero if a violation at or above this severity is found. "
    "Use 'none' to always exit 0.",
)
@click.option(
    "--loglevel",
    type=click.Choice([level.value for level in constants.LogLevel]),
    default=constants.LogLevel.INFO.value,
    help="The log level to use.",
)
@json_option
@interactive_option
def scan_command(
    directory: Path,
    token: str | None,
    fail_on: str,
    loglevel: str,
    as_json: bool,
    interactive: bool,
):
    """Run a Reflex-aware security review over your app source.

    Uploads the app source under DIRECTORY (the current directory by default)
    and reports security and logic flaws specific to Reflex apps.
    """
    from reflex_build_sdk import SecurityReviewFailedError, SecurityReviewTimeoutError

    from reflex_cli.utils import hosting

    console.set_log_level(loglevel)

    with hosting.reporting_api_errors():
        authenticated_client = hosting.get_authenticated_client(
            token=token, interactive=interactive
        )

        zip_bytes = _zip_app_source(directory)

        with tempfile.TemporaryDirectory() as workdir:
            # The review is uploaded from a file, streamed rather than held in
            # memory a second time beside the archive it was zipped into.
            archive = Path(workdir) / "source.zip"
            archive.write_bytes(zip_bytes)
            with console.status("Uploading app source..."):
                job_id = authenticated_client.api.security_reviews.submit(archive)

        try:
            with console.status("Scanning..."):
                review = authenticated_client.api.security_reviews.wait(
                    job_id,
                    timeout=_POLL_TIMEOUT_SECONDS,
                    poll_interval=_POLL_INTERVAL_SECONDS,
                )
        except SecurityReviewTimeoutError as err:
            logger.error("Security review timed out. Try again later.")
            raise click.exceptions.Exit(1) from err
        except SecurityReviewFailedError as err:
            logger.error(str(err))
            raise click.exceptions.Exit(1) from err

    result = dataclasses.asdict(review)

    if as_json:
        print_json(result)
    else:
        _print_violations(result)

    if fail_on != "none":
        threshold = _SEVERITY_RANK[fail_on]
        if any(
            _SEVERITY_RANK.get(violation.get("severity", "low"), len(_SEVERITY_ORDER))
            <= threshold
            for violation in result.get("violations", [])
        ):
            raise click.exceptions.Exit(1)
