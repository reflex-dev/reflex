"""Tests for reflex_components_ui.components.meter."""

from collections.abc import Callable
from typing import Any

from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin

import reflex as rx

METER = "@ui-sdk/react@0.1.0-beta.17/meter"


class MeterState(rx.State):
    """What a meter is bound to."""

    used: float = 68
    files: int = 3


def test_meter(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """A meter is UI SDK's: its label, its value, and a track around its indicator.

    The template of the label reads the details UI SDK hands it. The meter
    hands its parts its size and its variant as custom properties.
    """
    component = rx.ui.meter(
        value=3,
        min=0,
        max=12,
        format={"style": "decimal"},
        locale="en-US",
        value_label="{value} of {max} files",
        label="Files",
        size="1",
        variant="soft",
        high_contrast=True,
    )
    assert component.render() == {
        "name": "UISDKMeter",
        "props": [
            "className:sx_b29dd90c56_c",
            'format:({ ["style"] : "decimal" })',
            (
                "getValueLabel:((value, details) => (((value, formatted, percent, "
                'min, max) => String("{value} of {max} files")'
                '.replaceAll("{value}", String(value))'
                '.replaceAll("{formatted}", String(formatted))'
                '.replaceAll("{percent}", String(percent))'
                '.replaceAll("{min}", String(min))'
                '.replaceAll("{max}", String(max))))(value, details.formatted, '
                "details.percent, details.min, details.max))"
            ),
            'locale:"en-US"',
            "max:12",
            "min:0",
            "value:3",
        ],
        "children": [
            {
                "name": "UISDKMeterLabel",
                "props": ["className:sx_cca5d9cced_c"],
                "children": [{"contents": '"Files"'}],
            },
            {
                "name": "UISDKMeterValue",
                "props": ["className:sx_36fc07ed09_c"],
                "children": [],
            },
            {
                "name": "UISDKMeterTrack",
                "props": ["className:sx_5cfae0e4f3_c"],
                "children": [
                    {
                        "name": "UISDKMeterIndicator",
                        "props": ["className:sx_1e2275876c_c"],
                        "children": [],
                    }
                ],
            },
        ],
    }
    root, label, value, track, indicator = declared_styles(component)
    assert (
        root["--rx-meter-height"],
        root["--rx-meter-fill-color"],
        root["--rx-meter-fill-image"],
        root["--rx-meter-track-color"],
        label["fontSize"],
        value["fontVariantNumeric"],
        track["backgroundColor"],
        indicator["backgroundColor"],
    ) == (
        "var(--space-1)",
        "var(--accent-12)",
        "linear-gradient(var(--accent-a5), var(--accent-a5))",
        "var(--gray-a4)",
        "var(--rx-meter-font-size, var(--font-size-1))",
        "tabular-nums",
        "var(--rx-meter-track-color, var(--gray-a3))",
        "var(--rx-meter-fill-color, var(--accent-track))",
    )


def test_meter_without_a_label(ui_plugin: UIPlugin):
    """A meter without a label has its value and its track, and is named otherwise."""
    component = rx.ui.meter(value=MeterState.used, aria_label="Storage")
    rendered = component.render()
    assert (
        rendered["props"],
        [child["name"] for child in rendered["children"]],
    ) == (
        [
            '"aria-label":"Storage"',
            "className:sx_62356467a4_c",
            (
                "value:reflex___state____state__tests___units___reflex_components_"
                "ui___components___test_meter____meter_state.used_rx_state_"
            ),
        ],
        ["UISDKMeterValue", "UISDKMeterTrack"],
    )


def test_meter_takes_a_whole_number(ui_plugin: UIPlugin):
    """A meter bound to an int takes it, as its range does."""
    component = rx.ui.meter(value=MeterState.files, max=12, aria_label="Files")
    assert component.render()["props"][2:] == [
        "max:12",
        (
            "value:reflex___state____state__tests___units___reflex_components_"
            "ui___components___test_meter____meter_state.files_rx_state_"
        ),
    ]


def test_meter_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a meter imports its parts from UI SDK's meter entry, pinned."""
    imports = rx.ui.meter(value=1, label="One")._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        METER: [
            ImportVar(tag="Meter", alias="UISDKMeter"),
            ImportVar(tag="MeterLabel", alias="UISDKMeterLabel"),
            ImportVar(tag="MeterValue", alias="UISDKMeterValue"),
            ImportVar(tag="MeterTrack", alias="UISDKMeterTrack"),
            ImportVar(tag="MeterIndicator", alias="UISDKMeterIndicator"),
        ],
    }
