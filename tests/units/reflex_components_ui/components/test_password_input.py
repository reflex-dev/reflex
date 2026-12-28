"""Tests for reflex_components_ui.components.password_input."""

from collections.abc import Callable
from typing import Any

from reflex_base.utils.imports import ImportVar
from reflex_components_ui.components._icons import PATHS
from reflex_components_ui.plugin import UIPlugin

import reflex as rx

PASSWORD_INPUT = "@ui-sdk/react@0.1.0-beta.17/password-input"

# How the page names the state, in an event and in a value.
_PATH = "tests___units___reflex_components_ui___components___test_password_input____password_state"
STATE = f"reflex___state____state.{_PATH}"
STATE_VALUE = f"reflex___state____state__{_PATH}"


class PasswordState(rx.State):
    """What a password input is bound to."""

    password: str = ""
    shown: bool = False

    @rx.event
    def set_password(self, password: str):
        """Follow the password.

        Args:
            password: The password.
        """
        self.password = password

    @rx.event
    def set_shown(self, shown: bool):
        """Follow whether the password shows.

        Args:
            shown: Whether it shows.
        """
        self.shown = shown


def eye(name: str, class_name: str) -> dict[str, Any]:
    """The render of an eye of the toggle.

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


def test_password_input(ui_plugin: UIPlugin):
    """The high-level input is a box around the input and the toggle.

    The form options are the box's, the name of the field and the id the
    input's, and the toggle is named for what it does.
    """
    component = rx.ui.password_input(
        default_value="hunter2",
        default_visible=True,
        auto_complete="new-password",
        name="password",
        required=True,
        min_length=8,
        id="password",
        aria_label="Password",
        placeholder="Password",
        class_name="field",
    )
    assert component.render() == {
        "name": "UISDKPasswordInput",
        "props": [
            'autoComplete:"new-password"',
            'className:"field " + sx_629705dd3e_c',
            'defaultValue:"hunter2"',
            "defaultVisible:true",
            'name:"password"',
            "required:true",
        ],
        "children": [
            {
                "name": "UISDKPasswordInputControl",
                "props": [
                    '"aria-label":"Password"',
                    "className:sx_345c25de08_c",
                    'id:"password"',
                    "minLength:8",
                    'placeholder:"Password"',
                    "ref:ref_password",
                ],
                "children": [],
            },
            {
                "name": "UISDKPasswordInputToggle",
                "props": [
                    '"aria-label":"Show password"',
                    "className:sx_ffc64a4076_c",
                    '"data-side":"right"',
                ],
                "children": [
                    eye("eye", "sx_e4c3c96594_c"),
                    eye("eye_off", "sx_96fcac9386_c"),
                ],
            },
        ],
    }


def test_password_input_toggle_shows_one_eye_by_its_state(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The toggle tells its eyes which one shows: a class cannot select its ancestor."""
    styles = declared_styles(rx.ui.password_input(size="1"))
    assert [
        styles[0]["--text-field-height"],
        styles[2]["--rx-password-input-show"],
        styles[2]["--rx-password-input-hide"],
        styles[2]["width"],
        styles[3]["display"],
        styles[3]["width"],
        styles[4]["display"],
    ] == [
        "var(--space-5)",
        {"default": "block", "[data-visible]": "none"},
        {"default": "none", "[data-visible]": "block"},
        "calc(var(--text-field-height) - 2 * 3px)",
        "var(--rx-password-input-show)",
        "12px",
        "var(--rx-password-input-hide)",
    ]


def test_password_input_parts(ui_plugin: UIPlugin):
    """The parts compose as UI SDK's, a toggle given children showing them.

    Its visibility bound to state is shown as last reported until the state
    sends it back, as its value would be.
    """
    component = rx.ui.password_input.root(
        rx.ui.password_input.control(placeholder="Secret", max_length=64),
        rx.ui.password_input.toggle("Show", aria_label="Reveal"),
        visible=PasswordState.shown,
        on_visible_change=PasswordState.set_shown,
        variant="soft",
        read_only=True,
    )
    rendered = component.render()
    assert rendered["name"] == "ReflexUIScoped"
    assert rendered["props"] == [
        "className:sx_5784f5a519_c",
        (
            "onVisibleChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
            f'"{STATE}.set_shown", ({{ ["shown"] : _ev_0 }}), ({{  }})))], '
            "[_ev_0, _ev_1], ({  }))))"
        ),
        "readOnly:true",
        "rxAs:UISDKPasswordInput",
        'rxChange:"onVisibleChange"',
        'rxValue:"visible"',
        f"visible:{STATE_VALUE}.shown_rx_state_",
    ]
    assert rendered["children"][1] == {
        "name": "UISDKPasswordInputToggle",
        "props": [
            '"aria-label":"Reveal"',
            "className:sx_ffc64a4076_c",
            '"data-side":"right"',
        ],
        "children": [{"contents": '"Show"'}],
    }


def test_password_input_bound_to_state(ui_plugin: UIPlugin):
    """An input bound to state shows what it last reported until the state sends it back."""
    component = rx.ui.password_input(
        value=PasswordState.password, on_value_change=PasswordState.set_password
    )
    rendered = component.render()
    assert (rendered["name"], rendered["props"]) == (
        "ReflexUIScoped",
        [
            "className:sx_629705dd3e_c",
            (
                "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"{STATE}.set_password", ({{ ["password"] : _ev_0 }}), ({{  }})))], '
                "[_ev_0, _ev_1], ({  }))))"
            ),
            "rxAs:UISDKPasswordInput",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            f"value:{STATE_VALUE}.password_rx_state_",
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
        PASSWORD_INPUT: [
            ImportVar(tag="PasswordInput", alias="UISDKPasswordInput"),
            ImportVar(tag="PasswordInputControl", alias="UISDKPasswordInputControl"),
            ImportVar(tag="PasswordInputToggle", alias="UISDKPasswordInputToggle"),
        ],
    }
