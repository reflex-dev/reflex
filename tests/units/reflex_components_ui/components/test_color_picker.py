"""Tests for reflex_components_ui.components.color_picker."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

COLOR_PICKER = "@ui-sdk/react@0.1.0-beta.17/color-picker"

EYE_DROPPER_PATH = (
    "M10.5 1.5C11.33 0.67 12.67 0.67 13.5 1.5C14.33 2.33 14.33 3.67 13.5 4.5"
    "L12 6L12.85 6.85C13.05 7.05 13.05 7.36 12.85 7.56C12.66 7.75 12.34 7.75 "
    "12.15 7.56L11.5 6.92L5.06 13.35C4.87 13.55 4.62 13.69 4.36 13.75L2.16 "
    "14.3C1.79 14.39 1.46 14.06 1.55 13.69L2.1 11.49C2.16 11.23 2.3 10.98 2.5 "
    "10.79L8.08 3.5L7.44 2.85C7.25 2.66 7.25 2.34 7.44 2.15C7.64 1.95 7.95 "
    "1.95 8.15 2.15L9 3L10.5 1.5Z"
)


class ColorPickerState(rx.State):
    """What a color picker is bound to."""

    color: str = "#0ea5e9"
    presets: list[str] = ["#ef4444", "#22c55e"]
    show_alpha: bool = False

    @rx.event
    def set_color(self, color: str):
        """Follow the picker.

        Args:
            color: The color, as CSS.
        """
        self.color = color


def _part(name: str, *props: str, children: list | None = None) -> dict[str, Any]:
    """The render of a part of UI SDK.

    Args:
        name: Its export.
        *props: Its props, in order.
        children: Its children.

    Returns:
        The render.
    """
    return {"name": f"UISDK{name}", "props": list(props), "children": children or []}


def test_color_picker(ui_plugin: UIPlugin):
    """The high-level picker is an area, a swatch beside a hue slider, an input and an eye dropper.

    The input and the eye dropper are named, the eye dropper draws its icon,
    and the props of the picker are the root's.
    """
    component = rx.ui.color_picker(default_value="#0ea5e9", name="brand", id="cp")
    row = {"name": '"div"', "props": ["className:sx_385e9aaea1_c"]}
    assert component.render() == {
        "name": "UISDKColorPicker",
        "props": [
            "className:sx_773c4a78ae_c",
            'defaultValue:"#0ea5e9"',
            'id:"cp"',
            'name:"brand"',
            "ref:ref_cp",
        ],
        "children": [
            _part(
                "ColorPickerArea",
                "className:sx_a830f70320_c",
                children=[_part("ColorPickerAreaThumb", "className:sx_7778dd6394_c")],
            ),
            {
                **row,
                "children": [
                    _part("ColorPickerSwatch", "className:sx_69539d8967_c"),
                    {
                        "name": '"div"',
                        "props": ["className:sx_9cfd50b1af_c"],
                        "children": [
                            _part(
                                "ColorPickerSlider",
                                'channel:"hue"',
                                "className:sx_8f78ec9e85_c",
                                children=[
                                    _part(
                                        "ColorPickerSliderThumb",
                                        "className:sx_fd5312dfd7_c",
                                    )
                                ],
                            )
                        ],
                    },
                ],
            },
            {
                **row,
                "children": [
                    _part(
                        "ColorPickerInput",
                        '"aria-label":"Color"',
                        "className:sx_640b5d5afa_c",
                    ),
                    _part(
                        "ColorPickerEyeDropper",
                        '"aria-label":"Pick a color from the screen"',
                        "className:sx_d67d5052d7_c",
                        children=[
                            {
                                "name": '"svg"',
                                "props": [
                                    '"aria-hidden":true',
                                    "className:sx_f02efffa5e_c",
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
                                            f'd:"{EYE_DROPPER_PATH}"',
                                            'fillRule:"evenodd"',
                                        ],
                                        "children": [],
                                    }
                                ],
                            }
                        ],
                    ),
                ],
            },
        ],
    }


def test_color_picker_alpha_and_presets(ui_plugin: UIPlugin):
    """``alpha`` adds a slider for the alpha, and ``presets`` a named list of swatches."""
    component = rx.ui.color_picker(presets=["#ef4444", "#22c55e"], alpha=True)
    children = component.render()["children"]
    assert children[1]["children"][1]["children"] == [
        _part(
            "ColorPickerSlider",
            f'channel:"{channel}"',
            "className:sx_8f78ec9e85_c",
            children=[_part("ColorPickerSliderThumb", "className:sx_fd5312dfd7_c")],
        )
        for channel in ("hue", "alpha")
    ]
    assert children[3] == _part(
        "ColorPickerSwatches",
        '"aria-label":"Presets"',
        "className:sx_d099d64883_c",
        children=[
            _part("ColorPickerSwatchItem", "className:sx_1d7f09bb8a_c", f'value:"{c}"')
            for c in ("#ef4444", "#22c55e")
        ],
    )


def test_color_picker_presets_in_state(ui_plugin: UIPlugin):
    """Presets held in state are rendered for each color in the browser."""
    component = rx.ui.color_picker(presets=ColorPickerState.presets)
    swatches = component.children[-1]
    assert [type(child).__name__ for child in swatches.children] == ["Foreach"]
    item = swatches.children[0].render()
    assert (item["iterable_state"], item["children"][0]["name"]) == (
        (
            "reflex___state____state__tests___units___reflex_components_ui___"
            "components___test_color_picker____color_picker_state.presets_rx_state_"
        ),
        "UISDKColorPickerSwatchItem",
    )


def test_color_picker_parts(ui_plugin: UIPlugin):
    """Each part is UI SDK's, with its props under UI SDK's names.

    The size and the variant of the picker reach every part, the picker
    bound to state takes its value and hands a change to its handler, and
    an eye dropper given children shows them.
    """
    component = rx.ui.color_picker.root(
        rx.ui.color_picker.area(
            rx.ui.color_picker.area_canvas(),
            rx.ui.color_picker.area_thumb(),
            x="chroma",
            y="lightness",
        ),
        rx.ui.color_picker.slider(
            rx.ui.color_picker.slider_thumb(), channel="hue", orientation="vertical"
        ),
        rx.ui.color_picker.channel_input(channel="lightness", placeholder="L"),
        rx.ui.color_picker.eye_dropper("Pick"),
        space="oklch",
        format="hex",
        gamut=False,
        size="3",
        variant="soft",
        read_only=True,
        required=True,
        form="f",
        disabled=False,
        value=ColorPickerState.color,
        on_value_change=ColorPickerState.set_color,
        on_value_commit=ColorPickerState.set_color,
        color_scheme="ruby",
        radius="full",
    )
    handler = (
        "((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
        '"reflex___state____state.tests___units___reflex_components_ui___'
        'components___test_color_picker____color_picker_state.set_color", '
        '({ ["color"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], ({  }))))'
    )
    assert component.render() == {
        "name": "ReflexUIScoped",
        "props": [
            (
                'className:sx_7b7ebfaedf_c + " " + reflexUIClasses_e201574881'
                ' + " " + reflexUIClasses_4c7cd6a7ce'
            ),
            "disabled:false",
            'form:"f"',
            'format:"hex"',
            "gamut:false",
            f"onValueChange:{handler}",
            f"onValueCommit:{handler}",
            "readOnly:true",
            "required:true",
            "rxAs:UISDKColorPicker",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            'space:"oklch"',
            (
                "value:reflex___state____state__tests___units___reflex_components_ui"
                "___components___test_color_picker____color_picker_state.color"
                "_rx_state_"
            ),
        ],
        "children": [
            _part(
                "ColorPickerArea",
                "className:sx_7a17510bf8_c",
                'x:"chroma"',
                'y:"lightness"',
                children=[
                    _part("ColorPickerAreaCanvas", "className:sx_18e79cd510_c"),
                    _part("ColorPickerAreaThumb", "className:sx_f64acd78ec_c"),
                ],
            ),
            _part(
                "ColorPickerSlider",
                'channel:"hue"',
                "className:sx_4bab93ce94_c",
                'orientation:"vertical"',
                children=[_part("ColorPickerSliderThumb", "className:sx_473172957a_c")],
            ),
            _part(
                "ColorPickerChannelInput",
                'channel:"lightness"',
                "className:sx_b965454640_c",
                'placeholder:"L"',
            ),
            _part(
                "ColorPickerEyeDropper",
                "className:sx_f07060a759_c",
                children=[{"contents": '"Pick"'}],
            ),
        ],
    }


def test_color_picker_parts_take_its_size_and_variant(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The size of the picker sizes its parts, and its variant draws its inputs."""
    component = rx.ui.color_picker.root(
        rx.ui.color_picker.area(rx.ui.color_picker.area_thumb()),
        rx.ui.color_picker.input(),
        size="3",
        variant="soft",
    )
    root, area, thumb, text = declared_styles(component)
    assert (
        root["rowGap"],
        area["--rx-color-picker-area-height"],
        thumb["--rx-color-picker-thumb-size"],
        thumb["translate"],
        text["--rx-color-picker-control-height"],
        text["color"],
        text["backgroundColor"],
        text["outlineColor"],
    ) == (
        "var(--space-4)",
        "calc(var(--space-9) * 3)",
        "calc(var(--space-4) + var(--space-1))",
        "-50% -50%",
        "var(--space-7)",
        {
            "default": "var(--accent-12)",
            ":disabled": "var(--gray-a11)",
            "[data-readonly]": "var(--gray-a11)",
        },
        {
            "default": "var(--accent-a3)",
            ":disabled": "var(--gray-a3)",
            "::selection": "var(--focus-a5)",
        },
        "var(--accent-8)",
    )


