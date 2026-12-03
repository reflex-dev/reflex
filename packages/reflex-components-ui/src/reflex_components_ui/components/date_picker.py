"""A date picker: the parts of ``@ui-sdk/react/date-picker``, in the look of Radix Themes.

UI SDK parses the date typed in the locale's format on Enter or blur, opens
the calendar in a popup from the trigger or Alt+ArrowDown, moves the focus
into it and back, and submits the ISO date under ``name``. A value is an ISO
string such as ``"2026-10-16"``, or ``[start, end]`` in range mode.

The calendar in the popup is made of the parts of ``rx.ui.calendar``, which
``rx.ui.date_picker`` names too: the Date Picker's entry exports the same
parts from the Calendar's, so they are imported from there.
"""

from __future__ import annotations

import datetime
from collections.abc import Sequence
from typing import Any, ClassVar, Literal, TypedDict

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_base.vars.object import ObjectVar
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.core.cond import cond

from reflex_components_ui._ui_sdk_parts import DatePickerVars
from reflex_components_ui.base import Part, UIComponent
from reflex_components_ui.components._group import literal
from reflex_components_ui.components._sdk import (
    COLLISION_PADDING,
    PlacedContent,
    SDKPart,
    entry,
)
from reflex_components_ui.components._template import TemplatePart
from reflex_components_ui.components.calendar import (
    CalendarDay,
    CalendarGrid,
    CalendarHeading,
    CalendarMonthSelect,
    CalendarNext,
    CalendarOptions,
    CalendarPrevious,
    CalendarWeekday,
    CalendarWeekdays,
    CalendarWeeks,
    CalendarYearSelect,
    DateValue,
    as_date,
    date_event,
    date_props,
    default_parts,
    icon,
)
from reflex_components_ui.event import ChangeDetails, with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.date_picker import (
    DATE_PICKER,
    DATE_PICKER_BUTTON,
    DATE_PICKER_CONTENT,
    DATE_PICKER_HINT,
    DATE_PICKER_INPUT,
    DATE_PICKER_PRESET,
)

_LIBRARY = entry("date-picker")

# What a preset selects: a date, or the two ends of a range.
PresetValue = str | datetime.date | Sequence[str | datetime.date]

_CALENDAR_ICON = (
    "M4.5 1C4.77614 1 5 1.22386 5 1.5V2H10V1.5C10 1.22386 10.2239 1 10.5 1C"
    "10.7761 1 11 1.22386 11 1.5V2H12.5C13.3284 2 14 2.67157 14 3.5V12.5C14 "
    "13.3284 13.3284 14 12.5 14H2.5C1.67157 14 1 13.3284 1 12.5V3.5C1 2.67157 "
    "1.67157 2 2.5 2H4V1.5C4 1.22386 4.22386 1 4.5 1ZM10 3V3.5C10 3.77614 "
    "10.2239 4 10.5 4C10.7761 4 11 3.77614 11 3.5V3H12.5C12.7761 3 13 3.22386 "
    "13 3.5V5H2V3.5C2 3.22386 2.22386 3 2.5 3H4V3.5C4 3.77614 4.22386 4 4.5 4C"
    "4.77614 4 5 3.77614 5 3.5V3H10ZM2 6V12.5C2 12.7761 2.22386 13 2.5 13H12.5"
    "C12.7761 13 13 12.7761 13 12.5V6H2Z"
)
_CROSS = (
    "M12.8536 2.85355C13.0488 2.65829 13.0488 2.34171 12.8536 2.14645C12.6583 "
    "1.95118 12.3417 1.95118 12.1464 2.14645L7.5 6.79289L2.85355 2.14645C2.65829 "
    "1.95118 2.34171 1.95118 2.14645 2.14645C1.95118 2.34171 1.95118 2.65829 "
    "2.14645 2.85355L6.79289 7.5L2.14645 12.1464C1.95118 12.3417 1.95118 12.6583 "
    "2.14645 12.8536C2.34171 13.0488 2.65829 13.0488 2.85355 12.8536L7.5 8.20711"
    "L12.1464 12.8536C12.3417 13.0488 12.6583 13.0488 12.8536 12.8536C13.0488 "
    "12.6583 13.0488 12.3417 12.8536 12.1464L8.20711 7.5L12.8536 2.85355Z"
)


