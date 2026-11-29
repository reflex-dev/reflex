"""Tests for reflex_components_ui.components.dropdown_menu."""

import itertools
from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.components import _popup
from reflex_components_ui.components._menu import _CHEVRON
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx


@pytest.fixture(autouse=True)
def ids(monkeypatch: pytest.MonkeyPatch):
    """Number the popups of each test from one."""
    monkeypatch.setattr(_popup, "_ids", itertools.count(1))


def test_dropdown_menu(ui_plugin: UIPlugin):
    """A dropdown menu is its trigger, then a popover of items whose look the content hands its items and its sub-menus, which a script moves through."""
    menu = rx.ui.dropdown_menu
    component = menu.root(
        menu.trigger(rx.el.button("Options")),
        menu.content(
            menu.item("Edit", shortcut="⌘ E", text_value="Change"),
            menu.item("Delete", color_scheme="red", disabled=True),
            menu.separator(),
            menu.sub(menu.sub_trigger("More"), menu.sub_content(menu.item("Share"))),
            variant="soft",
            size="1",
            high_contrast=True,
            loop=True,
            side_offset=6,
        ),
        default_open=True,
    )
    assert component.render() == {
        "name": "Fragment",
        "props": [],
        "children": [
            {
                "name": '"button"',
                "props": [
                    '"aria-controls":"rx-dropdown-menu-2"',
                    '"aria-expanded":false',
                    '"aria-haspopup":"menu"',
                    '"data-state":"closed"',
                    "onKeyDown:menuTrigger",
                    'popovertarget:"rx-dropdown-menu-2"',
                ],
                "children": [{"contents": '"Options"'}],
            },
            {
                "name": '"div"',
                "props": [
                    "className:sx_47b417df9e_c",
                    '"data-default-open":true',
                    '"data-loop":true',
                    '"data-rx-popup":""',
                    'id:"rx-dropdown-menu-2"',
                    "onBeforeToggle:((event) => { (menuEvent)(event); (popupBeforeToggle)(event); })",
                    "onBlur:menuEvent",
                    "onClick:menuEvent",
                    "onKeyDown:menuEvent",
                    "onPointerLeave:menuEvent",
                    "onPointerMove:menuEvent",
                    "onToggle:menuEvent",
                    'popover:"auto"',
                    "ref:((popup) => menuSync(popup, null))",
                    'role:"menu"',
                    "tabIndex:-1",
                ],
                "children": [
                    {
                        "name": '"div"',
                        "props": ["className:sx_b8ae355be2_c"],
                        "children": [
                            {
                                "name": '"div"',
                                "props": ["className:sx_453162d43a_c"],
                                "children": [
                                    {
                                        "name": '"div"',
                                        "props": [
                                            "className:sx_da4b1b2e3f_c",
                                            '"data-text-value":"Change"',
                                            'role:"menuitem"',
                                            "tabIndex:-1",
                                        ],
                                        "children": [
                                            {"contents": '"Edit"'},
                                            {
                                                "name": '"div"',
                                                "props": ["className:sx_da7de3c8ae_c"],
                                                "children": [
                                                    {"contents": '"\\u2318 E"'}
                                                ],
                                            },
                                        ],
                                    },
                                    {
                                        "name": '"div"',
                                        "props": [
                                            '"aria-disabled":true',
                                            'className:sx_52d0500fbd_c + " " + reflexUIClasses_01ac7ed29f',
                                            'role:"menuitem"',
                                            "tabIndex:-1",
                                        ],
                                        "children": [{"contents": '"Delete"'}],
                                    },
                                    {
                                        "name": '"div"',
                                        "props": [
                                            '"aria-orientation":"horizontal"',
                                            "className:sx_834f03d11d_c",
                                            'role:"separator"',
                                        ],
                                        "children": [],
                                    },
                                    {
                                        "name": "Fragment",
                                        "props": [],
                                        "children": [
                                            {
                                                "name": '"div"',
                                                "props": [
                                                    '"aria-controls":"rx-menu-sub-1"',
                                                    '"aria-expanded":false',
                                                    '"aria-haspopup":"menu"',
                                                    "className:sx_da4b1b2e3f_c",
                                                    '"data-rx-opens":"rx-menu-sub-1"',
                                                    '"data-state":"closed"',
                                                    'role:"menuitem"',
                                                    "tabIndex:-1",
                                                ],
                                                "children": [
                                                    {"contents": '"More"'},
                                                    {
                                                        "name": '"div"',
                                                        "props": [
                                                            "className:sx_da7de3c8ae_c"
                                                        ],
                                                        "children": [
                                                            {
                                                                "name": '"svg"',
                                                                "props": [
                                                                    '"aria-hidden":true',
                                                                    "className:sx_ddf3393e61_c",
                                                                    'fill:"currentcolor"',
                                                                    'height:"9"',
                                                                    'viewBox:"0 0 9 9"',
                                                                    'width:"9"',
                                                                    'xmlns:"http://www.w3.org/2000/svg"',
                                                                ],
                                                                "children": [
                                                                    {
                                                                        "name": '"path"',
                                                                        "props": [
                                                                            f'd:"{_CHEVRON}"'
                                                                        ],
                                                                        "children": [],
                                                                    }
                                                                ],
                                                            }
                                                        ],
                                                    },
                                                ],
                                            },
                                            {
                                                "name": '"div"',
                                                "props": [
                                                    "className:sx_f920401ab7_c",
                                                    '"data-rx-popup":""',
                                                    'id:"rx-menu-sub-1"',
                                                    "onBeforeToggle:((event) => { (menuEvent)(event); (popupBeforeToggle)(event); })",
                                                    "onBlur:menuEvent",
                                                    "onClick:menuEvent",
                                                    "onKeyDown:menuEvent",
                                                    "onPointerLeave:menuEvent",
                                                    "onPointerMove:menuEvent",
                                                    "onToggle:menuEvent",
                                                    'popover:"auto"',
                                                    "ref:((popup) => menuSync(popup, null))",
                                                    'role:"menu"',
                                                    "tabIndex:-1",
                                                ],
                                                "children": [
                                                    {
                                                        "name": '"div"',
                                                        "props": [
                                                            "className:sx_b8ae355be2_c"
                                                        ],
                                                        "children": [
                                                            {
                                                                "name": '"div"',
                                                                "props": [
                                                                    "className:sx_453162d43a_c"
                                                                ],
                                                                "children": [
                                                                    {
                                                                        "name": '"div"',
                                                                        "props": [
                                                                            "className:sx_da4b1b2e3f_c",
                                                                            'role:"menuitem"',
                                                                            "tabIndex:-1",
                                                                        ],
                                                                        "children": [
                                                                            {
                                                                                "contents": '"Share"'
                                                                            }
                                                                        ],
                                                                    }
                                                                ],
                                                            }
                                                        ],
                                                    }
                                                ],
                                            },
                                        ],
                                    },
                                ],
                            }
                        ],
                    }
                ],
            },
        ],
    }


