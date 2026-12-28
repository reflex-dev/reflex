"""Each docs page ships only its own components."""

from pathlib import Path

import pytest

from reflex_docs.reflex_docs import _page_module, _stable_page_factory, app

APP = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("path", "module"),
    [
        ("/", "docs_routes.index"),
        ("/library/forms/button/", "docs_routes.library.forms.button"),
        ("overview/", "docs_routes.overview"),
    ],
)
def test_page_module_names_the_route(path: str, module: str):
    """The route alone decides the name."""
    assert _page_module(path) == module
    assert _stable_page_factory(lambda: None, path).__module__ == module


def test_page_edits_stay_out_of_the_app_wide_files():
    """The compiler must find each page's own file, or one edit rebuilds them all."""
    from reflex.compiler.page_cache import PageSources, _component_source_files

    page = app._unevaluated_pages["recipes"].component
    files = _component_source_files(page, PageSources(APP))
    assert files == {
        str(APP / "reflex_docs" / name)
        for name in ("reflex_docs.py", "pages/docs/recipes_overview.py")
    }


def test_pages_do_not_share_a_module():
    """A shared module would load the demos of all the pages that share it."""
    modules = [
        page._source_module
        for page in app._unevaluated_pages.values()
        if (page._source_module or "").startswith("docs_routes.")
    ]
    assert modules
    assert len(modules) == len(set(modules))
