"""Tests for reflex_components_ui.components.menubar."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.config import get_config
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

MENU = "@ui-sdk/react@0.1.0-beta.17/menu"
MENUBAR = "@ui-sdk/react@0.1.0-beta.17/menubar"

mb = rx.ui.menubar

# The element that scrolls the items of a menu, and the one that holds them.
SCROLL, VIEWPORT = "className:sx_b8ae355be2_c", "className:sx_453162d43a_c"

# The check a checkbox or radio item shows before its text while checked.
CHECK = {
    "name": '"span"',
    "props": ["className:sx_0796999dae_c"],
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
                        (
                            'd:"M8.53547 0.62293C8.88226 0.849446 8.97976 1.3142 '
                            "8.75325 1.66099L4.5083 8.1599C4.38833 8.34356 4.19397 "
                            "8.4655 3.9764 8.49358C3.75883 8.52167 3.53987 8.45309 "
                            "3.3772 8.30591L0.616113 5.80777C0.308959 5.52987 "
                            "0.285246 5.05559 0.563148 4.74844C0.84105 4.44128 "
                            "1.31533 4.41757 1.62249 4.69547L3.73256 6.60459L7.49741 "
                            '0.840706C7.72393 0.493916 8.18868 0.396414 8.53547 0.62293Z"'
                        ),
                        'fillRule:"evenodd"',
                    ],
                    "children": [],
                }
            ],
        }
    ],
}


class MenubarState(rx.State):
    """What a menubar is bound to."""

    ruler: bool = False

    @rx.event
    def set_ruler(self, ruler: bool):
        """Follow whether a menu is open.

        Args:
            ruler: Whether it is open.
        """
        self.ruler = ruler

    @rx.event
    def choose(self, value: str):
        """Follow an item that runs.

        Args:
            value: The value of the item.
        """

    @rx.event
    def toggle(self, checked: bool, value: str):
        """Follow a checkbox item of the menu.

        Args:
            checked: Whether it is checked.
            value: The value of the item.
        """


def _menu(*items: Any, **props: Any) -> dict[str, Any]:
    """The render of the content of a menu: its items inside what scrolls them.

    Args:
        *items: The renders of the items.
        **props: The class name and other props of the content, in order.

    Returns:
        The render.
    """
    return {
        "name": "UISDKMenuContent",
        "props": list(props.values()),
        "children": [
            {
                "name": '"div"',
                "props": [SCROLL],
                "children": [
                    {"name": '"div"', "props": [VIEWPORT], "children": list(items)}
                ],
            }
        ],
    }


def test_menubar(ui_plugin: UIPlugin):
    """The bar is UI SDK's, and each menu in it the parts of UI SDK's menu.

    An item hands its shortcut to UI SDK, which shows its keys and binds
    nothing; the content is lined up with the start of its trigger.
    """
    component = mb.root(
        mb.menu(
            mb.trigger("File", shortcut="alt+f", id="file"),
            mb.content(
                mb.item("New", value="new", shortcut="mod+n", destructive=True),
                mb.group(mb.item(mb.item_icon("+", mirror=True), "Add", label="Add")),
                mb.separator(),
                size="1",
                variant="soft",
                side="right",
            ),
            loop=False,
            modal=True,
            delay=0,
        ),
        orientation="vertical",
        loop=True,
        disabled=False,
        modal="pointer",
        aria_label="App",
    )
    assert component.render() == {
        "name": "UISDKMenubar",
        "props": [
            '"aria-label":"App"',
            "className:sx_e39bd9bfea_c",
            "disabled:false",
            "loop:true",
            'modal:"pointer"',
            'orientation:"vertical"',
        ],
        "children": [
            {
                "name": "UISDKMenu",
                "props": ["delay:0", "loop:false", "modal:true"],
                "children": [
                    {
                        "name": "UISDKMenuTrigger",
                        "props": [
                            "className:sx_0426afec60_c",
                            'id:"file"',
                            "ref:ref_file",
                            'shortcut:"alt+f"',
                        ],
                        "children": [{"contents": '"File"'}],
                    },
                    _menu(
                        {
                            "name": "UISDKMenuItem",
                            "props": [
                                "className:sx_5c93cdaf19_c",
                                '"data-rx-menu-item":""',
                                "destructive:true",
                                'shortcut:"mod+n"',
                                'value:"new"',
                            ],
                            "children": [{"contents": '"New"'}],
                        },
                        {
                            "name": "UISDKMenuGroup",
                            "props": [],
                            "children": [
                                {
                                    "name": "UISDKMenuItem",
                                    "props": [
                                        "className:sx_5c93cdaf19_c",
                                        '"data-rx-menu-item":""',
                                        'label:"Add"',
                                    ],
                                    "children": [
                                        {
                                            "name": "UISDKMenuItemIcon",
                                            "props": [
                                                "className:sx_99927af2f0_c",
                                                "mirror:true",
                                            ],
                                            "children": [{"contents": '"+"'}],
                                        },
                                        {"contents": '"Add"'},
                                    ],
                                },
                            ],
                        },
                        {
                            "name": "UISDKMenuSeparator",
                            "props": ["className:sx_834f03d11d_c"],
                            "children": [],
                        },
                        align='align:"start"',
                        class_name="className:sx_94fcdb63b8_c",
                        collision="collisionPadding:10",
                        side='side:"right"',
                        offset="sideOffset:4",
                    ),
                ],
            }
        ],
    }


def test_menubar_hands_its_size_to_its_triggers(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The size of the bar sizes its triggers, and a trigger whose menu is open is tinted."""
    component = mb.root(
        mb.menu(mb.trigger("File")), size="3", variant="ghost", color_scheme="ruby"
    )
    bar, menu, trigger = declared_styles(component)
    assert (
        bar["--menubar-trigger-height"],
        bar["--menubar-trigger-padding-x"],
        bar["flexDirection"],
        "boxShadow" in bar,
        menu,
        trigger["height"],
        trigger["backgroundColor"],
        trigger["color"],
    ) == (
        "var(--space-7)",
        "var(--space-4)",
        {"default": "row", "[data-orientation='vertical']": "column"},
        False,
        {},
        "var(--menubar-trigger-height)",
        {
            "default": "transparent",
            "@media (hover: hover)": {
                ":hover:not([aria-disabled='true'])": "var(--gray-a3)"
            },
            "[data-open]": "var(--accent-a4)",
        },
        {
            "default": "inherit",
            "[data-open]": "var(--accent-a11)",
            "[aria-disabled='true']": "var(--gray-a8)",
        },
    )


