"""A time input: the parts of ``@ui-sdk/react/time-input``, in the look of a text field.

It works as a date input does, with segments for the hour, the minute and,
on a 12-hour clock, AM or PM. The value is a 24-hour time such as
``"14:30"`` whatever clock it shows: a state field typed ``datetime.time``
sends one, and a handler that takes a ``datetime.time`` gets one.
"""

from __future__ import annotations

import datetime
from typing import ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.vars.base import Var

from reflex_components_ui.base import UIComponent
from reflex_components_ui.components._sdk import entry
from reflex_components_ui.components.date_input import Segment, SegmentedRoot

_LIBRARY = entry("time-input")

# A time as a prop takes it: a 24-hour string such as "14:30", or a time,
# which state sends as one.
ISOTime = str | datetime.time


class TimeInputSegment(Segment):
    """A part of the time: a small input, or the text between two of them."""

    library = _LIBRARY

    tag = "TimeInputSegment"


class TimeInputRoot(SegmentedRoot):
    """A time of day typed one part at a time, on the clock of the locale."""

    library = _LIBRARY

    tag = "TimeInput"

    _segment: ClassVar[type[Component]] = TimeInputSegment

    _granularity: ClassVar[str] = "minute"

    _cuts: ClassVar[dict[str, int]] = {"hour": 5, "minute": 5, "second": 8}

    # The stub names what a handler of a time takes.
    _pyi_imports: ClassVar[dict[str, list[str]]] = {
        # The stub of the base class leaves its private members out.
        **UIComponent._pyi_imports,  # pyright: ignore[reportAttributeAccessIssue]
        "reflex_components_ui.components.date_input": ["SegmentedArg"],
    }

    value: Var[ISOTime | None] = field(
        doc=(
            'The value: a time like `"14:30"`, or `"14:30:15"` with seconds, or '
            "None. Pass it to control the input, with `on_value_change`."
        )
    )

    default_value: Var[ISOTime | None] = field(
        doc="The value it starts with, when uncontrolled, and goes back to when its form resets."
    )

    granularity: Var[Literal["hour", "minute", "second"]] = field(
        doc='The smallest unit it shows: `"hour"`, `"minute"` (the default) or `"second"`.'
    )

    min: Var[ISOTime] = field(
        doc='The earliest time, like `"09:00"`. A time before it is invalid.'
    )

    max: Var[ISOTime] = field(
        doc='The latest time, like `"17:30"`. A time after it is invalid.'
    )


class TimeInput(ComponentNamespace):
    """The parts of a time input, and the time input of one call."""

    root = staticmethod(TimeInputRoot.create)
    segment = staticmethod(TimeInputSegment.create)
    __call__ = staticmethod(TimeInputRoot.create)


time_input = TimeInput()
