"""Tests for reflex_components_ui.components._sdk."""

from typing import Any, ClassVar

from reflex_base.event import passthrough_event_spec
from reflex_base.utils import format
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.constants import UI_SDK_REACT
from reflex_components_ui.event import with_details
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import ComponentStyles

import reflex as rx
from tests.units.reflex_components_ui.render import tree


class Toggle(rx.ui.SDKComponent):
    """A part of UI SDK that rx.ui does not wrap, as an app wraps it."""

    library = rx.ui.SDKComponent.entry("toggle")
    tag = "Toggle"

    pressed: rx.Var[bool]
    on_pressed_change: rx.EventHandler[with_details(passthrough_event_spec(bool))]

    styles: ClassVar[ComponentStyles] = {
        "base": {
            "padding": "4px",
            "background_color": {"default": "white", "[data-pressed]": "black"},
        },
    }


class ToggleState(rx.State):
    """What a wrapped part is bound to."""

    bold: rx.Field[bool] = rx.field(False)

    @rx.event
    def set_bold(self, pressed: bool, details: rx.ui.ChangeDetails):
        """Press or unpress.

        Args:
            pressed: Whether it is pressed.
            details: Why.
        """
        self.bold = pressed


def test_an_entry_point_of_ui_sdk_is_at_the_version_rx_ui_pins():
    assert rx.ui.SDKComponent.entry("toggle") == f"{UI_SDK_REACT}/toggle"


def test_a_part_an_app_wraps_renders_as_rx_uis_own(ui_plugin: UIPlugin):
    """It is imported under a name of its own, takes its class names and its slot's style, and says the details of a change."""
    component = rx.ui.box(
        Toggle.create(
            "Bold",
            pressed=ToggleState.bold,
            on_pressed_change=ToggleState.set_bold,
            class_name="tool",
        ),
        slots={"toggle": {"color": "red"}},
    ).children[0]
    styles: Any = component._element_styles()  # pyright: ignore[reportAttributeAccessIssue]
    assert styles.style.style == {
        "paddingTop": "4px",
        "paddingRight": "4px",
        "paddingBottom": "4px",
        "paddingLeft": "4px",
        "backgroundColor": {"default": "white", "[data-pressed]": "black"},
        "color": "red",
    }
    name = component._emit().classes  # pyright: ignore[reportAttributeAccessIssue]
    handler = format.format_event_handler(ToggleState.set_bold)  # pyright: ignore[reportArgumentType]
    assert tree(component.render()) == (
        "UISDKToggle",
        [
            f'className:"tool " + {name}',
            (
                "onPressedChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"{handler}", ({{ ["pressed"] : _ev_0, '
                '["details"] : ({ reason: _ev_1?.reason, source: _ev_1?.source }) }), '
                "({  })))], [_ev_0, _ev_1], ({  }))))"
            ),
            f"pressed:{ToggleState.bold!s}",
        ],
        ['"Bold"'],
    )
    assert component._get_all_imports()[f"{UI_SDK_REACT}/toggle"] == [
        ImportVar(tag="Toggle", alias="UISDKToggle")
    ]
