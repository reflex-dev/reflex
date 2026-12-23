"""Helpers shared by the reflex_i18n tests."""

import logging
from pathlib import Path

import pytest


def logged_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The warnings logged so far.

    Args:
        caplog: The log capture.

    Returns:
        Their messages.
    """
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


def write_po(
    catalog_dir: Path,
    locale: str,
    body: str = "",
    *,
    plural: str | None = "(n != 1)",
    header_lines: str = "",
) -> Path:
    """Write a ``.po`` file.

    Args:
        catalog_dir: The catalog directory, created if missing.
        locale: The file's locale.
        body: The messages after the header.
        plural: The expression of a two-form ``Plural-Forms`` header, or None
            for a header without one.
        header_lines: Further header lines.

    Returns:
        The written file.
    """
    catalog_dir.mkdir(parents=True, exist_ok=True)
    plural_line = (
        "" if plural is None else f'"Plural-Forms: nplurals=2; plural={plural};\\n"\n'
    )
    path = catalog_dir / f"{locale}.po"
    path.write_text(
        'msgid ""\nmsgstr ""\n'
        '"Content-Type: text/plain; charset=UTF-8\\n"\n'
        f"{plural_line}{header_lines}\n{body}",
        encoding="utf-8",
    )
    return path
