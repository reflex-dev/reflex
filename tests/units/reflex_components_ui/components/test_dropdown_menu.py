"""Tests for reflex_components_ui.components.dropdown_menu."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

MENU = "@ui-sdk/react@0.1.0-beta.17/menu"


def _tree(rendered: dict[str, Any]) -> Any:
    """Project a render onto what a test reads: names, props and text.

    Args:
        rendered: The render of a component.

    Returns:
        The text of a text node, ``("svg",)`` for an icon, else the name, the
        props and the projection of each child.
    """
    if "contents" in rendered:
        return rendered["contents"]
    if rendered["name"] == '"svg"':
        return ("svg",)
    return (
        rendered["name"],
        rendered["props"],
        [_tree(child) for child in rendered["children"]],
    )


def _scrolled(*items: Any) -> tuple[str, list[str], list[Any]]:
    """The elements that scroll the items of a menu, around them.

    Args:
        *items: The projections of the items.

    Returns:
        The projection.
    """
    return (
        '"div"',
        ["className:sx_b8ae355be2_c"],
        [('"div"', ["className:sx_453162d43a_c"], list(items))],
    )


class MenuState(rx.State):
    """What a menu is bound to."""

    shown: bool = False

    @rx.event
    def set_shown(self, shown: bool):
        """Follow the menu.

        Args:
            shown: Whether it is open.
        """
        self.shown = shown


def test_dropdown_menu(ui_plugin: UIPlugin):
    """A dropdown menu is the parts of UI SDK, in the look its content hands its items and sub-menus.

    The props of Radix take the names of UI SDK, those of the content that
    are the menu's move to it, and the placement of Radix Themes is the
    default: below and at the start of the trigger, 4px from it, 10px from
    the edges, and a sub-menu as high as the padding of its menu. A label
    and a group are parts of their own, as in Radix.
    """
    menu = rx.ui.dropdown_menu
    component = menu.root(
        menu.trigger(rx.el.button("Options")),
        menu.content(
            menu.item("Edit", shortcut="⌘ E", text_value="edit"),
            menu.label("View"),
            menu.group(menu.item("Zoom")),
            menu.separator(),
            menu.sub(
                menu.sub_trigger("More"),
                menu.sub_content(menu.item("Archive", disabled=True)),
            ),
            size="1",
            variant="soft",
            loop=True,
            side="top",
            side_offset=8,
            avoid_collisions=False,
        ),
        modal=False,
        dir="rtl",
    )
    item = "className:sx_5c93cdaf19_c"
    assert _tree(component.render()) == (
        "UISDKMenu",
        ["loop:true", "modal:false"],
        [
            ("UISDKMenuTrigger", ['render:(jsx("button", ({}), "Options"))'], []),
            (
                "UISDKMenuContent",
                [
                    'align:"start"',
                    "className:sx_94fcdb63b8_c",
                    "collisionPadding:10",
                    'side:"top"',
                    "sideOffset:8",
                ],
                [
                    _scrolled(
                        (
                            "UISDKMenuItem",
                            [item, 'label:"edit"'],
                            [
                                '"Edit"',
                                (
                                    '"div"',
                                    ["className:sx_da7de3c8ae_c"],
                                    ['"\\u2318 E"'],
                                ),
                            ],
                        ),
                        ('"div"', ["className:sx_b13742d240_c"], ['"View"']),
                        ("UISDKMenuGroup", [], [("UISDKMenuItem", [item], ['"Zoom"'])]),
                        ("UISDKMenuSeparator", ["className:sx_834f03d11d_c"], []),
                        (
                            "UISDKMenuSub",
                            ["loop:false"],
                            [
                                (
                                    "UISDKMenuSubTrigger",
                                    [item],
                                    [
                                        '"More"',
                                        (
                                            '"div"',
                                            ["className:sx_da7de3c8ae_c"],
                                            [("svg",)],
                                        ),
                                    ],
                                ),
                                (
                                    "UISDKMenuSubContent",
                                    [
                                        "alignOffset:-4",
                                        "className:sx_94fcdb63b8_c",
                                        "collisionPadding:10",
                                        "sideOffset:1",
                                    ],
                                    [
                                        _scrolled((
                                            "UISDKMenuItem",
                                            [item, "disabled:true"],
                                            ['"Archive"'],
                                        ))
                                    ],
                                ),
                            ],
                        ),
                    )
                ],
            ),
        ],
    )


def test_dropdown_menu_styles(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """UI SDK places the menu; it comes in from the side it ended up on, and its items highlight by UI SDK's state."""
    menu = rx.ui.dropdown_menu
    component = menu.root(
        menu.trigger(rx.el.button("Options")), menu.content(menu.item("Edit"))
    )
    root, trigger, content, _, _, item = declared_styles(component)
    placement = (
        "position",
        "opacity",
        "transform",
        "transitionProperty",
        "transitionDuration",
        "maxHeight",
        "transformOrigin",
        "--rx-popup-from",
        "display",
    )
    assert (root, trigger) == ({}, {})
    assert {key: content.get(key) for key in placement} == {
        "position": "fixed",
        "opacity": {"default": 1, "@starting-style": 0, "[data-ending-style]": 0},
        "transform": {
            "default": "none",
            "@starting-style": "var(--rx-popup-from)",
            "[data-ending-style]": "var(--rx-popup-from)",
        },
        "transitionProperty": "opacity, transform",
        "transitionDuration": {
            "default": "0s",
            "@media (prefers-reduced-motion: no-preference)": {
                "default": "160ms",
                "[data-ending-style]": "100ms",
            },
        },
        "maxHeight": "var(--available-height)",
        "transformOrigin": "var(--transform-origin)",
        "--rx-popup-from": {
            "[data-side='bottom']": "translateY(-4px) scale(0.97)",
            "[data-side='top']": "translateY(4px) scale(0.97)",
            "[data-side='left']": "translateX(4px) scale(0.97)",
            "[data-side='right']": "translateX(-4px) scale(0.97)",
        },
        "display": {"default": "none", ":popover-open": "flex"},
    }
    highlight = (
        "color",
        "backgroundColor",
        "--rx-menu-shortcut-color",
        "--rx-menu-chevron-color",
    )
    assert {key: item.get(key) for key in highlight} == {
        "color": {
            "[aria-disabled='true']": "var(--gray-a8)",
            "[data-highlighted]": "var(--accent-contrast)",
        },
        "backgroundColor": {
            "[data-highlighted]": "var(--accent-9)",
            ":not([data-highlighted])[data-open]": "var(--gray-a3)",
        },
        "--rx-menu-shortcut-color": {
            "default": "var(--gray-a11)",
            "[data-highlighted]": "currentColor",
            "[aria-disabled='true']": "currentColor",
            "[data-open]": "currentColor",
        },
        "--rx-menu-chevron-color": {
            "default": "var(--gray-12)",
            "[data-highlighted]": "var(--accent-contrast)",
        },
    }