def test_dropdown_menu_styles(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The menu has the look of the menu of Radix Themes, its items the one of its items, as the menu hands them down."""
    menu = rx.ui.dropdown_menu
    component = menu.root(
        menu.trigger(rx.el.button("Options")), menu.content(menu.item("Edit"))
    )
    assert declared_styles(component) == [
        {},
        {},
        {
            "position": "fixed",
            "top": "auto",
            "right": "auto",
            "bottom": "auto",
            "left": "auto",
            "marginTop": "calc(var(--rx-popup-offset, 4px) + var(--rx-popup-snap-y, 0px))",
            "marginRight": "calc(0px - var(--rx-popup-snap-x, 0px))",
            "marginBottom": "calc(10px - var(--rx-popup-snap-y, 0px))",
            "marginLeft": "calc(var(--rx-popup-shift, 0px) + var(--rx-popup-snap-x, 0px))",
            "paddingTop": "0",
            "paddingRight": "0",
            "paddingBottom": "0",
            "paddingLeft": "0",
            "borderTopWidth": "0",
            "borderRightWidth": "0",
            "borderBottomWidth": "0",
            "borderLeftWidth": "0",
            "borderTopStyle": "solid",
            "borderRightStyle": "solid",
            "borderBottomStyle": "solid",
            "borderLeftStyle": "solid",
            "boxSizing": "border-box",
            "width": "max-content",
            "height": "auto",
            "maxWidth": "calc(100vw - 10px * 2)",
            "positionTryFallbacks": "flip-block, flip-inline",
            "opacity": {
                "default": 0,
                ":popover-open": {"default": 1, "@starting-style": 0},
            },
            "transform": {
                "default": "var(--rx-popup-from)",
                ":popover-open": {
                    "default": "none",
                    "@starting-style": "var(--rx-popup-from)",
                },
            },
            "transitionProperty": "opacity, transform, display, overlay",
            "transitionDuration": {
                "default": "0s",
                "@media (prefers-reduced-motion: no-preference)": {
                    "default": "100ms",
                    ":popover-open": "160ms",
                },
            },
            "transitionTimingFunction": "cubic-bezier(0.16, 1, 0.3, 1)",
            "color": "var(--gray-12)",
            "fontFamily": "var(--default-font-family)",
            "fontWeight": "var(--font-weight-regular)",
            "fontStyle": "normal",
            "textAlign": "start",
            "display": {"default": "none", ":popover-open": "flex"},
            "flexDirection": "column",
            "overflowX": "hidden",
            "overflowY": "hidden",
            "backgroundColor": "var(--color-panel-solid)",
            "boxShadow": "var(--shadow-5)",
            "outlineStyle": "none",
            "--base-menu-content-padding": "var(--space-2)",
            "--base-menu-item-padding-right": "var(--space-3)",
            "--base-menu-item-height": "var(--space-6)",
            "borderTopLeftRadius": "var(--radius-4)",
            "borderTopRightRadius": "var(--radius-4)",
            "borderBottomRightRadius": "var(--radius-4)",
            "borderBottomLeftRadius": "var(--radius-4)",
            "--rx-menu-font-size": "var(--font-size-2)",
            "--rx-menu-line-height": "var(--line-height-2)",
            "--rx-menu-letter-spacing": "var(--letter-spacing-2)",
            "--rx-menu-item-radius": "var(--radius-2)",
            "--rx-menu-icon-size": "calc(10px * var(--scaling))",
            "--base-menu-item-padding-left": "var(--space-3)",
            "positionArea": "bottom span-right",
            "maxHeight": "calc(100% - var(--rx-popup-offset, 4px) - 10px)",
            "--rx-popup-from": "translateY(-4px) scale(0.97)",
            "transformOrigin": "top left",
        },
        {
            "flexGrow": "1",
            "flexShrink": "1",
            "flexBasis": "0%",
            "minHeight": "0",
            "overflowX": "auto",
            "overflowY": "auto",
            "scrollbarWidth": "thin",
            "scrollbarColor": "var(--gray-a8) transparent",
        },
        {
            "flexGrow": "1",
            "flexShrink": "1",
            "flexBasis": "0%",
            "minWidth": "0",
            "minHeight": "0",
            "display": "flex",
            "flexDirection": "column",
            "overflowX": "auto",
            "overflowY": "auto",
            "padding": "var(--base-menu-content-padding)",
            "boxSizing": "border-box",
        },
        {
            "display": "flex",
            "alignItems": "center",
            "rowGap": "var(--space-2)",
            "columnGap": "var(--space-2)",
            "height": "var(--base-menu-item-height)",
            "paddingLeft": "var(--base-menu-item-padding-left)",
            "paddingRight": "var(--base-menu-item-padding-right)",
            "boxSizing": "border-box",
            "position": "relative",
            "outlineStyle": "none",
            "outlineWidth": "medium",
            "outlineColor": "currentColor",
            "scrollMarginTop": "var(--base-menu-content-padding)",
            "scrollMarginBottom": "var(--base-menu-content-padding)",
            "userSelect": "none",
            "cursor": {
                "default": "var(--cursor-menu-item)",
                "[aria-disabled='true']": "default",
            },
            "pointerEvents": {"default": "auto", "[aria-disabled='true']": "none"},
            "fontSize": "var(--rx-menu-font-size)",
            "lineHeight": "var(--rx-menu-line-height)",
            "letterSpacing": "var(--rx-menu-letter-spacing)",
            "borderRadius": "var(--rx-menu-item-radius)",
            "color": {
                "[aria-disabled='true']": "var(--gray-a8)",
                ":focus": "var(--accent-contrast)",
            },
            "--rx-menu-shortcut-color": {
                "default": "var(--gray-a11)",
                ":focus": "currentColor",
                "[aria-disabled='true']": "currentColor",
                "[data-state='open']": "currentColor",
            },
            "--rx-menu-chevron-color": {
                "default": "var(--gray-12)",
                ":focus": "var(--accent-contrast)",
            },
            "--rx-menu-check": {
                "default": "none",
                "[aria-checked='true']": "inline-flex",
            },
            "backgroundColor": {
                ":focus": "var(--accent-9)",
                ":not(:focus)[data-state='open']": "var(--gray-a3)",
            },
        },
    ]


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

    @rx.event
    def escaped(self):
        """Hear Escape."""


def test_dropdown_menu_bound_to_state(ui_plugin: UIPlugin):
    """A menu bound to state hands its script its state, and what it does when it opens, closes or is dismissed; a choice is a press on the item."""
    name = MenuState.get_full_name()
    menu = rx.ui.dropdown_menu
    component = menu.root(
        menu.trigger(rx.el.button("Options")),
        menu.content(
            menu.item("Edit", on_select=MenuState.escaped),
            on_escape_key_down=MenuState.escaped,
        ),
        open=MenuState.shown,
        on_open_change=MenuState.set_shown,
    )
    _, content = component.render()["children"]
    on = (
        f'({{ open: ((_ev_0) => (addEvents([(ReflexEvent("{name}.set_shown", '
        '({ ["shown"] : _ev_0 }), ({  })))], [_ev_0], ({  })))), escape: '
        f'((...args) => (addEvents([(ReflexEvent("{name}.escaped", ({{  }}), '
        "({  })))], args, ({  })))) })"
    )
    assert content["props"] == [
        "className:sx_2c641f6169_c",
        '"data-rx-popup":""',
        'id:"rx-dropdown-menu-1"',
        f"onBeforeToggle:((event) => {{ (((event) => menuEvent(event, {on})))(event); (popupBeforeToggle)(event); }})",
        f"onBlur:((event) => menuEvent(event, {on}))",
        f"onClick:((event) => menuEvent(event, {on}))",
        f"onKeyDown:((event) => menuEvent(event, {on}))",
        f"onPointerLeave:((event) => menuEvent(event, {on}))",
        f"onPointerMove:((event) => menuEvent(event, {on}))",
        f"onToggle:((event) => menuEvent(event, {on}))",
        'popover:"auto"',
        f"ref:((popup) => menuSync(popup, {MenuState.shown!s}))",
        'role:"menu"',
        "tabIndex:-1",
    ]
    item = content["children"][0]["children"][0]["children"][0]
    assert item["props"] == [
        "className:sx_85bc40da55_c",
        (
            f'onClick:((...args) => (addEvents([(ReflexEvent("{name}.escaped", '
            "({  }), ({  })))], args, ({  }))))"
        ),
        'role:"menuitem"',
        "tabIndex:-1",
    ]


def test_dropdown_menu_imports_its_script(ui_plugin: UIPlugin):
    """A page with a menu loads the script of the menus, and what puts a popup on whole pixels."""
    menu = rx.ui.dropdown_menu
    component = menu.root(
        menu.trigger(rx.el.button("Options")), menu.content(menu.item("Edit"))
    )
    imports = component._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "behaviors" in module
    } == {
        "$/reflex-ui/behaviors/menu.js": [
            ImportVar(tag="menuTrigger"),
            ImportVar(tag="menuSync"),
            ImportVar(tag="menuEvent"),
        ],
        "$/reflex-ui/behaviors/popup.js": [ImportVar(tag="popupBeforeToggle")],
    }


def test_menu_is_the_dropdown_menu(ui_plugin: UIPlugin):
    """rx.ui.menu is rx.ui.dropdown_menu, as rx.menu is rx.dropdown_menu."""
    assert rx.ui.menu is rx.ui.dropdown_menu


def test_dropdown_menu_trigger_needs_an_element(ui_plugin: UIPlugin):
    """A trigger of anything but one element fails with the name of the component."""
    with pytest.raises(StyleError) as error:
        rx.ui.dropdown_menu.trigger("Options")
    assert str(error.value) == (
        "rx.ui.dropdown_menu.trigger: it is rendered as its child, so it needs exactly "
        "one child that is an element, such as a button."
    )
