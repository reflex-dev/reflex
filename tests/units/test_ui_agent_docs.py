"""Unit tests for scripts/ui_agent_docs.py (the agent docs of rx.ui)."""

from pathlib import Path

import pytest
from reflex_components_ui import _agent_docs

from scripts import ui_agent_docs


def test_check_passes_on_the_committed_docs(capsys: pytest.CaptureFixture):
    """The docs in the repository are what the script renders."""
    assert ui_agent_docs.main(["--check"]) == 0
    assert capsys.readouterr() == ("", "")


def test_check_reports_stale_docs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
):
    """A file that differs, and one no longer rendered, are both reported.

    Args:
        tmp_path: Where the docs are made to be.
        monkeypatch: The pytest fixture that points the script there.
        capsys: The pytest fixture that captures the report.
    """
    monkeypatch.setattr(_agent_docs, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(_agent_docs, "render", lambda library: {"llms.txt": "index\n"})
    (tmp_path / "llms.txt").write_text("old\n", encoding="utf-8")
    (tmp_path / "gone.md").write_text("gone\n", encoding="utf-8")
    assert ui_agent_docs.main(["--check"]) == 1
    assert capsys.readouterr().err == (
        "The rx.ui agent docs are stale:\n"
        "  gone.md\n"
        "  llms.txt\n"
        "Run `uv run python scripts/ui_agent_docs.py`.\n"
    )
    assert ui_agent_docs.main([]) == 0
    assert capsys.readouterr().out == f"Wrote 1 file in {tmp_path}.\n"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["llms.txt"]


def test_library_is_the_repository_s():
    """The examples come from the library of the repository, wherever it runs."""
    assert Path(__file__).parents[2] / "docs" / "library" == ui_agent_docs.LIBRARY_DIR
