"""Tests for reflex_components_ui.components.color_mode."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.components.component import Component
from reflex_components_ui.components.color_mode import LiteralPosition
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

# What the icon of the color mode renders: a sun in light mode, a moon in dark.
ICON = {
    "name": "Fragment",
    "props": [],
    "children": [
        {
            "cond_state": '(resolvedColorMode?.valueOf?.() === "light"?.valueOf?.())',
            "true_value": {
                "name": "Fragment",
                "props": [],
                "children": [{"name": "LucideSun", "props": [], "children": []}],
            },
            "false_value": {
                "name": "Fragment",
                "props": [],
                "children": [{"name": "LucideMoon", "props": [], "children": []}],
            },
        }
    ],
}

TOGGLE = "onClick:((_e) => (toggleColorMode(_e)))"


def _icon_button_style(
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    compiled: Callable[[Component], Component],
    **overrides: Any,
) -> dict[str, Any]:
    """Get the style of an icon button, with what a color mode button sets.

    Args:
        declared_styles: The fixture that reads what an element declares.
        compiled: The fixture that adds the styles a compile adds.
        **overrides: The properties the color mode button sets beside.

    Returns:
        The whole declared style.
    """
    (style,) = declared_styles(compiled(rx.ui.icon_button("sun")))
    return {
        **style,
        "backgroundColor": "transparent",
        "color": "inherit",
        "cursor": {**style["cursor"], ":hover": "pointer"},
        "zIndex": "20",
        **overrides,
    }


def test_icon_follows_the_color_mode():
    assert rx.ui.color_mode.icon().render() == ICON


def test_icon_takes_components_of_its_own():
    rendered = rx.ui.color_mode.icon(rx.text("light"), rx.text("dark")).render()
    assert rendered == rx.color_mode.icon(rx.text("light"), rx.text("dark")).render()


def test_button_toggles_the_color_mode(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    compiled: Callable[[Component], Component],
):
    """A transparent icon button in the flow of the page."""
    component = compiled(rx.ui.color_mode.button())
    assert component.render() == {
        "name": "UISDKButton",
        "props": [
            '"aria-label":"Toggle color mode"',
            "className:sx_7c9bd25a71_c",
            TOGGLE,
            'type:"submit"',
        ],
        "children": [ICON],
    }
    assert declared_styles(component) == [_icon_button_style(declared_styles, compiled)]


def test_button_takes_the_name_it_is_given(
    ui_plugin: UIPlugin, compiled: Callable[[Component], Component]
):
    """A name given to the button replaces the one it has by default.

    Args:
        ui_plugin: The plugin that compiles rx.ui styles.
        compiled: Compiles a component's styles.
    """
    component = compiled(rx.ui.color_mode.button(aria_label="Switch theme"))
    assert component.render()["props"][0] == '"aria-label":"Switch theme"'


def test_button_in_a_corner_is_fixed_there(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    compiled: Callable[[Component], Component],
):
    corners: dict[LiteralPosition, dict[str, str]] = {
        "top-left": {"top": "2rem", "left": "2rem"},
        "top-right": {"top": "2rem", "right": "2rem"},
        "bottom-left": {"bottom": "2rem", "left": "2rem"},
        "bottom-right": {"bottom": "2rem", "right": "2rem"},
    }
    for position, edges in corners.items():
        component = compiled(rx.ui.color_mode.button(position=position))
        assert declared_styles(component) == [
            _icon_button_style(declared_styles, compiled, position="fixed", **edges)
        ]


def test_button_keeps_what_its_props_set(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    compiled: Callable[[Component], Component],
):
    """A CSS position is the position, and a prop wins over the placement."""
    component = compiled(
        rx.ui.color_mode.button(position="top-left", top="10px", color="red")
    )
    assert declared_styles(component) == [
        _icon_button_style(
            declared_styles,
            compiled,
            position="fixed",
            top="10px",
            left="2rem",
            color="red",
        )
    ]
    # A CSS position, which the Radix button takes too, though its type does not.
    component = compiled(rx.ui.color_mode.button(position="sticky"))  # pyright: ignore[reportArgumentType]
    assert declared_styles(component) == [
        _icon_button_style(declared_styles, compiled, position="sticky")
    ]


def test_button_placed_by_state(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    compiled: Callable[[Component], Component],
):
    """Each edge is a custom property the browser chooses a value of."""
    position = rx.Var("corner", _var_type=str)
    component = compiled(rx.ui.color_mode.button(position=position))
    [styles] = [
        prop for prop in component.render()["props"] if prop.startswith("style:")
    ]
    assert styles == (
        'style:({ "--v0": ((["top-left", "top-right", "bottom-left", '
        '"bottom-right"].includes(corner) ? "fixed" : corner)) ?? "initial", '
        '"--v1": ((["top-left", "top-right"].includes(corner) ? "2rem" : "")) '
        '?? "initial", "--v2": ((["bottom-left", "bottom-right"].includes(corner) '
        '? "2rem" : "")) ?? "initial", "--v3": ((["top-left", '
        '"bottom-left"].includes(corner) ? "2rem" : "")) ?? "initial", '
        '"--v4": ((["top-right", "bottom-right"].includes(corner) ? "2rem" : "")) '
        '?? "initial" })'
    )


def test_button_that_allows_the_system_mode_opens_a_menu(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    compiled: Callable[[Component], Component],
):
    """The button opens a menu of the three modes, with the props on itself.

    The trigger of the menu renders as the button, which UI SDK gives the
    attributes of a trigger.
    """
    component = compiled(rx.ui.color_mode.button(allow_system=True))
    trigger, content = component.render()["children"]
    assert trigger == {
        "name": "UISDKMenuTrigger",
        "props": [
            (
                'render:(jsx(UISDKButton, ({"aria-label":"Choose color mode",'
                "className:sx_7c9bd25a71_c}), (jsx(Fragment, "
                '({}), ((resolvedColorMode?.valueOf?.() === "light"?.valueOf?.()) ? '
                "(jsx(Fragment, ({}), (jsx(LucideSun, ({}))))) : (jsx(Fragment, ({}), "
                "(jsx(LucideMoon, ({}))))))))))"
            )
        ],
        "children": [],
    }
    items = content["children"][0]["children"][0]["children"]
    assert [(item["children"][0]["contents"], item["props"][1]) for item in items] == [
        (
            f'"{mode.title()}"',
            (
                'onClick:((_e) => (addEvents([(ReflexEvent("_call_function", '
                f'({{ ["function"] : (() => (setColorMode("{mode}"))), '
                '["callback"] : null }), ({  })))], [_e], ({  }))))'
            ),
        )
        for mode in ("light", "dark", "system")
    ]
    button = component.children[0]._child  # pyright: ignore[reportAttributeAccessIssue]
    assert declared_styles(button) == [_icon_button_style(declared_styles, compiled)]


def test_switch_is_on_in_dark_mode(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    compiled: Callable[[Component], Component],
):
    component = compiled(rx.ui.color_mode.switch(size="3"))
    assert component.render() == {
        "name": '"input"',
        "props": [
            'checked:!((resolvedColorMode?.valueOf?.() === "light"?.valueOf?.()))',
            "className:sx_31b0c2f6a1_c",
            "onChange:((_e) => (toggleColorMode(_e)))",
            'role:"switch"',
            'type:"checkbox"',
        ],
        "children": [],
    }
    assert declared_styles(component) == declared_styles(
        compiled(rx.ui.switch(size="3"))
    )


def test_namespace_is_the_color_mode():
    assert str(rx.ui.color_mode) == str(rx.color_mode) == "rawColorMode"
    assert rx.ui.color_mode._get_all_var_data() == rx.color_mode._get_all_var_data()


def test_button_that_allows_the_system_mode_keeps_its_corner(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    compiled: Callable[[Component], Component],
):
    """The position of the button is the CSS property, not a prop it takes."""
    component = compiled(
        rx.ui.color_mode.button(allow_system=True, position="top-right")
    )
    button = component.children[0]._child  # pyright: ignore[reportAttributeAccessIssue]
    assert declared_styles(button) == [
        _icon_button_style(
            declared_styles, compiled, position="fixed", top="2rem", right="2rem"
        )
    ]


def test_controls_name_themselves_in_errors(ui_plugin: UIPlugin):
    with pytest.raises(StyleError) as error:
        rx.ui.color_mode.switch(paddng="1px")
    assert str(error.value) == (
        'rx.ui.color_mode.switch: unknown CSS property "paddng". '
        'Did you mean "padding"?'
    )
