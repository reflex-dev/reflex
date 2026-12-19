"""A timeline: dated events in order, like an activity feed or an order's progress.

The parts are those of ``@ui-sdk/react/timeline``: UI SDK makes the events a
list, or a feed of articles, with one tab stop, moves between them with the
arrow keys, names each event by its title and describes it by its time and
description, and marks the current step with ``aria-current``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.foreach import Foreach

from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.timeline import (
    TIMELINE,
    TIMELINE_CONNECTOR,
    TIMELINE_DESCRIPTION,
    TIMELINE_ITEM,
    TIMELINE_MARKER,
    TIMELINE_TIME,
    TIMELINE_TITLE,
)
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("timeline")

LiteralTimelineSize = Literal["1", "2", "3"]
LiteralTimelineVariant = Literal["solid", "soft", "outline"]
LiteralTimelineOrientation = Literal["vertical", "horizontal"]
LiteralTimelineStatus = Literal["complete", "current", "upcoming"]


class TimelinePart(SDKPart):
    """A part of a timeline."""

    library = _LIBRARY


class TimelineRoot(TimelinePart):
    """A list of dated events, with one tab stop and the arrow keys between them."""

    tag = "Timeline"

    styles: ClassVar[ComponentStyles] = TIMELINE

    orientation: Var[LiteralTimelineOrientation] = field(
        doc='Which way the events run, and which arrow keys move between them: "vertical" (Up and Down) or "horizontal" (Left and Right).'
    )

    loop: Var[bool] = field(
        doc="Whether the arrow keys wrap from the last event to the first."
    )

    feed: Var[bool] = field(
        doc="Whether the events are a feed that loads more as people scroll, rather than a list: each event becomes an article, and Page Down and Page Up move between them."
    )

    busy: Var[bool] = field(
        doc="Whether a feed is loading or changing events, which sets aria-busy so screen readers wait."
    )

    size: Var[Responsive[LiteralTimelineSize]] = field(
        doc='The size of the markers and the text: "1" - "3".'
    )

    variant: Var[LiteralTimelineVariant] = field(
        doc='How the markers are drawn: "solid", "soft" or "outline".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the complete and current events."
    )


class TimelineItem(TimelinePart):
    """One event: its marker, its connector to the next one and its text."""

    tag = "TimelineItem"

    styles: ClassVar[ComponentStyles] = TIMELINE_ITEM

    value: Var[str] = field(doc="Names the event. Generated when left out.")

    status: Var[LiteralTimelineStatus] = field(
        doc='Where the event stands in a process: "complete", "current" or "upcoming". The current one says aria-current="step" and takes the tab stop first.'
    )


class TimelineMarker(TimelinePart):
    """The dot on the line, or the icon it holds. Hidden from screen readers."""

    tag = "TimelineMarker"

    styles: ClassVar[ComponentStyles] = TIMELINE_MARKER


class TimelineConnector(TimelinePart):
    """The line to the next event, hidden after the last. Hidden from screen readers."""

    tag = "TimelineConnector"

    styles: ClassVar[ComponentStyles] = TIMELINE_CONNECTOR


class TimelineTitle(TimelinePart):
    """What happened: the name of the event."""

    tag = "TimelineTitle"

    styles: ClassVar[ComponentStyles] = TIMELINE_TITLE


class TimelineTime(TimelinePart):
    """When it happened: a ``time`` element."""

    tag = "TimelineTime"

    styles: ClassVar[ComponentStyles] = TIMELINE_TIME

    date_time: Var[str] = field(
        doc='The date in a machine-readable form, such as "2026-11-10T14:32", while the text stays friendly.'
    )


class TimelineDescription(TimelinePart):
    """More about the event."""

    tag = "TimelineDescription"

    styles: ClassVar[ComponentStyles] = TIMELINE_DESCRIPTION


def _event(item: Any, literal: bool) -> Component:
    """Create the item of one event of the list a timeline is given.

    Args:
        item: The event: a dict, or the Var of one row of a list in state.
        literal: Whether the event is a dict, whose missing keys render no part.

    Returns:
        The item.
    """

    def get(key: str) -> Any:
        """Read a key of the event.

        Args:
            key: The key.

        Returns:
            Its value: None where a dict lacks it, else the Var of the field.
        """
        return item.get(key) if literal else item[key]

    parts: list[Component] = [TimelineMarker.create(), TimelineConnector.create()]
    if not literal or "title" in item:
        parts.append(TimelineTitle.create(get("title")))
    if not literal or "time" in item:
        parts.append(TimelineTime.create(get("time"), date_time=get("date_time")))
    if not literal or "description" in item:
        parts.append(TimelineDescription.create(get("description")))
    return TimelineItem.create(*parts, value=get("value"), status=get("status"))


def timeline_of(
    items: Sequence[Mapping[str, Any]] | Var[Sequence[Mapping[str, Any]]],
    **props: Any,
) -> Component:
    """Create a timeline from a list of events.

    Args:
        items: The events, each a dict of ``title``, ``time``, ``date_time``,
            ``description``, ``status`` and ``value``, all optional: a list,
            or a list in state.
        **props: The props of the root, such as ``aria_label``.

    Returns:
        The timeline, an item for each event.

    Raises:
        TypeError: If the events are not a list.
    """
    if isinstance(items, str) or not isinstance(items, (Sequence, Var)):
        msg = (
            "rx.ui.timeline takes a list of events, each a dict of title, time, "
            "date_time, description, status and value. Build one part by part "
            "with rx.ui.timeline.root."
        )
        raise TypeError(msg)
    if isinstance(items, Var):
        return TimelineRoot.create(
            Foreach.create(items, lambda item: _event(item, literal=False)), **props
        )
    return TimelineRoot.create(*(_event(item, literal=True) for item in items), **props)


class Timeline(ComponentNamespace):
    """Dated events in order, like an activity feed or an order's progress."""

    root = staticmethod(TimelineRoot.create)
    item = staticmethod(TimelineItem.create)
    marker = staticmethod(TimelineMarker.create)
    connector = staticmethod(TimelineConnector.create)
    title = staticmethod(TimelineTitle.create)
    time = staticmethod(TimelineTime.create)
    description = staticmethod(TimelineDescription.create)
    __call__ = staticmethod(timeline_of)


timeline = Timeline()
