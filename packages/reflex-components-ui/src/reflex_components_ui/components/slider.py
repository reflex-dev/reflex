"""A slider: the parts of ``@ui-sdk/react/slider``, drawn as Radix Themes draws a slider.

UI SDK moves a thumb with the pointer and the keys, a native range input
inside each thumb taking the focus, keeps several thumbs in order, and
places the thumbs and the filled part of the track.
"""

from __future__ import annotations

import functools
from collections.abc import Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler
from reflex_base.utils.types import typehint_issubclass
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.foreach import foreach

from reflex_components_ui.base import Part
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.event import with_details
from reflex_components_ui.props import style_before
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles import ui_sdk
from reflex_components_ui.styles.slider import SLIDER
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("slider")


def float_values_event(value: Var[list[float]]) -> tuple[Var[list[float]]]:
    """Get the values of a slider from a change of one of its thumbs.

    Args:
        value: The value of each thumb, as UI SDK says it.

    Returns:
        The value of each thumb.
    """
    return (value,)


def int_values_event(value: Var[list[int]]) -> tuple[Var[list[int]]]:
    """Get the whole values of a slider from a change of one of its thumbs.

    Args:
        value: The value of each thumb, as UI SDK says it.

    Returns:
        The value of each thumb.
    """
    return (value,)


on_value_event_spec = (float_values_event, int_values_event)

# The same, with the details of the change after the values.
_on_value_change_spec = (
    with_details(float_values_event),
    with_details(int_values_event),
)


def _label(index: int, count: int) -> dict[str, Any]:
    """Name a thumb of a slider with several, as Radix does.

    Args:
        index: Which thumb it is, from 0.
        count: How many thumbs the slider has.

    Returns:
        The label of the thumb, or nothing for the only thumb of a slider:
        its name is the one the slider is given.
    """
    if count == 1:
        return {}
    if count == 2:
        return {"aria_label": ("Minimum", "Maximum")[index]}
    return {"aria_label": f"Value {index + 1} of {count}"}


def _bound_label(values: Var, index: Var) -> Var:
    """Name a thumb of a slider bound to a list, as ``_label`` does, in the browser.

    Args:
        values: The list the slider is bound to.
        index: Which thumb it is, from 0.

    Returns:
        The label of the thumb, undefined for the only thumb of a slider.
    """
    count = f"({values!s} ?? []).length"
    return Var(
        f"({count} === 1 ? undefined : {count} === 2 ? "
        f'["Minimum", "Maximum"][{index!s}] : '
        f"`Value ${{{index!s} + 1}} of ${{{count}}}`)",
        _var_type=str,
        _var_data=values._get_all_var_data(),
    )


class SliderThumb(SDKPart, Part):
    """A thumb of a slider, around the range input that takes the focus."""

    library = _LIBRARY

    tag = "SliderThumb"

    index: Var[int] = field(doc="Which thumb it is, from 0.")


class _SliderPart(SDKPart, Part):
    """A part of a slider that UI SDK places: the control, the track, its fill."""

    library = _LIBRARY