def test_menubar_checked_items(ui_plugin: UIPlugin):
    """Checkbox and radio items show a check unless they hold an indicator of their own.

    They keep their menu open, as UI SDK does, unless they are told otherwise.
    """
    content = mb.content(
        mb.checkbox_item("Ruler", value="ruler", default_checked=True),
        mb.radio_group(
            mb.group_label("Theme"),
            mb.radio_item(
                mb.item_indicator("•", keep_mounted=True), "Light", value="l"
            ),
            mb.radio_item("Dark", value="d", close_on_select=True),
            default_value="l",
            name="theme",
        ),
    )
    viewport = content.render()["children"][0]["children"][0]
    assert viewport["children"] == [
        {
            "name": "UISDKMenuCheckboxItem",
            "props": [
                "className:sx_b9894c01e4_c",
                "defaultChecked:true",
                'value:"ruler"',
            ],
            "children": [CHECK, {"contents": '"Ruler"'}],
        },
        {
            "name": "UISDKMenuRadioGroup",
            "props": ['defaultValue:"l"', 'name:"theme"'],
            "children": [
                {
                    "name": "UISDKMenuGroupLabel",
                    "props": ["className:sx_b13742d240_c"],
                    "children": [{"contents": '"Theme"'}],
                },
                {
                    "name": "UISDKMenuRadioItem",
                    "props": ["className:sx_b9894c01e4_c", 'value:"l"'],
                    "children": [
                        {
                            "name": "UISDKMenuItemIndicator",
                            "props": ["className:sx_9d79a91fea_c", "keepMounted:true"],
                            "children": [{"contents": '"\\u2022"'}],
                        },
                        {"contents": '"Light"'},
                    ],
                },
                {
                    "name": "UISDKMenuRadioItem",
                    "props": [
                        "className:sx_b9894c01e4_c",
                        "closeOnSelect:true",
                        'value:"d"',
                    ],
                    "children": [CHECK, {"contents": '"Dark"'}],
                },
            ],
        },
    ]


