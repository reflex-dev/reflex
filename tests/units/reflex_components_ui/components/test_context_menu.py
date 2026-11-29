"""Tests for reflex_components_ui.components.context_menu."""

import itertools
from collections.abc import Callable
from typing import Any

import pytest
from reflex_components_ui.components import _popup
from reflex_components_ui.components.radio_group import RadioGroupRoot
from reflex_components_ui.components.select import _CHECK
from reflex_components_ui.plugin import UIPlugin

import reflex as rx


@pytest.fixture(autouse=True)
def ids(monkeypatch: pytest.MonkeyPatch):
    """Number the popups of each test from one."""
    monkeypatch.setattr(_popup, "_ids", itertools.count(1))


def test_context_menu(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """A context menu is the element it is on, the point it opens at, then a popover of items; a checkbox item says whether it is checked, and the menu leaves room for its check."""
    menu = rx.ui.context_menu
    component = menu.root(
        menu.trigger(rx.el.div("Area"), disabled=True),
        menu.content(
            menu.item("Copy"),
            menu.checkbox("Grid", default_checked=True, shortcut="⌘ G"),
            menu.label("View"),
            menu.group(menu.item("Zoom")),
            menu.separator(),
        ),
    )
    assert component.render() == {
        "name": "Fragment",
        "props": [],
        "children": [
            {
                "name": '"div"',
                "props": [
                    '"data-disabled":(true ? "" : undefined)',
                    '"data-rx-opens":"rx-context-menu-1"',
                    '"data-state":"closed"',
                    "onContextMenu:menuContext",
                ],
                "children": [{"contents": '"Area"'}],
            },
            {
                "name": "Fragment",
                "props": [],
                "children": [
                    {
                        "name": '"span"',
                        "props": ['"aria-hidden":true', "className:sx_7e3d745d7a_c"],
                        "children": [],
                    },
                    {
                        "name": '"div"',
                        "props": [
                            "className:sx_5dd7216c67_c",
                            '"data-rx-popup":""',
                            'id:"rx-context-menu-1"',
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
                                                    "className:sx_85bc40da55_c",
                                                    'role:"menuitem"',
                                                    "tabIndex:-1",
                                                ],
                                                "children": [{"contents": '"Copy"'}],
                                            },
                                            {
                                                "name": '"div"',
                                                "props": [
                                                    '"aria-checked":true',
                                                    "className:sx_85bc40da55_c",
                                                    '"data-state":(true ? "checked" : "unchecked")',
                                                    "onClick:((event) => menuCheck(event, null, false))",
                                                    'role:"menuitemcheckbox"',
                                                    "tabIndex:-1",
                                                ],
                                                "children": [
                                                    {"contents": '"Grid"'},
                                                    {
                                                        "name": '"span"',
                                                        "props": [
                                                            "className:sx_0796999dae_c"
                                                        ],
                                                        "children": [
                                                            {
                                                                "name": '"svg"',
                                                                "props": [
                                                                    '"aria-hidden":true',
                                                                    "className:sx_2f40c68fbd_c",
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
                                                                            'clipRule:"evenodd"',
                                                                            f'd:"{_CHECK}"',
                                                                            'fillRule:"evenodd"',
                                                                        ],
                                                                        "children": [],
                                                                    }
                                                                ],
                                                            }
                                                        ],
                                                    },
                                                    {
                                                        "name": '"div"',
                                                        "props": [
                                                            "className:sx_da7de3c8ae_c"
                                                        ],
                                                        "children": [
                                                            {"contents": '"\\u2318 G"'}
                                                        ],
                                                    },
                                                ],
                                            },
                                            {
                                                "name": '"div"',
                                                "props": ["className:sx_b13742d240_c"],
                                                "children": [{"contents": '"View"'}],
                                            },
                                            {
                                                "name": '"div"',
                                                "props": ['role:"group"'],
                                                "children": [
                                                    {
                                                        "name": '"div"',
                                                        "props": [
                                                            "className:sx_85bc40da55_c",
                                                            'role:"menuitem"',
                                                            "tabIndex:-1",
                                                        ],
                                                        "children": [
                                                            {"contents": '"Zoom"'}
                                                        ],
                                                    }
                                                ],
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
    # The items, the check, the shortcut, the label and the separator.
    assert declared_styles(component)[3:] == [
        {
            "position": "fixed",
            "top": "auto",
            "right": "auto",
            "bottom": "auto",
            "left": "auto",
            "marginTop": "calc(var(--rx-popup-shift, 0px) + var(--rx-popup-snap-y, 0px))",
            "marginRight": "calc(10px - var(--rx-popup-snap-x, 0px))",
            "marginBottom": "calc(0px - var(--rx-popup-snap-y, 0px))",
            "marginLeft": "calc(var(--rx-popup-offset, 2px) + var(--rx-popup-snap-x, 0px))",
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
            "maxWidth": "calc(100% - var(--rx-popup-offset, 2px) - 10px)",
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
            "--rx-popup-shift": "-8px",
            "--base-menu-item-padding-left": "var(--space-5)",
            "positionArea": "right span-bottom",
            "--rx-popup-from": "translateX(-4px) scale(0.97)",
            "transformOrigin": "left top",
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
        {
            "position": "absolute",
            "left": "0",
            "width": "var(--base-menu-item-padding-left)",
            "display": "var(--rx-menu-check)",
            "alignItems": "center",
            "justifyContent": "center",
        },
        {"width": "var(--rx-menu-icon-size)", "height": "var(--rx-menu-icon-size)"},
        {
            "display": "flex",
            "alignItems": "center",
            "marginLeft": "auto",
            "paddingLeft": "var(--space-4)",
            "color": "var(--rx-menu-shortcut-color)",
        },
        {
            "display": "flex",
            "alignItems": "center",
            "height": "var(--base-menu-item-height)",
            "paddingLeft": "var(--base-menu-item-padding-left)",
            "paddingRight": "var(--base-menu-item-padding-right)",
            "boxSizing": "border-box",
            "color": "var(--gray-a10)",
            "userSelect": "none",
            "cursor": "default",
            "fontSize": "var(--rx-menu-font-size)",
            "lineHeight": "var(--rx-menu-line-height)",
            "letterSpacing": "var(--rx-menu-letter-spacing)",
            "marginTop": {
                ":is(:is([role=menuitem], [role=menuitemcheckbox]) + *)": "var(--space-2)"
            },
        },
        {},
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
        {
            "height": "1px",
            "marginTop": "var(--space-2)",
            "marginBottom": "var(--space-2)",
            "marginLeft": "var(--base-menu-item-padding-left)",
            "marginRight": "var(--base-menu-item-padding-right)",
            "backgroundColor": "var(--gray-a6)",
        },
    ]


class GridState(rx.State):
    """What a checkbox item and a radio group are bound to."""

    grid: bool = True
    unit: str = "a"

    @rx.event
    def set_unit(self, unit: str):
        """Follow the group.

        Args:
            unit: The value of the group.
        """
        self.unit = unit

    @rx.event
    def set_grid(self, grid: bool):
        """Follow the item.

        Args:
            grid: Whether it is checked.
        """
        self.grid = grid


def test_context_menu_checkbox_bound_to_state(ui_plugin: UIPlugin):
    """A checkbox item bound to state shows the state, and hands its script what it does when it changes."""
    name = GridState.get_full_name()
    item = rx.ui.context_menu.checkbox(
        "Grid", checked=GridState.grid, on_change=GridState.set_grid
    )
    assert item.render()["props"] == [
        f'"aria-checked":{GridState.grid!s}',
        "className:sx_85bc40da55_c",
        f'"data-state":({GridState.grid!s} ? "checked" : "unchecked")',
        (
            "onClick:((event) => menuCheck(event, ((_ev_0) => (addEvents("
            f'[(ReflexEvent("{name}.set_grid", ({{ ["grid"] : _ev_0 }}), ({{  }})))], '
            "[_ev_0], ({  })))), true))"
        ),
        'role:"menuitemcheckbox"',
        "tabIndex:-1",
    ]


def test_context_menu_radio_is_a_radio_group(ui_plugin: UIPlugin):
    """rx.ui.context_menu.radio is a group of radio buttons from its items, as rx.context_menu.radio is."""
    assert isinstance(rx.ui.context_menu.radio(["a", "b"]), RadioGroupRoot)


def test_context_menu_radio_group_hears_no_change_of_its_own(ui_plugin: UIPlugin):
    """A radio group of a menu is a group to assistive technology, and its change is the business of its items, as in Radix."""
    group = rx.ui.context_menu.radio_group(
        rx.el.input(type="checkbox"), value=GridState.unit, on_change=GridState.set_unit
    )
    assert group.render()["props"] == ['role:"group"']
