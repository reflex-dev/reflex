import logging
import os
import sys
import typing
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, List, Literal, NoReturn  # noqa: UP035

import httpx2
import pytest
from packaging import version
from pytest_mock import MockerFixture
from reflex_base import constants
from reflex_base.event import EventHandler
from reflex_base.js.modules import _SCRIPTS_ATTR, _ScriptModule
from reflex_base.registry import RegistrationContext
from reflex_base.utils.exceptions import ReflexError, SystemPackageMissingError
from reflex_base.vars.base import Var

import reflex as rx
from reflex.environment import environment
from reflex.plugins import RadixThemesPlugin
from reflex.state import BaseState
from reflex.utils import exec as utils_exec
from reflex.utils import frontend_skeleton, js_runtimes, prerequisites, templates, types


class ExampleTestState(BaseState):
    """Test state class."""

    def test_event_handler(self):
        """Test event handler."""


def test_func():
    pass


@pytest.mark.parametrize(
    ("cls", "expected"),
    [
        (str, False),
        (int, False),
        (float, False),
        (bool, False),
        (List, True),  # noqa: UP006
        (list[int], True),
    ],
)
def test_is_generic_alias(cls: type, expected: bool):
    """Test checking if a class is a GenericAlias.

    Args:
        cls: The class to check.
        expected: Whether the class is a GenericAlias.
    """
    assert types.is_generic_alias(cls) == expected


@pytest.mark.parametrize(
    ("subclass", "superclass", "expected"),
    [
        *[
            (base_type, base_type, True)
            for base_type in [int, float, str, bool, list, dict]
        ],
        *[
            (one_type, another_type, False)
            for one_type in [int, float, str, list, dict]
            for another_type in [int, float, str, list, dict]
            if one_type != another_type
        ],
        (bool, int, True),
        (int, bool, False),
        (list, list, True),
        (list, list[str], True),  # this is wrong, but it's a limitation of the function
        (list[int], list, True),
        (list[int], list[str], False),
        (list[int], list[int], True),
        (list[int], list[float], False),
        (list[int], list[int | float], True),
        (list[int], list[float | str], False),
        (int | float, list[int | float], False),
        (int | float, int | float | str, True),
        (int | float, str | float, False),
        (dict[str, int], dict[str, int], True),
        (dict[str, bool], dict[str, int], True),
        (dict[str, int], dict[str, bool], False),
        (dict[str, Any], dict[str, str], False),
        (dict[str, str], dict[str, str], True),
        (dict[str, str], dict[str, Any], True),
        (dict[str, Any], dict[str, Any], True),
        (Mapping[str, int], dict[str, int], False),
        (Sequence[int], list[int], False),
        (Sequence[int] | list[int], list[int], False),
        (str, Literal["test", "value"], True),
        (str, Literal["test", "value", 2, 3], True),
        (int, Literal["test", "value"], False),
        (int, Literal["test", "value", 2, 3], True),
        (Literal["test", "value"], str, True),
        (Literal["test", "value", 2, 3], str, False),
        (Literal["test", "value"], int, False),
        (Literal["test", "value", 2, 3], int, False),
        *[
            (NoReturn, super_class, True)
            for super_class in [int, float, str, bool, list, dict, object, Any]
        ],
        *[
            (list[NoReturn], list[super_class], True)
            for super_class in [int, float, str, bool, list, dict, object, Any]
        ],
    ],
)
def test_typehint_issubclass(subclass, superclass, expected):
    assert types.typehint_issubclass(subclass, superclass) == expected


@pytest.mark.parametrize(
    ("subclass", "superclass", "expected"),
    [
        *[
            (base_type, base_type, True)
            for base_type in [int, float, str, bool, list, dict]
        ],
        *[
            (one_type, another_type, False)
            for one_type in [int, float, str, list, dict]
            for another_type in [int, float, str, list, dict]
            if one_type != another_type
        ],
        (bool, int, True),
        (int, bool, False),
        (list, list, True),
        (list, list[str], True),  # this is wrong, but it's a limitation of the function
        (list[int], list, True),
        (list[int], list[str], False),
        (list[int], list[int], True),
        (list[int], list[float], False),
        (list[int], list[int | float], True),
        (list[int], list[float | str], False),
        (int | float, list[int | float], False),
        (int | float, int | float | str, True),
        (int | float, str | float, False),
        (dict[str, int], dict[str, int], True),
        (dict[str, bool], dict[str, int], True),
        (dict[str, int], dict[str, bool], False),
        (dict[str, Any], dict[str, str], False),
        (dict[str, str], dict[str, str], True),
        (dict[str, str], dict[str, Any], True),
        (dict[str, Any], dict[str, Any], True),
        (Mapping[str, int], dict[str, int], True),
        (Sequence[int], list[int], True),
        (Sequence[int] | list[int], list[int], True),
        (str, Literal["test", "value"], True),
        (str, Literal["test", "value", 2, 3], True),
        (int, Literal["test", "value"], False),
        (int, Literal["test", "value", 2, 3], True),
        *[
            (NoReturn, super_class, True)
            for super_class in [int, float, str, bool, list, dict, object, Any]
        ],
        *[
            (list[NoReturn], list[super_class], True)
            for super_class in [int, float, str, bool, list, dict, object, Any]
        ],
    ],
)
def test_typehint_issubclass_mutable_as_immutable(subclass, superclass, expected):
    assert (
        types.typehint_issubclass(
            subclass, superclass, treat_mutable_superclasss_as_immutable=True
        )
        == expected
    )


