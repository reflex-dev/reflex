"""Tests for navigation on the docs landing page."""

import re
from pathlib import Path

import reflex as rx

LANDING_CSS = Path(__file__).parents[1] / "assets" / "docs-landing.css"


def test_directory_link_is_a_single_navigation_target():
    """Category rows link to the library without nesting a button in the link."""
    import reflex_docs.pages  # noqa: F401
    from reflex_docs.pages.docs_landing.views.directory import directory_link

    (link,) = directory_link("Data Display", "/library/data-display/").children

    assert type(link).__name__ == "ReactRouterLink"
    assert str(link.to).strip('"') == "/library/data-display/"
    label, arrow = link.children
    assert str(label.contents) == '"Data Display"'
    assert arrow.tag == "svg"
    assert arrow.custom_attrs["aria-hidden"] is True


def test_guide_card_link_is_named_by_its_title_and_covers_the_card():
    """Cards are named by their title, and the link area fills the whole card."""
    import reflex_docs.pages  # noqa: F401
    from reflex_docs.pages.docs_landing.views.framework import guide_card

    card = guide_card(
        "Database", "Store your data", "/database/", rx.el.div(aria_hidden=True)
    )
    links = [
        component
        for component in _descendants(card)
        if type(component).__name__ == "ReactRouterLink"
    ]
    assert len(links) == 1
    label, arrow = links[0].children
    assert str(label.contents) == '"Database"'
    assert arrow.custom_attrs["aria-hidden"] is True
    assert str(links[0].class_name).strip('"') == "dl-cover-link"
    assert "dl-cover" in str(card.class_name).strip('"').split()
    assert _declarations(".dl-cover-link::after")["inset"] == "0"


def test_card_focus_outline_is_inside_the_clipped_card():
    """The focus indicator must be visible within the rounded clipping box."""
    focus = _declarations(".dl-cover-link:focus-visible::after")
    assert focus["outline"] == "2px solid var(--ring)"
    assert focus["outline-offset"] == "-4px"


def _descendants(component: rx.Component) -> list[rx.Component]:
    """Collect a component and everything it contains.

    Args:
        component: Root of the tree.

    Returns:
        All components in the tree, in document order.
    """
    return [
        component,
        *(found for child in component.children for found in _descendants(child)),
    ]


def _declarations(selector: str) -> dict[str, str]:
    """Read the declarations of one rule of the landing stylesheet.

    Args:
        selector: Exact selector at the start of a line.

    Returns:
        Property names and values.
    """
    match = re.search(
        rf"^{re.escape(selector)} {{ (.*?) }}$", LANDING_CSS.read_text(), re.MULTILINE
    )
    assert match is not None
    return dict(
        declaration.strip().split(": ", 1)
        for declaration in match[1].split(";")
        if declaration.strip()
    )
