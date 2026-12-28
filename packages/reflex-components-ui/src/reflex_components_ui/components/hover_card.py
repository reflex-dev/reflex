"""A hover card: the parts of ``@ui-sdk/react/hover-card``, in the look of Radix Themes.

UI SDK opens the card when the pointer rests on its trigger or the focus
reaches it, keeps it open while the pointer is on its way to the card, and
places it beside the trigger.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import ComponentNamespace, field
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui._ui_sdk_parts import HoverCardVars
from reflex_components_ui.components._sdk import (
    COLLISION_PADDING,
    PlacedContent,
    PopupRootPart,
    SDKPart,
    entry,
)
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.hover_card import HOVER_CARD_CONTENT

# How long the pointer rests on the trigger before the card opens, and how
# long the card waits for the pointer to come back before it closes, in
# milliseconds, as in Radix Themes.
_OPEN_DELAY = 200
_CLOSE_DELAY = 150

_LIBRARY = entry("hover-card")


class HoverCardRoot(PopupRootPart):
    """For sighted users to preview content available behind a link."""

    library = _LIBRARY

    tag = "HoverCard"

    _sdk_names: ClassVar[dict[str, str]] = {"openDelay": "delay"}

    _defaults: ClassVar[dict[str, Any]] = {
        "delay": _OPEN_DELAY,
        "closeDelay": _CLOSE_DELAY,
    }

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

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the open state changes."
    )


class HoverCardTrigger(SDKPart):
    """Wraps the link that will open the hover card: it is rendered as it."""

    library = _LIBRARY

    tag = "HoverCardTrigger"

    _renders_child: ClassVar[bool] = True


class HoverCardContent(PlacedContent, elements.Div):
    """Contains the content of the open hover card."""

    library = _LIBRARY

    tag = "HoverCardContent"

    styles: ClassVar[ComponentStyles] = HOVER_CARD_CONTENT

    # Where Radix Themes places a hover card.
    _placement: ClassVar[dict[str, Any]] = {
        "side": "bottom",
        "align": "start",
        "sideOffset": 8,
        "collisionPadding": COLLISION_PADDING,
    }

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

    def _exclude_props(self) -> list[str]:
        """Keep the props of the placement of Radix that UI SDK does not have off.

        Returns:
            The props read as styles, and those UI SDK does without: it always
            keeps a card in the viewport.
        """
        return [
            *super()._exclude_props(),
            "avoid_collisions",
            "sticky",
            "hide_when_detached",
        ]


class HoverCard(ComponentNamespace):
    """For sighted users to preview content available behind a link."""

    # The CSS variables UI SDK sets on the parts, as values of a style.
    vars = HoverCardVars

    root = __call__ = staticmethod(HoverCardRoot.create)
    trigger = staticmethod(HoverCardTrigger.create)
    content = staticmethod(HoverCardContent.create)


hover_card = HoverCard()