def test_validate_none_bun_path(mocker: MockerFixture):
    """Test that an error is thrown when a bun path is not specified.

    Args:
        mocker: Pytest mocker object.
    """
    mocker.patch("reflex.utils.path_ops.get_bun_path", return_value=None)
    # with pytest.raises(click.exceptions.Exit):
    js_runtimes.validate_bun()


def test_validate_invalid_bun_path(mocker: MockerFixture):
    """Test that an error is thrown when a custom specified bun path is not valid
    or does not exist.

    Args:
        mocker: Pytest mocker object.
    """
    mock_path = mocker.Mock()
    mocker.patch("reflex.utils.path_ops.get_bun_path", return_value=mock_path)
    mocker.patch("reflex.utils.path_ops.samefile", return_value=False)
    mocker.patch("reflex.utils.js_runtimes.get_bun_version", return_value=None)

    with pytest.raises(SystemExit):
        js_runtimes.validate_bun()


def test_validate_bun_path_incompatible_version(mocker: MockerFixture):
    """Test that an error is thrown when the bun version does not meet minimum requirements.

    Args:
        mocker: Pytest mocker object.
    """
    mock_path = mocker.Mock()
    mock_path.samefile.return_value = False
    mocker.patch("reflex.utils.path_ops.get_bun_path", return_value=mock_path)
    mocker.patch("reflex.utils.path_ops.samefile", return_value=False)
    mocker.patch(
        "reflex.utils.js_runtimes.get_bun_version",
        return_value=version.parse("0.6.5"),
    )

    # This will just warn the user, not raise an error
    js_runtimes.validate_bun()


def test_remove_existing_bun_installation(mocker: MockerFixture):
    """Test that existing bun installation is removed.

    Args:
        mocker: Pytest mocker.
    """
    mocker.patch("reflex.utils.js_runtimes.Path.exists", return_value=True)
    rm = mocker.patch("reflex.utils.js_runtimes.path_ops.rm", mocker.Mock())

    js_runtimes.remove_existing_bun_installation()
    rm.assert_called_once()


@pytest.mark.parametrize(
    ("cls", "cls_check", "expected"),
    [
        (int, int, True),
        (int, float, False),
        (int, int | float, True),
        (float, int | float, True),
        (str, int | float, False),
        (list[int], list[int], True),
        (list[int], list[float], False),
        (int | float, int | float, True),
        (int | Var[int], Var[int], False),
        (int, Any, True),
        (Any, Any, True),
        (int | float, Any, True),
        (str, Literal["test", "value"] | int, True),
        (int, Literal["test", "value"] | int, True),
        (str, Literal["test", "value"], True),
        (int, Literal["test", "value"], False),
    ],
)
def test_issubclass(cls: type, cls_check: type, expected: bool):
    assert types.typehint_issubclass(cls, cls_check) == expected


@pytest.mark.parametrize("cls", [Literal["test", 1], Literal[1, "test"]])
def test_unsupported_literals(cls: type):
    with pytest.raises(TypeError):
        types.get_base_class(cls)


@pytest.mark.parametrize(
    ("app_name", "expected_config_name"),
    [
        ("appname", "AppnameConfig"),
        ("app_name", "AppnameConfig"),
        ("app-name", "AppnameConfig"),
        ("appname2.io", "AppnameioConfig"),
    ],
)
def test_create_config(app_name: str, expected_config_name: str, mocker: MockerFixture):
    """Test templates.rxconfig_template is formatted with correct app name and config class name.

    Args:
        app_name: App name.
        expected_config_name: Expected config name.
        mocker: Mocker object.
    """
    mocker.patch("pathlib.Path.write_text")
    tmpl_mock = mocker.patch("reflex.compiler.templates.rxconfig_template")
    templates.create_config(app_name)
    tmpl_mock.assert_called_with(app_name=app_name)


@pytest.fixture
def tmp_working_dir(tmp_path):
    """Create a temporary directory and chdir to it.

    After the test executes, chdir back to the original working directory.

    Args:
        tmp_path: pytest tmp_path fixture creates per-test temp dir

    Yields:
        subdirectory of tmp_path which is now the current working directory.
    """
    old_pwd = Path.cwd()
    working_dir = tmp_path / "working_dir"
    working_dir.mkdir()
    os.chdir(working_dir)
    yield working_dir
    os.chdir(old_pwd)


def test_create_config_e2e(tmp_working_dir):
    """Create a new config file, exec it, and make assertions about the config.

    Args:
        tmp_working_dir: a new directory that is the current working directory
            for the duration of the test.
    """
    app_name = "e2e"
    templates.create_config(app_name)
    eval_globals = {}
    exec((tmp_working_dir / constants.Config.FILE).read_text(), eval_globals)
    config = eval_globals["config"]
    assert config.app_name == app_name
    # The default template must declare RadixThemesPlugin explicitly. The blank
    # app renders Radix Themes components, so without an explicit plugin the
    # compiler falls back to implicit enablement and emits a deprecation warning
    # on the first `reflex run` of a freshly scaffolded app (issue #6483).
    assert any(isinstance(plugin, RadixThemesPlugin) for plugin in config.plugins)


def test_remote_template_download_timeout(mocker: MockerFixture, tmp_path: Path):
    """Allow a slow archive response while keeping connection failures fast.

    Args:
        mocker: Patches the download without contacting a template host.
        tmp_path: Temporary download directory.
    """
    url = "https://example.com/template.zip"
    mocker.patch.object(templates.tempfile, "mkdtemp", return_value=str(tmp_path))
    download = mocker.patch.object(
        templates.net, "get", side_effect=httpx2.ReadTimeout("timed out")
    )
    with pytest.raises(SystemExit) as error:
        templates.create_config_init_app_from_remote_template("example", url)
    assert error.value.code == 1
    download.assert_called_once_with(
        url, follow_redirects=True, timeout=httpx2.Timeout(5.0, read=30.0)
    )


