"""Tests for reflex_components_ui.components.context_menu."""

from typing import Any, Literal

import pytest
from reflex_base.components.component import Component
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.components.radio_group import RadioGroupRoot
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from tests.units.reflex_components_ui.render import tree

MENU = "@ui-sdk/react@0.1.0-beta.17/menu"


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


def test_context_menu(ui_plugin: UIPlugin):
    """A context menu is the parts of UI SDK: its area is the element it is on, and the menu opens beside the pointer.

    The placement of Radix Themes is the default: right of the pointer, 2px
    from it and as far up as the padding of the menu, 10px from the edges. A
    checkbox item closes the menu when it is chosen, as in Radix, and keeps
    its state under a value of its own. The direction is the page's.
    """
    menu = rx.ui.context_menu
    component = menu.root(
        menu.trigger(rx.el.div("Area"), disabled=True),
        menu.content(
            menu.item("Copy"),
            menu.checkbox("Grid", default_checked=True, shortcut="⌘ G"),
            menu.label("View"),
            menu.group(menu.item("Zoom")),
            menu.separator(),
            menu.sub(
                menu.sub_trigger("Share"),
                menu.sub_content(menu.item("Email")),
            ),
            size="1",
            variant="soft",
            sticky="always",
        ),
        modal=False,
        dir="rtl",
    )
    item = "className:sx_5c93cdaf19_c"
    value = component.children[1].children[0].children[0].children[1]._key  # pyright: ignore[reportAttributeAccessIssue]
    assert tree(component.render()) == (
        "UISDKMenu",
        ["loop:false", "modal:false"],
        [
            (
                "UISDKMenuContextTrigger",
                ["disabled:true", 'render:(jsx("div", ({}), "Area"))'],
                [],
            ),
            (
                "UISDKMenuContent",
                [
                    'align:"start"',
                    "alignOffset:-4",
                    "className:sx_1555e4b025_c",
                    "collisionPadding:10",
                    'side:"right"',
                    "sideOffset:2",
                ],
                [
                    _scrolled(
                        ("UISDKMenuItem", [item], ['"Copy"']),
                        (
                            "UISDKMenuCheckboxItem",
                            [
                                item,
                                "closeOnSelect:true",
                                "defaultChecked:true",
                                f'value:"{value}"',
                            ],
                            [
                                ('"span"', ["className:sx_0796999dae_c"], [("svg",)]),
                                '"Grid"',
                                (
                                    '"div"',
                                    ["className:sx_da7de3c8ae_c"],
                                    ['"\\u2318 G"'],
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
                                        '"Share"',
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
                                    [_scrolled(("UISDKMenuItem", [item], ['"Email"']))],
                                ),
                            ],
                        ),
                    )
                ],
            ),
        ],
    )


def test_context_menu_keeps_an_offset_it_is_given(ui_plugin: UIPlugin):
    """A menu given an offset along the pointer is placed by it, not by its padding."""
    menu = rx.ui.context_menu
    content = menu.content(menu.item("Copy"), align_offset=3)
    assert tree(content.render())[1] == [
        'align:"start"',
        "alignOffset:3",
        "className:sx_cf3c9fe7e2_c",
        "collisionPadding:10",
        'side:"right"',
        "sideOffset:2",
    ]


class SizeState(rx.State):
    """The size a menu is bound to."""

    size: Literal["1", "2"] = "1"


def test_context_menu_size_bound_to_state(ui_plugin: UIPlugin):
    """A menu of a size bound to state is raised by the padding of that size."""
    menu = rx.ui.context_menu
    content = menu.content(menu.item("Copy"), size=SizeState.size)
    size = (
        "reflex___state____state__tests___units___reflex_components_ui___"
        "components___test_context_menu____size_state.size_rx_state_"
    )
    assert tree(content.render())[1] == [
        'align:"start"',
        f'alignOffset:({size} === "1" ? -4 : -8)',
        f'className:sx_46dd3a2071_c + " " + (sx_46dd3a2071_0[{size}] ?? sx_46dd3a2071_0d)',
        "collisionPadding:10",
        'side:"right"',
        "sideOffset:2",
    ]


@pytest.mark.parametrize(
    ("items", "indent"),
    [
        ([rx.ui.context_menu.item("Copy")], "var(--space-3)"),
        (
            [rx.ui.context_menu.item("Copy"), rx.ui.context_menu.checkbox("Grid")],
            "var(--space-5)",
        ),
    ],
)
def test_context_menu_leaves_room_for_a_check(
    items: list[Any], indent: str, ui_plugin: UIPlugin
):
    """A menu with a checkbox item leaves room before the text of its items for the check.

    Args:
        items: The items of the menu.
        indent: The room before the text of an item.
        ui_plugin: The configured plugin.
    """
    content = rx.ui.context_menu.content(*items)
    style = content._element_styles().style.style  # pyright: ignore[reportAttributeAccessIssue]
    assert style["--base-menu-item-padding-left"] == indent