def _dismiss_event(details: ObjectVar[ChangeDetails]) -> tuple[Var[str]]:
    """Hand a refused dismissal to a handler.

    Args:
        details: What UI SDK says of the dismissal.

    Returns:
        Why the popup was to close: ``"outside-press"``, ``"escape-key"``,
        ``"back"`` or ``"swipe"``.
    """
    return (details.reason.to(str),)


class DatePickerPart(SDKPart):
    """A part of a date picker."""

    library = _LIBRARY


class DatePickerRoot(CalendarOptions):
    """A text field to type a date in, and a calendar in a popup to choose one from."""

    library = _LIBRARY

    tag = "DatePicker"

    # Bound to state with a handler, its value and open state each show what it last
    # reported until state sends it back, so presses and keys in quick
    # succession are not lost.
    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
        ("open", "open", "onOpenChange", "on_open_change"),
    )

    styles: ClassVar[ComponentStyles] = DATE_PICKER

    # A form finds the names this submits under, for a handler that types them.
    _is_form_control: ClassVar[bool] = True

    # The stub names what a handler of a date takes.
    _pyi_imports: ClassVar[dict[str, list[str]]] = {
        # The stub of the base class leaves its private members out.
        **UIComponent._pyi_imports,  # pyright: ignore[reportAttributeAccessIssue]
        "reflex_components_ui.components.calendar": ["DateArg"],
    }

    mode: Var[Literal["single", "range"]] = field(
        doc='How many dates it selects: `"single"` (the default) one, or `"range"` a start and an end, with an input for each.'
    )

    value: Var[DateValue] = field(
        doc=(
            'The selected value: an ISO date such as `"2026-10-16"`, '
            "`[start, end]` in range mode, or None. Pass it to control the date "
            "picker, with `on_value_change`."
        )
    )

    default_value: Var[DateValue] = field(
        doc="The value it starts with, when uncontrolled, and goes back to when its form resets."
    )

    open: Var[bool] = field(
        doc="Whether the popup is open. Pass it to control the popup, with `on_open_change`."
    )

    default_open: Var[bool] = field(
        doc="Whether the popup starts open, when uncontrolled."
    )

    close_on_select: Var[bool] = field(
        doc="Whether picking a date, a range's end, or a preset closes the popup. Defaults to True."
    )

    presentation: Var[Literal["popover", "sheet", "auto"]] = field(
        doc='How the popup presents: `"popover"` (the default), `"sheet"` up from the bottom of the screen, or `"auto"` a sheet on small touch screens.'
    )

    dismissible: Var[bool] = field(
        doc=(
            "Whether Escape, an outside press or focus leaving can close the "
            "popup. Pass False while a choice is unfinished, and explain in "
            "`on_dismiss_attempt`."
        )
    )

    name: Var[str] = field(
        doc="The name the date submits under, as an ISO date. In range mode both ends submit under it unless `start_name` and `end_name` are set."
    )

    start_name: Var[str] = field(doc="The name a range's start submits under.")

    end_name: Var[str] = field(doc="The name a range's end submits under.")

    form: Var[str] = field(
        doc="The id of the form it belongs to, when it isn't inside it."
    )

    required: Var[bool] = field(
        doc="Whether a date must be entered before its form submits."
    )

    variant: Var[Literal["classic", "surface", "soft"]] = field(
        doc='The look of the field, as a text field\'s: `"classic"`, `"surface"` (the default) or `"soft"`.'
    )

    on_value_change: EventHandler[date_event] = field(
        doc=(
            "Fires when a date is picked, a typed date is committed on Enter "
            "or blur, a preset or Clear is pressed, or the form resets: with "
            'the new value and the reason (`"item-press"`, `"input-commit"`, '
            '`"preset-press"`, `"clear-press"`, `"reset"`). A range changes once '
            "both ends are set."
        )
    )

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc=(
            "Fires when the popup opens or closes: with whether it opens and "
            'the reason (`"trigger-press"`, `"item-press"`, `"outside-press"`, '
            '`"escape-key"`, `"focus-out"` and others).'
        )
    )

    on_open_change_complete: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Fires once the popup has finished opening or closing, after any animation."
    )

    on_dismiss_attempt: EventHandler[_dismiss_event] = field(
        doc="Fires when `dismissible=False` refused a dismissal made on purpose, with its reason."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a date picker.

        Args:
            *children: The parts. Without any, the date picker renders a field
                with an input, or one for each end of a range, and the
                trigger, and a calendar in its popup.
            **props: The properties of the date picker.

        Returns:
            The date picker.
        """
        if not children:
            children = (
                DatePickerField.create(
                    *_inputs(props.get("mode")), DatePickerTrigger.create()
                ),
                DatePickerContent.create(*default_parts(props.get("months"))),
            )
        return super().create(*children, **date_props(props))

    def _form_control_names(self) -> list[Any]:
        """Name the fields the date picker submits.

        Returns:
            The name of the date; in range mode, or a mode bound to state, of
            each end, which is ``start_name`` or ``end_name`` where given, and
            else ``name``.
        """
        mode = literal(self.mode)
        if not isinstance(mode, Var) and mode != "range":
            return [self.name]
        return [
            self.name if end is None else end
            for end in (self.start_name, self.end_name)
        ]


def _inputs(mode: Any) -> tuple[Component, ...]:
    """Make the inputs of a date picker given no parts.

    Args:
        mode: Its mode, or None for a single date.

    Returns:
        An input, or one for each end of a range with a dash between them.
    """
    mode = literal(mode)
    start = DatePickerInput.create()
    if not isinstance(mode, Var) and mode != "range":
        return (start,)
    end = (
        Part.create(
            "\u2013", part="separator", tag="span", custom_attrs={"aria-hidden": True}
        ),
        DatePickerInput.create(end=True),
    )
    if isinstance(mode, Var):
        return start, cond(mode == "range", Fragment.create(*end))
    return start, *end


class DatePickerField(Part):
    """The box of a text field around the inputs and the buttons of a date picker."""

    _named_as: ClassVar[str | None] = "date_picker.field"

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the field.

        Args:
            *children: Its inputs and buttons.
            **props: The properties of the field.

        Returns:
            The field: a child of the date picker, or of another of its parts
            that is not one of UI SDK.
        """
        return super().create(*children, part="field", tag="div", **props)


class DatePickerInput(DatePickerPart):
    """The text input a date is typed in, in the locale's format."""

    tag = "DatePickerInput"

    styles: ClassVar[ComponentStyles] = DATE_PICKER_INPUT

    end: Var[bool] = field(
        doc="Whether it's a range's end. The input without it holds the start, or the date."
    )

    placeholder: Var[str] = field(doc="What the input shows while it is empty.")


class DatePickerButton(DatePickerPart):
    """A button of a date picker, which shows an icon without children."""

    styles: ClassVar[ComponentStyles] = DATE_PICKER_BUTTON

    # The icon it shows without children.
    _path: ClassVar[str] = ""

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the button.

        Args:
            *children: What it shows. Defaults to its icon.
            **props: The properties of the button. ``aria_label`` names it in
                another language.

        Returns:
            The button.
        """
        return super().create(*(children or (icon("icon", cls._path),)), **props)


class DatePickerTrigger(DatePickerButton):
    """Opens and closes the calendar. Named by the chosen date."""

    tag = "DatePickerTrigger"

    _path: ClassVar[str] = _CALENDAR_ICON


class DatePickerClear(DatePickerButton):
    """Clears the value and focuses the input. Hidden while there is nothing to clear."""

    tag = "DatePickerClear"

    _path: ClassVar[str] = _CROSS


class DatePickerHintState(TypedDict):
    """What a hint's function is called with."""

    placeholder: str
    example: str


class DatePickerHint(TemplatePart, DatePickerPart):
    """Describes the expected format to the input, like "MM/DD/YYYY"."""

    tag = "DatePickerHint"

    styles: ClassVar[ComponentStyles] = DATE_PICKER_HINT

    _signature: ClassVar[str] = "((rx_tpl_state) => ({body}))"

    _arguments: ClassVar[tuple[tuple[str, Any], ...]] = (
        ("state", DatePickerHintState),
    )


class DatePickerContent(PlacedContent, DatePickerPart):
    """The popup that holds the calendar."""

    tag = "DatePickerContent"

    styles: ClassVar[ComponentStyles] = DATE_PICKER_CONTENT

    # Where Radix Themes places a popover.
    _placement: ClassVar[dict[str, Any]] = {
        "side": "bottom",
        "align": "start",
        "sideOffset": 8,
        "collisionPadding": COLLISION_PADDING,
    }

    side: Var[Literal["top", "right", "bottom", "left"]] = field(
        doc="Which side of the input the popup opens on. Flips when there isn't room."
    )

    align: Var[Literal["start", "center", "end"]] = field(
        doc="How the popup lines up with the input along that side."
    )

    side_offset: Var[int] = field(doc="Gap between the input and the popup, in pixels.")

    align_offset: Var[int] = field(doc="Shift along the input, in pixels.")

    collision_padding: Var[int] = field(
        doc="Space to keep from the viewport edges, in pixels."
    )

    arrow_padding: Var[int] = field(
        doc="Space to keep between an arrow and the popup's corners, in pixels."
    )

    anchor: Var[str] = field(
        doc="A CSS selector of the element to place the popup against instead of the input, like the field around both inputs of a range."
    )

    keep_mounted: Var[bool] = field(
        doc="Whether the popup stays in the page, hidden, while closed."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the popup.

        Args:
            *children: The parts of the calendar. Without any, it renders the
                heading between Previous and Next, over a grid.
            **props: The properties of the popup.

        Returns:
            The popup.
        """
        return super().create(*(children or default_parts(None)), **props)


class DatePickerPreset(DatePickerPart):
    """Chooses its value and closes the popup. Selected while its value is the one chosen."""

    tag = "DatePickerPreset"

    styles: ClassVar[ComponentStyles] = DATE_PICKER_PRESET

    value: Var[PresetValue] = field(
        doc="The value it selects: an ISO date, or `[start, end]` in range mode."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a preset.

        Args:
            *children: What it shows.
            **props: The properties of the preset.

        Returns:
            The preset, its value written as ISO dates.
        """
        if "value" in props:
            props["value"] = as_date(props["value"])
        return super().create(*children, **props)


class DatePickerPresets(Part):
    """A row of presets below the calendar."""

    _named_as: ClassVar[str | None] = "date_picker.presets"

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the row.

        Args:
            *children: The presets.
            **props: The properties of the row.

        Returns:
            The row: a child of the popup, or of another part inside it that
            is not one of UI SDK.
        """
        return super().create(*children, part="presets", tag="div", **props)


class DatePicker(ComponentNamespace):
    """The parts of a date picker, and the date picker of one call."""

    # The CSS variables UI SDK sets on the parts, as values of a style.
    vars = DatePickerVars

    root = staticmethod(DatePickerRoot.create)
    field = staticmethod(DatePickerField.create)
    input = staticmethod(DatePickerInput.create)
    trigger = staticmethod(DatePickerTrigger.create)
    clear = staticmethod(DatePickerClear.create)
    hint = staticmethod(DatePickerHint.create)
    content = staticmethod(DatePickerContent.create)
    preset = staticmethod(DatePickerPreset.create)
    presets = staticmethod(DatePickerPresets.create)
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
    __call__ = staticmethod(DatePickerRoot.create)


date_picker = DatePicker()