def test_color_picker_draws_the_states_of_ui_sdk(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The look follows the attributes UI SDK sets on its parts.

    An eye dropper the browser can't use is hidden, a selected preset is
    ringed, a thumb outside the gamut is dashed, and an alpha slider is
    drawn over squares.
    """
    component = rx.ui.color_picker.root(
        rx.ui.color_picker.slider(rx.ui.color_picker.slider_thumb(), channel="alpha"),
        rx.ui.color_picker.eye_dropper(),
        rx.ui.color_picker.swatches(rx.ui.color_picker.swatch_item(value="red")),
    )
    _, slider, thumb, eye_dropper, _icon, _swatches, item = declared_styles(component)
    checker = "repeating-conic-gradient(var(--gray-a5) 0 25%, transparent 0 50%)"
    assert (
        slider["backgroundImage"],
        thumb["borderTopStyle"],
        thumb["translate"],
        eye_dropper["display"],
        item["outlineColor"],
    ) == (
        {
            "default": "var(--color-slider-background)",
            "[data-channel='alpha']": f"var(--color-slider-background), {checker}",
        },
        {"default": "solid", "[data-out-of-gamut]": "dashed"},
        {
            "default": "calc(var(--color-slider-thumb-position) * -1) -50%",
            "[data-orientation='vertical']": (
                "-50% var(--color-slider-thumb-position)"
            ),
        },
        {"default": "inline-flex", "[data-unsupported]": "none"},
        {
            "[data-selected]": "var(--gray-12)",
            ":focus-visible": "var(--focus-8)",
        },
    )


def test_color_picker_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a picker imports the parts it renders from UI SDK, pinned."""
    imports = rx.ui.color_picker()._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        COLOR_PICKER: [
            ImportVar(tag=tag, alias=f"UISDK{tag}")
            for tag in (
                "ColorPicker",
                "ColorPickerArea",
                "ColorPickerAreaThumb",
                "ColorPickerSwatch",
                "ColorPickerSlider",
                "ColorPickerSliderThumb",
                "ColorPickerInput",
                "ColorPickerEyeDropper",
            )
        ],
    }