def test_initialize_app_directory_keeps_existing_files(
    tmp_working_dir, tmp_path, caplog: pytest.LogCaptureFixture
):
    """A template is added beside what the directory already holds.

    Args:
        tmp_working_dir: a new directory that is the current working directory
            for the duration of the test.
        tmp_path: pytest tmp_path fixture, which holds the template.
        caplog: The log capture fixture.
    """
    template = tmp_path / "template"
    (template / "code").mkdir(parents=True)
    (template / "code" / "__init__.py").write_text("")
    (template / "code" / "tmpl.py").write_text("from tmpl import x\n")
    (template / "assets").mkdir()
    (template / "assets" / "favicon.ico").write_bytes(b"template icon")
    (template / "assets" / "new.png").write_bytes(b"new")
    (template / "README.md").write_text("template readme")
    (template / "requirements.txt").write_text("template requirements")

    (tmp_working_dir / "assets").mkdir()
    (tmp_working_dir / "assets" / "favicon.ico").write_bytes(b"my icon")
    (tmp_working_dir / "assets" / "logo.png").write_bytes(b"logo")
    (tmp_working_dir / "README.md").write_text("my readme")
    (tmp_working_dir / "code").mkdir()
    (tmp_working_dir / "code" / "notes.txt").write_text("notes")

    templates.initialize_app_directory(
        "shop",
        template_name="tmpl",
        template_code_dir_name="code",
        template_dir=template,
    )

    assert {p.name: p.read_bytes() for p in (tmp_working_dir / "assets").iterdir()} == {
        "favicon.ico": b"my icon",
        "logo.png": b"logo",
        "new.png": b"new",
    }
    assert (tmp_working_dir / "README.md").read_text() == "my readme"
    assert (tmp_working_dir / "requirements.txt").read_text() == "template requirements"
    assert sorted(
        r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
    ) == [
        "Kept the existing README.md; the template's copy was not written.",
        f"Kept the existing {Path('assets', 'favicon.ico')}; the template's copy was not written.",
    ]
    assert [p.name for p in (tmp_working_dir / "code").iterdir()] == ["notes.txt"]
    assert {p.name: p.read_text() for p in (tmp_working_dir / "shop").iterdir()} == {
        "__init__.py": "",
        "shop.py": "from shop import x\n",
    }


def test_initialize_app_directory_keeps_a_clashing_file_or_folder(
    tmp_working_dir, tmp_path, caplog: pytest.LogCaptureFixture
):
    """A file in a template folder's place, or the reverse, is kept and init finishes.

    Args:
        tmp_working_dir: a new directory that is the current working directory
            for the duration of the test.
        tmp_path: pytest tmp_path fixture, which holds the template.
        caplog: The log capture fixture.
    """
    template = tmp_path / "template"
    (template / "code").mkdir(parents=True)
    (template / "code" / "__init__.py").write_text("")
    (template / "code" / "tmpl.py").write_text("from tmpl import x\n")
    (template / "assets" / "icons").mkdir(parents=True)
    (template / "assets" / "icons" / "a.svg").write_text("template icon")
    (template / "assets" / "favicon.ico").write_text("template icon")
    (template / "docs").mkdir()
    (template / "docs" / "index.md").write_text("template docs")
    (template / "README.md").write_text("template readme")

    (tmp_working_dir / "assets").mkdir()
    (tmp_working_dir / "assets" / "icons").write_text("my file")
    (tmp_working_dir / "docs").write_text("my file")
    (tmp_working_dir / "README.md").mkdir()

    templates.initialize_app_directory(
        "shop",
        template_name="tmpl",
        template_code_dir_name="code",
        template_dir=template,
    )

    assert {p.name: p.read_text() for p in (tmp_working_dir / "assets").iterdir()} == {
        "icons": "my file",
        "favicon.ico": "template icon",
    }
    assert (tmp_working_dir / "docs").read_text() == "my file"
    assert list((tmp_working_dir / "README.md").iterdir()) == []
    assert sorted(
        r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
    ) == [
        "Kept the existing README.md; the template's copy was not written.",
        f"Kept the existing {Path('assets', 'icons')}; the template's copy was not written.",
        "Kept the existing docs; the template's copy was not written.",
    ]
    assert {p.name: p.read_text() for p in (tmp_working_dir / "shop").iterdir()} == {
        "__init__.py": "",
        "shop.py": "from shop import x\n",
    }


