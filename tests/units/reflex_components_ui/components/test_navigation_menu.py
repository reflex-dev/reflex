"""Tests for reflex_components_ui.components.navigation_menu."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

NAVIGATION_MENU = "@ui-sdk/react@0.1.0-beta.17/navigation-menu"

# The chevron of a trigger, which turns over while its panel is open.
CHEVRON = {
    "name": '"svg"',
    "props": [
        '"aria-hidden":true',
        "className:sx_63b15ad203_c",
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
                (
                    'd:"M0.135232 3.15803C0.324102 2.95657 0.640521 2.94637 0.841971 '
                    "3.13523L4.5 6.56464L8.158 3.13523C8.3595 2.94637 8.6759 2.95657 "
                    "8.8648 3.15803C9.0536 3.35949 9.0434 3.67591 8.842 3.86477L4.84197 "
                    "7.6148C4.64964 7.7951 4.35036 7.7951 4.15803 7.6148L0.158031 "
                    '3.86477C-0.0434285 3.67591 -0.0536285 3.35949 0.135232 3.15803Z"'
                )
            ],
            "children": [],
        }
    ],
}


class NavigationMenuState(rx.State):
    """What a navigation menu is bound to."""

    section: str | None = None

    @rx.event
    def set_section(self, section: str | None):
        """Follow the navigation menu.

        Args:
            section: The value of the open item, or None.
        """
        self.section = section


def test_navigation_menu(ui_plugin: UIPlugin):
    """The parts are those of UI SDK, under its names, with the props it takes.

    A panel is placed with the gap and the room of Radix Themes where it is
    given none, and a link inside a panel is a row of it.
    """
    nm = rx.ui.navigation_menu
    component = nm.root(
        nm.list(
            nm.item(
                nm.trigger("Products", disabled=False),
                nm.content(
                    nm.link(
                        nm.link_icon("→", mirror=True),
                        "Analytics",
                        href="/a",
                        close_on_select=False,
                    ),
                    side="right",
                    align="end",
                    side_offset=4,
                    align_offset=2,
                    collision_padding=6,
                    arrow_padding=3,
                    anchor="#bar",
                    keep_mounted=True,
                    hidden_until_found=True,
                ),
                value="products",
            ),
            nm.item(nm.link("Blog", href="/blog", current=True)),
        ),
        nm.viewport(),
        nm.indicator(),
        default_value="products",
        delay=50,
        close_delay=100,
        open_on_hover=False,
        close_on_select=True,
        orientation="vertical",
        size="1",
        color_scheme="ruby",
        aria_label="Main",
    )
    assert component.render() == {
        "name": "UISDKNavigationMenu",
        "props": [
            '"aria-label":"Main"',
            'className:sx_7ab8fa063b_c + " " + reflexUIClasses_e201574881',
            "closeDelay:100",
            "closeOnSelect:true",
            'defaultValue:"products"',
            "delay:50",
            "openOnHover:false",
            'orientation:"vertical"',
        ],
        "children": [
            {
                "name": "UISDKNavigationMenuList",
                "props": ["className:sx_2b7724cd72_c"],
                "children": [
                    {
                        "name": "UISDKNavigationMenuItem",
                        "props": ["className:sx_39a49a9866_c", 'value:"products"'],
                        "children": [
                            {
                                "name": "UISDKNavigationMenuTrigger",
                                "props": [
                                    "className:sx_ad6b7590f1_c",
                                    "disabled:false",
                                ],
                                "children": [{"contents": '"Products"'}, CHEVRON],
                            },
                            {
                                "name": "UISDKNavigationMenuContent",
                                "props": [
                                    'align:"end"',
                                    "alignOffset:2",
                                    'anchor:"#bar"',
                                    "arrowPadding:3",
                                    "className:sx_8b8550297c_c",
                                    "collisionPadding:6",
                                    "hiddenUntilFound:true",
                                    "keepMounted:true",
                                    'side:"right"',
                                    "sideOffset:4",
                                ],
                                "children": [
                                    {
                                        "name": "UISDKNavigationMenuLink",
                                        "props": [
                                            "className:sx_5f526b8825_c",
                                            "closeOnSelect:false",
                                            'href:"/a"',
                                        ],
                                        "children": [
                                            {
                                                "name": "UISDKNavigationMenuLinkIcon",
                                                "props": [
                                                    "className:sx_473c263b01_c",
                                                    "mirror:true",
                                                ],
                                                "children": [{"contents": '"\\u2192"'}],
                                            },
                                            {"contents": '"Analytics"'},
                                        ],
                                    }
                                ],
                            },
                        ],
                    },
                    {
                        "name": "UISDKNavigationMenuItem",
                        "props": ["className:sx_39a49a9866_c"],
                        "children": [
                            {
                                "name": "UISDKNavigationMenuLink",
                                "props": [
                                    "className:sx_e99b79e4ba_c",
                                    "current:true",
                                    'href:"/blog"',
                                ],
                                "children": [{"contents": '"Blog"'}],
                            }
                        ],
                    },
                ],
            },
            {
                "name": "UISDKNavigationMenuViewport",
                "props": [
                    "className:sx_7b7541ac1c_c",
                    "collisionPadding:10",
                    "sideOffset:8",
                ],
                "children": [],
            },
            {
                "name": "UISDKNavigationMenuIndicator",
                "props": ["className:sx_c15983ec5f_c"],
                "children": [],
            },
        ],
    }


def test_navigation_menu_panel_is_a_popup_without_a_viewport(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """Without a viewport a panel is a popup of its own; in one it sits at its corner."""
    nm = rx.ui.navigation_menu

    def content(*parts: Any) -> dict[str, Any]:
        styles = declared_styles(
            nm.root(nm.list(nm.item(nm.content(nm.link("A", href="/a")))), *parts)
        )
        return styles[3]

    alone, in_viewport = content(), content(nm.viewport())
    assert (
        alone["position"],
        alone["backgroundColor"],
        in_viewport["position"],
        in_viewport["top"],
        in_viewport["insetInlineStart"],
        in_viewport["transform"],
    ) == (
        "fixed",
        "var(--color-panel-solid)",
        "absolute",
        "0",
        "0",
        {
            "default": "none",
            "[data-starting-style]": "var(--rx-navigation-menu-from, none)",
            "[data-ending-style]": "var(--rx-navigation-menu-to, none)",
        },
    )
    assert "backgroundColor" not in in_viewport


def test_navigation_menu_link_is_a_row_of_a_panel(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """A link of the list is a ghost button; one in a panel is a row with room for a description."""
    nm = rx.ui.navigation_menu
    (in_list,) = declared_styles(nm.link("Blog", href="/blog"))
    _, in_panel = declared_styles(nm.content(nm.link("Analytics", href="/a")))
    assert (
        in_list["height"],
        in_list["color"],
        in_panel["height"],
        in_panel["flexDirection"],
    ) == (
        "var(--navigation-menu-item-height)",
        {
            "default": "var(--gray-12)",
            "[data-current]": "var(--accent-a11)",
            "[data-disabled]": "var(--gray-a8)",
        },
        "auto",
        "column",
    )


def test_navigation_menu_bound_to_state(ui_plugin: UIPlugin):
    """A menu bound to state takes the open item, and hands a change to its handlers."""
    component = rx.ui.navigation_menu.root(
        value=NavigationMenuState.section,
        on_value_change=NavigationMenuState.set_section,
        on_open_change_complete=rx.console_log("done"),
    )
    assert component.render()["props"] == [
        "className:sx_46e53a796c_c",
        (
            "onOpenChangeComplete:((_ev_0) => (addEvents([(ReflexEvent("
            '"_call_function", ({ ["function"] : (() => (console?.["log"]("done"))), '
            '["callback"] : null }), ({  })))], [_ev_0], ({  }))))'
        ),
        (
            # The details of a change follow the value.
            "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
            '"reflex___state____state.tests___units___reflex_components_ui___'
            'components___test_navigation_menu____navigation_menu_state.set_section", '
            '({ ["section"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], ({  }))))'
        ),
        # Bound to state, it is shown the value it last reported until state answers.
        "rxAs:UISDKNavigationMenu",
        'rxChange:"onValueChange"',
        'rxValue:"value"',
        (
            "value:reflex___state____state__tests___units___reflex_components_ui___"
            "components___test_navigation_menu____navigation_menu_state.section_rx_state_"
        ),
    ]


def test_navigation_menu_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a navigation menu imports the parts it renders from their own entry."""
    nm = rx.ui.navigation_menu
    component = nm.root(nm.list(nm.item(nm.link("Blog", href="/blog"))))
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        NAVIGATION_MENU: [
            ImportVar(tag="NavigationMenu", alias="UISDKNavigationMenu"),
            ImportVar(tag="NavigationMenuList", alias="UISDKNavigationMenuList"),
            ImportVar(tag="NavigationMenuItem", alias="UISDKNavigationMenuItem"),
            ImportVar(tag="NavigationMenuLink", alias="UISDKNavigationMenuLink"),
        ],
    }


def test_navigation_menu_refuses_a_size_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.navigation_menu.root(size="3")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.navigation_menu.root: unknown size "3". The values are "1", "2".'
    )
