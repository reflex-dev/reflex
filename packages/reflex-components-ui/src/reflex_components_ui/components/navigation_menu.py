"""A navigation menu: site links, and triggers that show panels of links.

The parts are those of ``@ui-sdk/react/navigation-menu``: UI SDK opens a
panel on a press or under the pointer, moves between the triggers with the
arrow keys, closes the panel on Escape, on a press outside and on a link,
places it, and marks the current page with ``aria-current``.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui.components._as_child import AsChildPart
from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._sdk import COLLISION_PADDING, SDKPart, entry
from reflex_components_ui.components.select import (
    _CHEVRON,  # pyright: ignore[reportAttributeAccessIssue]
    _icon,  # pyright: ignore[reportAttributeAccessIssue]
)
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.navigation_menu import (
    NAVIGATION_MENU,
    NAVIGATION_MENU_CONTENT,
    NAVIGATION_MENU_INDICATOR,
    NAVIGATION_MENU_ITEM,
    NAVIGATION_MENU_LINK,
    NAVIGATION_MENU_LINK_ICON,
    NAVIGATION_MENU_LIST,
    NAVIGATION_MENU_TRIGGER,
    NAVIGATION_MENU_VIEWPORT,
)
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("navigation-menu")

LiteralSide = Literal["top", "right", "bottom", "left"]
LiteralAlign = Literal["start", "center", "end"]


def _on_value_change(value: Var[str | None]) -> tuple[Var[str | None]]:
    """Hand over the value of the open item, or None when every panel closes.

    Args:
        value: The value UI SDK gives.

    Returns:
        The value.
    """
    return (value,)


class NavigationMenuRoot(SDKPart, elements.Nav):
    """The navigation. Name it with aria_label."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
    )

    library = _LIBRARY

    tag = "NavigationMenu"

    styles: ClassVar[ComponentStyles] = NAVIGATION_MENU

    value: Var[str | None] = field(
        doc="The open item's value. Pass it with on_value_change to control the menu. None closes every panel."
    )

    default_value: Var[str | None] = field(
        doc="The item open at first, when uncontrolled."
    )

    delay: Var[int] = field(
        doc="Milliseconds the pointer rests on a trigger before its panel opens."
    )

    close_delay: Var[int] = field(
        doc="Milliseconds before the open panel closes once the pointer leaves its trigger and the panel."
    )

    open_on_hover: Var[bool] = field(
        doc="Whether resting the pointer on a trigger opens its panel. False makes a click-only menu."
    )

    close_on_select: Var[bool] = field(
        doc="Whether pressing a link closes the menu. A link's own close_on_select wins."
    )

    orientation: Var[Literal["horizontal", "vertical"]] = field(
        doc="Which arrow keys move between the top-level items, and the side panels open on."
    )

    size: Var[Responsive[Literal["1", "2"]]] = field(
        doc='The size of the triggers, the links and the panels: "1" or "2".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the current page's link and of the indicator."
    )

    on_value_change: EventHandler[with_details(_on_value_change)] = field(
        doc="Fired when an item opens, with its value, or the open one closes, with None."
    )

    on_open_change_complete: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Fired once the menu has finished opening or closing, after its animation."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the menu, and tell its panels whether a viewport holds them.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        if next(descendants(self, NavigationMenuViewport, NavigationMenuRoot), None):
            for content in descendants(self, NavigationMenuContent, NavigationMenuRoot):
                content._viewport = "true"
                content._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]


class NavigationMenuList(SDKPart):
    """The list of the top-level items."""

    library = _LIBRARY

    tag = "NavigationMenuList"

    styles: ClassVar[ComponentStyles] = NAVIGATION_MENU_LIST


class NavigationMenuItem(SDKPart):
    """An item: a trigger and its panel, or a plain link."""

    library = _LIBRARY

    tag = "NavigationMenuItem"

    styles: ClassVar[ComponentStyles] = NAVIGATION_MENU_ITEM

    value: Var[str] = field(
        doc="Identifies the item, for value and on_value_change. Generated when left out."
    )


