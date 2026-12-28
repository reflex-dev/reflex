"""Tests for the roots of the popups, which render no element of their own."""

from collections.abc import Callable

import pytest
from reflex_base.components.component import Component
from reflex_components_ui.plugin import UIPlugin

import reflex as rx

KEY = 'key:"a"'


@pytest.mark.parametrize(
    ("root", "name", "props"),
    [
        (rx.ui.popover.root, "UISDKPopover", [KEY]),
        (rx.ui.dropdown_menu.root, "UISDKMenu", [KEY, "loop:false"]),
        (rx.ui.dropdown_menu.sub, "UISDKMenuSub", [KEY, "loop:false"]),
        (rx.ui.context_menu.root, "UISDKMenu", [KEY, "loop:false"]),
        (rx.ui.context_menu.sub, "UISDKMenuSub", [KEY, "loop:false"]),
        (rx.ui.hover_card.root, "UISDKHoverCard", ["closeDelay:150", "delay:200", KEY]),
    ],
)
def test_a_popup_in_a_list_keeps_its_key(
    root: Callable[..., Component],
    name: str,
    props: list[str],
    ui_plugin: UIPlugin,
):
    """The root of a popup carries its key: ``rx.foreach`` keys each item by it.

    A root of UI SDK is a component that renders no element. The arrow keys
    of a menu stop at its ends, and a hover card waits as long as in Radix
    Themes.

    Args:
        root: The root of a popup.
        name: What the root renders as.
        props: The props it renders.
        ui_plugin: The configured plugin.
    """
    component = root(rx.el.span("a"), key="a")
    assert (component.render()["name"], component.render()["props"]) == (name, props)