def test_color_picker_refuses_a_size_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.color_picker.root(variant="ghost")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.color_picker.root: unknown variant "ghost". The values are '
        '"classic", "surface", "soft".'
    )


def _sliders(picker: Any) -> list[dict[str, Any]]:
    """Find the column of sliders a high-level color picker renders.

    Args:
        picker: The color picker.

    Returns:
        The render of what the column holds.
    """
    row = picker.children[1].render()
    return row["children"][1]["children"]


def _slider(channel: str) -> dict[str, Any]:
    """The render of a slider of a high-level color picker.

    Args:
        channel: The channel it edits.

    Returns:
        The render.
    """
    return {
        "name": "UISDKColorPickerSlider",
        "props": [f'channel:"{channel}"', "className:sx_8f78ec9e85_c"],
        "children": [
            {
                "name": "UISDKColorPickerSliderThumb",
                "props": ["className:sx_fd5312dfd7_c"],
                "children": [],
            }
        ],
    }


def test_color_picker_alpha_bound_to_state_shows_its_slider_by_it(
    ui_plugin: UIPlugin,
):
    """A bound ``alpha`` shows the alpha slider under a condition; a literal one, or none."""
    hue, alpha = _slider("hue"), _slider("alpha")
    assert _sliders(rx.ui.color_picker(alpha=ColorPickerState.show_alpha)) == [
        hue,
        {
            "name": "Fragment",
            "props": [],
            "children": [
                {
                    "cond_state": (
                        "reflex___state____state__tests___units___"
                        "reflex_components_ui___components___test_color_picker"
                        "____color_picker_state.show_alpha_rx_state_"
                    ),
                    "true_value": {
                        "name": "Fragment",
                        "props": [],
                        "children": [alpha],
                    },
                    "false_value": {"name": "Fragment", "props": [], "children": []},
                }
            ],
        },
    ]
    assert _sliders(rx.ui.color_picker(alpha=rx.Var.create(False))) == [hue]
    assert _sliders(rx.ui.color_picker(alpha=True)) == [hue, alpha]