def test_initialize_app_directory_uses_the_template_lockfile(tmp_working_dir, tmp_path):
    """The template's lockfile replaces the one init wrote for the bare frontend.

    Args:
        tmp_working_dir: a new directory that is the current working directory
            for the duration of the test.
        tmp_path: pytest tmp_path fixture, which holds the template.
    """
    template = tmp_path / "template"
    (template / "code").mkdir(parents=True)
    (template / "code" / "tmpl.py").write_text("")
    (template / constants.Bun.ROOT_LOCKFILE_DIR).mkdir()
    (template / constants.Bun.ROOT_LOCKFILE_DIR / "package.json").write_text("template")
    (template / constants.Bun.ROOT_LOCKFILE_DIR / "bun.lock").write_text("template")
    (tmp_working_dir / constants.Bun.ROOT_LOCKFILE_DIR).mkdir()
    (tmp_working_dir / constants.Bun.ROOT_LOCKFILE_DIR / "package.json").write_text(
        "generated"
    )

    templates.initialize_app_directory(
        "shop",
        template_name="tmpl",
        template_code_dir_name="code",
        template_dir=template,
    )

    lockfile_dir = tmp_working_dir / constants.Bun.ROOT_LOCKFILE_DIR
    assert {p.name: p.read_text() for p in lockfile_dir.iterdir()} == {
        "package.json": "template",
        "bun.lock": "template",
    }


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("app_name", ["assets", "Assets", "readme"])
def test_initialize_app_directory_named_like_a_template_entry(
    tmp_working_dir, tmp_path, mocker: MockerFixture, app_name: str, reverse: bool
):
    """An app named like a template entry gets only its code there, in either order.

    Args:
        tmp_working_dir: a new directory that is the current working directory
            for the duration of the test.
        tmp_path: pytest tmp_path fixture, which holds the template.
        mocker: Mocker object.
        app_name: the app's name, which may match a template entry on this file system.
        reverse: whether the template's entries are listed in reverse order.
    """
    template = tmp_path / "template"
    (template / "code").mkdir(parents=True)
    (template / "code" / "__init__.py").write_text("")
    (template / "code" / "tmpl.py").write_text("from tmpl import x\n")
    (template / "assets").mkdir()
    (template / "assets" / "favicon.ico").write_bytes(b"\xa8 not text")
    (template / "README").write_text("template readme")

    iterdir = Path.iterdir

    def ordered_iterdir(self: Path):
        entries = list(iterdir(self))
        return iter(sorted(entries, reverse=reverse) if self == template else entries)

    mocker.patch.object(Path, "iterdir", ordered_iterdir)

    templates.initialize_app_directory(
        app_name,
        template_name="tmpl",
        template_code_dir_name="code",
        template_dir=template,
    )

    assert {p.name: p.read_text() for p in (tmp_working_dir / app_name).iterdir()} == {
        "__init__.py": "",
        f"{app_name}.py": f"from {app_name} import x\n",
    }


class DataFrame:
    """A Fake pandas DataFrame class."""


@pytest.mark.parametrize(
    ("class_type", "expected"),
    [
        (list, False),
        (int, False),
        (dict, False),
        (DataFrame, True),
        (typing.Any, False),
    ],
)
def test_is_dataframe(class_type, expected):
    """Test that a type name is DataFrame.

    Args:
        class_type: the class type.
        expected: whether type name is DataFrame
    """
    assert types.is_dataframe(class_type) == expected


@pytest.mark.parametrize("gitignore_exists", [True, False])
def test_initialize_non_existent_gitignore(
    tmp_path, mocker: MockerFixture, gitignore_exists
):
    """Test that the generated .gitignore_file file on reflex init contains the correct file
    names with correct formatting.

    Args:
        tmp_path: The root test path.
        mocker: The mock object.
        gitignore_exists: Whether a gitignore file exists in the root dir.
    """
    expected = constants.GitIgnore.DEFAULTS.copy()
    mocker.patch("reflex.constants.GitIgnore.FILE", tmp_path / ".gitignore")

    gitignore_file = tmp_path / ".gitignore"

    if gitignore_exists:
        gitignore_file.touch()
        gitignore_file.write_text(
            """*.db
        __pycache__/
        """
        )

    frontend_skeleton.initialize_gitignore(gitignore_file=gitignore_file)

    assert gitignore_file.exists()
    file_content = [
        line.strip() for line in gitignore_file.open().read().splitlines() if line
    ]
    assert set(file_content) - expected == set()


def test_initialize_agents_md_fetches_canonical(tmp_path, mocker):
    """Test that AGENTS.md is fetched and a CLAUDE.md bridge is created when absent."""
    agents_file = tmp_path / "AGENTS.md"
    claude_file = tmp_path / "CLAUDE.md"
    response = mocker.Mock()
    response.text = "# canonical agents"
    get = mocker.patch("reflex.utils.net.get", return_value=response)

    frontend_skeleton.initialize_agents_md(
        agents_file=agents_file, claude_file=claude_file, url="http://x/AGENTS.md"
    )

    get.assert_called_once_with("http://x/AGENTS.md", timeout=5)
    assert agents_file.read_text() == (
        f"{constants.AgentsMd.BEGIN_MARKER}\n"
        "# canonical agents\n"
        f"{constants.AgentsMd.END_MARKER}\n"
    )
    assert claude_file.read_text() == "@AGENTS.md\n"


def test_initialize_agents_md_prepends_to_unmanaged_existing(tmp_path, mocker):
    """Test that the managed section is prepended to an existing file without markers."""
    agents_file = tmp_path / "AGENTS.md"
    agents_file.write_text("custom content\n")
    response = mocker.Mock()
    response.text = "canonical content"
    mocker.patch("reflex.utils.net.get", return_value=response)

    frontend_skeleton.initialize_agents_md(
        agents_file=agents_file, claude_file=tmp_path / "CLAUDE.md"
    )

    assert agents_file.read_text() == (
        f"{constants.AgentsMd.BEGIN_MARKER}\n"
        "canonical content\n"
        f"{constants.AgentsMd.END_MARKER}\n\n"
        "custom content\n"
    )


