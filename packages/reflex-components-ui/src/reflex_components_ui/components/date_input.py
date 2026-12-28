"""A date input: the parts of ``@ui-sdk/react/date-input``, in the look of a text field.

UI SDK renders a small input for each part of the date, in the order the
locale writes it, steps a part with the arrow keys, moves on as a part
fills, takes a pasted date, and submits the ISO date under ``name``. The
value is an ISO string such as ``"2026-11-02"``, or ``"2026-11-02T14:30"``
with a time: a state field typed ``datetime.date`` or ``datetime.datetime``
sends one, and a handler that takes one gets it.
"""

from __future__ import annotations

import datetime
import json
from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Literal, TypedDict, TypeVar

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler
from reflex_base.utils.types import safe_issubclass, value_inside_optional
from reflex_base.vars.base import Var, VarData
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.components._group import literal
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.components._template import TemplatePart, in_scope
from reflex_components_ui.components.calendar import ISODate, holds_datetime
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.date_input import DATE_INPUT, DATE_INPUT_SEGMENT
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

# What a handler of a date input or a time input may take its value as: an
# ISO string, a date or a date and time, or a time.
SegmentedArg = TypeVar("SegmentedArg", bound=str | datetime.date | datetime.time | None)


def segmented_value(value: Var[SegmentedArg]) -> tuple[Var[SegmentedArg]]:
    """Hand a new value of a date input or a time input to a handler.

    Args:
        value: The ISO value, or None once a segment is emptied.

    Returns:
        The value, which a handler may take as a string, a ``datetime.date``,
        a ``datetime.datetime`` or a ``datetime.time``.
    """
    return (value,)


# A change of the value, and the details UI SDK says of it.
value_event = with_details(segmented_value)


class SegmentState(TypedDict):
    """A segment, which a segmented input calls its function with for each."""

    key: str
    type: str
    text: str
    value: int | None
    min: int
    max: int
    empty: bool
    editable: bool
    label: str


def _cut(cuts: dict[str, int], granularity: Any) -> int | str:
    """Find how long a value is written at a granularity.

    Args:
        cuts: The length of a value at each granularity.
        granularity: The granularity, or a Var holding it.

    Returns:
        The length, or the JavaScript that works it out from a Var.
    """
    if not isinstance(granularity, Var):
        return cuts[granularity]
    choices = " : ".join(
        f"{granularity!s} === {json.dumps(unit)} ? {length}"
        for unit, length in cuts.items()
    )
    return f"({choices} : {max(cuts.values())})"


def iso(value: Any, cuts: dict[str, int], granularity: Any) -> Any:
    """Write a date, a time or a date and time in the form UI SDK reports it.

    UI SDK reports ``"14:30"`` and ``"2026-11-02T14:30"`` by the minute, with
    seconds by the second: a value in that form is recognized when state
    sends back the one the input reported. State sends a time as
    ``"14:30:00"`` and a date and time as ``"2026-11-02 14:30:00"``, which
    are cut in the browser. An aware value is the wall-clock time of its own
    zone, without the offset UI SDK does not read.

    Args:
        value: A value of an input, as given.
        cuts: The length of a value at each granularity.
        granularity: The granularity of the input, or a Var holding it.

    Returns:
        The value, as UI SDK reports it.
    """
    cut = _cut(cuts, granularity)
    if isinstance(value, (datetime.datetime, datetime.time)):
        written = value.replace(tzinfo=None).isoformat(timespec="seconds")
        if isinstance(cut, int):
            return written[:cut]
        return Var(f"{json.dumps(written)}.slice(0, {cut})", _var_type=str)
    if isinstance(value, datetime.date):
        return value.isoformat()
    if not isinstance(value, Var):
        return value
    var_type = value_inside_optional(value._var_type)
    if holds_datetime(var_type):
        expression = f'({value!s})?.slice(0, {cut}).replace(" ", "T")'
    elif safe_issubclass(var_type, datetime.time):
        expression = f"({value!s})?.slice(0, {cut})"
    else:
        return value
    return Var(
        expression,
        _var_type=str,
        _var_data=VarData.merge(
            value._get_all_var_data(),
            granularity._get_all_var_data() if isinstance(granularity, Var) else None,
        ),
    )


