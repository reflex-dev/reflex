"""Tests for reflex_components_ui.components.visually_hidden."""

from typing import Any

import pytest
from reflex_base.config import get_config
from reflex_components_ui.plugin import UIPlugin

import reflex as rx


@pytest.mark.parametrize("look", ["radix", "ui-sdk", "none"])
def test_visually_hidden_hides_under_every_look(
    monkeypatch: pytest.MonkeyPatch, look: str
):
    """A span of one pixel, clipped to nothing and out of the flow, whatever the look of the app."""
    monkeypatch.setattr(
        get_config(),
        "plugins",
        [UIPlugin(theme=rx.ui.Theme(look=look))],  # pyright: ignore[reportArgumentType]
    )
    hidden: Any = rx.ui.visually_hidden(rx.ui.dialog.title("Edit"), id="title")
    assert hidden.render()["name"] == '"span"'
    assert hidden._element_styles().style.style == {
        "position": "absolute",
        "borderTopWidth": "0",
        "borderRightWidth": "0",
        "borderBottomWidth": "0",
        "borderLeftWidth": "0",
        "width": "1px",
        "height": "1px",
        "paddingTop": "0",
        "paddingRight": "0",
        "paddingBottom": "0",
        "paddingLeft": "0",
        "marginTop": "-1px",
        "marginRight": "-1px",
        "marginBottom": "-1px",
        "marginLeft": "-1px",
        "overflowX": "hidden",
        "overflowY": "hidden",
        "clip": "rect(0, 0, 0, 0)",
        "whiteSpace": "nowrap",
        "wordWrap": "normal",
    }