@pytest.mark.parametrize(
    "malformed",
    [
        f"user notes\n{constants.AgentsMd.END_MARKER}\nstale\n{constants.AgentsMd.BEGIN_MARKER}\nmore notes\n",
        f"user notes\n{constants.AgentsMd.BEGIN_MARKER}\nunclosed\n",
        f"user notes\n{constants.AgentsMd.END_MARKER}\norphaned\n",
    ],
)
def test_initialize_agents_md_repairs_malformed_markers(tmp_path, mocker, malformed):
    """Test that out-of-order or unpaired markers are dropped and the section prepended.

    Args:
        tmp_path: pytest temporary directory fixture.
        mocker: pytest-mock fixture.
        malformed: An AGENTS.md body with an invalid marker arrangement.
    """
    agents_file = tmp_path / "AGENTS.md"
    agents_file.write_text(malformed)
    response = mocker.Mock()
    response.text = "canonical content"
    mocker.patch("reflex.utils.net.get", return_value=response)

    frontend_skeleton.initialize_agents_md(
        agents_file=agents_file, claude_file=tmp_path / "CLAUDE.md"
    )

    content = agents_file.read_text()
    managed = (
        f"{constants.AgentsMd.BEGIN_MARKER}\n"
        "canonical content\n"
        f"{constants.AgentsMd.END_MARKER}"
    )
    assert content.startswith(managed + "\n")
    rest = content.removeprefix(managed)
    assert constants.AgentsMd.BEGIN_MARKER not in rest
    assert constants.AgentsMd.END_MARKER not in rest
    assert "user notes" in rest


def test_initialize_agents_md_refreshes_managed_section(tmp_path, mocker):
    """Test that only the marked section is refreshed, preserving user content."""
    agents_file = tmp_path / "AGENTS.md"
    agents_file.write_text(
        "# my project notes\n\n"
        f"{constants.AgentsMd.BEGIN_MARKER}\n"
        "old canonical content\n"
        f"{constants.AgentsMd.END_MARKER}\n\n"
        "more user notes\n"
    )
    response = mocker.Mock()
    response.text = "new canonical content"
    mocker.patch("reflex.utils.net.get", return_value=response)

    frontend_skeleton.initialize_agents_md(
        agents_file=agents_file, claude_file=tmp_path / "CLAUDE.md"
    )

    assert agents_file.read_text() == (
        "# my project notes\n\n"
        f"{constants.AgentsMd.BEGIN_MARKER}\n"
        "new canonical content\n"
        f"{constants.AgentsMd.END_MARKER}\n\n"
        "more user notes\n"
    )


def test_initialize_agents_md_warns_on_fetch_failure(tmp_path, mocker, caplog):
    """Test that a failed fetch warns without writing AGENTS.md or the bridge."""
    import httpx2

    agents_file = tmp_path / "AGENTS.md"
    claude_file = tmp_path / "CLAUDE.md"
    mocker.patch("reflex.utils.net.get", side_effect=httpx2.ConnectError("boom"))

    frontend_skeleton.initialize_agents_md(
        agents_file=agents_file, claude_file=claude_file
    )

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert not agents_file.exists()
    assert not claude_file.exists()


def test_initialize_agents_md_skips_bridge_when_claude_imports_agents(tmp_path, mocker):
    """Test that a CLAUDE.md importing AGENTS.md is left untouched."""
    agents_file = tmp_path / "AGENTS.md"
    claude_file = tmp_path / "CLAUDE.md"
    claude_file.write_text("@AGENTS.md\n\n# my claude notes\n")
    response = mocker.Mock()
    response.text = "canonical content"
    mocker.patch("reflex.utils.net.get", return_value=response)

    frontend_skeleton.initialize_agents_md(
        agents_file=agents_file, claude_file=claude_file
    )

    assert claude_file.read_text() == "@AGENTS.md\n\n# my claude notes\n"
    assert "canonical content" in agents_file.read_text()


def test_initialize_agents_md_targets_claude_without_import(tmp_path, mocker):
    """Test that the managed section goes into a CLAUDE.md lacking the import."""
    agents_file = tmp_path / "AGENTS.md"
    claude_file = tmp_path / "CLAUDE.md"
    claude_file.write_text("# my claude notes\n")
    response = mocker.Mock()
    response.text = "canonical content"
    mocker.patch("reflex.utils.net.get", return_value=response)

    frontend_skeleton.initialize_agents_md(
        agents_file=agents_file, claude_file=claude_file
    )

    assert claude_file.read_text() == (
        f"{constants.AgentsMd.BEGIN_MARKER}\n"
        "canonical content\n"
        f"{constants.AgentsMd.END_MARKER}\n\n"
        "# my claude notes\n"
    )
    assert not agents_file.exists()


def test_initialize_agents_md_targets_both_when_agents_exists(tmp_path, mocker):
    """Test that both files are managed when CLAUDE.md lacks the import but AGENTS.md exists."""
    agents_file = tmp_path / "AGENTS.md"
    agents_file.write_text(
        f"{constants.AgentsMd.BEGIN_MARKER}\n"
        "old content\n"
        f"{constants.AgentsMd.END_MARKER}\n\n"
        "# agents notes\n"
    )
    claude_file = tmp_path / "CLAUDE.md"
    claude_file.write_text("# my claude notes\n")
    response = mocker.Mock()
    response.text = "canonical content"
    mocker.patch("reflex.utils.net.get", return_value=response)

    frontend_skeleton.initialize_agents_md(
        agents_file=agents_file, claude_file=claude_file
    )

    managed = (
        f"{constants.AgentsMd.BEGIN_MARKER}\n"
        "canonical content\n"
        f"{constants.AgentsMd.END_MARKER}"
    )
    assert agents_file.read_text() == f"{managed}\n\n# agents notes\n"
    assert claude_file.read_text() == f"{managed}\n\n# my claude notes\n"


