"""Tests for reflex_components_ui.components.slider."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from tests.units.reflex_components_ui.render import tree


def _parts(control: str, track: str, fill: str, area: str, *thumbs: Any) -> Any:
    """The parts of a slider inside its root.

    Args:
        control: The class of the control.
        track: The class of the track.
        fill: The class of the filled part of the track.
        area: The class of where the thumbs travel.
        *thumbs: The projection of each thumb.

    Returns:
        The projection of the control.
    """
    return [
        (
            "UISDKSliderControl",
            [f"className:{control}"],
            [
                (
                    "UISDKSliderTrack",
                    [f"className:{track}"],
                    [("UISDKSliderIndicator", [f"className:{fill}"], [])],
                ),
                ('"span"', [f"className:{area}"], list(thumbs)),
            ],
        )
    ]


def test_slider(ui_plugin: UIPlugin):
    """A slider is the parts of UI SDK, with a thumb for its value: the ``aria_*`` of a slider with one thumb are its thumb's."""
    slider = rx.ui.slider(
        default_value=40,
        aria_label="Volume",
        name="vol",
        id="vol",
        size="1",
        variant="classic",
        min=0,
        max=200,
        step=5,
    )
    assert tree(slider.render()) == (
        "UISDKSlider",
        [
            "className:sx_cf9e3f467c_c",
            "defaultValue:[40]",
            'id:"vol"',
            "max:200",
            "min:0",
            'name:"vol"',
            "ref:ref_vol",
            "step:5",
        ],
        _parts(
            "sx_9d6c9b96ec_c",
            "sx_ba51ac2911_c",
            "sx_cb84de2a22_c",
            "sx_303e2c1e35_c",
            (
                "UISDKSliderThumb",
                ['"aria-label":"Volume"', "className:sx_3ebcf889ae_c", "index:0"],
                [],
            ),
        ),
    )


def test_slider_with_several_thumbs(ui_plugin: UIPlugin):
    """The thumbs of a slider with several are named as Radix names them, and the ``aria_*`` are the group's; disabled and vertical reach UI SDK."""
    slider = rx.ui.slider(
        default_value=[20, 60], aria_label="Span", disabled=True, orientation="vertical"
    )
    thumb = "className:sx_fb79566a6a_c"
    assert tree(slider.render()) == (
        "UISDKSlider",
        [
            '"aria-label":"Span"',
            "className:sx_7a1da8ae44_c",
            "defaultValue:[20, 60]",
            "disabled:true",
            'orientation:"vertical"',
        ],
        _parts(
            "sx_c3c3faff51_c",
            "sx_1b5891cf0a_c",
            "sx_71e44b49d0_c",
            "sx_ec96b33674_c",
            ("UISDKSliderThumb", ['"aria-label":"Minimum"', thumb, "index:0"], []),
            ("UISDKSliderThumb", ['"aria-label":"Maximum"', thumb, "index:1"], []),
        ),
    )
    three = rx.ui.slider(default_value=[1, 2, 3])
    assert [
        thumb.render()["props"][0] for thumb in three.children[0].children[1].children
    ] == [
        '"aria-label":"Value 1 of 3"',
        '"aria-label":"Value 2 of 3"',
        '"aria-label":"Value 3 of 3"',
    ]


