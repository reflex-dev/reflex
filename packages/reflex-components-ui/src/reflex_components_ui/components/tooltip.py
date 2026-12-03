"""A tooltip: the parts of ``@ui-sdk/react/tooltip``, in the look of Radix Themes.

UI SDK opens the tooltip when the pointer rests on what it describes or the
focus reaches it, closes it on a press, on Escape and when the pointer or
the focus leaves, and places it beside what it describes.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import Var

from reflex_components_ui.base import Part
from reflex_components_ui.components._group import choose, literal
from reflex_components_ui.components._sdk import (
    COLLISION_PADDING,
    PlacedContent,
    PopupRootPart,
    SDKPart,
    entry,
)
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.tooltip import ARROW, OFFSET_DEFAULT, TOOLTIP

LiteralSideType = Literal[
    "top",
    "right",
    "bottom",
    "left",
]

LiteralAlignType = Literal[
    "start",
    "center",
    "end",
]

LiteralStickyType = Literal[
    "partial",
    "always",
]

ARIA_LABEL_KEY = "aria_label"

# How long the pointer rests on something before its tooltip opens, as in
# Radix Themes, and how long a tooltip waits for the pointer to reach it, in
# milliseconds.
_OPEN_DELAY = 200
_CLOSE_DELAY = 100

_LIBRARY = entry("tooltip")

# The props of rx.ui.tooltip that its root takes: whether it is open, and when.
_ROOT_PROPS = (
    "open",
    "default_open",
    "on_open_change",
    "delay_duration",
    "disable_hoverable_content",
)


class TooltipRoot(PopupRootPart):
    """A tooltip: no element, what it describes and its popup."""

    library = _LIBRARY

    tag = "Tooltip"

    _sdk_names: ClassVar[dict[str, str]] = {"delayDuration": "delay"}

    # The tooltip describes what it is on, as in Radix: UI SDK names what has
    # no name of its own.
    _defaults: ClassVar[dict[str, Any]] = {
        "delay": _OPEN_DELAY,
        "type": "description",
    }

    default_open: Var[bool] = field(doc="Whether the tooltip is open at first.")

    open: Var[bool] = field(doc="Whether the tooltip is open.")

    delay_duration: Var[float | int] = field(
        doc="How long the pointer rests on the trigger before the tooltip opens."
    )

    disable_hoverable_content: Var[bool] = field(
        doc="Whether the tooltip closes as soon as the pointer leaves the trigger."
    )

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the open state changes."
    )

    def _exclude_props(self) -> list[str]:
        """Keep what the root turns into a delay off it.

        Returns:
            The props read as styles, and ``disable_hoverable_content``.
        """
        return [*super()._exclude_props(), "disable_hoverable_content"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the root, which waits for the pointer to reach the tooltip.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with how long the tooltip waits before it closes: not at
            all when the pointer cannot rest on it.
        """
        still = self.disable_hoverable_content
        return (
            super()
            ._render(props)
            .add_props(
                closeDelay=_CLOSE_DELAY
                if still is None
                else choose(literal(still), 0, _CLOSE_DELAY)
            )
        )


class TooltipTrigger(SDKPart):
    """What a tooltip describes: the child of the tooltip, rendered as it."""

    library = _LIBRARY

    tag = "TooltipTrigger"

    _renders_child: ClassVar[bool] = True

    # Created by rx.ui.tooltip from its child, which its errors are about.
    _named_as: ClassVar[str | None] = "tooltip"


