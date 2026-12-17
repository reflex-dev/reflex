"""Regression tests for the Markdown demo collector."""

from pathlib import Path

import pytest

from .conftest import DemoModule, _locate_demos


def test_nested_demo_lines(tmp_path: Path) -> None:
    """Repeated quoted examples retain their own lines inside a directive."""
    path = tmp_path / "doc.md"
    example = (
        "> ```python demo\n> rx.text(\n>     'Hello'\n> )\n> ```\n>\n"
        "> ```python test\n> def test_text(demo):\n>     assert demo\n> ```\n"
    )
    path.write_text("---\ntitle: Demo\n---\n````md alert\n" + example * 2 + "````\n")
    demos = _locate_demos("/demo/", path)
    assert [(d.line, d.test_lines) for d in demos] == [(6, (12,)), (16, (22,))]


@pytest.mark.parametrize(("separator", "line"), [("", 6), ("```\n```python test\n", 8)])
def test_duplicate_test_names(
    tmp_path: Path, request: pytest.FixtureRequest, separator: str, line: int
) -> None:
    """Reject shadowed tests both within and across blocks of a demo."""
    path = tmp_path / "doc.md"
    path.write_text(
        "```python demo\nrx.text('Hello')\n```\n```python test\n"
        "def test_same(): assert False\n"
        f"{separator}def test_same(): assert True\n```\n"
    )
    (demo,) = _locate_demos("/demo/", path)
    module = DemoModule.from_parent(request.session, path=path, demo=demo)
    with pytest.raises(pytest.Collector.CollectError) as err:
        module._getobj()
    assert str(err.value) == (
        f"{path}:{line}: duplicate test 'test_same' (first defined on line 5)"
    )
