"""Tests for reflex_components_ui.components.time_input."""

import datetime

from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin

import reflex as rx

TIME_INPUT = "@ui-sdk/react@0.1.0-beta.17/time-input"


class AlarmState(rx.State):
    """What a time input is bound to."""

    alarm: datetime.time | None = None

    @rx.event
    def set_alarm(self, alarm: datetime.time | None):
        """Follow the time input.

        Args:
            alarm: The time.
        """
        self.alarm = alarm


def test_time_input_renders_a_segment_for_each_part(ui_plugin: UIPlugin):
    """A time of Python is ISO; one of state is sent as it is, and comes back as a time."""
    component = rx.ui.time_input(
        value=AlarmState.alarm,
        on_value_change=AlarmState.set_alarm,
        default_value=datetime.time(9, 30),
        hour_cycle=12,
        size="3",
    )
    state = (
        "tests___units___reflex_components_ui___components___test_time_input"
        "____alarm_state"
    )
    assert component.render() == {
        "name": "ReflexUIScoped",
        "props": [
            "className:sx_d45221f3cc_c",
            'defaultValue:"09:30:00"',
            "hourCycle:12",
            (
                "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"reflex___state____state.{state}.set_alarm", ({{ ["alarm"] : '
                "_ev_0 }), ({  })))], [_ev_0, _ev_1], ({  }))))"
            ),
            "rxAs:UISDKTimeInput",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            f"value:reflex___state____state__{state}.alarm_rx_state_",
        ],
        "children": [
            {
                "contents": (
                    "((state) => state.segments.map((segment) => ((jsx("
                    "UISDKTimeInputSegment, ({className:sx_7396ce3201_c,"
                    "key:segment.key,segment:segment}))))))"
                )
            }
        ],
    }


def test_time_input_imports_its_entry_alone(ui_plugin: UIPlugin):
    """A page with a time input imports the input and its segment from its entry."""
    imports = rx.ui.time_input()._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        TIME_INPUT: [
            ImportVar(tag="TimeInput", alias="UISDKTimeInput"),
            ImportVar(tag="TimeInputSegment", alias="UISDKTimeInputSegment"),
        ],
    }
