"""Tests for reflex_components_ui.components.toggle."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

TOGGLE = "@ui-sdk/react@0.1.0-beta.17/toggle"

STATE = (
    "reflex___state____state.tests___units___reflex_components_ui___"
    "components___test_toggle____toggle_state"
)
STATE_VAR = (
    "reflex___state____state__tests___units___reflex_components_ui___"
    "components___test_toggle____toggle_state"
)


class ToggleState(rx.State):
    """What the toggles are bound to."""

    pinned: bool = False
    formats: list[str] = ["bold"]

    @rx.event
    def set_pinned(self, pinned: bool):
        """Follow the toggle.

        Args:
            pinned: Whether it is pressed.
        """
        self.pinned = pinned

    @rx.event
    def set_formats(self, formats: list[str]):
        """Follow the group.

        Args:
            formats: The values of the pressed toggles.
        """
        self.formats = formats


def test_toggle(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """A toggle is UI SDK's, with its props under UI SDK's names, and its icon its part.

    A toggle that holds an icon alone has no padding on its sides, so it is
    as wide as it is tall.
    """
    component = rx.ui.toggle(
        rx.ui.toggle.icon(rx.el.span("B"), mirror=True),
        default_pressed=True,
        disabled=True,
        focusable_when_disabled=True,
        aria_label="Bold",
        size="1",
        variant="ghost",
        high_contrast=True,
        id="bold",
    )
    assert component.render() == {
        "name": "UISDKToggle",
        "props": [
            '"aria-label":"Bold"',
            "className:sx_fb40d5bf49_c",
            "defaultPressed:true",
            "disabled:true",
            "focusableWhenDisabled:true",
            'id:"bold"',
            "ref:ref_bold",
        ],
        "children": [
            {
                "name": "UISDKToggleIcon",
                "props": ["className:sx_cfa8c93e16_c", "mirror:true"],
                "children": [
                    {
                        "name": '"span"',
                        "props": [],
                        "children": [{"contents": '"B"'}],
                    }
                ],
            }
        ],
    }
    toggle_style, icon_style = declared_styles(component)
    assert (
        toggle_style["paddingLeft"],
        toggle_style["color"],
        icon_style["transform"],
    ) == (
        "0",
        {
            "default": "var(--gray-a11)",
            "@media (hover: hover)": {
                ":hover:not([data-pressed], [data-disabled])": "var(--gray-a12)"
            },
            "[data-pressed]": "var(--accent-12)",
            "[data-disabled]": "var(--gray-a8)",
        },
        {"default": "none", ":dir(rtl)[data-mirror]": "scaleX(-1)"},
    )


def test_toggle_with_text_keeps_its_padding(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """A toggle with text has the padding of a button of its size, and is soft at first."""
    component = rx.ui.toggle("Pin")
    (style,) = declared_styles(component)
    assert (style["paddingLeft"], style["backgroundColor"]) == (
        "var(--space-3)",
        {
            "default": "var(--gray-a3)",
            "@media (hover: hover)": {
                ":hover:not([data-pressed], [data-disabled])": "var(--gray-a4)"
            },
            "[data-pressed]": "var(--accent-a4)",
            "[data-disabled]": "var(--gray-a3)",
        },
    )


def test_toggle_group_gives_its_toggles_its_look(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The toggles of a group take its size and variant, unless they have their own.

    The look of the toggles is not rendered on the group; its orientation
    is, for UI SDK, besides laying the toggles out in a column.
    """
    component = rx.ui.toggle_group.root(
        rx.ui.toggle_group.item("A", value="a"),
        rx.ui.toggle_group.item("B", value="b", size="3"),
        default_value=["a"],
        multiple=True,
        deselectable=False,
        disabled=False,
        orientation="vertical",
        loop=True,
        size="1",
        variant="outline",
        high_contrast=True,
        aria_label="Letters",
    )
    assert component.render() == {
        "name": "UISDKToggleGroup",
        "props": [
            '"aria-label":"Letters"',
            "className:sx_df6a1d8a2c_c",
            'defaultValue:["a"]',
            "deselectable:false",
            "disabled:false",
            "loop:true",
            "multiple:true",
            'orientation:"vertical"',
        ],
        "children": [
            {
                "name": "UISDKToggle",
                "props": ["className:sx_5c504c4a70_c", 'value:"a"'],
                "children": [{"contents": '"A"'}],
            },
            {
                "name": "UISDKToggle",
                "props": ["className:sx_b0eeea64ab_c", 'value:"b"'],
                "children": [{"contents": '"B"'}],
            },
        ],
    }
    group, first, second = declared_styles(component)
    assert (
        group["flexDirection"],
        first["height"],
        first["boxShadow"]["default"],
        second["height"],
    ) == (
        "column",
        "var(--toggle-height)",
        "inset 0 0 0 1px var(--gray-a7)",
        "var(--toggle-height)",
    )
    assert (first["--toggle-height"], second["--toggle-height"]) == (
        "var(--space-5)",
        "var(--space-7)",
    )


