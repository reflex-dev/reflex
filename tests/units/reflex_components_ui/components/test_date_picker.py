"""Tests for reflex_components_ui.components.date_picker."""

import datetime
from typing import Literal

from reflex_base.utils.imports import ImportVar
from reflex_components_ui.event import ChangeDetails
from reflex_components_ui.plugin import UIPlugin

import reflex as rx

DATE_PICKER = "@ui-sdk/react@0.1.0-beta.17/date-picker"
CALENDAR = "@ui-sdk/react@0.1.0-beta.17/calendar"

INPUT = {
    "name": "UISDKDatePickerInput",
    "props": ["className:sx_fef923df44_c"],
    "children": [],
}
END = {
    "name": "UISDKDatePickerInput",
    "props": ["className:sx_fef923df44_c", "end:true"],
    "children": [],
}
DASH = {
    "name": '"span"',
    "props": ['"aria-hidden":true', "className:sx_7922fee8c2_c"],
    "children": [{"contents": '"\\u2013"'}],
}


class PickerState(rx.State):
    """What a date picker is bound to."""

    mode: Literal["single", "range"] = "range"
    due: datetime.date | None = None
    when: datetime.datetime | None = None
    open: bool = False

    @rx.event
    def set_due(self, due: datetime.date | None):
        """Follow the date picker.

        Args:
            due: The chosen date.
        """
        self.due = due

    @rx.event
    def opened(self, open: bool, details: ChangeDetails):
        """Hear the popup open or close.

        Args:
            open: Whether it opens.
            details: Why, and from what.
        """

    @rx.event
    def refused(self, reason: str):
        """Hear a refused dismissal.

        Args:
            reason: What tried to dismiss the popup.
        """


def test_date_picker_given_no_parts_renders_a_field_and_a_calendar(ui_plugin: UIPlugin):
    """A range picker has an input for each end, a dash between them, and a trigger.

    Its popup is placed as a Radix popover is, and holds a calendar of the
    calendar's parts. The root is the element of the field and the popup.
    """
    rendered = rx.ui.date_picker(mode="range", name="stay", default_open=True).render()
    field, content = rendered["children"]
    assert (
        rendered["props"],
        field["props"],
        field["children"][:3],
        field["children"][3]["name"],
        field["children"][3]["props"],
        content["name"],
        content["props"],
        [child["name"] for child in content["children"]],
    ) == (
        [
            "className:sx_4c3a00b2af_c",
            "defaultOpen:true",
            'mode:"range"',
            'name:"stay"',
        ],
        ["className:sx_ef2a84dd30_c"],
        [INPUT, DASH, END],
        "UISDKDatePickerTrigger",
        ["className:sx_59ddd5cf55_c"],
        "UISDKDatePickerContent",
        [
            'align:"start"',
            "className:sx_0e27262ab6_c",
            "collisionPadding:10",
            'side:"bottom"',
            "sideOffset:8",
        ],
        ['"div"', "UISDKCalendarGrid"],
    )


def test_date_picker_of_a_mode_bound_to_state_shows_the_end_while_a_range(
    ui_plugin: UIPlugin,
):
    """The end of a range is rendered under the condition of the mode."""
    field = rx.ui.date_picker(mode=PickerState.mode).render()["children"][0]
    condition = field["children"][1]["children"][0]
    assert (
        field["children"][0],
        condition["cond_state"],
        condition["true_value"]["children"],
        condition["false_value"]["children"],
    ) == (
        INPUT,
        (
            "(reflex___state____state__tests___units___reflex_components_ui___"
            "components___test_date_picker____picker_state.mode_rx_state_?."
            'valueOf?.() === "range"?.valueOf?.())'
        ),
        [DASH, END],
        [],
    )


def test_date_picker_parts(ui_plugin: UIPlugin):
    """The hint is a function of its state; a preset holds a date; Clear shows a cross."""
    hint = rx.ui.date_picker.hint(lambda state: rx.el.span("Like ", state.example))
    preset = rx.ui.date_picker.preset("Today", value=datetime.date(2026, 10, 16))
    clear = rx.ui.date_picker.clear(aria_label="Clear date")
    assert (
        hint.render(),
        preset.render(),
        clear.render()["props"],
    ) == (
        {
            "name": "UISDKDatePickerHint",
            "props": ["className:sx_6679ee6960_c"],
            "children": [
                {
                    "contents": (
                        '((rx_tpl_state) => ((jsx("span", ({}), "Like ", '
                        'rx_tpl_state?.["example"]))))'
                    )
                }
            ],
        },
        {
            "name": "UISDKDatePickerPreset",
            "props": ["className:sx_b8ef53585a_c", 'value:"2026-10-16"'],
            "children": [{"contents": '"Today"'}],
        },
        ['"aria-label":"Clear date"', "className:sx_59ddd5cf55_c"],
    )


