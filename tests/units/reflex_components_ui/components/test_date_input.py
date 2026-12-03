"""Tests for reflex_components_ui.components.date_input."""

import datetime

from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin

import reflex as rx

DATE_INPUT = "@ui-sdk/react@0.1.0-beta.17/date-input"

SEGMENTS = (
    "((state) => state.segments.map((segment) => ((jsx(UISDKDateInputSegment, "
    "({className:sx_7396ce3201_c,key:segment.key,segment:segment}))))))"
)


class InputState(rx.State):
    """What a date input is bound to."""

    at: datetime.datetime | None = None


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
                    "((state) => state.segments.map((segment) => ((jsx("
                    'UISDKDateInputSegment, ({className:"seg " + sx_7396ce3201_c,'
                    "key:segment.key,segment:segment}))))))"
                )
            }
        ],
    )


def test_date_input_writes_dates_and_times_as_iso(ui_plugin: UIPlugin):
    """A date and time of Python or of state reaches UI SDK as ISO, with a ``T``."""
    component = rx.ui.date_input(
        value=InputState.at,
        granularity="minute",
        min=datetime.datetime(2026, 1, 1, 9, 0),
        max=datetime.date(2026, 12, 31),
    )
    rendered = component.render()
    assert (rendered["name"], rendered["props"]) == (
        "ReflexUIScoped",
        [
            "className:sx_2e3c5156cc_c",
            'granularity:"minute"',
            'max:"2026-12-31"',
            'min:"2026-01-01T09:00:00"',
            "rxAs:UISDKDateInput",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            (
                "value:(reflex___state____state__tests___units___reflex_components_ui"
                "___components___test_date_input____input_state.at_rx_state_)?."
                'replace(" ", "T")'
            ),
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