def test_toggle_group_of_items(ui_plugin: UIPlugin):
    """The group called with a list has a toggle for each value, which shows it."""
    component = rx.ui.toggle_group(["left", "right"], default_value=["left"])
    assert [
        (child["name"], child["props"][1:], child["children"])
        for child in component.render()["children"]
    ] == [
        ("UISDKToggle", ['value:"left"'], [{"contents": '"left"'}]),
        ("UISDKToggle", ['value:"right"'], [{"contents": '"right"'}]),
    ]


def test_toggle_group_of_items_in_state(ui_plugin: UIPlugin):
    """A list in state gives the group a toggle for each of its values, in the browser."""
    component = rx.ui.toggle_group(ToggleState.formats)
    (child,) = component.render()["children"]
    assert (child["iterable_state"], child["children"][0]["name"]) == (
        f"{STATE_VAR}.formats_rx_state_",
        "UISDKToggle",
    )


def test_toggles_bound_to_state(ui_plugin: UIPlugin):
    """A toggle and a group bound to state hand a change to their handlers.

    Each shows what it last reported until the state sends it back.
    """
    toggle = rx.ui.toggle(
        "Pin", pressed=ToggleState.pinned, on_pressed_change=ToggleState.set_pinned
    )
    group = rx.ui.toggle_group.root(
        rx.ui.toggle_group.item("B", value="bold"),
        value=ToggleState.formats,
        on_value_change=ToggleState.set_formats,
    )
    rendered_toggle, rendered_group = toggle.render(), group.render()
    assert (rendered_toggle["name"], rendered_group["name"]) == (
        "ReflexUIScoped",
        "ReflexUIScoped",
    )
    assert (rendered_toggle["props"][1:], rendered_group["props"][1:]) == (
        [
            (
                f'onPressedChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("{STATE}.'
                'set_pinned", ({ ["pinned"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], '
                "({  }))))"
            ),
            f"pressed:{STATE_VAR}.pinned_rx_state_",
            "rxAs:UISDKToggle",
            'rxChange:"onPressedChange"',
            'rxValue:"pressed"',
        ],
        [
            (
                f'onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("{STATE}.'
                'set_formats", ({ ["formats"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], '
                "({  }))))"
            ),
            "rxAs:UISDKToggleGroup",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            f"value:{STATE_VAR}.formats_rx_state_",
        ],
    )


def test_toggle_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with toggles imports their parts from UI SDK's toggle entry, pinned."""
    component = rx.ui.toggle_group.root(
        rx.ui.toggle_group.item(rx.ui.toggle.icon(rx.el.span("B")), value="b")
    )
    imports = component._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        TOGGLE: [
            ImportVar(tag="ToggleGroup", alias="UISDKToggleGroup"),
            ImportVar(tag="Toggle", alias="UISDKToggle"),
            ImportVar(tag="ToggleIcon", alias="UISDKToggleIcon"),
        ],
    }


def test_toggle_refuses_a_variant_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.toggle("Pin", variant="solid")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.toggle.root: unknown variant "solid". The values are "soft", "surface", '
        '"outline", "ghost".'
    )


def test_a_toggle_of_client_state_is_plainly_controlled(ui_plugin: UIPlugin):
    """Client state is back by the next render: no value is held while it catches up.

    A change the handler refuses shows the real value at once. A value that
    reads the backend state too is still held for it.
    """
    grid = rx.client_state(False, name="grid")
    client = rx.ui.toggle("Grid", pressed=grid.value, on_pressed_change=grid.set)
    mixed = rx.ui.toggle(
        "Grid",
        pressed=rx.cond(ToggleState.pinned, grid.value, False),
        on_pressed_change=grid.set,
    )
    rendered_client, rendered_mixed = client.render(), mixed.render()
    assert (rendered_client["name"], rendered_mixed["name"]) == (
        "UISDKToggle",
        "ReflexUIScoped",
    )
    assert [prop for prop in rendered_client["props"] if prop.startswith("rx")] == []
    assert [prop for prop in rendered_mixed["props"] if prop.startswith("rx")] == [
        "rxAs:UISDKToggle",
        'rxChange:"onPressedChange"',
        'rxValue:"pressed"',
    ]