class Slider(SDKPart):
    """Provides user selection from a range of values."""

    ui_sdk_styles: ClassVar[ComponentStyles | None] = ui_sdk.SLIDER

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_change",
        ),
    )

    # A form finds the name this submits under, for a handler that types it.
    _is_form_control: ClassVar[bool] = True

    library = _LIBRARY

    tag = "Slider"

    styles: ClassVar[ComponentStyles] = SLIDER

    _sdk_names: ClassVar[dict[str, str]] = {"onChange": "onValueChange"}

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior."
    )

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(doc='Button size "1" - "3"')

    variant: Var[Literal["classic", "surface", "soft"]] = field(doc="Variant of button")

    color_scheme: Var[LiteralAccentColor] = field(doc="Override theme color for button")

    high_contrast: Var[bool] = field(
        doc="Whether to render the button with higher contrast color against background"
    )

    radius: Var[Literal["none", "small", "full"]] = field(
        doc='Override theme radius for button: "none" | "small" | "full"'
    )

    default_value: Var[Sequence[float | int] | float | int] = field(
        doc="The value of the slider when initially rendered. Use when you do not need to control the state of the slider."
    )

    value: Var[Sequence[float | int]] = field(
        doc="The controlled value of the slider. Must be used in conjunction with onValueChange."
    )

    name: Var[str] = field(
        doc="The name of the slider. Submitted with its owning form as part of a name/value pair."
    )

    width: Var[str | None] = field(
        default=Var.create("100%"), doc="The width of the slider."
    )

    min: Var[float | int] = field(doc="The minimum value of the slider.")

    max: Var[float | int] = field(doc="The maximum value of the slider.")

    step: Var[float | int] = field(doc="The step value of the slider.")

    disabled: Var[bool] = field(doc="Whether the slider is disabled")

    orientation: Var[Literal["horizontal", "vertical"]] = field(
        doc="The orientation of the slider."
    )

    on_change: EventHandler[_on_value_change_spec] = field(
        doc="Fired when the value of the slider changes."
    )

    on_value_commit: EventHandler[_on_value_change_spec] = field(
        doc="Fired when a thumb is released after being dragged."
    )

    @classmethod
    @functools.cache
    def _literal_props(cls) -> dict[str, tuple[str, ...]]:
        """Get the props that take listed values.

        Returns:
            The values of each such prop, the radius among them: a slider
            has fewer than a theme.
        """
        return {
            **super()._literal_props(),  # pyright: ignore[reportAttributeAccessIssue]
            "radius": ("none", "small", "full"),
        }

    @classmethod
    def create(
        cls,
        *children,
        **props,
    ) -> Component:
        """Create a Slider component.

        A slider has a thumb for each of its values. The ``aria_*``
        attributes of a slider with one thumb are the ones of its thumb;
        with several, they are the ones of the group the thumbs are.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The component.
        """
        default_value = props.pop("default_value", [50])
        width = props.pop("width", "100%")
        if isinstance(default_value, Var):
            if typehint_issubclass(default_value._var_type, int | float):
                default_value = [default_value]
        elif isinstance(default_value, (int, float)):
            default_value = [default_value]
        value = props.get("value")
        values = default_value if value is None else value
        if value is None:
            props["default_value"] = default_value
        thumbs: list[Any]
        if isinstance(values, Var):
            # The thumbs of a list in state are counted and named in the browser.
            thumbs = [
                foreach(
                    values,
                    lambda _, index: SliderThumb.create(
                        part="thumb",
                        index=index,
                        aria_label=_bound_label(values, index),
                    ),
                )
            ]
        else:
            several = len(values) > 1
            named: dict[str, Any] = {
                key: props.pop(key) for key in list(props) if key.startswith("aria_")
            }
            if several and named:
                props.setdefault("custom_attrs", {}).update({
                    key.replace("_", "-"): value for key, value in named.items()
                })
            thumbs = [
                SliderThumb.create(
                    part="thumb",
                    index=index,
                    **(_label(index, len(values)) if several else named),
                )
                for index in range(len(values))
            ]
        style_before(props, {"width": width})
        return super().create(
            _SliderPart.create(
                _SliderPart.create(
                    _SliderPart.create(part="range", tag="SliderIndicator"),
                    part="track",
                    tag="SliderTrack",
                ),
                # Where the thumbs travel: as far as the ones of Radix Themes,
                # which stay on the track at either end.
                Part.create(*thumbs, part="thumbs", tag="span"),
                part="control",
                tag="SliderControl",
            ),
            *children,
            **props,
        )

    def _set_slot(self) -> None:
        """Render the slider itself: it has no child to be rendered as."""

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the slider, which hands UI SDK what also selects its styles.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with whether it is disabled and its orientation, which
            are variants of its style table and so not rendered by it.
        """
        given = {
            name: value
            for name, value in (
                ("disabled", self.disabled),
                ("orientation", self.orientation),
            )
            if value is not None
        }
        return super()._render(props).add_props(**given)

    def _exclude_props(self) -> list[str]:
        """Keep the props that are styles off the slider.

        Returns:
            The props read as styles, ``as_child`` and the width.
        """
        return [*super()._exclude_props(), "as_child", "width"]


slider = Slider.create
