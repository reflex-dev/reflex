"""A calendar: the parts of ``@ui-sdk/react/calendar``, in the look of Radix Themes.

UI SDK lays out the months, moves the focus through the days with the keys,
selects one date, several or a range, and names every day, grid and button
to assistive technology. Dates are ISO strings such as ``"2026-10-16"``: a
state field typed ``datetime.date`` sends one, and a handler that takes a
``datetime.date`` gets one.

The weeks and the weekdays of a grid call their children with each cell and
each column: in rx.ui they take the element they render for each, or a
Python function that makes it. A Date Picker renders the same parts in its
popup; they come from this entry, which the Date Picker's own loads.
"""

from __future__ import annotations

import datetime
from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Literal, TypedDict, TypeVar, get_args, get_origin

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler
from reflex_base.utils.types import is_union, safe_issubclass, value_inside_optional
from reflex_base.vars.base import Var
from reflex_base.vars.sequence import ArrayVar
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.foreach import foreach
from reflex_components_core.el import elements

from reflex_components_ui.base import Part
from reflex_components_ui.components._group import literal
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.components._template import TemplatePart, in_scope
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.calendar import (
    CALENDAR,
    CALENDAR_DAY,
    CALENDAR_GRID,
    CALENDAR_HEADING,
    CALENDAR_SELECT,
    CALENDAR_STEP,
    CALENDAR_WEEKDAY,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("calendar")

LiteralNameFormat = Literal["long", "narrow", "short"]

# A date as a prop takes it: an ISO string such as "2026-10-16", or a date,
# which state sends as one.
ISODate = str | datetime.date

# The value of a calendar or a date picker: a date, a list of them, or none.
DateValue = ISODate | Sequence[ISODate] | None


def holds_datetime(var_type: Any) -> bool:
    """Tell whether a value of a type may be a date and time.

    Args:
        var_type: The type of a Var, such as ``datetime.date | datetime.datetime``.

    Returns:
        Whether it is a date and time, or a union or optional that admits one.
    """
    var_type = value_inside_optional(var_type)
    if is_union(var_type):
        return any(holds_datetime(member) for member in get_args(var_type))
    return safe_issubclass(var_type, datetime.datetime)


def _is_sequence(var_type: Any) -> bool:
    """Tell whether a type is a list or a tuple of items, rather than one value.

    Args:
        var_type: The type of a Var, without its None.

    Returns:
        Whether it is.
    """
    origin = get_origin(var_type) or var_type
    return safe_issubclass(origin, Sequence) and not safe_issubclass(origin, str)


def as_date(value: Any) -> Any:
    """Write a date, a date and time, or a list of them as the ISO dates UI SDK reads.

    A date and time is its own date: an aware one in its own zone. State sends
    one as ``"2026-10-16 14:30:00"``, which is cut to the date in the browser.

    Args:
        value: A date of a calendar or a date picker, as given.

    Returns:
        The value, its dates ISO strings.
    """
    if isinstance(value, datetime.datetime):
        return value.date().isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [as_date(item) for item in value]
    if not isinstance(value, Var):
        return value
    var_type = value_inside_optional(value._var_type)
    if _is_sequence(var_type):
        if not any(holds_datetime(item) for item in get_args(var_type)):
            return value
        expression, written = f"{value!s}?.map((date) => date?.slice(0, 10))", list[str]
    elif holds_datetime(var_type):
        expression, written = f"({value!s})?.slice(0, 10)", str
    else:
        return value
    return Var(expression, _var_type=written, _var_data=value._get_all_var_data())


# The props of a calendar or a date picker that hold dates.
DATE_PROPS = ("value", "default_value", "min", "max", "today")


def date_props(props: dict[str, Any]) -> dict[str, Any]:
    """Write the dates among the props of a calendar or a date picker as ISO dates.

    Args:
        props: The props it is created with.

    Returns:
        The props.
    """
    for name in DATE_PROPS:
        if name in props:
            props[name] = as_date(props[name])
    return props


CHEVRON_LEFT = (
    "M8.84182 3.13514C9.04327 3.32401 9.05348 3.64042 8.86462 3.84188L5.43521 "
    "7.49991L8.86462 11.1579C9.05348 11.3594 9.04327 11.6758 8.84182 11.8647C"
    "8.64036 12.0535 8.32394 12.0433 8.13508 11.8419L4.38508 7.84188C4.20477 "
    "7.64955 4.20477 7.35027 4.38508 7.15794L8.13508 3.15794C8.32394 2.95648 "
    "8.64036 2.94628 8.84182 3.13514Z"
)
CHEVRON_RIGHT = (
    "M6.1584 3.13508C6.35985 2.94621 6.67627 2.95642 6.86514 3.15788L10.6151 "
    "7.15788C10.7954 7.3502 10.7954 7.64949 10.6151 7.84182L6.86514 11.8418C"
    "6.67627 12.0433 6.35985 12.0535 6.1584 11.8646C5.95694 11.6757 5.94673 "
    "11.3593 6.1356 11.1579L9.565 7.49985L6.1356 3.84182C5.94673 3.64036 "
    "5.95694 3.32394 6.1584 3.13508Z"
)


class CalendarCell(TypedDict):
    """A cell of a grid's weeks, which ``rx.ui.calendar.weeks`` calls its function with."""

    date: str
    outside: bool
    hidden: bool


# What a handler of a date may take it as: an ISO string, a date, or a list
# of either for several dates or a range.
DateArg = TypeVar("DateArg", bound=str | datetime.date | Sequence | None)


def date_value(value: Var[DateArg]) -> tuple[Var[DateArg]]:
    """Hand a new date to a handler.

    Args:
        value: The new value: an ISO date, a list of them, or None.

    Returns:
        The value, which a handler may take as a string, a ``datetime.date``
        or a list.
    """
    return (value,)


def text_value(value: Var[str]) -> tuple[Var[str]]:
    """Hand a new text of UI SDK to a handler, such as a month like ``"2026-11"``.

    Args:
        value: The new value.

    Returns:
        The value.
    """
    return (value,)


# A change of a date, or of a text, and the details UI SDK says of it.
date_event = with_details(date_value)
text_event = with_details(text_value)


def icon(part: str, path: str) -> Component:
    """Create an icon of Radix Icons, which is nothing to assistive technology.

    Args:
        part: The part of the style table that sizes it.
        path: The outline of the icon, in a box of 15.

    Returns:
        The icon.
    """
    return Part.create(
        elements.svg.path(
            d=path, custom_attrs={"fillRule": "evenodd", "clipRule": "evenodd"}
        ),
        part=part,
        tag="svg",
        custom_attrs={
            "viewBox": "0 0 15 15",
            "fill": "currentcolor",
            "xmlns": "http://www.w3.org/2000/svg",
            "aria-hidden": True,
        },
    )


class CalendarPart(SDKPart):
    """A part of a calendar, which names the props it is given where it is rendered.

    A day rendered for each cell of a grid takes its date from the cell
    unless it is given one: ``_from_call`` holds the JavaScript of each such
    prop, with ``{cell}`` for the argument of the function around it.
    """

    library = _LIBRARY

    # The JavaScript a prop takes where the part is not given it.
    _from_call: ClassVar[dict[str, str]] = {}

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the part, with what it takes from where it is rendered.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        tag = super()._render(props)
        bound = {
            name: Var(in_scope(expression))
            for name, expression in self._from_call.items()
            if name not in tag.props
        }
        return tag.add_props(**bound) if bound else tag


class CalendarStateful(TemplatePart, CalendarPart):
    """A part whose content can be a function of its state."""

    _signature: ClassVar[str] = "(({state}) => ({body}))"


class CalendarOptions(CalendarPart):
    """What a calendar and a date picker are both given: the months, the dates and the look."""

    month: Var[str] = field(
        doc=(
            'The first month shown, like `"2026-10"`. Pass it to control the '
            "month shown, with `on_month_change`."
        )
    )

    default_month: Var[str] = field(
        doc=(
            "The first month it shows, when uncontrolled. Defaults to the "
            "selected date's month, else today's."
        )
    )

    min: Var[ISODate] = field(
        doc="The earliest date that can be picked. Keys stop there, and Previous stops at its month."
    )

    max: Var[ISODate] = field(doc="The latest date that can be picked.")

    unavailable: Var[str | Sequence[Any] | Mapping[str, Any]] = field(
        doc=(
            "Dates that can't be picked, like booked days: an ISO date, "
            '`{"from": ..., "to": ...}`, `{"weekday": [0, 6]}` for weekends, '
            '`{"before": ...}`, `{"after": ...}`, or a list of these. Weekday 0 '
            "is Sunday. They stay focusable, so keyboard users hear them."
        )
    )

    disabled: Var[bool] = field(doc="Whether nothing can be picked, focused or turned.")

    read_only: Var[bool] = field(doc="Whether dates can be focused but not picked.")

    months: Var[int] = field(
        doc=(
            "How many months show side by side, each in its own grid. A "
            "calendar given no children renders a grid for each."
        )
    )

    page_by: Var[Literal["month", "page"]] = field(
        doc='Whether Previous, Next and keys turn one month (`"month"`), or all the months shown (`"page"`).'
    )

    locale: Var[str] = field(
        doc=(
            'The language of the names and labels, like `"de-DE"`. Defaults to '
            "the page's `lang`, then the browser's."
        )
    )

    week_starts_on: Var[int] = field(
        doc="The first day of the week, 0 for Sunday. Defaults to the locale's."
    )

    weekday_format: Var[LiteralNameFormat] = field(
        doc='How weekday headers are written: `"narrow"`, `"short"` or `"long"`.'
    )

    month_format: Var[LiteralNameFormat] = field(
        doc='How month names are written in the heading and the month select: `"narrow"`, `"short"` or `"long"`.'
    )

    fixed_weeks: Var[bool] = field(
        doc="Whether every month shows six weeks, so the calendar doesn't change height."
    )

    show_outside_days: Var[bool] = field(
        doc="Whether the days of the months before and after show at the edges."
    )

    today: Var[ISODate] = field(
        doc="Today's date, for `aria-current` and the starting month. Defaults to today in `time_zone`, read in the browser."
    )

    time_zone: Var[str] = field(
        doc='The time zone that says what day today is, like `"America/New_York"`. Defaults to the browser\'s.'
    )

    min_days: Var[int] = field(
        doc="The fewest days a range can span, counting both ends."
    )

    max_days: Var[int] = field(
        doc="The most days a range can span, counting both ends."
    )

    allow_unavailable: Var[bool] = field(
        doc="Whether a range may hold unavailable dates between its ends, like a stay over a booked night."
    )

    debug: Var[bool] = field(
        doc="Logs every state change with its reason to the console, in development builds."
    )

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc='The size of the days, the buttons and the text: `"1"`, `"2"` (the default) or `"3"`.'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the selection, today and the buttons."
    )

    radius: Var[LiteralRadius] = field(
        doc='The radius of the days and the buttons. `"full"` makes them round.'
    )

    high_contrast: Var[bool] = field(
        doc="Whether the selection has the most contrast the accent gives."
    )

    on_month_change: EventHandler[text_event] = field(
        doc=(
            'Fires when the months shown change: with the first month, like `"2026-11"`, '
            'and the reason (`"previous-press"`, `"next-press"`, `"list-navigation"`, '
            '`"item-press"` or `"select-change"`).'
        )
    )


