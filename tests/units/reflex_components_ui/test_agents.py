"""Tests for the command that sets a Reflex project up for a coding agent."""

import ast
import re
from pathlib import Path
from typing import Any

import pytest
from reflex_base.components.component import Component
from reflex_components_ui import agents

import reflex as rx

SKILL_FILES = [
    "SKILL.md",
    "references/accessibility.md",
    "references/build-interface.md",
    "references/state-and-events.md",
    "references/styling.md",
    "references/testing.md",
    "references/traps.md",
]

_PYTHON = re.compile(r"^```python\n(.*?)^```", re.MULTILINE | re.DOTALL)


def _tree(root: Path) -> dict[str, str]:
    """Read every file under a directory.

    Args:
        root: The directory.

    Returns:
        The text of each file, by its path under the directory.
    """
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Make a Reflex project and work in a directory inside it.

    Args:
        tmp_path: The pytest fixture for a temporary directory.
        monkeypatch: The pytest fixture that changes the current directory.

    Returns:
        The root of the project, which holds rxconfig.py.
    """
    (tmp_path / "rxconfig.py").write_text("", encoding="utf-8")
    (tmp_path / "app").mkdir()
    monkeypatch.chdir(tmp_path / "app")
    return tmp_path


def test_install_skill_writes_into_the_project(
    project: Path, capsys: pytest.CaptureFixture
):
    """The skill goes into the project's root, whatever directory runs it."""
    assert agents.main(["install-skill"]) == 0
    assert capsys.readouterr().out == (
        f"Installed the rx-ui skill in {project / '.claude' / 'skills' / 'rx-ui'}:\n"
        + "".join(f"  added {path}\n" for path in SKILL_FILES)
    )
    installed = _tree(project / ".claude" / "skills" / "rx-ui")
    assert list(installed) == SKILL_FILES
    assert installed == _tree(agents.SKILL_DIR)


def test_install_skill_again_changes_nothing(
    project: Path, capsys: pytest.CaptureFixture
):
    """A second install of the same skill succeeds and says so."""
    assert agents.main(["install-skill", "--dest", "skills/rx-ui"]) == 0
    capsys.readouterr()
    assert agents.main(["install-skill", "--dest", "skills/rx-ui"]) == 0
    assert capsys.readouterr().out == (
        f"The rx-ui skill in {project / 'skills' / 'rx-ui'} is up to "
        "date: nothing changed.\n"
    )


def test_install_skill_keeps_a_skill_that_differs(
    project: Path, capsys: pytest.CaptureFixture
):
    """Without --force a file that differs stops the install, and nothing is written."""
    dest = project / ".claude" / "skills" / "rx-ui"
    dest.mkdir(parents=True)
    (dest / "SKILL.md").write_text("mine\n", encoding="utf-8")
    assert agents.main(["install-skill"]) == 1
    assert capsys.readouterr().err == (
        f"{dest} has a different rx-ui skill (SKILL.md). Pass --force to replace it.\n"
    )
    assert _tree(dest) == {"SKILL.md": "mine\n"}


def test_install_skill_force_overwrites_and_removes(
    project: Path, capsys: pytest.CaptureFixture
):
    """--force overwrites what differs, removes what the skill no longer ships."""
    dest = project / ".claude" / "skills" / "rx-ui"
    agents.install_skill(dest)
    (dest / "references" / "traps.md").write_text("edited\n", encoding="utf-8")
    (dest / "references" / "old.md").write_text("old\n", encoding="utf-8")
    assert agents.main(["install-skill", "--force"]) == 0
    assert capsys.readouterr().out == (
        f"Installed the rx-ui skill in {dest}:\n"
        "  overwrote references/traps.md\n"
        "  removed references/old.md\n"
    )
    assert _tree(dest) == _tree(agents.SKILL_DIR)


def test_install_skill_outside_a_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
):
    """Without rxconfig.py above it, a relative destination is an error."""
    monkeypatch.chdir(tmp_path)
    assert agents.main(["install-skill"]) == 1
    assert capsys.readouterr().err == (
        f"No rxconfig.py in {tmp_path} or above it. Run this in a Reflex project, "
        "or give the directory of the skill with --dest.\n"
    )
    assert _tree(tmp_path) == {}


def test_install_skill_to_an_absolute_directory_needs_no_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
):
    """An absolute --dest is used as it is, and is shown relative to the cwd."""
    monkeypatch.chdir(tmp_path)
    assert agents.main(["install-skill", "--dest", str(tmp_path / "rx-ui")]) == 0
    assert capsys.readouterr().out == (
        "Installed the rx-ui skill in rx-ui:\n"
        + "".join(f"  added {path}\n" for path in SKILL_FILES)
    )


def test_docs_prints_where_the_docs_are(capsys: pytest.CaptureFixture):
    """The docs command prints the directory that holds llms.txt."""
    assert agents.main(["docs"]) == 0
    assert capsys.readouterr().out == f"{agents.DOCS_DIR}\n"
    assert (agents.DOCS_DIR / "llms.txt").is_file()


def _examples() -> list[tuple[str, int, str]]:
    """Find every python example of the skill.

    Returns:
        The file, the number of the example in it, and its code.
    """
    return [
        (path, number, match[1])
        for path, text in _tree(agents.SKILL_DIR).items()
        for number, match in enumerate(_PYTHON.finditer(text))
    ]


def _build(value: Any) -> int:
    """Render a component an example builds, which raises what a compile would.

    Args:
        value: What a statement of the example evaluates to.

    Returns:
        1 when it is a component, else 0.
    """
    if not isinstance(value, Component):
        return 0
    value.render()
    return 1


@pytest.mark.parametrize(
    ("path", "number", "code"),
    _examples(),
    ids=[f"{path}:{number}" for path, number, _ in _examples()],
)
def test_skill_examples_build(ui_plugin, path: str, number: int, code: str):
    """Every python example of the skill runs, and each component it builds renders.

    Args:
        ui_plugin: The configured plugin, as an app has it.
        path: The file of the example.
        number: The number of the example in the file.
        code: The example.
    """
    namespace: dict[str, Any] = {
        "__name__": f"rx_ui_skill_{Path(path).stem.replace('-', '_')}_{number}",
        "rx": rx,
    }
    built = 0
    for statement in ast.parse(code).body:
        if isinstance(statement, ast.Expr):
            value = eval(
                compile(ast.Expression(statement.value), path, "eval"), namespace
            )
            built += _build(value)
            continue
        exec(compile(ast.Module([statement], []), path, "exec"), namespace)
        if isinstance(statement, ast.FunctionDef) and not statement.args.args:
            function = namespace[statement.name]
            if not statement.decorator_list:
                built += _build(function())
    # An example builds a component, sets up tokens, or is a test module.
    assert built or path in ("references/styling.md", "references/testing.md")


def test_skill_has_examples():
    """The examples the test above builds are the ones the skill has."""
    assert [(path, number) for path, number, _ in _examples()] == [
        ("references/build-interface.md", 0),
        ("references/state-and-events.md", 0),
        ("references/state-and-events.md", 1),
        ("references/state-and-events.md", 2),
        ("references/styling.md", 0),
        ("references/styling.md", 1),
        ("references/styling.md", 2),
        ("references/styling.md", 3),
        ("references/styling.md", 4),
        ("references/testing.md", 0),
    ]
