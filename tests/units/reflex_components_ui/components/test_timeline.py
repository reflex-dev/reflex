"""Tests for reflex_components_ui.components.timeline."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from tests.units.reflex_components_ui.render import tree

TIMELINE = "@ui-sdk/react@0.1.0-beta.17/timeline"

# The class names of each part, which no prop of theirs changes.
ITEM = "className:sx_64d484eb86_c"
MARKER = "className:sx_dcb24fd0d3_c"
CONNECTOR = "className:sx_39cbd49437_c"
TITLE = "className:sx_98e303aa72_c"
TIME = "className:sx_9f01210e99_c"
DESCRIPTION = "className:sx_c9cb041e94_c"


class TimelineState(rx.State):
    """The events a timeline renders."""

    events: list[dict[str, str]] = []


def test_timeline(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The parts are those of UI SDK, with its props, and the root hands its look down."""
    component = rx.ui.timeline.root(
        rx.ui.timeline.item(
            rx.ui.timeline.marker(id="dot"),
            rx.ui.timeline.connector(),
            rx.ui.timeline.title("Shipped"),
            rx.ui.timeline.time("Nov 3", date_time="2026-11-03"),
            rx.ui.timeline.description("On its way."),
            value="shipped",
            status="current",
        ),
        orientation="horizontal",
        loop=False,
        feed=True,
        busy=False,
        size="3",
        variant="outline",
        color_scheme="ruby",
        aria_label="Order",
    )
    assert tree(component.render()) == (
        "UISDKTimeline",
        [
            '"aria-label":"Order"',
            "busy:false",
            'className:sx_aa33dc40b6_c + " " + reflexUIClasses_e201574881',
            "feed:true",
            "loop:false",
            'orientation:"horizontal"',
        ],
        [
            (
                "UISDKTimelineItem",
                [ITEM, 'status:"current"', 'value:"shipped"'],
                [
                    ("UISDKTimelineMarker", [MARKER, 'id:"dot"', "ref:ref_dot"], []),
                    ("UISDKTimelineConnector", [CONNECTOR], []),
                    ("UISDKTimelineTitle", [TITLE], ['"Shipped"']),
                    ("UISDKTimelineTime", [TIME, 'dateTime:"2026-11-03"'], ['"Nov 3"']),
                    ("UISDKTimelineDescription", [DESCRIPTION], ['"On its way."']),
                ],
            )
        ],
    )
    root, item, marker, connector, *_ = declared_styles(component)
    assert (
        root["--timeline-marker-size"],
        root["--rx-timeline-marker-now-edge"],
        root["display"],
        item["--rx-timeline-connector"],
        marker["backgroundColor"],
        marker["boxShadow"],
        connector["display"],
        connector["backgroundColor"],
    ) == (
        "20px",
        "var(--accent-9)",
        {"default": "flex", "[data-orientation='horizontal']": "grid"},
        {"default": "block", "[data-last]": "none", ":last-child": "none"},
        {
            "default": "var(--rx-timeline-marker-fill)",
            "[data-complete]": "var(--rx-timeline-marker-done-fill)",
            "[data-current]": "var(--rx-timeline-marker-now-fill)",
        },
        {"default": "none", "[data-current]": "0 0 0 3px var(--accent-a4)"},
        "var(--rx-timeline-connector)",
        {"default": "var(--gray-a6)", "[data-complete]": "var(--accent-9)"},
    )


def test_timeline_of_a_list(ui_plugin: UIPlugin):
    """A list of events renders an item for each, with the parts its keys name."""
    component = rx.ui.timeline(
        [
            {"title": "Placed", "time": "Nov 1", "date_time": "2026-11-01"},
            {"title": "Shipped", "description": "On its way.", "status": "current"},
        ],
        aria_label="Order",
    )
    assert tree(component.render()) == (
        "UISDKTimeline",
        ['"aria-label":"Order"', "className:sx_c372ae3b6a_c"],
        [
            (
                "UISDKTimelineItem",
                [ITEM],
                [
                    ("UISDKTimelineMarker", [MARKER], []),
                    ("UISDKTimelineConnector", [CONNECTOR], []),
                    ("UISDKTimelineTitle", [TITLE], ['"Placed"']),
                    ("UISDKTimelineTime", [TIME, 'dateTime:"2026-11-01"'], ['"Nov 1"']),
                ],
            ),
            (
                "UISDKTimelineItem",
                [ITEM, 'status:"current"'],
                [
                    ("UISDKTimelineMarker", [MARKER], []),
                    ("UISDKTimelineConnector", [CONNECTOR], []),
                    ("UISDKTimelineTitle", [TITLE], ['"Shipped"']),
                    ("UISDKTimelineDescription", [DESCRIPTION], ['"On its way."']),
                ],
            ),
        ],
    )


def test_timeline_of_a_list_in_state(ui_plugin: UIPlugin):
    """A list in state renders an item for each row, every part reading its key."""
    rendered = rx.ui.timeline(TimelineState.events).render()
    item = "item_rx_state_"
    (loop,) = rendered["children"]
    (row,) = loop["children"]
    assert (rendered["props"], row["props"][0], row["props"][2:], tree(row)[2]) == (
        ["className:sx_c372ae3b6a_c"],
        ITEM,
        [f'status:{item}?.["status"]', f'value:{item}?.["value"]'],
        [
            ("UISDKTimelineMarker", [MARKER], []),
            ("UISDKTimelineConnector", [CONNECTOR], []),
            ("UISDKTimelineTitle", [TITLE], [f'{item}?.["title"]']),
            (
                "UISDKTimelineTime",
                [TIME, f'dateTime:{item}?.["date_time"]'],
                [f'{item}?.["time"]'],
            ),
            ("UISDKTimelineDescription", [DESCRIPTION], [f'{item}?.["description"]']),
        ],
    )


def test_timeline_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a timeline imports the parts it renders from their own entry."""
    component = rx.ui.timeline([{"title": "Placed", "time": "Nov 1"}])
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        TIMELINE: [
            ImportVar(tag="Timeline", alias="UISDKTimeline"),
            ImportVar(tag="TimelineItem", alias="UISDKTimelineItem"),
            ImportVar(tag="TimelineMarker", alias="UISDKTimelineMarker"),
            ImportVar(tag="TimelineConnector", alias="UISDKTimelineConnector"),
            ImportVar(tag="TimelineTitle", alias="UISDKTimelineTitle"),
            ImportVar(tag="TimelineTime", alias="UISDKTimelineTime"),
        ],
    }


def test_timeline_refuses_a_variant_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.timeline.root(variant="ghost")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.timeline.root: unknown variant "ghost". The values are "solid", '
        '"soft", "outline".'
    )


def test_timeline_of_what_is_no_list_is_refused(ui_plugin: UIPlugin):
    """The one-call form takes a list of events, and says how to build one otherwise."""
    with pytest.raises(TypeError) as error:
        rx.ui.timeline("Placed")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        "rx.ui.timeline takes a list of events, each a dict of title, time, "
        "date_time, description, status and value. Build one part by part with "
        "rx.ui.timeline.root."
    )