def test_initialize_agents_md_handles_symlinked_claude(tmp_path, mocker):
    """Test that a CLAUDE.md symlinked to AGENTS.md is managed as one file."""
    agents_file = tmp_path / "AGENTS.md"
    agents_file.write_text("shared notes\n")
    claude_file = tmp_path / "CLAUDE.md"
    claude_file.symlink_to(agents_file)
    response = mocker.Mock()
    response.text = "canonical content"
    mocker.patch("reflex.utils.net.get", return_value=response)

    frontend_skeleton.initialize_agents_md(
        agents_file=agents_file, claude_file=claude_file
    )

    assert claude_file.is_symlink()
    assert agents_file.read_text() == (
        f"{constants.AgentsMd.BEGIN_MARKER}\n"
        "canonical content\n"
        f"{constants.AgentsMd.END_MARKER}\n\n"
        "shared notes\n"
    )
    assert claude_file.read_text() == agents_file.read_text()


def test_initialize_requirements_txt_skips_when_pyproject_exists(tmp_path):
    """Test that pyproject-based apps do not get a requirements.txt file."""
    pyproject_file = tmp_path / "pyproject.toml"
    pyproject_file.write_text('[project]\nname = "existing-app"\n')
    requirements_file = tmp_path / "requirements.txt"

    result = frontend_skeleton.initialize_requirements_txt(
        pyproject_file_path=pyproject_file,
        requirements_file_path=requirements_file,
    )

    assert not result
    assert not requirements_file.exists()


def test_initialize_requirements_txt_appends_reflex_to_existing_requirements(tmp_path):
    """Test that legacy requirements.txt projects keep working without pyproject.toml."""
    pyproject_file = tmp_path / "pyproject.toml"
    requirements_file = tmp_path / "requirements.txt"
    requirements_file.write_text("sqlmodel==0.0.37\n")

    result = frontend_skeleton.initialize_requirements_txt(
        pyproject_file_path=pyproject_file,
        requirements_file_path=requirements_file,
    )

    assert not result
    assert not pyproject_file.exists()
    assert requirements_file.read_text().endswith(
        f"\nreflex=={constants.Reflex.VERSION}"
    )


def test_initialize_requirements_txt_preserves_existing_requirements(tmp_path):
    """Test that existing requirements.txt projects do not get a second manifest."""
    pyproject_file = tmp_path / "pyproject.toml"
    requirements_file = tmp_path / "requirements.txt"
    requirements_text = f"reflex=={constants.Reflex.VERSION}\nredis==7.3.0\n"
    requirements_file.write_text(requirements_text)

    result = frontend_skeleton.initialize_requirements_txt(
        pyproject_file_path=pyproject_file,
        requirements_file_path=requirements_file,
    )

    assert not result
    assert requirements_file.read_text() == requirements_text
    assert not pyproject_file.exists()


def test_validate_app_name(tmp_path, mocker: MockerFixture):
    """Test that an error is raised if the app name is reflex or if the name is not according to python package naming conventions.

    Args:
        tmp_path: Test working dir.
        mocker: Pytest mocker object.
    """
    reflex = tmp_path / "reflex"
    reflex.mkdir()

    mocker.patch("os.getcwd", return_value=str(reflex))

    with pytest.raises(SystemExit):
        prerequisites.validate_app_name()

    with pytest.raises(SystemExit):
        prerequisites.validate_app_name(app_name="1_test")


def test_bun_install_without_unzip(mocker: MockerFixture):
    """Test that an error is thrown when installing bun with unzip not installed.

    Args:
        mocker: Pytest mocker object.
    """
    mocker.patch("reflex.utils.path_ops.which", return_value=None)
    mocker.patch("pathlib.Path.exists", return_value=False)
    mocker.patch("reflex.utils.prerequisites.constants.IS_WINDOWS", False)

    with pytest.raises(SystemPackageMissingError):
        js_runtimes.install_bun()


@pytest.mark.parametrize("bun_version", [constants.Bun.VERSION, "1.0.0"])
def test_bun_install_version(mocker: MockerFixture, bun_version):
    """Test that bun is downloaded when the host version(installed by reflex)
    different from the current version set in reflex.

    Args:
        mocker: Pytest mocker object.
        bun_version: the host bun version

    """
    mocker.patch("reflex.utils.prerequisites.constants.IS_WINDOWS", False)
    mocker.patch("pathlib.Path.exists", return_value=True)
    mocker.patch(
        "reflex.utils.js_runtimes.get_bun_version",
        return_value=version.parse(bun_version),
    )
    mocker.patch("reflex.utils.path_ops.which")
    mock = mocker.patch("reflex.utils.js_runtimes.download_and_run")

    js_runtimes.install_bun()
    if bun_version == constants.Bun.VERSION:
        mock.assert_not_called()
    else:
        mock.assert_called_once()


@pytest.mark.parametrize("is_windows", [True, False])
def test_create_reflex_dir(mocker: MockerFixture, is_windows):
    """Test that a reflex directory is created on initializing frontend
    dependencies.

    Args:
        mocker: Pytest mocker object.
        is_windows: Whether platform is windows.
    """
    mocker.patch("reflex.utils.prerequisites.constants.IS_WINDOWS", is_windows)
    mocker.patch("reflex.utils.processes.run_concurrently", mocker.Mock())
    mocker.patch(
        "reflex.utils.frontend_skeleton.initialize_web_directory", mocker.Mock()
    )
    mocker.patch("reflex.utils.processes.run_concurrently")
    mocker.patch("reflex.utils.js_runtimes.validate_bun")
    create_cmd = mocker.patch(
        "reflex.utils.prerequisites.path_ops.mkdir", mocker.Mock()
    )

    prerequisites.initialize_reflex_user_directory()

    assert create_cmd.called


