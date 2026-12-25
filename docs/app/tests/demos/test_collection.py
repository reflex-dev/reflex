"""Regression tests for the Markdown demo collector."""

from pathlib import Path

import pytest

from .conftest import DemoModule, _locate_demos


def test_every_demo_is_tested_or_marked_notest() -> None:
    """A demo has `python test` blocks below it or carries the `notest` flag."""
    from reflex_docs.pages.docs import doc_page_sources

    untested = [
        f"{demo.source_path}:{demo.line}"
        for route, source_path in sorted(doc_page_sources.items())
        for demo in _locate_demos(route, Path(source_path))
        if demo.demo.untested
    ]
    assert untested == []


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


@pytest.mark.parametrize("body", ["# TODO", "def check_value(demo): pass"])
def test_empty_demo_module(
    tmp_path: Path, request: pytest.FixtureRequest, body: str
) -> None:
    """A test fence with no pytest items must fail collection."""
    path = tmp_path / "empty.md"
    path.write_text(f"```python demo\nrx.text('A')\n```\n```python test\n{body}\n```\n")
    (demo,) = _locate_demos("/demo/", path)
    module = DemoModule.from_parent(request.session, path=path, demo=demo)
    with pytest.raises(pytest.Collector.CollectError) as err:
        list(module.collect())
    assert str(err.value) == f"{path}:5: no tests collected for demo on line 2"


def test_empty_second_fence(tmp_path: Path, request: pytest.FixtureRequest) -> None:
    """One valid test cannot mask an uncollected adjacent fence."""
    path = tmp_path / "adjacent.md"
    path.write_text(
        "```python demo\nrx.text('A')\n```\n"
        "```python test\ndef test_first(): pass\n```\n"
        "```python test\ndef check_second(): pass\n```\n"
    )
    (demo,) = _locate_demos("/demo/", path)
    module = DemoModule.from_parent(request.session, path=path, demo=demo)
    with pytest.raises(pytest.Collector.CollectError) as err:
        list(module.collect())
    assert str(err.value) == f"{path}:8: no tests collected for demo on line 2"


@pytest.mark.parametrize(
    ("name", "route", "compiled"),
    [
        ("box.md", "/library/layout/box/", "/library/layout/box/"),
        ("box-ll.md", "/library/layout/box/low/", "/library/layout/box/"),
        ("box-ui.md", "/library/layout/box/ui/", "/library/layout/box/"),
        ("meter-ui.md", "/library/data-display/meter/", "/library/data-display/meter/"),
    ],
)
def test_variant_demos_compile_with_their_main_page(
    tmp_path: Path, name: str, route: str, compiled: str
) -> None:
    """A Low Level or rx.ui page is built only with the main page it varies.

    A page of a component of rx.ui alone has no main page and is built itself.
    """
    path = tmp_path / name
    path.write_text("```python demo\nrx.text('A')\n```\n")
    (demo,) = _locate_demos(route, path)
    assert demo.compiled_route == compiled
