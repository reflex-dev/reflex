import sys
from pathlib import Path

import pytest

from reflex.utils.misc import get_module_path


@pytest.fixture
def sys_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(sys, "path", [str(tmp_path)])
    return tmp_path


def test_get_module_path_module_and_package(sys_path: Path):
    (sys_path / "app").mkdir()
    (sys_path / "app" / "__init__.py").touch()
    (sys_path / "app" / "app.py").touch()

    assert get_module_path("app") == sys_path / "app" / "__init__.py"
    assert get_module_path("app.app") == sys_path / "app" / "app.py"
    assert get_module_path("missing") is None
    assert get_module_path("app.missing") is None


def test_get_module_path_package_shadows_module(sys_path: Path):
    (sys_path / "app.py").touch()
    (sys_path / "app").mkdir()
    (sys_path / "app" / "__init__.py").touch()
    (sys_path / "app" / "app.py").touch()

    assert get_module_path("app") == sys_path / "app" / "__init__.py"
    assert get_module_path("app.app") == sys_path / "app" / "app.py"


def test_get_module_path_module_shadows_namespace_dir(sys_path: Path):
    (sys_path / "app.py").touch()
    (sys_path / "app").mkdir()

    assert get_module_path("app") == sys_path / "app.py"
