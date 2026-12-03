"""Tests for reflex_components_ui.components.otp_input."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.components._icons import PATHS
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

OTP_INPUT = "@ui-sdk/react@0.1.0-beta.17/otp-input"

# How the page names the state, in an event and in a value.
_PATH = "tests___units___reflex_components_ui___components___test_otp_input___otp_state"
STATE = f"reflex___state____state.{_PATH}"
STATE_VALUE = f"reflex___state____state__{_PATH}"


class OTPState(rx.State):
    """What an OTP input is bound to."""

    code: str = ""
    pattern: str = "digits"
    length: int = 6

    @rx.event
    def set_code(self, code: str):
        """Follow the code.

        Args:
            code: The code.
        """
        self.code = code


def slots(indices: range, class_name: str) -> list[dict[str, Any]]:
    """The render of a run of slots.

    Args:
        indices: Which characters they show.
        class_name: The expression of their class names.

    Returns:
        The render of each.
    """
    return [
        {
            "name": "UISDKOTPInputSlot",
            "props": [f"className:{class_name}", f"index:{index}"],
            "children": [],
        }
        for index in indices
    ]


SEPARATOR = {
    "name": "UISDKOTPInputSeparator",
    "props": ["className:sx_9ed0a3cc0f_c"],
    "children": [
        {
            "name": '"svg"',
            "props": [
                '"aria-hidden":true',
                "className:sx_f5f80e7179_c",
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
                        f'd:"{PATHS["minus"]}"',
                        'fillRule:"evenodd"',
                    ],
                    "children": [],
                }
            ],
        }
    ],
}


def test_otp_input_in_groups(ui_plugin: UIPlugin):
    """The high-level input has a group of slots for each run, a separator between two.

    Its length is the sum of the runs, and a pattern that UI SDK does not
    name is a regular expression.
    """
    component = rx.ui.otp_input(
        groups=[3, 3],
        pattern="[0-9A-F]",
        input_mode="text",
        name="code",
        id="code",
        aria_label="Code",
        size="3",
    )
    group = "sx_891ad2eab2_c"
    assert component.render() == {
        "name": "UISDKOTPInput",
        "props": [
            '"aria-label":"Code"',
            "className:sx_065d273e24_c",
            'id:"code"',
            'inputMode:"text"',
            "maxLength:6",
            'name:"code"',
            'pattern:new RegExp("[0-9A-F]")',
            "ref:ref_code",
        ],
        "children": [
            {
                "name": "UISDKOTPInputGroup",
                "props": [f"className:{group}"],
                "children": slots(range(3), "sx_b1174ef9ad_c"),
            },
            SEPARATOR,
            {
                "name": "UISDKOTPInputGroup",
                "props": [f"className:{group}"],
                "children": slots(range(3, 6), "sx_b1174ef9ad_c"),
            },
        ],
    }


def test_otp_input_names_a_pattern_ui_sdk_names(ui_plugin: UIPlugin):
    """A named pattern is passed as it is, and one bound to state is read in the browser."""
    named = rx.ui.otp_input(max_length=4, pattern="digits", default_value="12")
    assert named.render()["props"] == [
        "className:sx_065d273e24_c",
        'defaultValue:"12"',
        "maxLength:4",
        'pattern:"digits"',
    ]
    bound = rx.ui.otp_input.root(pattern=OTPState.pattern)
    assert bound.render()["props"] == [
        "className:sx_065d273e24_c",
        (
            f'pattern:(["digits", "letters", "alphanumeric"].includes({STATE_VALUE}.pattern_rx_state_) '
            f"? {STATE_VALUE}.pattern_rx_state_ : new RegExp({STATE_VALUE}.pattern_rx_state_))"
        ),
    ]


def test_otp_input_slots_take_the_look_of_the_root(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """Each slot below the root, at any depth, has its size and variant; the caret blinks."""
    component = rx.ui.otp_input.root(
        rx.ui.box(rx.ui.otp_input.group(rx.ui.otp_input.slot(index=0))),
        rx.ui.otp_input.separator("/"),
        size="1",
        variant="soft",
    )
    styles = declared_styles(component)
    slot = styles[3]
    assert [
        slot["--otp-input-slot-size"],
        slot["color"],
        slot["outlineStyle"],
        slot["animationName"]["::after"]["[data-fake-caret]"][
            "@media (prefers-reduced-motion: reduce)"
        ],
    ] == [
        "var(--space-5)",
        {"default": "var(--accent-12)", "[data-disabled]": "var(--gray-a11)"},
        {"default": "none", "[data-active]": "solid"},
        "none",
    ]
    assert component.render()["children"][1] == {
        "name": "UISDKOTPInputSeparator",
        "props": ["className:sx_9ed0a3cc0f_c"],
        "children": [{"contents": '"/"'}],
    }


def test_otp_input_bound_to_state(ui_plugin: UIPlugin):
    """An input bound to state shows what it last reported until the state sends it back."""
    component = rx.ui.otp_input(
        max_length=4,
        value=OTPState.code,
        on_value_change=OTPState.set_code,
        on_value_commit=OTPState.set_code,
    )
    event = (
        f'((_ev_0, _ev_1) => (addEvents([(ReflexEvent("{STATE}.set_code", '
        '({ ["code"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], ({  }))))'
    )
    rendered = component.render()
    assert (rendered["name"], rendered["props"]) == (
        "ReflexUIScoped",
        [
            "className:sx_065d273e24_c",
            "maxLength:4",
            f"onValueChange:{event}",
            f"onValueCommit:{event}",
            "rxAs:UISDKOTPInput",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            f"value:{STATE_VALUE}.code_rx_state_",
        ],
    )
    imports = component._get_all_imports()
    assert {
        module: names
        for module, names in imports.items()
        if "ui-sdk" in module or "reflex-ui" in module
    } == {
        "$/reflex-ui/scoped-id.js": [ImportVar(tag="ReflexUIScoped")],
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        OTP_INPUT: [
            ImportVar(tag="OTPInput", alias="UISDKOTPInput"),
            ImportVar(tag="OTPInputGroup", alias="UISDKOTPInputGroup"),
            ImportVar(tag="OTPInputSlot", alias="UISDKOTPInputSlot"),
        ],
    }


def test_otp_input_needs_slots_it_can_count(ui_plugin: UIPlugin):
    """The high-level input builds its slots at compile time, from a length that adds up."""
    with pytest.raises(StyleError) as error:
        rx.ui.otp_input(max_length=OTPState.length)
    assert str(error.value) == (
        "rx.ui.otp_input: max_length is bound to state, but its slots are "
        "created at compile time. Give it a number, or build the slots with "
        "rx.ui.otp_input.slot."
    )
    with pytest.raises(StyleError) as error:
        rx.ui.otp_input(max_length=6, groups=[3, 2])
    assert str(error.value) == (
        "rx.ui.otp_input: the groups [3, 2] have 5 slots, but max_length is 6."
    )
