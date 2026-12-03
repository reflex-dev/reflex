"""Tests for the command that sets a project up for a coding agent."""

from pathlib import Path

import pytest
from reflex_components_ui import agent_docs, agents

SKILL_FILES = [
    "SKILL.md",
    "references/accessibility.md",
    "references/build-interface.md",
    "references/state-and-events.md",
    "references/styling.md",
    "references/testing.md",
    "references/traps.md",
]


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


def test_install_skill_copies_the_skill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
):
    monkeypatch.chdir(tmp_path)
    assert agents.main(["install-skill"]) == 0
    assert capsys.readouterr().out == (
        "Installed the rx.ui skill in .claude/skills/rx-ui: 7 files.\n"
    )
    installed = _tree(tmp_path / ".claude" / "skills" / "rx-ui")
    assert list(installed) == SKILL_FILES
    assert installed == _tree(agents.SKILL_DIR)


def test_install_skill_keeps_a_skill_already_there(
    tmp_path: Path, capsys: pytest.CaptureFixture
):
    dest = tmp_path / "skills" / "rx-ui"
    dest.mkdir(parents=True)
    (dest / "SKILL.md").write_text("mine\n", encoding="utf-8")
    assert agents.main(["install-skill", "--dest", str(dest)]) == 1
    assert capsys.readouterr().err == (
        f"{dest} already has the rx.ui skill (SKILL.md). Pass --force to replace it.\n"
    )
    assert _tree(dest) == {"SKILL.md": "mine\n"}
    assert agents.main(["install-skill", "--dest", str(dest), "--force"]) == 0
    assert capsys.readouterr().out == (
        f"Installed the rx.ui skill in {dest.as_posix()}: 7 files.\n"
    )
    assert _tree(dest) == _tree(agents.SKILL_DIR)


def test_docs_prints_where_the_docs_are(capsys: pytest.CaptureFixture):
    assert agents.main(["docs"]) == 0
    assert capsys.readouterr().out == f"{agent_docs.DOCS_DIR}\n"
    assert (agent_docs.DOCS_DIR / "llms.txt").is_file()


def test_generate_check_reports_stale_docs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
):
    monkeypatch.setattr(
        agent_docs,
        "render",
        lambda library: {"llms.txt": "different\n", "components/new.md": "new\n"},
    )
    assert agents.main(["generate", "--check"]) == 1
    # Every file on disk but llms.txt is no longer rendered.
    assert capsys.readouterr().err == (
        "The rx.ui agent docs are stale:\n"
        + "".join(
            f"  {path}\n"
            for path in sorted({*_tree(agent_docs.DOCS_DIR), "components/new.md"})
        )
        + "Run `uv run python -m reflex_components_ui.agents generate`.\n"
    )


def test_generate_writes_the_docs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
):
    monkeypatch.setattr(agent_docs, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(agent_docs, "render", lambda library: {"llms.txt": "index\n"})
    assert agents.main(["generate"]) == 0
    assert capsys.readouterr().out == f"Wrote 1 file in {tmp_path}.\n"
    assert _tree(tmp_path) == {"llms.txt": "index\n"}
