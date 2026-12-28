"""Tests for the drawn component previews."""

import re
from pathlib import Path
from xml.etree import ElementTree

import pytest

from reflex_docs.components.docpage.component_previews import (
    DRAWINGS,
    component_preview,
    preview_kind,
    preview_svg,
)
from reflex_docs.pages.docs import component_list, graphing_components

STYLESHEET = Path(__file__).parents[1] / "assets" / "docs-previews.css"

LISTED = [
    (component[0], section)
    for gallery in (component_list, graphing_components)
    for section, components in gallery.items()
    for component in components
]


def test_every_listed_component_has_its_own_drawing():
    """No component uses the fallback or shares a drawing, and none is unused."""
    kinds = {entry: preview_kind(*entry) for entry in LISTED}
    assert [entry for entry, kind in kinds.items() if kind is None] == []
    assert sorted(kinds.values()) == sorted(DRAWINGS)


@pytest.mark.parametrize(
    ("name", "section", "kind"),
    [
        ("data_table", "Tables-And-Data-Grids", "Data Table"),
        ("Data Table", "tables-and-data-grids", "Data Table"),
        ("tooltip", "Overlay", "Tooltip"),
        ("tooltip", "General", "Chart Tooltip"),
        ("text", "Typography", "Text"),
        ("text", "Html", "HTML Text"),
        ("unknown", "Forms", None),
    ],
)
def test_preview_kind(name: str, section: str, kind: str | None):
    """Names resolve in any spelling and sections tell duplicates apart.

    Args:
        name: Component name.
        section: Library category.
        kind: Expected drawing.
    """
    assert preview_kind(name, section) == kind


@pytest.mark.parametrize("kind", [*DRAWINGS, None])
def test_drawing_is_valid_and_themed(kind: str | None):
    """Drawings are well formed and only use colors the stylesheet defines.

    Args:
        kind: Drawing to check, or None for the fallback.
    """
    svg = preview_svg(kind)
    root = ElementTree.fromstring(svg)
    assert len(root) > 0
    paints = {
        element.get(paint)
        for element in root
        for paint in ("fill", "stroke")
        if element.get(paint) not in {None, "none"}
    }
    defined = set(re.findall(r"(--preview-[a-z-]+):", STYLESHEET.read_text()))
    assert paints <= {f"var({name})" for name in defined}


def test_fallback_differs_from_every_drawing():
    """An unknown component gets a neutral drawing of its own."""
    assert preview_svg(None) not in {preview_svg(kind) for kind in DRAWINGS}


def test_preview_is_decorative():
    """The drawing is hidden from assistive technology."""
    rendered = str(component_preview("button", "Forms"))
    assert '"aria-hidden":true' in rendered.replace(" ", "")
    assert "docs-preview" in rendered