def test_dropdown_menu_bound_to_state(ui_plugin: UIPlugin):
    """A menu bound to state takes whether it is open from it, and calls the events of Radix by the reason of a change."""
    menu = rx.ui.dropdown_menu
    component = menu.root(
        menu.content(
            menu.item("Edit", on_select=MenuState.set_shown(False)),
            on_escape_key_down=rx.console_log("esc"),
        ),
        open=MenuState.shown,
        on_open_change=MenuState.set_shown,
    )
    handler = (
        '"reflex___state____state.tests___units___reflex_components_ui___'
        'components___test_dropdown_menu____menu_state.set_shown"'
    )
    assert _tree(component.render()) == (
        "ReflexUIScoped",
        [
            "loop:false",
            (
                "onOpenChange:((value, details) => { const change = ((_ev_0, _ev_1) => "
                f'(addEvents([(ReflexEvent({handler}, ({{ ["shown"] : _ev_0 }}), '
                "({  })))], [_ev_0, _ev_1], ({  })))), openAutoFocus = undefined, "
                "closeAutoFocus = undefined, "
                'escape = ((...args) => (addEvents([(ReflexEvent("_call_function", '
                '({ ["function"] : (() => (console?.["log"]("esc"))), '
                '["callback"] : null }), ({  })))], args, ({  })))), '
                "outside = undefined, focusOutside = undefined, interact = undefined; "
                'if (details?.reason === "escape-key") escape?.(); '
                'if (details?.reason === "outside-press") { outside?.(); interact?.(); } '
                'if (details?.reason === "focus-out") { focusOutside?.(); interact?.(); } '
                "change?.(value, details); if (value) openAutoFocus?.(); else "
                "closeAutoFocus?.(); })"
            ),
            (
                "open:reflex___state____state__tests___units___reflex_components_ui___"
                "components___test_dropdown_menu____menu_state.shown_rx_state_"
            ),
            "rxAs:UISDKMenu",
            'rxChange:"onOpenChange"',
            'rxValue:"open"',
        ],
        [
            (
                "UISDKMenuContent",
                [
                    'align:"start"',
                    "className:sx_cf3c9fe7e2_c",
                    "collisionPadding:10",
                    'side:"bottom"',
                    "sideOffset:4",
                ],
                [
                    _scrolled((
                        "UISDKMenuItem",
                        [
                            "className:sx_b9894c01e4_c",
                            (
                                "onSelect:((...args) => (addEvents([(ReflexEvent("
                                f'{handler}, ({{ ["shown"] : false }}), ({{  }})))], '
                                "args, ({  }))))"
                            ),
                        ],
                        ['"Edit"'],
                    ))
                ],
            )
        ],
    )


def test_dropdown_menu_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a menu imports its parts from UI SDK, pinned, and no script."""
    menu = rx.ui.dropdown_menu
    component = menu.root(
        menu.trigger(rx.el.button("Options")), menu.content(menu.item("Edit"))
    )
    imports = component._get_all_imports()
    assert {
        module: names
        for module, names in imports.items()
        if "ui-sdk" in module or "behaviors" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        MENU: [
            ImportVar(tag="Menu", alias="UISDKMenu"),
            ImportVar(tag="MenuTrigger", alias="UISDKMenuTrigger"),
            ImportVar(tag="MenuContent", alias="UISDKMenuContent"),
            ImportVar(tag="MenuItem", alias="UISDKMenuItem"),
        ],
    }


def test_menu_is_the_dropdown_menu(ui_plugin: UIPlugin):
    """rx.ui.menu is rx.ui.dropdown_menu, as rx.menu is rx.dropdown_menu."""
    assert rx.ui.menu is rx.ui.dropdown_menu


def test_dropdown_menu_trigger_needs_an_element(ui_plugin: UIPlugin):
    """A trigger of anything but one element fails with the name of the component."""
    with pytest.raises(StyleError) as error:
        rx.ui.dropdown_menu.trigger("Options")
    assert str(error.value) == (
        "rx.ui.dropdown_menu.trigger: it is rendered as its child, so it needs "
        "exactly one child that is an element, such as a button."
    )
