"""A waterfall: a trace's spans, or a page's requests, as bars on one time axis.

The parts are those of ``@ui-sdk/react/waterfall``: UI SDK makes the rows a
treegrid with one tab stop, places each span's bar through ``--waterfall-start``
and ``--waterfall-size``, expands and collapses spans with children, selects a
row, moves between rows and cells with the keys and by typing, and tells
screen readers when each span starts and how long it lasts.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.event import EventHandler
from reflex_base.vars.base import Var
from reflex_base.vars.object import ObjectVar
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.foreach import Foreach

from reflex_components_ui.components._menu import (
    _CHEVRON,  # pyright: ignore[reportAttributeAccessIssue]
)
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.components.select import (
    _icon,  # pyright: ignore[reportAttributeAccessIssue]
)
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.waterfall import (
    INDICATOR_STRUCTURE,
    WATERFALL,
    WATERFALL_AXIS,
    WATERFALL_BAR,
    WATERFALL_CELL,
    WATERFALL_COLUMN_HEADER,
    WATERFALL_HEADER_ROW,
    WATERFALL_INDICATOR,
    WATERFALL_MARK,
    WATERFALL_ROW,
    WATERFALL_ROW_HEADER,
    WATERFALL_TICK,
)
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("waterfall")

LiteralWaterfallSize = Literal["1", "2", "3"]
LiteralWaterfallVariant = Literal["ghost", "surface"]


def on_value_change_spec(value: Var[str | None]) -> tuple[Var[str | None]]:
    """Hand over the selected span.

    Args:
        value: The value of the selected span, or None when nothing is.

    Returns:
        The value.
    """
    return (value,)


def on_expanded_change_spec(expanded: Var[list[str]]) -> tuple[Var[list[str]]]:
    """Hand over the expanded spans.

    Args:
        expanded: The values of the spans that show their children.

    Returns:
        The values.
    """
    return (expanded,)


def on_highlight_spec(
    value: Var[str], details: ObjectVar[Mapping[str, Any]]
) -> tuple[Var[str], Var[int]]:
    """Hand over the row the keyboard moved to, and its place.

    Args:
        value: The value of the row's span.
        details: What UI SDK says of it, its ``index`` among the rows that show.

    Returns:
        The value, and the index from 0.
    """
    return (value, details["index"].to(int))


class WaterfallPart(SDKPart):
    """A part of a waterfall."""

    library = _LIBRARY


class WaterfallRoot(WaterfallPart):
    """The spans of a trace as a treegrid of rows, with one tab stop."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
    )

    tag = "Waterfall"

    styles: ClassVar[ComponentStyles] = WATERFALL

    items: Var[Sequence[Mapping[str, Any]]] = field(
        doc="The spans, each a dict of value, label, start and duration in milliseconds, and the spans it started as children."
    )

    range: Var[Sequence[float]] = field(
        doc="The stretch of time the axis shows, as [start, end] in milliseconds: bars outside it shrink to its edges. Change it to zoom or pan."
    )

    value: Var[str | None] = field(
        doc="The selected span's value, with on_value_change. None selects nothing."
    )

    default_value: Var[str | None] = field(
        doc="The span selected at first, when uncontrolled."
    )

    expanded: Var[Sequence[str]] = field(
        doc="The values of the spans that show their children, with on_expanded_change."
    )

    default_expanded: Var[Sequence[str]] = field(
        doc="The spans expanded at first, when uncontrolled."
    )

    format: Var[Mapping[str, Any]] = field(
        doc='How times read on the axis and to screen readers: Intl.NumberFormat options for a number of milliseconds, such as {"style": "unit", "unit": "millisecond", "unitDisplay": "narrow"}.'
    )

    locale: Var[str] = field(
        doc="The locale times are formatted in. Defaults to the page's lang."
    )

    size: Var[Responsive[LiteralWaterfallSize]] = field(
        doc='The size of the rows and their text: "1" - "3".'
    )

    variant: Var[LiteralWaterfallVariant] = field(
        doc='The look: "ghost" (rows alone) or "surface" (a bordered panel).'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The color of the bars and of the selected row."
    )

    on_value_change: EventHandler[with_details(on_value_change_spec)] = field(
        doc="Fired when a row is selected by a click, Enter or Space, with its span's value."
    )

    on_expanded_change: EventHandler[with_details(on_expanded_change_spec)] = field(
        doc="Fired when spans expand or collapse, with the values of the expanded spans."
    )

    on_highlight: EventHandler[on_highlight_spec] = field(
        doc="Fired when the keyboard moves to a row, with its span's value and its index among the rows that show."
    )


class WaterfallHeaderRow(WaterfallPart):
    """The row of column headers, above the rows."""

    tag = "WaterfallHeaderRow"

    styles: ClassVar[ComponentStyles] = WATERFALL_HEADER_ROW


class WaterfallColumnHeader(WaterfallPart):
    """A column's header, like "Name", or the one that holds the axis."""

    tag = "WaterfallColumnHeader"

    styles: ClassVar[ComponentStyles] = WATERFALL_COLUMN_HEADER


