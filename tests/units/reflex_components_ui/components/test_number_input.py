"""Tests for reflex_components_ui.components.number_input."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.components._icons import PATHS
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

NUMBER_INPUT = "@ui-sdk/react@0.1.0-beta.17/number-input"

# How the page names the state, in an event and in a value.
_PATH = "tests___units___reflex_components_ui___components___test_number_input____number_input_state"
STATE = f"reflex___state____state.{_PATH}"
STATE_VALUE = f"reflex___state____state__{_PATH}"


class NumberInputState(rx.State):
    """What a number input is bound to."""

    count: float | None = 1

    @rx.event
    def set_count(self, count: float | None):
        """Follow the number input.

        Args:
            count: The number, or None when the input is empty.
        """
        self.count = count


def icon(name: str, class_name: str) -> dict[str, Any]:
    """The render of an icon of a step button.

    Args:
        name: The icon.
        class_name: The expression of its class names.

    Returns:
        The render.
    """
    return {
        "name": '"svg"',
        "props": [
            '"aria-hidden":true',
            f"className:{class_name}",
            'fill:"currentcolor"',
            'height:"15"',
            'viewBox:"0 0 15 15"',
            'width:"15"',
            'xmlns:"http://www.w3.org/2000/svg"',
        ],
        "children": [
            {
                "name": '"path"',
                "props": [
                    'clipRule:"evenodd"',
                    f'd:"{PATHS[name]}"',
                    'fillRule:"evenodd"',
                ],
                "children": [],
            }
        ],
    }


def group(control: list[str], button: str, icon_class: str) -> dict[str, Any]:
    """The render of the box of the high-level number input.

    Args:
        control: The props of the input.
        button: The expression of the class names of a step button.
        icon_class: The expression of the class names of its icon.

    Returns:
        The render.
    """
    return {
        "name": "UISDKNumberInputGroup",
        "props": ["className:sx_ff3fb9d45c_c"],
        "children": [
            {
                "name": "UISDKNumberInputDecrement",
                "props": [
                    '"aria-label":"Decrease"',
                    f"className:{button}",
                    '"data-side":"left"',
                ],
                "children": [icon("minus", icon_class)],
            },
            {"name": "UISDKNumberInputControl", "props": control, "children": []},
            {
                "name": "UISDKNumberInputIncrement",
                "props": [
                    '"aria-label":"Increase"',
                    f"className:{button}",
                    '"data-side":"right"',
                ],
                "children": [icon("plus", icon_class)],
            },
        ],
    }


def test_number_input(ui_plugin: UIPlugin):
    """The high-level input is a box: a decrement, the input and an increment.

    The input takes the name and the id, the root the value, the range and
    the classes.
    """
    component = rx.ui.number_input(
        default_value=3,
        min=0,
        max=10,
        step=0.5,
        large_step=5,
        small_step=0.1,
        format={"style": "unit", "unit": "kilogram"},
        locale="de",
        wheel=True,
        name="weight",
        required=True,
        id="weight",
        aria_label="Weight",
        placeholder="0",
        class_name="field",
    )
    assert component.render() == {
        "name": "UISDKNumberInput",
        "props": [
            'className:"field " + sx_a088d40a93_c',
            "defaultValue:3",
            'format:({ ["style"] : "unit", ["unit"] : "kilogram" })',
            "largeStep:5",
            'locale:"de"',
            "max:10",
            "min:0",
            'name:"weight"',
            "required:true",
            "smallStep:0.1",
            "step:0.5",
            "wheel:true",
        ],
        "children": [
            group(
                [
                    '"aria-label":"Weight"',
                    "className:sx_345c25de08_c",
                    'id:"weight"',
                    'placeholder:"0"',
                    "ref:ref_weight",
                    "spellCheck:false",
                ],
                "sx_663bbb6d4a_c",
                "sx_f02efffa5e_c",
            )
        ],
    }


def test_number_input_parts_take_the_size_of_the_root(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """Each part below the root, at any depth, has the look of its size and variant."""
    component = rx.ui.number_input.root(
        rx.ui.box(
            rx.ui.number_input.scrub_area(
                rx.ui.number_input.scrub_area_cursor("<>"),
                "W",
                orientation="vertical",
                pixels_per_step=2,
            ),
        ),
        rx.ui.number_input.group(
            rx.ui.number_input.decrement(disabled=True),
            rx.ui.number_input.control(aria_label="Width", auto_focus=True),
        ),
        size="3",
        variant="soft",
        read_only=True,
    )
    styles = declared_styles(component)
    assert [
        styles[2]["fontSize"],
        styles[2]["cursor"],
        styles[4]["--text-field-height"],
        styles[4]["color"],
        styles[5]["width"],
        styles[6]["color"],
    ] == [
        "var(--font-size-3)",
        {
            "default": "ew-resize",
            "[data-orientation='vertical']": "ns-resize",
            ":is([data-disabled], [data-readonly])": "var(--cursor-disabled)",
        },
        "var(--space-7)",
        "var(--accent-12)",
        "calc(var(--text-field-height) - 2 * 5px)",
        # A read-only input is gray; the placeholder of a soft one is the accent's.
        {
            "default": "inherit",
            ":is(:disabled, :read-only)": "var(--gray-a11)",
            "::placeholder": "var(--accent-12)",
        },
    ]
    rendered = component.render()
    assert rendered["props"] == ["className:sx_a088d40a93_c", "readOnly:true"]
    scrub = rendered["children"][0]["children"][0]
    assert (scrub["name"], scrub["props"]) == (
        "UISDKNumberInputScrubArea",
        ["className:sx_60d040a3c5_c", 'orientation:"vertical"', "pixelsPerStep:2"],
    )
    assert rendered["children"][1]["children"] == [
        {
            "name": "UISDKNumberInputDecrement",
            "props": [
                "className:sx_18548b6a77_c",
                '"data-side":"left"',
                "disabled:true",
            ],
            "children": [],
        },
        {
            "name": "UISDKNumberInputControl",
            "props": [
                '"aria-label":"Width"',
                "autoFocus:true",
                "className:sx_d1160bcc70_c",
                "spellCheck:false",
            ],
            "children": [],
        },
    ]


def test_number_input_bound_to_state(ui_plugin: UIPlugin):
    """An input bound to state shows what it last reported until the state sends it back."""
    component = rx.ui.number_input.root(
        value=NumberInputState.count,
        on_value_change=NumberInputState.set_count,
        on_value_commit=NumberInputState.set_count,
    )
    assert component.render() == {
        "name": "ReflexUIScoped",
        "props": [
            "className:sx_a088d40a93_c",
            (
                "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"{STATE}.set_count", ({{ ["count"] : _ev_0 }}), ({{  }})))], '
                "[_ev_0, _ev_1], ({  }))))"
            ),
            (
                "onValueCommit:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"{STATE}.set_count", ({{ ["count"] : _ev_0 }}), ({{  }})))], '
                "[_ev_0, _ev_1], ({  }))))"
            ),
            "rxAs:UISDKNumberInput",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            f"value:{STATE_VALUE}.count_rx_state_",
        ],
        "children": [],
    }


def test_number_input_imports_its_parts(ui_plugin: UIPlugin):
    """A page with a number input imports the parts it renders, from their own entry."""
    imports = rx.ui.number_input()._get_all_imports()
    assert {
        module: names
        for module, names in imports.items()
        if "ui-sdk" in module or "reflex-ui" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        NUMBER_INPUT: [
            ImportVar(tag="NumberInput", alias="UISDKNumberInput"),
            ImportVar(tag="NumberInputGroup", alias="UISDKNumberInputGroup"),
            ImportVar(tag="NumberInputDecrement", alias="UISDKNumberInputDecrement"),
            ImportVar(tag="NumberInputControl", alias="UISDKNumberInputControl"),
            ImportVar(tag="NumberInputIncrement", alias="UISDKNumberInputIncrement"),
        ],
    }


def test_number_input_refuses_a_size_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.number_input(size="4")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.number_input.root: unknown size "4". The values are "1", "2", "3".'
    )