class SegmentedRoot(TemplatePart):
    """A date or a time typed a part at a time, in a box of a text field."""

    # A form finds the name this submits under, for a handler that types it.
    _is_form_control: ClassVar[bool] = True

    styles: ClassVar[ComponentStyles] = DATE_INPUT

    _signature: ClassVar[str] = (
        "(({state}) => {state}.segments.map(({segment}) => ({body})))"
    )

    _arguments: ClassVar[tuple[tuple[str, Any], ...]] = (("segment", SegmentState),)

    _repeats: ClassVar[bool] = True

    # Bound to state, it shows the value it last reported until state sends
    # one back, so keys pressed in quick succession are not lost.
    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
    )

    # The granularity it has without one, and how long a value is at each.
    _granularity: ClassVar[str]
    _cuts: ClassVar[dict[str, int]]

    # The class of a segment.
    _segment: ClassVar[type[Component]]

    hour_cycle: Var[Literal[12, 24]] = field(
        doc="A 12 or 24 hour clock for the time. Defaults to the locale's."
    )

    locale: Var[str] = field(
        doc="The language whose order, separators and clock it shows. Defaults to the page's."
    )

    disabled: Var[bool] = field(doc="Whether it can't be focused or used.")

    read_only: Var[bool] = field(
        doc="Whether the value can be focused and seen but not changed."
    )

    required: Var[bool] = field(
        doc="Whether a value must be entered before its form submits."
    )

    name: Var[str] = field(doc="The name the value submits under, in its form.")

    form: Var[str] = field(
        doc="The id of the form it belongs to, when it isn't inside it."
    )

    debug: Var[bool] = field(
        doc="Logs every state change with its reason to the console, in development builds."
    )

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc='The size of the box, as a text field\'s: `"1"`, `"2"` (the default) or `"3"`.'
    )

    variant: Var[Literal["classic", "surface", "soft"]] = field(
        doc='The look of the box, as a text field\'s: `"classic"`, `"surface"` (the default) or `"soft"`.'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the box, its focus ring and the focused segment."
    )

    radius: Var[LiteralRadius] = field(doc="The radius of the box.")

    on_value_change: EventHandler[value_event] = field(
        doc=(
            "Fires once every segment holds something, with the ISO value, "
            "and again with None when one is emptied; and the reason "
            '(`"input-change"`, `"step-key"`, `"paste"`, `"reset"`, `"restore"`).'
        )
    )

    @classmethod
    def _default_template(cls) -> Component:
        """Make the segment rendered for each part of the value.

        Returns:
            A segment.
        """
        return cls._segment.create()

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the input, its values written as UI SDK reads them.

        Args:
            *children: The segment rendered for each part of the value, or a
                function of a segment that makes it. Defaults to a segment.
            **props: The properties of the input.

        Returns:
            The input.
        """
        granularity = literal(props.get("granularity"))
        if granularity is None:
            granularity = cls._granularity
        for name in _VALUES:
            if name in props:
                props[name] = iso(props[name], cls._cuts, granularity)
        return super().create(*children, **props)


# The props that hold a date or a time.
_VALUES = ("value", "default_value", "min", "max")


class Segment(SDKPart):
    """A part of the value: a small input, or the text between two of them."""

    styles: ClassVar[ComponentStyles] = DATE_INPUT_SEGMENT

    segment: Var[Mapping[str, Any]] = field(
        doc=(
            "The segment it shows. Inside its input it is the segment it is "
            "rendered for, so you don't pass it."
        )
    )

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the segment, the one it is rendered for unless it is given one.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        tag = super()._render(props)
        bound = {}
        if "segment" not in tag.props:
            bound["segment"] = Var(in_scope("{segment}"))
        if "key" not in tag.props:
            bound["key"] = Var(in_scope("{segment}.key"))
        return tag.add_props(**bound) if bound else tag


_DATE_LIBRARY = entry("date-input")


class DateInputSegment(Segment):
    """A part of the date: a small input, or the text between two of them."""

    library = _DATE_LIBRARY

    tag = "DateInputSegment"


class DateInputRoot(SegmentedRoot):
    """A date typed one part at a time, in the order the locale writes it."""

    library = _DATE_LIBRARY

    tag = "DateInput"

    _segment: ClassVar[type[Component]] = DateInputSegment

    _granularity: ClassVar[str] = "day"

    _cuts: ClassVar[dict[str, int]] = {
        "day": 10,
        "hour": 16,
        "minute": 16,
        "second": 19,
    }

    value: Var[ISODate | None] = field(
        doc=(
            'The value: an ISO date like `"2026-11-02"`, with a time granularity '
            'a date and time like `"2026-11-02T14:30"`, or None. Pass it to '
            "control the input, with `on_value_change`."
        )
    )

    default_value: Var[ISODate | None] = field(
        doc="The value it starts with, when uncontrolled, and goes back to when its form resets."
    )

    granularity: Var[Literal["day", "hour", "minute", "second"]] = field(
        doc='The smallest unit it shows: `"day"` (the default) a date, and `"hour"`, `"minute"` or `"second"` add the time.'
    )

    min: Var[ISODate] = field(
        doc="The earliest value, as an ISO date or date and time. A value before it is invalid."
    )

    max: Var[ISODate] = field(
        doc="The latest value. A date alone takes any time that day. A value after it is invalid."
    )

    unavailable: Var[str | Sequence[Any] | Mapping[str, Any]] = field(
        doc=(
            "Dates that can't be chosen, as in the calendar: an ISO date, "
            '`{"from": ..., "to": ...}`, `{"weekday": [0, 6]}`, '
            '`{"before": ...}`, `{"after": ...}`, or a list of these. A value '
            "on one is invalid."
        )
    )


class DateInput(ComponentNamespace):
    """The parts of a date input, and the date input of one call."""

    root = staticmethod(DateInputRoot.create)
    segment = staticmethod(DateInputSegment.create)
    __call__ = staticmethod(DateInputRoot.create)


date_input = DateInput()
