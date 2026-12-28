"""A carousel: slides one view at a time, paged with buttons, dots, swipes and keys.

The parts are those of ``@ui-sdk/react/carousel``: UI SDK scrolls and snaps
the slides natively, pages them with Previous, Next, the indicators and the
arrow keys, rotates them on a timer that stops when the keyboard moves in,
and names the carousel, each slide and each control as the carousel pattern
of WAI-ARIA asks.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui.base import Part
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.event import with_details
from reflex_components_ui.props import LiteralVariant
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.carousel import (
    CAROUSEL,
    CAROUSEL_CONTENT,
    CAROUSEL_CONTROL,
    CAROUSEL_INDICATOR,
    CAROUSEL_INDICATOR_GROUP,
    CAROUSEL_ITEM,
    CAROUSEL_PLAY_TOGGLE,
    CAROUSEL_VIEWPORT,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("carousel")

LiteralCarouselOrientation = Literal["horizontal", "vertical"]
LiteralCarouselAlign = Literal["start", "center", "end"]
LiteralCarouselControlSize = Literal["1", "2", "3", "4"]

# The icons of Radix, on their grid of fifteen units a side.
_CHEVRON_LEFT = (
    "M8.84182 3.13514C9.04327 3.32401 9.05348 3.64042 8.86462 3.84188L5.43521 "
    "7.49991L8.86462 11.1579C9.05348 11.3594 9.04327 11.6758 8.84182 11.8647C8.64036 "
    "12.0535 8.32394 12.0433 8.13508 11.8419L4.38508 7.84188C4.20477 7.64955 4.20477 "
    "7.35027 4.38508 7.15794L8.13508 3.15794C8.32394 2.95648 8.64036 2.94628 8.84182 "
    "3.13514Z"
)
_CHEVRON_RIGHT = (
    "M6.1584 3.13508C6.35985 2.94621 6.67627 2.95642 6.86514 3.15788L10.6151 "
    "7.15788C10.7954 7.3502 10.7954 7.64949 10.6151 7.84182L6.86514 11.8418C6.67627 "
    "12.0433 6.35985 12.0535 6.1584 11.8646C5.95694 11.6757 5.94673 11.3593 6.1356 "
    "11.1579L9.565 7.49985L6.1356 3.84182C5.94673 3.64036 5.95694 3.32394 6.1584 "
    "3.13508Z"
)
_PLAY = (
    "M3.24182 2.32181C3.3919 2.23132 3.5784 2.22601 3.73338 2.30781L12.7334 "
    "7.05781C12.8974 7.14436 13 7.31457 13 7.5C13 7.68543 12.8974 7.85564 12.7334 "
    "7.94219L3.73338 12.6922C3.5784 12.774 3.3919 12.7687 3.24182 12.6782C3.09175 "
    "12.5877 3 12.4252 3 12.25V2.75C3 2.57476 3.09175 2.4123 3.24182 2.32181ZM4 "
    "3.57925V11.4207L11.4288 7.5L4 3.57925Z"
)
_PAUSE = (
    "M6.04995 2.74998C6.04995 2.44623 5.80371 2.19998 5.49995 2.19998C5.19619 "
    "2.19998 4.94995 2.44623 4.94995 2.74998V12.25C4.94995 12.5537 5.19619 12.8 "
    "5.49995 12.8C5.80371 12.8 6.04995 12.5537 6.04995 12.25V2.74998ZM10.05 "
    "2.74998C10.05 2.44623 9.80371 2.19998 9.49995 2.19998C9.19619 2.19998 8.94995 "
    "2.44623 8.94995 2.74998V12.25C8.94995 12.5537 9.19619 12.8 9.49995 12.8C9.80371 "
    "12.8 10.05 12.5537 10.05 12.25V2.74998Z"
)


def icon(path: str, part: str | None = None) -> Component:
    """Create an icon of Radix, in the current color and hidden from assistive technology.

    Args:
        path: The outline of the icon, on its grid of fifteen units a side.
        part: The part of the style table that styles it, if any.

    Returns:
        The icon.
    """
    attributes = {
        "width": "15",
        "height": "15",
        "viewBox": "0 0 15 15",
        "fill": "currentcolor",
        "xmlns": "http://www.w3.org/2000/svg",
        "aria-hidden": True,
    }
    path_element = elements.svg.path(
        d=path, custom_attrs={"fillRule": "evenodd", "clipRule": "evenodd"}
    )
    if part is None:
        return elements.svg(path_element, custom_attrs=attributes)
    return Part.create(path_element, part=part, tag="svg", custom_attrs=attributes)


class CarouselRoot(SDKPart):
    """The carousel: a region that holds the slides and the controls that page them."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "page",
            "page",
            "onPageChange",
            "on_page_change",
        ),
    )

    library = _LIBRARY

    tag = "Carousel"

    styles: ClassVar[ComponentStyles] = CAROUSEL

    page: Var[int] = field(
        doc="The current page, from 1. Pass it with on_page_change to control the carousel."
    )

    default_page: Var[int] = field(
        doc="The page it starts on, from 1, when uncontrolled."
    )

    playing: Var[bool] = field(
        doc="Whether it rotates through the pages on its own. Pass it with on_playing_change to control rotation."
    )

    default_playing: Var[bool] = field(
        doc="Whether it starts rotating, when uncontrolled. It does not when the user prefers reduced motion."
    )

    interval: Var[int] = field(
        doc="How long each page shows while rotating, in milliseconds. 5000 by default."
    )

    orientation: Var[LiteralCarouselOrientation] = field(
        doc="Which way the slides scroll, and which arrow keys page."
    )

    align: Var[LiteralCarouselAlign] = field(
        doc="Where a page lines up in the viewport."
    )

    slides_per_page: Var[int | Literal["auto"]] = field(
        doc='How many slides one page holds: Next moves this many, and each indicator stands for this many. "auto" fits as many as the viewport shows.'
    )

    loop: Var[bool] = field(
        doc="Whether the slides go round: Next on the last page goes to the first."
    )

    skip_snaps: Var[bool] = field(
        doc="Whether a fast swipe can pass over pages. Without it, one swipe moves one page."
    )

    drag_free: Var[bool] = field(
        doc="Whether swipes and drags coast to wherever they stop instead of a page."
    )

    drag: Var[bool] = field(
        doc="Whether swiping, dragging and scrolling move the slides. Without it, only the controls and keys do."
    )

    on_page_change: EventHandler[with_details(passthrough_event_spec(int))] = field(
        doc="Fired when the page changes, with the new page, from 1."
    )

    on_page_change_complete: EventHandler[passthrough_event_spec(int)] = field(
        doc="Fired once the slides come to rest on a page, after a spring, a drag or a scroll, with that page."
    )

    on_playing_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when rotation starts or stops, with whether it rotates."
    )

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the carousel, with where a page lines up.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: ``align`` is a variant of the style table, so that it is
            not the alignment of a flex container, and UI SDK reads it.
        """
        tag = super()._render(props)
        if self.align is not None:
            tag = tag.add_props(align=self.align)
        return tag


class CarouselViewport(SDKPart):
    """The scrolling window, which takes the focus for the arrow keys."""

    library = _LIBRARY

    tag = "CarouselViewport"

    styles: ClassVar[ComponentStyles] = CAROUSEL_VIEWPORT


class CarouselContent(SDKPart):
    """The row of slides inside the viewport: a column when vertical."""

    library = _LIBRARY

    tag = "CarouselContent"

    styles: ClassVar[ComponentStyles] = CAROUSEL_CONTENT


class CarouselItem(SDKPart):
    """One slide, named by its position, like "2 of 5", and as wide as the viewport."""

    library = _LIBRARY

    tag = "CarouselItem"

    styles: ClassVar[ComponentStyles] = CAROUSEL_ITEM


class CarouselButton(SDKPart):
    """A button of a carousel, which takes the look of an rx.ui button."""

    library = _LIBRARY

    size: Var[Responsive[LiteralCarouselControlSize]] = field(
        doc='The size of the button: "1" - "4".'
    )

    variant: Var[LiteralVariant] = field(
        doc='The variant of the button: "classic" | "solid" | "soft" | "surface" | "outline" | "ghost". Soft by default.'
    )

    color_scheme: Var[LiteralAccentColor] = field(doc="The color of the button.")

    high_contrast: Var[bool] = field(
        doc="Whether the button has a higher contrast color against the background."
    )

    radius: Var[LiteralRadius] = field(doc="The radius of the button.")


class CarouselStepButton(CarouselButton):
    """Previous or Next: an icon button showing a chevron unless it is given what to show."""

    styles: ClassVar[ComponentStyles] = CAROUSEL_CONTROL

    # The chevron it shows, and the name it has, when it is given nothing.
    _chevron: ClassVar[str]
    _label: ClassVar[str]

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the button, a chevron named for what it does unless it is given children.

        Args:
            *children: What the button shows.
            **props: The properties of the button.

        Returns:
            The button.
        """
        if not children:
            children = (icon(cls._chevron),)
            props.setdefault("aria_label", cls._label)
        return super().create(*children, **props)


