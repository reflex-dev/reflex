"""The page shell keeps its article first and apart from the navigation."""

import importlib

import pytest
import reflex as rx
from reflex_site_shared.docs.markdown import render_markdown


@pytest.fixture
def docpage_module(monkeypatch):
    """Load the page template without keeping the test page's edit link.

    Args:
        monkeypatch: Restores the template's registry after the test.

    Returns:
        The docpage template module.
    """
    import reflex_docs.pages  # noqa: F401

    module = importlib.import_module("reflex_docs.templates.docpage.docpage")
    monkeypatch.setattr(module, "doc_edit_hrefs", dict(module.doc_edit_hrefs))
    return module


def _outline(components: list[rx.Component]) -> list[tuple[str, str]]:
    """List the tag and first class of components.

    Args:
        components: The components, with plain class names.

    Returns:
        A pair per component, with empty strings for what it lacks.
    """
    return [
        (
            (child.tag or "").strip('"'),
            next(iter(str(child.class_name or "").strip('"').split()), ""),
        )
        for child in components
    ]


def test_article_leads_and_navigation_stays_outside_main(docpage_module):
    """Server HTML opens with the article, which is all that main contains."""
    content = rx.el.div(id="content")
    page = docpage_module.docpage(set_path="/getting-started/basics/", t="Basics")(
        lambda: ([(1, "Basics"), (2, "Next steps")], content)
    ).component()

    _, layout = page.children
    column = layout.children[0]
    assert (column.tag or "").strip('"') == "div"
    assert _outline(layout.children[1:]) == [
        ("nav", "docs-sidebar"),
        ("nav", "docs-page-nav"),
        ("nav", "docs-toc"),
        ("footer", "docs-site-footer"),
    ]
    main = column.children[1]
    assert (main.tag or "").strip('"') == "main"
    assert _outline(main.children) == [("article", "docs-article")]
    assert main.children[0].children == [content]


def test_every_tab_panel_is_mounted():
    """Inactive panels reach the server HTML and are hidden by their state."""
    tabs = render_markdown(
        "```md tabs\n## First\n\nFirst body.\n\n## Second\n\nSecond body.\n```\n",
        virtual_filepath="tests/agent-tabs.md",
    ).children[0]

    _, *panels = tabs.children
    assert [
        (str(panel.value), str(panel.force_mount), panel.class_name) for panel in panels
    ] == [
        ('"tab1"', "true", "pt-6 data-[state=inactive]:hidden"),
        ('"tab2"', "true", "pt-6 data-[state=inactive]:hidden"),
    ]
