"""A meter: the parts of ``@ui-sdk/react/meter``, drawn as a progress bar of Radix Themes.

UI SDK gives the meter the ``meter`` role and its value, formats the value
for screen readers and for the value part, and sets the width of the
indicator.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.components._render import text_template
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.meter import (
    METER,
    METER_INDICATOR,
    METER_LABEL,
    METER_TRACK,
    METER_VALUE,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("meter")

# What the template of a label names, in the order its function takes them.
_LABEL_NAMES = ("value", "formatted", "percent", "min", "max")


def _value_label(template: Var) -> Var:
    """Write the function that names the value of a meter from a template.

    Args:
        template: The text, with ``{value}``, ``{formatted}``, ``{percent}``,
            ``{min}`` and ``{max}`` in it.

    Returns:
        ``getValueLabel``, which UI SDK calls with the value and its details.
    """
    fill = text_template(template, _LABEL_NAMES)
    return Var(
        f"((value, details) => ({fill!s})(value, details.formatted, "
        "details.percent, details.min, details.max))",
        _var_data=fill._get_all_var_data(),
    )


class MeterRoot(SDKPart):
    """A measurement within a known range, such as the storage used of a quota."""

    library = _LIBRARY

    tag = "Meter"

    styles: ClassVar[ComponentStyles] = METER

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc='The size of the track and of the text above it: "1" | "2" | "3".'
    )

    variant: Var[Literal["classic", "surface", "soft"]] = field(
        doc='The look of the track: "classic" | "surface" | "soft".'
    )

    color_scheme: Var[LiteralAccentColor] = field(doc="The color of the indicator.")

    high_contrast: Var[bool] = field(
        doc="Whether the indicator is drawn in the darkest step of its color."
    )

    radius: Var[LiteralRadius] = field(
        doc='The radius of the track: "none" | "small" | "medium" | "large" | "full".'
    )

    value: Var[float | int] = field(
        doc=(
            "The reading, between `min` and `max`. Outside them, the fill and "
            "the percentage are clamped."
        )
    )

    min: Var[float | int] = field(doc="The lowest value. 0 by default.")

    max: Var[float | int] = field(doc="The highest value. 100 by default.")

    format: Var[Mapping[str, Any]] = field(
        doc=(
            "How the value reads, for screen readers and the value part: the "
            "options of `Intl.NumberFormat`, such as "
            '`{"style": "unit", "unit": "gigabyte"}`. A percent style, the '
            "default, says where the value sits between `min` and `max`."
        )
    )

    locale: Var[str] = field(
        doc=(
            "The locale the value is formatted in. The page's `lang` by "
            "default, or the browser's language without one."
        )
    )

    value_label: Var[str] = field(
        doc=(
            "What screen readers say for the value, when the formatted value "
            'says too little: "{value}", "{formatted}", "{percent}", "{min}" '
            'and "{max}" are replaced, as in "{value} of {max} files".'  # noqa: RUF027
        )
    )

    def _exclude_props(self) -> list[str]:
        """Keep the template of the label off: it is rendered as a function.

        Returns:
            The props read as styles, and the template of the label.
        """
        return [*super()._exclude_props(), "value_label"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the meter, which names its value with a function.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with ``getValueLabel`` when a label is given.
        """
        tag = super()._render(props)
        if self.value_label is None:
            return tag
        return tag.add_props(getValueLabel=_value_label(self.value_label))

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the meter, its label included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self.value_label is not None:
            yield _value_label(self.value_label)


class MeterLabel(SDKPart):
    """The visible name of the meter, which UI SDK points the meter at."""

    library = _LIBRARY

    tag = "MeterLabel"

    styles: ClassVar[ComponentStyles] = METER_LABEL


class MeterValue(SDKPart):
    """The formatted value, such as "68%": hidden from screen readers, which read the meter's own."""

    library = _LIBRARY

    tag = "MeterValue"

    styles: ClassVar[ComponentStyles] = METER_VALUE


class MeterTrack(SDKPart):
    """The bar the indicator fills."""

    library = _LIBRARY

    tag = "MeterTrack"

    styles: ClassVar[ComponentStyles] = METER_TRACK


class MeterIndicator(SDKPart):
    """The filled part of the track, as wide as the value."""

    library = _LIBRARY

    tag = "MeterIndicator"

    styles: ClassVar[ComponentStyles] = METER_INDICATOR


class HighLevelMeter(MeterRoot):
    """A meter with its label, its value and its track."""

    label: Var[str] = field(
        doc="The visible name of the meter. Without one, give it an `aria_label`."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a meter: its label, its value, and a track with its indicator.

        Args:
            *children: More children, after the track.
            **props: The props of the meter, and its ``label``.

        Returns:
            The meter.
        """
        label = props.pop("label", None)
        return MeterRoot.create(
            *([] if label is None else [MeterLabel.create(label)]),
            MeterValue.create(),
            MeterTrack.create(MeterIndicator.create()),
            *children,
            **props,
        )


class Meter(ComponentNamespace):
    """A measurement within a known range."""

    root = staticmethod(MeterRoot.create)
    label = staticmethod(MeterLabel.create)
    value = staticmethod(MeterValue.create)
    track = staticmethod(MeterTrack.create)
    indicator = staticmethod(MeterIndicator.create)
    __call__ = staticmethod(HighLevelMeter.create)


meter = Meter()