def test_output_system_info(mocker: MockerFixture):
    """Make sure reflex does not crash dumping system info.

    Args:
        mocker: Pytest mocker object.

    This test makes no assertions about the output, other than it executes
    without crashing.
    """
    mocker.patch("reflex_base.utils.log._log_level", constants.LogLevel.DEBUG)
    utils_exec.output_system_info()


@pytest.mark.parametrize(
    "callable", [ExampleTestState.test_event_handler, test_func, lambda x: x]
)
def test_style_prop_with_event_handler_value(callable):
    """Test that a type error is thrown when a style prop has a
    callable as value.

    Args:
        callable: The callable function or event handler.

    """
    import reflex as rx

    style = {
        "color": (
            EventHandler(fn=callable)
            if type(callable) is not EventHandler
            else callable
        )
    }

    with pytest.raises(ReflexError):
        rx.box(style=style)


def test_is_prod_mode() -> None:
    """Test that the prod mode is correctly determined."""
    environment.REFLEX_ENV_MODE.set(constants.Env.PROD)
    assert utils_exec.is_prod_mode()
    environment.REFLEX_ENV_MODE.set(None)
    assert not utils_exec.is_prod_mode()


def test_preview_env_is_not_prod_mode() -> None:
    """Preview is a development mode, so is_prod_mode must stay False."""
    environment.REFLEX_ENV_MODE.set(constants.Env.PREVIEW)
    try:
        assert not utils_exec.is_prod_mode()
    finally:
        environment.REFLEX_ENV_MODE.set(None)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("dev", constants.Env.DEV),
        ("preview", constants.Env.PREVIEW),
        ("prod", constants.Env.PROD),
    ],
)
def test_env_enum_roundtrip(value: str, expected: constants.Env) -> None:
    """Each env string maps to the matching Env member (used by the run CLI)."""
    assert constants.Env(value) is expected


@pytest.mark.parametrize("minify", [True, False])
def test_vite_config_template_minify(minify: bool) -> None:
    """The vite config template emits the requested build.minify value."""
    from reflex.compiler import templates as compiler_templates

    config = compiler_templates.vite_config_template(
        base="/",
        hmr=True,
        force_full_reload=False,
        experimental_hmr=False,
        sourcemap=False,
        minify=minify,
    )
    expected = "true" if minify else "false"
    assert f"minify: {expected}," in config
    # CSS minification follows the JS minify flag.
    assert f"cssMinify: {expected}," in config


def test_vite_config_template_valid_rolldown_options() -> None:
    """The vite config only emits options accepted by rolldown-vite.

    rolldown-vite rejects `rollupOptions.jsx` ("Invalid input options") and
    deprecates `output.advancedChunks` in favor of `output.codeSplitting`
    (same shape), so the template must emit neither legacy option while
    keeping the reflex-env chunk group.
    """
    from reflex.compiler import templates as compiler_templates

    config = compiler_templates.vite_config_template(
        base="/",
        hmr=True,
        force_full_reload=False,
        experimental_hmr=False,
        sourcemap=False,
    )
    assert "jsx: {}" not in config
    assert "advancedChunks" not in config
    assert "codeSplitting: {" in config
    assert 'name: "reflex-env",' in config


def test_vite_config_template_pins_preview_host() -> None:
    """The vite config pins the preview server to an IPv4 loopback address.

    react-router prerenders by fetching pages from a `vite preview` server;
    without a pinned host, the bound socket and the fetched `localhost` URL
    can resolve to different address families and refuse the connection.
    """
    from reflex.compiler import templates as compiler_templates

    config = compiler_templates.vite_config_template(
        base="/",
        hmr=True,
        force_full_reload=False,
        experimental_hmr=False,
        sourcemap=False,
    )
    assert "preview: {" in config
    assert 'host: "127.0.0.1",' in config


_VITE_RESOLVE_ALIASES = (
    '    mainFields: ["browser", "module", "jsnext"],\n'
    "    alias: [\n"
    "      {\n"
    '        find: "$",\n'
    '        replacement: fileURLToPath(new URL("./", import.meta.url)),\n'
    "      },\n"
    "      {\n"
    '        find: "@",\n'
    '        replacement: fileURLToPath(new URL("./public", import.meta.url)),\n'
    "      },\n"
    "    ],\n"
)


_VITE_PRESERVE_SYMLINKS = (
    "    // utils/script_modules/<package> links to the app's package: its files\n"
    "    // resolve their imports from there, so packages come from .web. Not\n"
    "    // scoped to that link: Vite resolves stylesheet imports and dependencies\n"
    "    // without plugins, so it applies to links in node_modules too.\n"
    "    preserveSymlinks: true,\n"
)


@pytest.mark.parametrize(
    ("preserve_symlinks", "resolve_tail"),
    [(False, ""), (True, _VITE_PRESERVE_SYMLINKS)],
    ids=["without-modules", "with-modules"],
)
def test_vite_config_template_preserves_symlinks(
    preserve_symlinks: bool, resolve_tail: str
) -> None:
    """Vite resolves imports from the link to the app's package only when asked.

    The app's JavaScript modules are read through
    ``utils/script_modules/<package>``, so their npm imports resolve from
    ``.web/node_modules``. Without them, Vite resolves links as it does by
    default, which a package manager that links its packages needs.

    Args:
        preserve_symlinks: Whether the app imports a JavaScript module.
        resolve_tail: The end of the ``resolve`` block.
    """
    from reflex.compiler import templates as compiler_templates

    config = compiler_templates.vite_config_template(
        base="/",
        hmr=True,
        force_full_reload=False,
        experimental_hmr=False,
        sourcemap=False,
        preserve_symlinks=preserve_symlinks,
    )
    assert config.partition("\n  resolve: {\n")[2] == (
        _VITE_RESOLVE_ALIASES + resolve_tail + "  },\n}));"
    )