class CalendarRoot(CalendarOptions):
    """A month grid to choose one date, several dates, or a range."""

    tag = "Calendar"

    # Bound to state with a handler, its value and month each show what it last
    # reported until state sends it back, so presses and keys in quick
    # succession are not lost, nor the focus a key moves to another month.
    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
        ("month", "month", "onMonthChange", "on_month_change"),
    )

    styles: ClassVar[ComponentStyles] = CALENDAR

    mode: Var[Literal["single", "multiple", "range"]] = field(
        doc=(
            'How many dates it selects: `"single"` (the default) one, '
            '`"multiple"` any number, `"range"` a start and an end.'
        )
    )

    value: Var[DateValue] = field(
        doc=(
            'The selected value: an ISO date such as `"2026-10-16"` in single '
            'mode, a sorted list of them in `"multiple"`, `[start, end]` in '
            '`"range"`, or None. Pass it to control the calendar, with '
            "`on_value_change`."
        )
    )

    default_value: Var[DateValue] = field(
        doc="The value it starts with, when uncontrolled."
    )

    deselectable: Var[bool] = field(
        doc='Whether pressing the selected date again clears it, in `"single"` mode.'
    )

    variant: Var[Literal["solid", "soft"]] = field(
        doc='How a selected day is filled: `"solid"` (the default) in the accent, or `"soft"` with a tint of it.'
    )

    on_value_change: EventHandler[date_event] = field(
        doc=(
            "Fires when a date is pressed, or chosen with Enter or Space: with "
            "the new value, in the shape of the mode, and the reason "
            '(`"item-press"`). A range changes once both ends are picked.'
        )
    )

    on_focused_change: EventHandler[text_event] = field(
        doc=(
            "Fires when keys, a press or a screen reader move the focus to "
            'another day: with its ISO date and the reason (`"list-navigation"`, '
            '`"item-press"` or `"focus-in"`).'
        )
    )

    on_anchor_change: EventHandler[text_event] = field(
        doc=(
            "Fires when a range's start is picked, with its ISO date, and when "
            "the range ends or Escape drops it, with None; and the reason "
            '(`"item-press"` or `"escape-key"`).'
        )
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a calendar.

        Args:
            *children: The parts. Without any, the calendar renders its
                heading between Previous and Next, over a grid for each of
                its ``months``.
            **props: The properties of the calendar.

        Returns:
            The calendar.
        """
        if not children:
            children = default_parts(props.get("months"))
        return super().create(*children, **date_props(props))


def default_parts(months: Any) -> tuple[Component, ...]:
    """Make the parts of a calendar given none.

    Args:
        months: How many months it shows, or None for one.

    Returns:
        A row of the heading between Previous and Next, and the grids.
    """
    header = Part.create(
        CalendarPrevious.create(),
        CalendarHeading.create(),
        CalendarNext.create(),
        part="header",
    )
    count = literal(months)
    if isinstance(count, Var):
        grids = foreach(
            ArrayVar.range(count.to(int)),
            lambda offset: CalendarGrid.create(offset=offset),
        )
        return header, Part.create(grids, part="months")
    if count is None or count == 1:
        return header, CalendarGrid.create()
    return header, Part.create(
        *(CalendarGrid.create(offset=offset) for offset in range(count)),
        part="months",
    )


class CalendarStep(CalendarPart):
    """Previous or Next: a button that turns the months shown."""

    styles: ClassVar[ComponentStyles] = CALENDAR_STEP

    # The chevron it shows without children.
    _path: ClassVar[str] = ""

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the button.

        Args:
            *children: What it shows. Defaults to a chevron.
            **props: The properties of the button. ``aria_label`` names it in
                another language.

        Returns:
            The button.
        """
        return super().create(*(children or (icon("icon", cls._path),)), **props)


class CalendarPrevious(CalendarStep):
    """Shows the month before. Named "Previous month"; disabled at `min`."""

    tag = "CalendarPrevious"

    _path: ClassVar[str] = CHEVRON_LEFT


class CalendarNext(CalendarStep):
    """Shows the month after. Named "Next month"; disabled at `max`."""

    tag = "CalendarNext"

    _path: ClassVar[str] = CHEVRON_RIGHT


class CalendarHeadingState(TypedDict):
    """What a heading's function is called with."""

    month: str
    label: str


class CalendarHeading(CalendarStateful):
    """Names the months shown, like "October 2026". Screen readers hear it change."""

    tag = "CalendarHeading"

    styles: ClassVar[ComponentStyles] = CALENDAR_HEADING

    _arguments: ClassVar[tuple[tuple[str, Any], ...]] = (
        ("state", CalendarHeadingState),
    )


class CalendarMonthSelect(CalendarPart):
    """A native select of the months, in the locale, that turns the first month shown."""

    tag = "CalendarMonthSelect"

    styles: ClassVar[ComponentStyles] = CALENDAR_SELECT


class CalendarYearSelect(CalendarPart):
    """A native select of the years from `min` to `max`, or 10 either side of the year shown."""

    tag = "CalendarYearSelect"

    styles: ClassVar[ComponentStyles] = CALENDAR_SELECT


class CalendarGridState(TypedDict):
    """What a grid's function is called with."""

    month: str
    label: str
    weekdays: list[int]
    weeks: list[list[CalendarCell]]


class CalendarGrid(CalendarStateful):
    """One month's grid, a table named by its month."""

    tag = "CalendarGrid"

    styles: ClassVar[ComponentStyles] = CALENDAR_GRID

    _arguments: ClassVar[tuple[tuple[str, Any], ...]] = (("state", CalendarGridState),)

    offset: Var[int] = field(
        doc="Which of the months shown it is, from 0. The second of two is `offset=1`."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a grid.

        Args:
            *children: Its weekdays and weeks, or a function of its state that
                renders the table's head and body. Defaults to both.
            **props: The properties of the grid.

        Returns:
            The grid.
        """
        if not children:
            children = (CalendarWeekdays.create(), CalendarWeeks.create())
        return super().create(*children, **props)


class CalendarWeekdayState(TypedDict):
    """What a weekday's function is called with."""

    weekday: int
    label: str
    name: str


class CalendarWeekday(CalendarStateful):
    """A weekday's column header, which shows its name in `weekday_format`."""

    tag = "CalendarWeekday"

    styles: ClassVar[ComponentStyles] = CALENDAR_WEEKDAY

    _arguments: ClassVar[tuple[tuple[str, Any], ...]] = (
        ("state", CalendarWeekdayState),
    )

    _from_call: ClassVar[dict[str, str]] = {"index": "{index}"}

    index: Var[int] = field(
        doc="The column, from 0. Inside `rx.ui.calendar.weekdays` it is the column the weekday is rendered for."
    )


class CalendarWeekdays(TemplatePart, CalendarPart):
    """The header row of weekday names: a weekday for each column."""

    tag = "CalendarWeekdays"

    _signature: ClassVar[str] = "(({index}) => ({body}))"

    _arguments: ClassVar[tuple[tuple[str, Any], ...]] = (("index", int),)

    _repeats: ClassVar[bool] = True

    @classmethod
    def _default_template(cls) -> Component:
        """Make the weekday of each column.

        Returns:
            A weekday.
        """
        return CalendarWeekday.create()


class CalendarDayState(TypedDict):
    """What a day's function is called with."""

    date: str
    label: str
    selected: bool
    today: bool
    outside: bool
    disabled: bool
    unavailable: bool
    rangeStart: bool
    rangeEnd: bool
    inRange: bool


class CalendarDay(CalendarStateful):
    """A day, which shows the day of the month unless it has children."""

    tag = "CalendarDay"

    styles: ClassVar[ComponentStyles] = CALENDAR_DAY

    _arguments: ClassVar[tuple[tuple[str, Any], ...]] = (("state", CalendarDayState),)

    _from_call: ClassVar[dict[str, str]] = {"value": "{cell}.date"}

    value: Var[ISODate] = field(
        doc="Its ISO date. Inside `rx.ui.calendar.weeks` it is the date of the cell it is rendered for."
    )

    offset: Var[int] = field(
        doc="The offset of the grid it's in, read from that grid, so you don't pass it."
    )


class CalendarWeeks(TemplatePart, CalendarPart):
    """The weeks of the grid's month, a row each, with a day in each cell."""

    tag = "CalendarWeeks"

    _signature: ClassVar[str] = "(({cell}) => ({body}))"

    _arguments: ClassVar[tuple[tuple[str, Any], ...]] = (("cell", CalendarCell),)

    _repeats: ClassVar[bool] = True

    @classmethod
    def _default_template(cls) -> Component:
        """Make the day of each cell.

        Returns:
            A day.
        """
        return CalendarDay.create()


class Calendar(ComponentNamespace):
    """The parts of a calendar, and the calendar of one call."""

    root = staticmethod(CalendarRoot.create)
    previous = staticmethod(CalendarPrevious.create)
    heading = staticmethod(CalendarHeading.create)
    next = staticmethod(CalendarNext.create)
    month_select = staticmethod(CalendarMonthSelect.create)
    year_select = staticmethod(CalendarYearSelect.create)
    grid = staticmethod(CalendarGrid.create)
    weekdays = staticmethod(CalendarWeekdays.create)
    weekday = staticmethod(CalendarWeekday.create)
    weeks = staticmethod(CalendarWeeks.create)
    day = staticmethod(CalendarDay.create)
    __call__ = staticmethod(CalendarRoot.create)


calendar = Calendar()