class NavigationMenuTrigger(SDKPart, elements.Button):
    """The button that shows its item's panel, with a chevron after its text."""

    library = _LIBRARY

    tag = "NavigationMenuTrigger"

    styles: ClassVar[ComponentStyles] = NAVIGATION_MENU_TRIGGER

    disabled: Var[bool] = field(doc="Stops the trigger from opening its panel.")

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the trigger, its text followed by the chevron that turns over.

        Args:
            *children: What the trigger shows.
            **props: The properties of the trigger.

        Returns:
            The trigger.
        """
        return super().create(*children, _icon("icon", _CHEVRON), **props)


class _Placed(SDKPart):
    """A popup of the menu, placed beside the trigger of the open item."""

    library = _LIBRARY

    side: Var[LiteralSide] = field(
        doc="Which side of the trigger it opens on: below a horizontal menu, at the inline end of a vertical one. Flips when there isn't room."
    )

    align: Var[LiteralAlign] = field(
        doc="How it lines up with the trigger along that side."
    )

    side_offset: Var[int] = field(doc="Gap between the trigger and it, in pixels.")

    align_offset: Var[int] = field(doc="Shift along the trigger, in pixels.")

    collision_padding: Var[int] = field(
        doc="Space to keep from the viewport edges, in pixels."
    )

    arrow_padding: Var[int] = field(
        doc="Space to keep between an arrow and the popup's corners, in pixels."
    )

    anchor: Var[str] = field(
        doc="A CSS selector of the element to place it against instead of its trigger."
    )

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the popup, placed as Radix Themes places a popover.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with ``side`` and ``align``, which are variants of the
            style table, and the gap and the room of Radix Themes where it is
            given none.
        """
        tag = super()._render(props)
        placement: dict[str, Any] = {
            name: value
            for name, value in (("side", self.side), ("align", self.align))
            if value is not None
        }
        if self.side_offset is None:
            placement["sideOffset"] = 8
        if self.collision_padding is None:
            placement["collisionPadding"] = COLLISION_PADDING
        return tag.add_props(**placement)


class NavigationMenuContent(_Placed):
    """The panel of an item, shown in the viewport, or beside its trigger without one."""

    tag = "NavigationMenuContent"

    styles: ClassVar[ComponentStyles] = NAVIGATION_MENU_CONTENT

    keep_mounted: Var[bool] = field(
        doc="Whether the content stays in the page, hidden, while its item is closed, so crawlers and the server's HTML have it."
    )

    hidden_until_found: Var[bool] = field(
        doc='Whether closed content stays findable with hidden="until-found", so find in page opens its item. Implies keep_mounted.'
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the content, outside a viewport, and draw its links as rows.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # Whether a viewport of the menu holds the content: set by the root.
        self._viewport: Any = None
        super()._post_init(*args, **kwargs)
        for link in descendants(self, NavigationMenuLink, NavigationMenuContent):
            link._in_content = "true"
            link._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]


class NavigationMenuLink(AsChildPart, elements.A):
    """A link: a button of the list, or a row of a panel. Use as_child to render an rx.link."""

    library = _LIBRARY

    tag = "NavigationMenuLink"

    styles: ClassVar[ComponentStyles] = NAVIGATION_MENU_LINK

    current: Var[bool] = field(
        doc='Whether the link is the current page. Sets aria-current="page" and data-current.'
    )

    close_on_select: Var[bool] = field(
        doc="Whether pressing the link closes the menu. Overrides the menu's close_on_select."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the link, as one of the list.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # Whether the link is a row of a panel: set by its content.
        self._in_content: Any = None
        super()._post_init(*args, **kwargs)


class NavigationMenuLinkIcon(SDKPart):
    """An icon of a link, which lines up the links that have one."""

    library = _LIBRARY

    tag = "NavigationMenuLinkIcon"

    styles: ClassVar[ComponentStyles] = NAVIGATION_MENU_LINK_ICON

    mirror: Var[bool] = field(
        doc="Flips the icon in right-to-left text, for icons that point a way, like arrows."
    )


class NavigationMenuViewport(_Placed):
    """The one popup that holds whichever panel is open, and follows its size."""

    tag = "NavigationMenuViewport"

    styles: ClassVar[ComponentStyles] = NAVIGATION_MENU_VIEWPORT


class NavigationMenuIndicator(SDKPart):
    """A line under the open trigger, or the current page's link."""

    library = _LIBRARY

    tag = "NavigationMenuIndicator"

    styles: ClassVar[ComponentStyles] = NAVIGATION_MENU_INDICATOR


class NavigationMenu(ComponentNamespace):
    """Site links, and triggers that show panels of links."""

    root = __call__ = staticmethod(NavigationMenuRoot.create)
    list = staticmethod(NavigationMenuList.create)
    item = staticmethod(NavigationMenuItem.create)
    trigger = staticmethod(NavigationMenuTrigger.create)
    content = staticmethod(NavigationMenuContent.create)
    link = staticmethod(NavigationMenuLink.create)
    link_icon = staticmethod(NavigationMenuLinkIcon.create)
    viewport = staticmethod(NavigationMenuViewport.create)
    indicator = staticmethod(NavigationMenuIndicator.create)


navigation_menu = NavigationMenu()
