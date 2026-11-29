"""Tests for the roots of the popups, which render no element of their own."""

from collections.abc import Callable

import pytest
from reflex_base.components.component import Component
from reflex_components_ui.plugin import UIPlugin

import reflex as rx


@pytest.mark.parametrize(
    "root",
    [
        rx.ui.popover.root,
        rx.ui.dropdown_menu.root,
        rx.ui.dropdown_menu.sub,
        rx.ui.context_menu.root,
        rx.ui.hover_card.root,
    ],
)
def test_a_popup_in_a_list_keeps_its_key(
    root: Callable[..., Component], ui_plugin: UIPlugin
):
    """The fragment of a popup carries its key: ``rx.foreach`` keys each item by it.

    Args:
        root: The root of a popup.
        ui_plugin: The configured plugin.
    """
    component = root(rx.el.span("a"), key="a")
    assert (component.render()["name"], component.render()["props"]) == (
        "Fragment",
        ['key:"a"'],
    )
