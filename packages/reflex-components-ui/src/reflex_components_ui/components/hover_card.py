"""A hover card: a native ``popover`` that opens under the pointer and with the focus."""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import ComponentNamespace, field
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui.components._popup import HoverContent, HoverTrigger, PopupRoot
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.hover_card import HOVER_CARD_CONTENT

# How long the pointer rests on the trigger before the card opens, and how
# long the card waits for the pointer to come back before it closes, in
# milliseconds, as in Radix Themes.
_OPEN_DELAY = 200
_CLOSE_DELAY = 150


class HoverCardRoot(PopupRoot):
    """For sighted users to preview content available behind a link."""

    _prefix: ClassVar[str] = "rx-hover-card"

    default_open: Var[bool] = field(
        doc="The open state of the hover card when it is initially rendered. Use when you do not need to control its open state."
    )

    open: Var[bool] = field(
        doc="The controlled open state of the hover card. Must be used in conjunction with onOpenChange."
    )

    open_delay: Var[int] = field(
        doc="The duration from when the mouse enters the trigger until the hover card opens."
    )

    close_delay: Var[int] = field(
        doc="The duration from when the mouse leaves the trigger until the hover card closes."
    )

    on_open_change: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Fired when the open state changes."
    )


class HoverCardTrigger(HoverTrigger):
    """Wraps the link that will open the hover card."""


class HoverCardContent(HoverContent, elements.Div):
    """Contains the content of the open hover card."""

    styles: ClassVar[ComponentStyles] = HOVER_CARD_CONTENT

    side: Var[Responsive[Literal["top", "right", "bottom", "left"]]] = field(
        doc="The preferred side of the trigger to render against when open. Will be reversed when collisions occur and avoidCollisions is enabled."
    )

    side_offset: Var[int] = field(doc="The distance in pixels from the trigger.")

    align: Var[Literal["start", "center", "end"]] = field(
        doc="The preferred alignment against the trigger. May change when collisions occur."
    )

    align_offset: Var[int] = field(
        doc='An offset in pixels from the "start" or "end" alignment options.'
    )

    avoid_collisions: Var[bool] = field(
        doc="Whether or not the hover card should avoid collisions with its trigger."
    )

    collision_padding: Var[float | int | dict[str, float | int]] = field(
        doc="The distance in pixels from the boundary edges where collision detection should occur. Accepts a number (same for all sides), or a partial padding object, for example: { top: 20, left: 20 }."
    )

    sticky: Var[Literal["partial", "always"]] = field(
        doc='The sticky behavior on the align axis. "partial" will keep the content in the boundary as long as the trigger is at least partially in the boundary whilst "always" will keep the content in the boundary regardless'
    )

    hide_when_detached: Var[bool] = field(
        doc="Whether to hide the content when the trigger becomes fully occluded."
    )

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc='Hovercard size "1" - "3"'
    )

    def _join(self, root: PopupRoot, name: Any, on_open_change: Any) -> None:
        """Take the name of the card, whether it is open, and its delays.

        Args:
            root: The hover card the content is in.
            name: The id of the card.
            on_open_change: What the card does when it opens or closes.
        """
        super()._join(root, name, on_open_change)  # pyright: ignore[reportAttributeAccessIssue]
        for attribute, prop, default in (
            ("data-open-delay", "open_delay", _OPEN_DELAY),
            ("data-close-delay", "close_delay", _CLOSE_DELAY),
        ):
            delay = getattr(root, prop, None)
            self._popup[attribute] = default if delay is None else delay  # pyright: ignore[reportAttributeAccessIssue]


class HoverCard(ComponentNamespace):
    """For sighted users to preview content available behind a link."""

    root = __call__ = staticmethod(HoverCardRoot.create)
    trigger = staticmethod(HoverCardTrigger.create)
    content = staticmethod(HoverCardContent.create)


hover_card = HoverCard()