def test_menubar_sub_menu(ui_plugin: UIPlugin):
    """A submenu is UI SDK's, its first item level with its trigger, in the look of its menu."""
    sub = mb.sub(
        mb.sub_trigger("Share", disabled=True),
        mb.sub_content(mb.item("Mail"), keep_mounted=True, final_focus="none"),
        delay=0,
        default_open=True,
    )
    mb.content(sub, size="1")
    rendered = sub.render()
    assert (rendered["name"], rendered["props"]) == (
        "UISDKMenuSub",
        ["defaultOpen:true", "delay:0"],
    )
    trigger, content = rendered["children"]
    assert (trigger["name"], trigger["props"], content["name"], content["props"]) == (
        "UISDKMenuSubTrigger",
        ["className:sx_b9894c01e4_c", "disabled:true"],
        "UISDKMenuSubContent",
        [
            "alignOffset:-4",
            "className:sx_94fcdb63b8_c",
            "collisionPadding:10",
            'finalFocus:"none"',
            "keepMounted:true",
            "sideOffset:1",
        ],
    )


def test_menubar_events_bound_to_state(ui_plugin: UIPlugin):
    """A menu hands an item's value to its handler, and a checkbox item's value as the second argument."""
    menu = mb.menu(
        on_action=MenubarState.choose,
        on_checked_change=MenubarState.toggle,
        on_open_change=MenubarState.set_ruler,
    )
    prefix = (
        "reflex___state____state.tests___units___reflex_components_ui___"
        "components___test_menubar____menubar_state"
    )
    assert menu.render()["props"] == [
        (
            f'onAction:((_ev_0) => (addEvents([(ReflexEvent("{prefix}.choose", '
            '({ ["value"] : _ev_0 }), ({  })))], [_ev_0], ({  }))))'
        ),
        (
            "onCheckedChange:((_checked, _details) => (addEvents([(ReflexEvent("
            f'"{prefix}.toggle", ({{ ["checked"] : _checked, ["value"] : '
            '_details?.["value"] }), ({  })))], [_checked, _details], ({  }))))'
        ),
        (
            "onOpenChange:((value, details) => { const change = ((_ev_0, _ev_1) => "
            f'(addEvents([(ReflexEvent("{prefix}.set_ruler", ({{ ["ruler"] : _ev_0 }}), '
            "({  })))], [_ev_0, _ev_1], ({  })))), openAutoFocus = undefined, "
            "closeAutoFocus = undefined, escape = undefined, outside = undefined, "
            "focusOutside = undefined, interact = undefined; "
            'if (details?.reason === "escape-key") escape?.(); if (details?.reason '
            '=== "outside-press") { outside?.(); interact?.(); } if (details?.reason '
            '=== "focus-out") { focusOutside?.(); interact?.(); } change?.(value, details); '
            "if (value) openAutoFocus?.(); else closeAutoFocus?.(); })"
        ),
    ]


def test_menubar_imports_ui_sdk(ui_plugin: UIPlugin):
    """The bar comes from its own entry, and its menus from the menu's."""
    component = mb.root(mb.menu(mb.trigger("File"), mb.content(mb.item("New"))))
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        MENUBAR: [ImportVar(tag="Menubar", alias="UISDKMenubar")],
        MENU: [
            ImportVar(tag="Menu", alias="UISDKMenu"),
            ImportVar(tag="MenuTrigger", alias="UISDKMenuTrigger"),
            ImportVar(tag="MenuContent", alias="UISDKMenuContent"),
            ImportVar(tag="MenuItem", alias="UISDKMenuItem"),
        ],
    }


def test_menubar_refuses_a_size_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        mb.root(size="4")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.menubar.root: unknown size "4". The values are "1", "2", "3".'
    )


def test_menubar_check_shows_on_a_checked_item_alone_under_every_look(
    monkeypatch: pytest.MonkeyPatch,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
):
    """A checkbox item's check shows while it is checked, with no look as with Radix's."""
    monkeypatch.setattr(
        get_config(), "plugins", [UIPlugin(theme=rx.ui.Theme(look="none"))]
    )
    item, indicator, *_ = declared_styles(mb.checkbox_item("Ruler"))
    assert (item, indicator) == (
        {
            "--rx-menu-check": {
                "default": "none",
                "[aria-checked='true']": "inline-flex",
            }
        },
        {"display": "var(--rx-menu-check)"},
    )