class CarouselPrevious(CarouselStepButton):
    """Shows the previous page. It stays focusable at the start, with ``aria-disabled``."""

    tag = "CarouselPrevious"

    _chevron: ClassVar[str] = _CHEVRON_LEFT
    _label: ClassVar[str] = "Previous slide"


class CarouselNext(CarouselStepButton):
    """Shows the next page. It stays focusable at the end, with ``aria-disabled``."""

    tag = "CarouselNext"

    _chevron: ClassVar[str] = _CHEVRON_RIGHT
    _label: ClassVar[str] = "Next slide"


class CarouselIndicatorGroup(SDKPart):
    """The dots of the pages: a tablist, one Tab stop on the current page."""

    library = _LIBRARY

    tag = "CarouselIndicatorGroup"

    styles: ClassVar[ComponentStyles] = CAROUSEL_INDICATOR_GROUP


class CarouselIndicator(SDKPart):
    """A dot that shows and selects a page. Those past the page count hide themselves."""

    library = _LIBRARY

    tag = "CarouselIndicator"

    styles: ClassVar[ComponentStyles] = CAROUSEL_INDICATOR

    page: Var[int] = field(
        doc="The page it shows and selects, from 1. Inferred from the order of the indicators when left out."
    )


class CarouselPlayToggle(CarouselButton):
    """Starts and stops rotation: a button showing play or pause unless it is given what to show."""

    tag = "CarouselPlayToggle"

    styles: ClassVar[ComponentStyles] = CAROUSEL_PLAY_TOGGLE

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the toggle, the icon of what pressing it does unless it is given children.

        Args:
            *children: What the toggle shows.
            **props: The properties of the toggle.

        Returns:
            The toggle.
        """
        if not children:
            children = (icon(_PLAY, "play"), icon(_PAUSE, "pause"))
            props.setdefault("aria_label", "Rotate slides")
        return super().create(*children, **props)


class Carousel(ComponentNamespace):
    """Slides one view at a time."""

    root = __call__ = staticmethod(CarouselRoot.create)
    viewport = staticmethod(CarouselViewport.create)
    content = staticmethod(CarouselContent.create)
    item = staticmethod(CarouselItem.create)
    previous = staticmethod(CarouselPrevious.create)
    next = staticmethod(CarouselNext.create)
    indicator_group = staticmethod(CarouselIndicatorGroup.create)
    indicator = staticmethod(CarouselIndicator.create)
    play_toggle = staticmethod(CarouselPlayToggle.create)


carousel = Carousel()
