"""Tests for the high level radio group component."""

from enum import Enum
from typing import Literal

import pytest
from reflex_base.vars.base import Var
from reflex_components_radix.themes.components.radio_group import HighLevelRadioGroup

from reflex.state import State


class Size(str, Enum):
    """A string enum of sizes."""

    LARGE = "large"


class RadioGroupState(State):
    """State with variously typed radio group defaults."""

    plain: str = "large"
    literal: Literal["small", "large"] = "large"
    optional: str | None = "large"
    enum: Size = Size.LARGE
    number: int = 1
    numbers: list[int] = [1, 2]


def _default_value_props(default_value: Var | Size | str) -> list[str]:
    """Render a radio group and collect its default value props.

    Args:
        default_value: The default value passed to the radio group.

    Returns:
        The rendered `defaultValue` props.
    """
    component = HighLevelRadioGroup.create(
        ["small", "large"], default_value=default_value
    )
    return [
        prop for prop in component.render()["props"] if prop.startswith("defaultValue:")
    ]


@pytest.mark.parametrize(
    ("default_value", "js_value"),
    [
        (RadioGroupState.literal, str(RadioGroupState.literal)),
        (RadioGroupState.optional, str(RadioGroupState.optional)),
        (RadioGroupState.enum, str(RadioGroupState.enum)),
        (RadioGroupState.number, str(RadioGroupState.number)),
        (Size.LARGE, '"large"'),
    ],
)
def test_default_value_converted_like_items(
    default_value: Var | Size, js_value: str
) -> None:
    """A default not typed `str` only gets stringified if it is not a string at runtime.

    Args:
        default_value: The default value passed to the radio group.
        js_value: The javascript expression of the default value.
    """
    assert _default_value_props(default_value) == [
        f'defaultValue:(((typeof({js_value}))?.valueOf?.() === "string"?.valueOf?.()) ? {js_value} : (JSON.stringify({js_value})))'
    ]


@pytest.mark.parametrize(
    ("default_value", "js_value"),
    [
        (RadioGroupState.plain, str(RadioGroupState.plain)),
        ("large", '"large"'),
    ],
)
def test_str_default_value_unchanged(default_value: Var | str, js_value: str) -> None:
    """A `str` default is passed through as is.

    Args:
        default_value: The default value passed to the radio group.
        js_value: The javascript expression of the default value.
    """
    assert _default_value_props(default_value) == [f"defaultValue:{js_value}"]


@pytest.mark.parametrize(
    "items",
    [[1, 2], ["a", 1], [True], [{"a": 1}], RadioGroupState.numbers],
)
def test_non_str_items(items: list | Var) -> None:
    """Items that are not strings are stringified for the item value and its label.

    Args:
        items: The items passed to the radio group.
    """
    root = HighLevelRadioGroup.create(items).render()
    foreach = root["children"][0]["children"][0]
    radio_item, label = foreach["children"][0]["children"][0]["children"]
    expected = '(((typeof(value_rx_state_))?.valueOf?.() === "string"?.valueOf?.()) ? value_rx_state_ : (JSON.stringify(value_rx_state_)))'

    assert radio_item["props"] == ["disabled:false", f"value:{expected}"]
    assert label == {"contents": expected}