class GridState(rx.State):
    """What a checkbox item is bound to."""

    grid: bool = True
    unit: str = "px"

    @rx.event
    def set_grid(self, grid: bool):
        """Follow the checkbox item.

        Args:
            grid: Whether it is checked.
        """
        self.grid = grid

    @rx.event
    def set_unit(self, unit: str):
        """Follow the radio group.

        Args:
            unit: The unit.
        """
        self.unit = unit


def test_context_menu_checkbox_bound_to_state(ui_plugin: UIPlugin):
    """A checkbox item bound to state shows the state, hands over the new state, and keeps the value it is given."""
    name = GridState.get_full_name()
    item = rx.ui.context_menu.checkbox(
        "Grid", checked=GridState.grid, on_change=GridState.set_grid, value="grid"
    )
    assert item.render()["props"] == [
        f"checked:{GridState.grid!s}",
        "className:sx_b9894c01e4_c",
        "closeOnSelect:true",
        (
            "onCheckedChange:((_ev_0, _ev_1) => (addEvents("
            f'[(ReflexEvent("{name}.set_grid", ({{ ["grid"] : _ev_0 }}), ({{  }})))], '
            "[_ev_0, _ev_1], ({  }))))"
        ),
        "rxAs:UISDKMenuCheckboxItem",
        'rxChange:"onCheckedChange"',
        'rxValue:"checked"',
        'value:"grid"',
    ]
    assert item.render()["name"] == "ReflexUIScoped"


def test_context_menu_checkbox_items_keep_their_own_state(ui_plugin: UIPlugin):
    """Each checkbox item given no value has one of its own, and the item of a list one for its row: UI SDK keeps an item's state under its value, at the root of the menu, while the item unmounts with the closed menu."""
    first, second = (rx.ui.context_menu.checkbox(text) for text in ("Grid", "Rulers"))
    assert first._key != second._key  # pyright: ignore[reportAttributeAccessIssue]
    listed = rx.foreach(["Grid", "Rulers"], rx.ui.context_menu.checkbox).children[0]
    assert isinstance(listed, Component)
    key = listed.key
    assert listed.render()["props"] == [
        "className:sx_b9894c01e4_c",
        "closeOnSelect:true",
        f"key:{key!s}",
        f'value:("{listed._key}-" + {key!s})',  # pyright: ignore[reportAttributeAccessIssue]
    ]


def test_context_menu_radio_is_a_radio_group(ui_plugin: UIPlugin):
    """rx.ui.context_menu.radio is a group of radio buttons from its items, as rx.context_menu.radio is."""
    assert isinstance(rx.ui.context_menu.radio(["a", "b"]), RadioGroupRoot)


def test_context_menu_radio_group_hears_no_change_of_its_own(ui_plugin: UIPlugin):
    """A radio group of a menu is a group of UI SDK, and its change is the business of its items, as in Radix."""
    group = rx.ui.context_menu.radio_group(
        rx.el.input(type="checkbox"), value=GridState.unit, on_change=GridState.set_unit
    )
    assert (group.render()["name"], group.render()["props"]) == ("UISDKMenuGroup", [])


def test_context_menu_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a context menu imports its parts from UI SDK, pinned, and no script."""
    menu = rx.ui.context_menu
    component = menu.root(
        menu.trigger(rx.el.div("Area")),
        menu.content(menu.item("Copy"), menu.checkbox("Grid")),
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
            ImportVar(tag="MenuContextTrigger", alias="UISDKMenuContextTrigger"),
            ImportVar(tag="MenuContent", alias="UISDKMenuContent"),
            ImportVar(tag="MenuItem", alias="UISDKMenuItem"),
            ImportVar(tag="MenuCheckboxItem", alias="UISDKMenuCheckboxItem"),
        ],
    }


def test_context_menu_trigger_needs_an_element(ui_plugin: UIPlugin):
    """An area of anything but one element fails with the name of the component."""
    with pytest.raises(StyleError) as error:
        rx.ui.context_menu.trigger("Area")
    assert str(error.value) == (
        "rx.ui.context_menu.trigger: it is rendered as its child, so it needs "
        "exactly one child that is an element, such as a button."
    )
