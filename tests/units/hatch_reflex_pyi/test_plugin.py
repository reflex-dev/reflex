"""Tests for hatch_reflex_pyi.plugin."""

from __future__ import annotations

import pathlib
import subprocess

import pytest
from hatch_reflex_pyi.plugin import ReflexPyiBuildHook
from hatchling.builders.wheel import WheelBuilder


def test_stubs_stay_in_place_while_another_build_regenerates_them(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A wheel built concurrently from the same checkout can collect them any time."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "pkg"\nversion = "1.0"\n'
    )
    package = tmp_path / "src" / "pkg"
    package.mkdir(parents=True)
    (package / "module.py").write_text("")
    (package / "module.pyi").write_text("old")
    (package / "removed.pyi").write_text("stale")
    other_build = package / "__pycache__" / "other-build"
    (other_build / "pkg").mkdir(parents=True)
    (other_build / "pkg" / "module.pyi").write_text("staged by another build")

    def generate(
        args: list[str], cwd: str, check: bool, env: dict[str, str]
    ) -> subprocess.CompletedProcess[str]:
        assert (package / "module.pyi").read_text() == "old"
        (pathlib.Path(cwd) / "pkg" / "module.pyi").write_text("new")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", generate)
    builder = WheelBuilder(str(tmp_path))
    hook = ReflexPyiBuildHook(
        str(tmp_path), {}, builder.config, builder.metadata, str(tmp_path), "wheel"
    )
    hook.initialize("standard", {})

    assert (package / "module.pyi").read_text() == "new"
    assert not (package / "removed.pyi").exists()
    assert list((package / "__pycache__").iterdir()) == [other_build]