def test_date_picker_events(ui_plugin: UIPlugin):
    """The handlers get the value and the opening with their details, and a refused dismissal's reason."""
    component = rx.ui.date_picker.root(
        value=PickerState.due,
        on_value_change=PickerState.set_due,
        on_open_change=PickerState.opened,
        on_dismiss_attempt=PickerState.refused,
    )
    state = (
        "reflex___state____state.tests___units___reflex_components_ui___"
        "components___test_date_picker____picker_state"
    )
    rendered = component.render()
    assert (rendered["name"], rendered["props"]) == (
        "ReflexUIScoped",
        [
            "className:sx_4c3a00b2af_c",
            (
                "onDismissAttempt:((_details) => (addEvents([(ReflexEvent("
                f'"{state}.refused", ({{ ["reason"] : _details?.["reason"] }}), '
                "({  })))], [_details], ({  }))))"
            ),
            (
                "onOpenChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"{state}.opened", ({{ ["open"] : _ev_0, ["details"] : '
                "({ reason: _ev_1?.reason, source: _ev_1?.source }) }), "
                "({  })))], [_ev_0, _ev_1], ({  }))))"
            ),
            (
                "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"{state}.set_due", ({{ ["due"] : _ev_0 }}), ({{  }})))], '
                "[_ev_0, _ev_1], ({  }))))"
            ),
            "rxAs:UISDKDatePicker",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            (
                "value:reflex___state____state__tests___units___reflex_components_ui"
                "___components___test_date_picker____picker_state.due_rx_state_"
            ),
        ],
    )


def test_date_picker_imports_its_entry_and_the_calendars(ui_plugin: UIPlugin):
    """A page with a date picker imports its parts, and the calendar's it renders in the popup."""
    imports = rx.ui.date_picker()._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        DATE_PICKER: [
            ImportVar(tag="DatePicker", alias="UISDKDatePicker"),
            ImportVar(tag="DatePickerInput", alias="UISDKDatePickerInput"),
            ImportVar(tag="DatePickerTrigger", alias="UISDKDatePickerTrigger"),
            ImportVar(tag="DatePickerContent", alias="UISDKDatePickerContent"),
        ],
        CALENDAR: [
            ImportVar(tag="CalendarPrevious", alias="UISDKCalendarPrevious"),
            ImportVar(tag="CalendarHeading", alias="UISDKCalendarHeading"),
            ImportVar(tag="CalendarNext", alias="UISDKCalendarNext"),
            ImportVar(tag="CalendarGrid", alias="UISDKCalendarGrid"),
            ImportVar(tag="CalendarWeekdays", alias="UISDKCalendarWeekdays"),
            ImportVar(tag="CalendarWeekday", alias="UISDKCalendarWeekday"),
            ImportVar(tag="CalendarWeeks", alias="UISDKCalendarWeeks"),
            ImportVar(tag="CalendarDay", alias="UISDKCalendarDay"),
        ],
    }


def test_date_picker_shows_a_grid_for_each_month(ui_plugin: UIPlugin):
    """A date picker given no parts and two months shows two grids, side by side."""
    content = rx.ui.date_picker(mode="range", months=2).render()["children"][1]
    months = content["children"][1]
    assert (
        months["props"],
        [(grid["name"], grid["props"][1]) for grid in months["children"]],
    ) == (
        ["className:sx_bdacc5999c_c"],
        [("UISDKCalendarGrid", "offset:0"), ("UISDKCalendarGrid", "offset:1")],
    )


def test_date_picker_writes_dates_of_python_and_state_as_dates(ui_plugin: UIPlugin):
    """A date and time is a date to a date picker: its own date, as ISO."""
    component = rx.ui.date_picker(
        value=PickerState.when,
        min=datetime.datetime(2026, 10, 16, 9, 0),
        max=datetime.datetime(2026, 12, 31, 23, 0, tzinfo=datetime.UTC),
    )
    assert [
        prop
        for prop in component.render()["props"]
        if prop.startswith(("min", "max", "value"))
    ] == [
        'max:"2026-12-31"',
        'min:"2026-10-16"',
        (
            "value:(reflex___state____state__tests___units___reflex_components_ui"
            "___components___test_date_picker____picker_state.when_rx_state_)?."
            "slice(0, 10)"
        ),
    ]


def test_date_picker_keeps_its_value_and_open_state_each_on_its_own(
    ui_plugin: UIPlugin,
):
    """A value and an open state bound to state with handlers are each kept until state answers."""
    component = rx.ui.date_picker.root(
        value=PickerState.due,
        on_value_change=PickerState.set_due,
        open=PickerState.open,
        on_open_change=PickerState.opened,
    )
    assert [prop for prop in component.render()["props"] if prop.startswith("rx")] == [
        "rxAs:UISDKDatePicker",
        'rxBound:[["value", "onValueChange"], ["open", "onOpenChange"]]',
    ]
