"""Explicit JavaScript handles leave Python imports alone."""

import importlib
import sys
from pathlib import Path

import pytest
from reflex_base.js.modules import _app_modules, _JsFunction, _ScriptModule
from reflex_base.utils.exceptions import ReflexRuntimeError

import reflex as rx


def test_module_does_not_claim_python_imports(app_package: Path):
    """Registering a script leaves Python imports and sys.modules untouched.

    Args:
        app_package: Temporary app package.
    """
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("js_app.party")
    party = rx.js.module("party.js")
    assert party.celebrate == _JsFunction("js_app.party", "celebrate")
    assert "js_app.party" not in sys.modules
    (app_package / "party.py").write_text("value = 42")
    # The failed import cached the directory's listing, which a file written
    # within the same mtime tick does not invalidate.
    importlib.invalidate_caches()
    assert importlib.import_module("js_app.party").value == 42
    assert rx.js.module("party.js").go == _JsFunction("js_app.party", "go")
    assert _app_modules() == {
        "js_app.party": _ScriptModule(
            app_package.resolve() / "party.js", {"go", "celebrate"}
        )
    }


@pytest.mark.parametrize("file", ["typed.ts", "counter.tsx", "widget.jsx", "party.js"])
def test_nested_module(app_package: Path, file: str):
    """A nested file is relative to the app package.

    Args:
        app_package: Temporary app package.
        file: The script file name.
    """
    folder = app_package / "scripts"
    folder.mkdir()
    (app_package / file).rename(folder / file)
    assert rx.js.module(f"scripts/{file}").run == _JsFunction(
        f"js_app.scripts.{Path(file).stem}", "run"
    )


@pytest.mark.parametrize(
    "path", ["../js_vendor/widget.js", "missing.js", "__init__.py"]
)
def test_invalid_module(app_package: Path, path: str):
    """Reject missing files, unsupported formats and paths outside the app.

    Args:
        app_package: Temporary app package.
        path: The invalid file.
    """
    with pytest.raises(ReflexRuntimeError) as error:
        rx.js.module(path)
    assert (
        str(error.value)
        == f"Expected a .js, .ts, .jsx or .tsx file inside {app_package.resolve()}, got {path!r}."
    )
    assert _app_modules() == {}


def test_conflicting_files(app_package: Path):
    """Two files cannot claim the same frontend identifier.

    Args:
        app_package: Temporary app package.
    """
    (app_package / "party.ts").touch()
    rx.js.module("party.js")
    with pytest.raises(ReflexRuntimeError) as error:
        rx.js.module("party.ts")
    assert str(error.value) == (
        f"JavaScript module js_app.party already refers to {app_package.resolve() / 'party.js'}."
    )
