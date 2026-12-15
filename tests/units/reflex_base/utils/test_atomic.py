"""Tests for atomic file replacement."""

from pathlib import Path

import pytest
from reflex_base.utils.atomic import atomic_write


def test_atomic_write_replaces_symlink_target(tmp_path: Path):
    """Writing through a symlink replaces its target and keeps the link."""
    target = tmp_path / "target.txt"
    target.write_text("old", encoding="utf-8")
    alias = tmp_path / "alias.txt"
    try:
        alias.symlink_to(target)
    except OSError as error:
        pytest.skip(f"symlinks unavailable: {error}")

    with atomic_write(alias) as file:
        file.write("new")

    assert alias.is_symlink()
    assert target.read_text(encoding="utf-8") == "new"
    assert list(tmp_path.glob(".*.tmp")) == []