def test_compile_vite_config_preserves_symlinks_for_script_modules(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clean_registration_context: RegistrationContext,
) -> None:
    """Only an app that imports a JavaScript module gets ``preserveSymlinks``.

    Args:
        tmp_path: pytest tmp_path fixture.
        monkeypatch: pytest monkeypatch fixture.
        clean_registration_context: a fresh registry for the app's config.
    """
    config = rx.Config(app_name="app")
    clean_registration_context._set_config(config)

    def resolve_block() -> str:
        """Compile the config, and get its ``resolve`` block to the end.

        Returns:
            The end of the config, from its ``resolve`` block.
        """
        return frontend_skeleton._compile_vite_config(config).partition(
            "\n  resolve: {\n"
        )[2]

    assert resolve_block() == _VITE_RESOLVE_ALIASES + "  },\n}));"
    package = ModuleType("app")
    vars(package)[_SCRIPTS_ATTR] = {"app.party": _ScriptModule(tmp_path / "party.js")}
    monkeypatch.setitem(sys.modules, "app", package)
    assert resolve_block() == (
        _VITE_RESOLVE_ALIASES + _VITE_PRESERVE_SYMLINKS + "  },\n}));"
    )


def test_vite_config_template_imports_plugin_with_extension() -> None:
    """Local plugin imports carry a file extension.

    Vite's native config loader (planned to become the default) cannot resolve
    extensionless relative imports and warns about them today.
    """
    from reflex.compiler import templates as compiler_templates

    config = compiler_templates.vite_config_template(
        base="/",
        hmr=True,
        force_full_reload=False,
        experimental_hmr=False,
        sourcemap=False,
    )
    assert 'from "./vite-plugin-safari-cachebust.js"' in config


def test_vite_config_template_filters_react_dom_server_resolve_hook() -> None:
    """The react-dom/server resolveId hook declares a hook filter.

    Without a filter, rolldown calls the hook for every import in the module
    graph, which dominates build time on large apps.
    """
    from reflex.compiler import templates as compiler_templates

    config = compiler_templates.vite_config_template(
        base="/",
        hmr=True,
        force_full_reload=False,
        experimental_hmr=False,
        sourcemap=False,
    )
    assert "filter: { id: /react-dom\\/server/ }," in config
    assert "handler(source, importer) {" in config


@pytest.mark.parametrize("minify", [True, False])
def test_compile_vite_config_reads_minify_env(
    minify: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_compile_vite_config threads the VITE_MINIFY env var into the template."""
    monkeypatch.setenv(environment.VITE_MINIFY.name, "true" if minify else "false")
    config = frontend_skeleton._compile_vite_config(prerequisites.get_config())
    assert f"minify: {'true' if minify else 'false'}," in config


@pytest.mark.parametrize("prod_react", [True, False])
def test_vite_config_template_prod_react(prod_react: bool) -> None:
    """REFLEX_DEV_PROD_REACT swaps the browser's prebundled React for production.

    The swap lives in an optimizer-only plugin (never `resolve.alias`, which
    would stop Vite externalizing React for SSR), compiles JSX with the non-dev
    runtime, and changes the optimizer cache key via a define.
    """
    from reflex.compiler import templates as compiler_templates

    config = compiler_templates.vite_config_template(
        base="/",
        hmr=True,
        force_full_reload=prod_react,
        experimental_hmr=False,
        sourcemap=False,
        prod_react=prod_react,
    )
    markers = (
        "function prodReactPrebundle() {",
        "plugins: [prodReactPrebundle()],",
        'transform: { define: { "process.env.REFLEX_DEV_PROD_REACT": \'"1"\' } },',
        "jsx: { development: false },",
        '"react-dom/client": path.join(reactDomRoot, "cjs/react-dom-client.production.js"),',
        'packageRoot("scheduler", path.join(reactDomRoot, "package.json"))',
    )
    for marker in markers:
        assert (marker in config) is prod_react, marker
    assert "customResolver" not in config
    assert ("[fullReload()]" in config) is prod_react


@pytest.mark.parametrize("warmup_routes", [True, False])
def test_vite_config_template_warmup_routes(warmup_routes: bool) -> None:
    """REFLEX_VITE_WARMUP_ROUTES pre-transforms route modules at server start."""
    from reflex.compiler import templates as compiler_templates

    config = compiler_templates.vite_config_template(
        base="/",
        hmr=True,
        force_full_reload=False,
        experimental_hmr=False,
        sourcemap=False,
        warmup_routes=warmup_routes,
    )
    assert ('clientFiles: ["./app/routes/**/*.jsx"],' in config) is warmup_routes


def test_compile_vite_config_prod_react_forces_full_reload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Production React cannot be hot-patched, so the env var also forces full reloads."""
    from reflex_base.config import get_config

    monkeypatch.setenv(environment.REFLEX_DEV_PROD_REACT.name, "true")
    config = frontend_skeleton._compile_vite_config(get_config())
    assert "plugins: [prodReactPrebundle()]," in config
    assert "[fullReload()]" in config