def test_slider_styles(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The thumbs travel half a thumb in from either end of the track, as in Radix Themes, and a thumb is drawn by UI SDK's state."""
    _, _, _, _, area, thumb = declared_styles(rx.ui.slider(variant="soft"))
    assert area == {
        "position": "absolute",
        "pointerEvents": "none",
        "top": "0",
        "bottom": "0",
        "left": "calc(var(--slider-thumb-size) / 2)",
        "right": "calc(var(--slider-thumb-size) / 2)",
    }
    assert {
        key: thumb[key] for key in ("width", "backgroundColor", "cursor", "boxShadow")
    } == {
        "width": "calc(var(--slider-thumb-size) + var(--slider-track-size) * 0.5)",
        "backgroundColor": {"default": "white", "[data-disabled]": "var(--gray-1)"},
        "cursor": {
            "default": "var(--cursor-slider-thumb)",
            ":active": "var(--cursor-slider-thumb-active)",
            "[data-disabled]": "var(--cursor-disabled)",
        },
        "boxShadow": {
            "default": (
                "0 0 0 1px var(--black-a3), 0 0 0 1px var(--gray-a2), "
                "0 0 0 1px var(--accent-a2), 0 1px 2px var(--gray-a4), "
                "0 1px 3px -0.5px var(--gray-a3)"
            ),
            ":has(:focus-visible)": (
                "0 0 0 1px var(--black-a3), 0 0 0 1px var(--gray-a2), "
                "0 0 0 1px var(--accent-a2), 0 1px 2px var(--gray-a4), "
                "0 1px 3px -0.5px var(--gray-a3), 0 0 0 3px var(--accent-3), "
                "0 0 0 5px var(--focus-8)"
            ),
            "[data-disabled]": "0 0 0 1px var(--gray-5)",
        },
    }


def test_slider_unknown_radius(ui_plugin: UIPlugin):
    """A radius a slider does not have is an error that lists the ones it has."""
    with pytest.raises(StyleError) as error:
        rx.ui.slider(radius="large")  # pyright: ignore[reportArgumentType]
    assert (
        str(error.value)
        == 'rx.ui.slider: unknown radius "large". The values are "none", "small", "full".'
    )


class SliderState(rx.State):
    """What a slider is bound to."""

    span: list[float] = [20, 60]

    @rx.event
    def set_span(self, span: list[float]):
        """Follow the slider.

        Args:
            span: Its values.
        """
        self.span = span


def test_slider_bound_to_state(ui_plugin: UIPlugin):
    """A slider bound to a list has a thumb for each value, counted and named in the browser as Radix names them, and hands over the values UI SDK says."""
    name = SliderState.get_full_name()
    slider = rx.ui.slider(
        value=SliderState.span,
        on_change=SliderState.set_span,
        on_value_commit=SliderState.set_span,
    )
    handler = (
        f'((_ev_0, _ev_1) => (addEvents([(ReflexEvent("{name}.set_span", '
        '({ ["span"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], ({  }))))'
    )
    assert slider.render()["props"] == [
        "className:sx_9d165cc942_c",
        f"onValueChange:{handler}",
        f"onValueCommit:{handler}",
        "rxAs:UISDKSlider",
        'rxChange:"onValueChange"',
        'rxValue:"value"',
        f"value:{SliderState.span!s}",
    ]
    thumbs = slider.children[0].children[1].children[0]
    assert thumbs.render()["index_var_name"] == "index_rx_state_"
    count = f"({SliderState.span!s} ?? []).length"
    label = (
        f"({count} === 1 ? undefined : {count} === 2 ? "
        '["Minimum", "Maximum"][index_rx_state_] : '
        f"`Value ${{index_rx_state_ + 1}} of ${{{count}}}`)"
    )
    assert thumbs.children[0].render()["props"] == [
        f'"aria-label":{label}',
        "className:sx_fb79566a6a_c",
        "index:index_rx_state_",
        "key:index_rx_state_",
    ]


def test_slider_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a slider imports its parts from UI SDK, pinned, and no script."""
    assert {
        module: names
        for module, names in rx.ui.slider()._get_all_imports().items()
        if "ui-sdk" in module or "behaviors" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/slider": [
            ImportVar(tag="Slider", alias="UISDKSlider"),
            ImportVar(tag="SliderControl", alias="UISDKSliderControl"),
            ImportVar(tag="SliderTrack", alias="UISDKSliderTrack"),
            ImportVar(tag="SliderIndicator", alias="UISDKSliderIndicator"),
            ImportVar(tag="SliderThumb", alias="UISDKSliderThumb"),
        ],
    }
