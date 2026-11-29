"""Tests for the roots of the popups, which render no element of their own."""

from collections.abc import Callable

import pytest
from reflex_base.components.component import Component
from reflex_components_ui.plugin import UIPlugin

import reflex as rx


@pytest.mark.parametrize(
    ("root", "name"),
    [
        (rx.ui.popover.root, "Fragment"),
        (rx.ui.dropdown_menu.root, "Menu"),
        (rx.ui.dropdown_menu.sub, "MenuSub"),
        (rx.ui.context_menu.root, "Fragment"),
        (rx.ui.hover_card.root, "Fragment"),
    ],
)
def test_a_popup_in_a_list_keeps_its_key(
    root: Callable[..., Component], name: str, ui_plugin: UIPlugin
):
    """The root of a popup carries its key: ``rx.foreach`` keys each item by it.

    A root of UI SDK is a component that renders no element; the others
    render a fragment.

    Args:
        root: The root of a popup.
        name: What the root renders as.
        ui_plugin: The configured plugin.
    """
    component = root(rx.el.span("a"), key="a")
    assert (component.render()["name"], component.render()["props"]) == (
        name,
        ['key:"a"'],
    )