class Tooltip(PlacedContent):
    """Floating element that provides a control with contextual information via pointer or focus."""

    library = _LIBRARY

    tag = "TooltipContent"

    styles: ClassVar[ComponentStyles] = TOOLTIP

    # Where Radix Themes places a tooltip: as far from what it describes as
    # its arrow, which this one does not draw, takes it.
    _placement: ClassVar[dict[str, Any]] = {
        "side": "top",
        "align": "center",
        "collisionPadding": COLLISION_PADDING,
    }

    content: Var[str] = field(doc="The content of the tooltip.")

    default_open: Var[bool] = field(
        doc="The open state of the tooltip when it is initially rendered. Use when you do not need to control its open state."
    )

    open: Var[bool] = field(
        doc="The controlled open state of the tooltip. Must be used in conjunction with `on_open_change`."
    )

    side: Var[LiteralSideType] = field(
        doc='The preferred side of the trigger to render against when open. Will be reversed when collisions occur and `avoid_collisions` is enabled. Defaults to "top".'
    )

    side_offset: Var[float | int] = field(
        doc="The distance in pixels from the trigger. Defaults to 0."
    )

    align: Var[LiteralAlignType] = field(
        doc='The preferred alignment against the trigger. May change when collisions occur. Defaults to "center".'
    )

    align_offset: Var[float | int] = field(
        doc='An offset in pixels from the "start" or "end" alignment options.'
    )

    avoid_collisions: Var[bool] = field(
        doc="When true, overrides the side and align preferences to prevent collisions with boundary edges. Defaults to True."
    )

    collision_padding: Var[float | int | dict[str, float | int]] = field(
        doc='The distance in pixels from the boundary edges where collision detection should occur. Accepts a number (same for all sides), or a partial padding object, for example: { "top": 20, "left": 20 }. Defaults to 0.'
    )

    arrow_padding: Var[float | int] = field(
        doc="The padding between the arrow and the edges of the content. If your content has border-radius, this will prevent it from overflowing the corners. Defaults to 0."
    )

    sticky: Var[LiteralStickyType] = field(
        doc='The sticky behavior on the align axis. "partial" will keep the content in the boundary as long as the trigger is at least partially in the boundary whilst "always" will keep the content in the boundary regardless. Defaults to "partial".'
    )

    hide_when_detached: Var[bool] = field(
        doc="Whether to hide the content when the trigger becomes fully occluded. Defaults to False."
    )

    delay_duration: Var[float | int] = field(
        doc="Override the duration in milliseconds to customize the open delay for a specific tooltip. Default is 700."
    )

    disable_hoverable_content: Var[bool] = field(
        doc="Prevents Tooltip content from remaining open when hovering."
    )

    force_mount: Var[bool] = field(
        doc="Used to force mounting when more control is needed. Useful when controlling animation with React animation libraries."
    )

    aria_label: Var[str] = field(
        doc="By default, screenreaders will announce the content inside the component. If this is not descriptive enough, or you have content that cannot be announced, use aria-label as a more descriptive label."
    )

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the open state changes."
    )

    on_escape_key_down: EventHandler[no_args_event_spec] = field(
        doc="Fired when the escape key is pressed."
    )

    on_pointer_down_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when the pointer is down outside the tooltip."
    )

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Initialize the Tooltip component.

        Run some additional handling on the props.

        Args:
            *children: What the tooltip describes: one element.
            **props: The keyword arguments

        Returns:
            The tooltip: its root, around what it describes and its popup,
            which holds its text.
        """
        label = props.pop(ARIA_LABEL_KEY, None)
        if label is not None:
            props.setdefault("custom_attrs", {})["aria-label"] = label
        root = {name: props.pop(name) for name in _ROOT_PROPS if name in props}
        if "disable_hoverable_content" in root:
            props["disable_hoverable_content"] = root["disable_hoverable_content"]
        popup = super().create(
            Part.create(props.get("content"), part="text", tag="p"), **props
        )
        return TooltipRoot.create(TooltipTrigger.create(*children), popup, **root)

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the popup, as far from what it describes as the one of Radix.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, its offset from what it describes widened by the arrow of
            Radix Themes.
        """
        offset = self.side_offset
        if offset is None:
            gap: Any = OFFSET_DEFAULT + ARROW
        elif isinstance(known := literal(offset), Var):
            gap = Var(
                f"({known!s} + {ARROW})",
                _var_type=float,
                _var_data=known._get_all_var_data(),
            )
        else:
            gap = known + ARROW
        return super()._render(props).add_props(sideOffset=gap)

    def _exclude_props(self) -> list[str]:
        """Keep the props that are no attributes off the element.

        Returns:
            The props read as styles, and what the tooltip hands its text
            and its root, or UI SDK does without.
        """
        return [
            *super()._exclude_props(),
            "content",
            "side_offset",
            "arrow_padding",
            "force_mount",
            "avoid_collisions",
            "sticky",
            "hide_when_detached",
            "aria_label",
            *_ROOT_PROPS,
        ]


tooltip = Tooltip.create
