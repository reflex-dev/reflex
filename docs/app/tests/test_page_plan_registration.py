"""Keep XY startup page evaluation from creating uncompiled demo states."""

import subprocess
import sys
from pathlib import Path


def test_repeated_page_evaluation_preserves_component_states():
    """A second plugin evaluation must not create new frontend state names."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import reflex as rx
from reflex_docs.reflex_docs import app

page = next(
    page for route, page in app._unevaluated_pages.items()
    if "state-structure/component-state" in route
)
page.component()
before = {state.get_full_name() for state in rx.State.get_substates()}
page.component()
after = {state.get_full_name() for state in rx.State.get_substates()}
assert after == before, sorted(after - before)
""",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_repeated_page_evaluation_isolates_compiler_mutations():
    """Metadata, child edits, and styles must not contaminate future evaluations."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import reflex as rx
from reflex.compiler.utils import add_meta
from reflex_docs.reflex_docs import app

page = next(
    page for route, page in app._unevaluated_pages.items()
    if "state-structure/component-state" in route
)
first = page.component()
original_count = len(first.children)
original_child_count = len(first.children[0].children)
original_style = dict(first.children[0].style)
before = {state.get_full_name() for state in rx.State.get_substates()}
add_meta(first, title="First compile", image="first.png", meta=[])
first.children[0].children.append(rx.el.div("compile-only child"))
first.children[0].style["marginTop"] = "937px"
second = page.component()
assert len(second.children) == original_count
assert len(second.children[0].children) == original_child_count
assert dict(second.children[0].style) == original_style
assert {state.get_full_name() for state in rx.State.get_substates()} == before
add_meta(second, title="Second compile", image="second.png", meta=[])
third = page.component()
assert len(third.children) == original_count
assert dict(third.children[0].style) == original_style
""",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_docs_page_registration_digests_survive_evaluation():
    """Memoizing a page tree must keep its registration stable across builds."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import inspect
from pathlib import Path

from reflex.compiler import page_cache
from reflex.compiler.fingerprint import registration_digests
from reflex_docs.pages.docs import get_components_from_frontmatter
from reflex_docs.reflex_docs import app

pages = app._unevaluated_pages
before = registration_digests(pages.values())
after = registration_digests(pages.values())
assert after == before, [route for route in before if before[route] != after[route]]
for route in ("index", "api-reference/config"):
    pages[route].component()

# Both levels must track the documented module even if another page loaded it first.
for route, filename in (("input", "input.md"), ("input/low", "input-ll.md")):
    components = get_components_from_frontmatter(str(Path.cwd().parent / "library/forms" / filename))
    source = Path(inspect.getfile(components[0][0])).resolve()
    page_cache.enable_read_tracking(source.parent)
    with page_cache.record_reads() as reads:
        pages[f"library/forms/{route}"].component()
    assert str(source) in reads, (route, source)
assert registration_digests(pages.values()) == before
""",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_markdown_discovery_skips_runtime_directories(tmp_path: Path):
    """Writing session files must not invalidate every registered page."""
    from reflex.compiler import page_cache

    from reflex_docs.pages.docs import _markdown_files

    for name in (
        "app/.states/session.pkl",
        "app/README.md",
        "package/README.md",
        "guide/app/example.md",
        "index.md",
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    with page_cache.record_reads() as reads:
        paths = _markdown_files(tmp_path)

    assert paths == [tmp_path / "guide/app/example.md", tmp_path / "index.md"]
    assert f"dir:{tmp_path / 'guide'}" in reads.observed
    assert f"dir:{tmp_path / 'app/.states'}" not in reads.observed
    assert f"dir:{tmp_path / 'package'}" not in reads.observed
