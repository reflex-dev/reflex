"""Tests for reflex_components_ui.components.date_input."""

import datetime

from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin

import reflex as rx

DATE_INPUT = "@ui-sdk/react@0.1.0-beta.17/date-input"

SEGMENTS = (
    "((rx_tpl_state) => rx_tpl_state.segments.map((rx_tpl_segment) => ((jsx(UISDKDateInputSegment, "
    "({className:sx_7396ce3201_c,key:rx_tpl_segment.key,segment:rx_tpl_segment}))))))"
)


class InputState(rx.State):
    """What a date input is bound to."""

    at: datetime.datetime | None = None
    either: datetime.date | datetime.datetime = datetime.date(2026, 11, 2)


def test_date_input_renders_a_segment_for_each_part(ui_plugin: UIPlugin):
    """UI SDK calls the children with its state: a segment is rendered for each part.

    A segment given to the input is the one rendered, keyed by its part.
    """
    plain = rx.ui.date_input(name="born", required=True, locale="en-GB")
    styled = rx.ui.date_input(rx.ui.date_input.segment(class_name="seg"))
    assert (plain.render(), styled.render()["children"]) == (
        {
            "name": "UISDKDateInput",
            "props": [
                "className:sx_2e3c5156cc_c",
                'locale:"en-GB"',
                'name:"born"',
                "required:true",
            ],
            "children": [{"contents": SEGMENTS}],
        },
        [
            {
                "contents": (
                    "((rx_tpl_state) => rx_tpl_state.segments.map((rx_tpl_segment) => ((jsx("
                    'UISDKDateInputSegment, ({className:"seg " + sx_7396ce3201_c,'
                    "key:rx_tpl_segment.key,segment:rx_tpl_segment}))))))"
                )
            }
        ],
    )


def test_date_input_writes_dates_and_times_as_ui_sdk_reports_them(ui_plugin: UIPlugin):
    """A date and time of Python or of state reaches UI SDK in the form it reports.

    That is ISO with a ``T``, cut to the granularity and without an offset,
    so the value UI SDK reported is recognized when state sends it back. An
    aware date and time is written as the wall-clock time of its own zone.
    """
    state = (
        "reflex___state____state__tests___units___reflex_components_ui___"
        "components___test_date_input____input_state.at_rx_state_"
    )
    by_minute = rx.ui.date_input(
        value=InputState.at,
        granularity="minute",
        min=datetime.datetime(2026, 1, 1, 9, 0, 30),
        max=datetime.datetime(2026, 12, 31, 18, 0, tzinfo=datetime.UTC),
    )
    by_day = rx.ui.date_input(
        value=InputState.at, default_value=datetime.datetime(2026, 11, 2, 14, 30)
    )
    by_second = rx.ui.date_input(
        value=InputState.at,
        granularity="second",
        min=datetime.datetime(2026, 1, 1, 9, 0, 30, 500),
    )
    rendered = by_minute.render()
    assert (
        rendered["name"],
        rendered["props"],
        [p for p in by_day.render()["props"] if p.startswith(("value", "default"))],
        [p for p in by_second.render()["props"] if p.startswith(("value", "min"))],
    ) == (
        # Without a handler of its change, it shows the state's value alone.
        "UISDKDateInput",
        [
            "className:sx_2e3c5156cc_c",
            'granularity:"minute"',
            'max:"2026-12-31T18:00"',
            'min:"2026-01-01T09:00"',
            f'value:({state})?.slice(0, 16).replace(" ", "T")',
        ],
        [
            'defaultValue:"2026-11-02"',
            f'value:({state})?.slice(0, 10).replace(" ", "T")',
        ],
        [
            'min:"2026-01-01T09:00:30"',
            f'value:({state})?.slice(0, 19).replace(" ", "T")',
        ],
    )


def test_date_input_imports_its_entry_alone(ui_plugin: UIPlugin):
    """A page with a date input imports the input and its segment from its entry."""
    imports = rx.ui.date_input()._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        DATE_INPUT: [
            ImportVar(tag="DateInput", alias="UISDKDateInput"),
            ImportVar(tag="DateInputSegment", alias="UISDKDateInputSegment"),
        ],
    }


def test_date_input_cuts_a_field_that_may_hold_a_date_and_time(ui_plugin: UIPlugin):
    """A field typed ``date | datetime`` is cut as a date and time: a date is no longer."""
    component = rx.ui.date_input(value=InputState.either, granularity="minute")
    assert component.render()["props"][-1] == (
        "value:(reflex___state____state__tests___units___reflex_components_ui___"
        'components___test_date_input____input_state.either_rx_state_)?.slice(0, 16).replace(" ", "T")'
    )
