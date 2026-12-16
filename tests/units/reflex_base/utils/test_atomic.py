"""Tests for atomic file replacement."""

import os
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


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory permissions")
def test_atomic_write_requires_staging_by_default(tmp_path: Path):
    """Strict writers never truncate a target when staging is unavailable."""
    target = tmp_path / "reflex.json"
    target.write_bytes(b"old")
    tmp_path.chmod(0o555)
    try:
        if os.access(tmp_path, os.W_OK):
            pytest.skip("directory permissions are not enforced")
        with pytest.raises(PermissionError), atomic_write(target) as file:
            file.write("new")
        assert target.read_bytes() == b"old"
    finally:
        tmp_path.chmod(0o700)