class WaterfallAxis(WaterfallPart):
    """The ruler of round times above the bars, hidden from screen readers.

    Without children it shows its ticks.
    """

    tag = "WaterfallAxis"

    styles: ClassVar[ComponentStyles] = WATERFALL_AXIS

    max_ticks: Var[int] = field(
        doc="The most ticks the axis shows. Ticks fall on round times, so it may show fewer."
    )

    def _render(self, props: dict[str, Any] | None = None) -> Any:
        """Render the axis, marked for the base stylesheet, which places its ticks.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        return super()._render(props).add_props(**{"data-rx-waterfall-axis": True})


class WaterfallTick(WaterfallPart):
    """One time on the axis, placed by ``--waterfall-tick``. Without children it shows the time."""

    tag = "WaterfallTick"

    styles: ClassVar[ComponentStyles] = WATERFALL_TICK

    time: Var[float] = field(doc="The moment it marks, in milliseconds.")


class WaterfallMark(WaterfallPart):
    """A moment across every row, like DOMContentLoaded, placed by ``--waterfall-mark``."""

    tag = "WaterfallMark"

    styles: ClassVar[ComponentStyles] = WATERFALL_MARK

    time: Var[float] = field(doc="The moment it marks, in milliseconds.")


class WaterfallRow(WaterfallPart):
    """One span's row, which places its bar."""

    tag = "WaterfallRow"

    styles: ClassVar[ComponentStyles] = WATERFALL_ROW

    value: Var[str] = field(doc="The value of the span the row shows.")


class WaterfallRowHeader(WaterfallPart):
    """The cell that names the span, indented by its depth."""

    tag = "WaterfallRowHeader"

    styles: ClassVar[ComponentStyles] = WATERFALL_ROW_HEADER


class WaterfallIndicator(WaterfallPart):
    """What expands and collapses a span with children: a chevron that turns."""

    tag = "WaterfallIndicator"

    styles: ClassVar[ComponentStyles] = WATERFALL_INDICATOR

    _structure: ClassVar[ComponentStyles | None] = INDICATOR_STRUCTURE

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the indicator, a chevron when it is given nothing to show.

        Args:
            *children: What it shows instead of the chevron.
            **props: The properties of the indicator.

        Returns:
            The indicator.
        """
        return super().create(*(children or (_icon("icon", _CHEVRON),)), **props)


class WaterfallCell(WaterfallPart):
    """Any other column of a row, like a status or a size."""

    tag = "WaterfallCell"

    styles: ClassVar[ComponentStyles] = WATERFALL_CELL


class WaterfallBar(WaterfallPart):
    """The cell on the time axis, which draws the span's bar."""

    tag = "WaterfallBar"

    styles: ClassVar[ComponentStyles] = WATERFALL_BAR


def _flat(items: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Flatten spans into their rows, each followed by the spans it started.

    Args:
        items: The spans.

    Returns:
        Every span, in the order of its row.
    """
    return [row for item in items for row in (item, *_flat(item.get("children", ())))]


def _row(item: Any) -> Component:
    """Create the row of one span: its name, after a chevron, and its bar.

    Args:
        item: The span: a dict, or the Var of one row of a list in state.

    Returns:
        The row.
    """
    return WaterfallRow.create(
        WaterfallRowHeader.create(WaterfallIndicator.create(), item["label"]),
        WaterfallBar.create(),
        value=item["value"],
    )


def waterfall_of(
    items: Sequence[Mapping[str, Any]] | Var[Sequence[Mapping[str, Any]]],
    header: str | None = "Name",
    max_ticks: int | Var[int] | None = None,
    **props: Any,
) -> Component:
    """Create a waterfall from its spans: a row for each, and a header with the axis.

    Every span shows; the waterfall hides the rows of a collapsed span.

    Args:
        items: The spans, each a dict of ``value``, ``label``, ``start``,
            ``duration`` and ``children``: a list, or a list in state.
        header: The header of the column of names, or None for no header row.
        max_ticks: The most ticks the axis shows.
        **props: The props of the root, such as ``aria_label``.

    Returns:
        The waterfall.

    Raises:
        TypeError: If the spans are not a list.
    """
    if isinstance(items, str) or not isinstance(items, (Sequence, Var)):
        msg = (
            "rx.ui.waterfall takes a list of spans, each a dict of value, label, "
            "start, duration and children. Build one part by part with "
            "rx.ui.waterfall.root."
        )
        raise TypeError(msg)
    if isinstance(items, Var):
        flat = Var(
            "((function rows(spans) { return (spans ?? []).flatMap((span) => "
            f"[span, ...rows(span.children)]); }})({items!s}))",
            _var_type=list[dict[str, Any]],
            _var_data=items._get_all_var_data(),
        )
        rows: list[Component] = [Foreach.create(flat, _row)]
    else:
        rows = [_row(item) for item in _flat(items)]
    head = (
        []
        if header is None
        else [
            WaterfallHeaderRow.create(
                WaterfallColumnHeader.create(header),
                WaterfallColumnHeader.create(
                    WaterfallAxis.create(max_ticks=max_ticks),
                    aria_label="Timeline",
                ),
            )
        ]
    )
    return WaterfallRoot.create(*head, *rows, items=items, **props)


class Waterfall(ComponentNamespace):
    """A trace's spans, or a page's requests, as bars on one time axis."""

    root = staticmethod(WaterfallRoot.create)
    header_row = staticmethod(WaterfallHeaderRow.create)
    column_header = staticmethod(WaterfallColumnHeader.create)
    axis = staticmethod(WaterfallAxis.create)
    tick = staticmethod(WaterfallTick.create)
    mark = staticmethod(WaterfallMark.create)
    row = staticmethod(WaterfallRow.create)
    row_header = staticmethod(WaterfallRowHeader.create)
    indicator = staticmethod(WaterfallIndicator.create)
    cell = staticmethod(WaterfallCell.create)
    bar = staticmethod(WaterfallBar.create)
    __call__ = staticmethod(waterfall_of)


waterfall = Waterfall()
