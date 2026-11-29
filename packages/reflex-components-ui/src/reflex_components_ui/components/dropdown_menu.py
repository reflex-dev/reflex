"""A dropdown menu: the parts of ``@ui-sdk/react/menu``, in the look of Radix Themes.

UI SDK opens the menu in the top layer beside its trigger, places it,
moves through its items with the keys and by typing, opens its sub-menus
and closes it on Escape, on a press outside and on a choice.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.base import Part
from reflex_components_ui.components._group import descendants, literal
from reflex_components_ui.components._sdk import (
    PlacedContent,
    PopupRootPart,
    SDKPart,
    entry,
)
from reflex_components_ui.components.select import (
    _icon,  # pyright: ignore[reportAttributeAccessIssue]
)
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.menu import (
    MENU_SEPARATOR,
    SDK_DROPDOWN_MENU_CONTENT,
    SDK_MENU_ITEM,
    SDK_MENU_SUB_CONTENT,
)
from reflex_components_ui.themes import LiteralAccentColor

LiteralDirType = Literal["ltr", "rtl"]

LiteralSizeType = Literal["1", "2"]

LiteralVariantType = Literal["solid", "soft"]

LiteralSideType = Literal["top", "right", "bottom", "left"]

LiteralAlignType = Literal["start", "center", "end"]

LiteralStickyType = Literal[
    "partial",
    "always",
]

_LIBRARY = entry("menu")

# The chevron of an item that opens a sub-menu, as Radix Themes draws it.
_CHEVRON = (
    "M3.23826 0.201711C3.54108 -0.0809141 4.01567 -0.0645489 4.29829 0.238264"
    "L7.79829 3.98826C8.06724 4.27642 8.06724 4.72359 7.79829 5.01174"
    "L4.29829 8.76174C4.01567 9.06455 3.54108 9.08092 3.23826 8.79829"
    "C2.93545 8.51567 2.91909 8.04108 3.20171 7.73826L6.22409 4.5"
    "L3.20171 1.26174C2.91909 0.958928 2.93545 0.484337 3.23826 0.201711Z"
)

# What Radix Themes gives the content of a menu and of a sub-menu: the room
# beside what opens it and the room it keeps from the edges of the viewport.
_COLLISION_PADDING = 10


class MenuRootPart(PopupRootPart):
    """A menu or a sub-menu: no element, the root of its parts."""

    library = _LIBRARY

    # The arrow keys stop at the ends, as in Radix: UI SDK goes round.
    _defaults: ClassVar[dict[str, Any]] = {"loop": False}


class DropdownMenuRoot(MenuRootPart):
    """The Dropdown Menu Root Component."""

    tag = "Menu"

    default_open: Var[bool] = field(
        doc="The open state of the dropdown menu when it is initially rendered. Use when you do not need to control its open state."
    )

    open: Var[bool] = field(
        doc="The controlled open state of the dropdown menu. Must be used in conjunction with onOpenChange."
    )

    modal: Var[bool] = field(
        doc="The modality of the dropdown menu. When set to true, interaction with outside elements will be disabled and only menu content will be visible to screen readers. Defaults to True."
    )

    dir: Var[LiteralDirType] = field(
        doc="The reading direction of submenus when applicable. If omitted, inherits globally from DirectionProvider or assumes LTR (left-to-right) reading mode."
    )

    on_open_change: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Fired when the open state changes."
    )

    def _exclude_props(self) -> list[str]:
        """Keep the direction off the menu, which is no element.

        Returns:
            The props read as styles, and ``dir``: UI SDK reads the direction
            of the page around the menu.
        """
        return [*super()._exclude_props(), "dir"]


class DropdownMenuTrigger(SDKPart):
    """The button that toggles the dropdown menu."""

    library = _LIBRARY

    tag = "MenuTrigger"

    _renders_child: ClassVar[bool] = True

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )


class MenuContentPart(PlacedContent):
    """The content of a menu or a sub-menu, its items inside what scrolls them."""

    library = _LIBRARY

    _sdk_names: ClassVar[dict[str, str]] = {"forceMount": "keepMounted"}

    # Whether the arrow keys go round: a prop of the menu in UI SDK.
    _root_props: ClassVar[tuple[str, ...]] = ("loop",)

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the content, its items inside the element that scrolls them.

        Args:
            *children: The items.
            **props: The properties of the content.

        Returns:
            The content.
        """
        return super().create(
            Part.create(
                Part.create(*children, part="viewport", tag="div"),
                part="scroll",
                tag="div",
            ),
            **props,
        )

    def _post_init(self, *args, **kwargs):
        """Initialize the content, and give its items its look.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # Whether the menu has checkbox items, which leave room for a check.
        self._indented: Any = None
        super()._post_init(*args, **kwargs)
        self._look: tuple[Any, Any] = (
            getattr(self, "variant", None),
            getattr(self, "high_contrast", None),
        )
        self._join_items()

    def _join_items(self) -> None:
        """Give the items of the menu its look, those of its sub-menus too."""
        for member in descendants(
            self,
            (MenuItemPart, MenuContentPart),  # pyright: ignore[reportArgumentType]
            MenuContentPart,
        ):
            if isinstance(member, DropdownMenuSubContent):
                member._inherit(self)
            else:
                member._join(self)
        self._indented = False
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]

    def _exclude_props(self) -> list[str]:
        """Keep the props UI SDK has no use for off the content.

        Returns:
            The props read as styles, and those of the placement of Radix that
            UI SDK does not have: it always keeps a menu in the viewport.
        """
        return [
            *super()._exclude_props(),
            "as_child",
            "avoid_collisions",
            "sticky",
            "hide_when_detached",
        ]


class DropdownMenuContent(MenuContentPart):
    """The Dropdown Menu Content component that pops out when the dropdown menu is open."""

    tag = "MenuContent"

    # Where Radix Themes places a dropdown menu.
    _placement: ClassVar[dict[str, Any]] = {
        "side": "bottom",
        "align": "start",
        "sideOffset": 4,
        "collisionPadding": _COLLISION_PADDING,
    }

    styles: ClassVar[ComponentStyles] = SDK_DROPDOWN_MENU_CONTENT

    size: Var[Responsive[LiteralSizeType]] = field(
        doc='Dropdown Menu Content size "1" - "2"'
    )

    variant: Var[LiteralVariantType] = field(
        doc='Variant of Dropdown Menu Content: "solid" | "soft"'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="Override theme color for Dropdown Menu Content"
    )

    high_contrast: Var[bool] = field(
        doc="Renders the Dropdown Menu Content in higher contrast"
    )

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )

    loop: Var[bool] = field(
        doc="When True, keyboard navigation will loop from last item to first, and vice versa. Defaults to False."
    )

    force_mount: Var[bool] = field(
        doc="Used to force mounting when more control is needed. Useful when controlling animation with React animation libraries."
    )

    side: Var[LiteralSideType] = field(
        doc='The preferred side of the trigger to render against when open. Will be reversed when collisions occur and `avoid_collisions` is enabled. Defaults to "bottom".'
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

    sticky: Var[LiteralStickyType] = field(
        doc='The sticky behavior on the align axis. "partial" will keep the content in the boundary as long as the trigger is at least partially in the boundary whilst "always" will keep the content in the boundary regardless. Defaults to "partial".'
    )

    hide_when_detached: Var[bool] = field(
        doc="Whether to hide the content when the trigger becomes fully occluded. Defaults to False."
    )

    on_close_auto_focus: EventHandler[no_args_event_spec] = field(
        doc="Fired when the dialog is closed."
    )

    on_escape_key_down: EventHandler[no_args_event_spec] = field(
        doc="Fired when the escape key is pressed."
    )

    on_pointer_down_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when the pointer is down outside the dialog."
    )

    on_focus_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when focus moves outside the dialog."
    )

    on_interact_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when the pointer interacts outside the dialog."
    )


class MenuItemPart(SDKPart):
    """An item of a menu, which its menu gives its look."""

    library = _LIBRARY

    styles: ClassVar[ComponentStyles] = SDK_MENU_ITEM

    def _post_init(self, *args, **kwargs):
        """Initialize the item, as one outside a menu.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # The look of the menu the item is in, which Radix hands down.
        self._variant: Any = None
        self._contrast: Any = None
        super()._post_init(*args, **kwargs)

    def _join(self, menu: MenuContentPart) -> None:
        """Take the look of the menu the item is in.

        Args:
            menu: The content of the menu.
        """
        self._variant, self._contrast = menu._look
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]


class DropdownMenuSubTrigger(MenuItemPart):
    """An item that opens a submenu."""

    tag = "MenuSubTrigger"

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )

    disabled: Var[bool] = field(
        doc="When true, prevents the user from interacting with the item."
    )

    text_value: Var[str] = field(
        doc="Optional text used for typeahead purposes. By default the typeahead behavior will use the .textContent of the item. Use this when the content is complex, or you have non-textual content inside."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the item, with the chevron that says it opens a sub-menu.

        Args:
            *children: What the item shows.
            **props: The properties of the item.

        Returns:
            The item.
        """
        return super().create(
            *children,
            Part.create(_icon("chevron", _CHEVRON), part="shortcut", tag="div"),
            **props,
        )

    def _exclude_props(self) -> list[str]:
        """Keep the props UI SDK has no use for off the item.

        Returns:
            The props read as styles, ``as_child`` and ``text_value``.
        """
        return [*super()._exclude_props(), "as_child", "text_value"]


class DropdownMenuSub(MenuRootPart):
    """Contains all the parts of a submenu."""

    tag = "MenuSub"

    open: Var[bool] = field(
        doc="The controlled open state of the submenu. Must be used in conjunction with `on_open_change`."
    )

    default_open: Var[bool] = field(
        doc="The open state of the submenu when it is initially rendered. Use when you do not need to control its open state."
    )

    on_open_change: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Fired when the open state changes."
    )


class DropdownMenuSubContent(MenuContentPart):
    """The component that pops out when a submenu is open. Must be rendered inside DropdownMenuSub."""

    tag = "MenuSubContent"

    # Where Radix Themes places a sub-menu.
    _placement: ClassVar[dict[str, Any]] = {
        "sideOffset": 1,
        "collisionPadding": _COLLISION_PADDING,
    }

    styles: ClassVar[ComponentStyles] = SDK_MENU_SUB_CONTENT

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )

    loop: Var[bool] = field(
        doc="When True, keyboard navigation will loop from last item to first, and vice versa. Defaults to False."
    )

    force_mount: Var[bool] = field(
        doc="Used to force mounting when more control is needed. Useful when controlling animation with React animation libraries."
    )

    side_offset: Var[float | int] = field(
        doc="The distance in pixels from the trigger. Defaults to 0."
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

    sticky: Var[LiteralStickyType] = field(
        doc='The sticky behavior on the align axis. "partial" will keep the content in the boundary as long as the trigger is at least partially in the boundary whilst "always" will keep the content in the boundary regardless. Defaults to "partial".'
    )

    hide_when_detached: Var[bool] = field(
        doc="Whether to hide the content when the trigger becomes fully occluded. Defaults to False."
    )

    on_escape_key_down: EventHandler[no_args_event_spec] = field(
        doc="Fired when the escape key is pressed."
    )

    on_pointer_down_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when the pointer is down outside the dialog."
    )

    on_focus_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when focus moves outside the dialog."
    )

    on_interact_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when the pointer interacts outside the dialog."
    )

    def _inherit(self, menu: MenuContentPart) -> None:
        """Take the look of the menu the sub-menu opens from, as in Radix.

        Args:
            menu: The content of that menu.
        """
        self._look = menu._look
        self.size = getattr(menu, "size", None)
        self._join_items()

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the content, placed as Radix Themes places a sub-menu.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: as far up as the padding of the menu, where it is given
            no offset along its trigger, so that the text of its first item
            is level with the item it opens from.
        """
        tag = super()._render(props)
        if self.align_offset is not None:
            return tag
        size = literal(getattr(self, "size", None))
        return tag.add_props(alignOffset=-4 * int(size if size in ("1", "2") else 2))


class DropdownMenuItem(MenuItemPart):
    """The Dropdown Menu Item Component."""

    tag = "MenuItem"

    _sdk_names: ClassVar[dict[str, str]] = {"textValue": "label"}

    color_scheme: Var[LiteralAccentColor] = field(
        doc="Override theme color for Dropdown Menu Item"
    )

    shortcut: Var[str] = field(doc="Shortcut to render a menu item as a link")

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )

    disabled: Var[bool] = field(
        doc="When true, prevents the user from interacting with the item."
    )

    text_value: Var[str] = field(
        doc="Optional text used for typeahead purposes. By default the typeahead behavior will use the .textContent of the item. Use this when the content is complex, or you have non-textual content inside."
    )

    on_select: EventHandler[no_args_event_spec] = field(
        doc="Fired when the item is selected."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create an item, with its shortcut after what it shows.

        Args:
            *children: What the item shows.
            **props: The properties of the item.

        Returns:
            The item.
        """
        shortcut = props.get("shortcut")
        after = (
            []
            if shortcut is None
            else [Part.create(shortcut, part="shortcut", tag="div")]
        )
        return super().create(*children, *after, **props)

    def _exclude_props(self) -> list[str]:
        """Keep the props UI SDK has no use for off the item.

        Returns:
            The props read as styles, ``as_child`` and the shortcut, which is
            shown: a shortcut of UI SDK is a key it binds.
        """
        return [*super()._exclude_props(), "as_child", "shortcut"]


class DropdownMenuSeparator(SDKPart):
    """Dropdown Menu Separator Component. Used to visually separate items in the dropdown menu."""

    library = _LIBRARY

    tag = "MenuSeparator"

    styles: ClassVar[ComponentStyles] = MENU_SEPARATOR


class DropdownMenu(ComponentNamespace):
    """DropdownMenu components namespace."""

    root = staticmethod(DropdownMenuRoot.create)
    trigger = staticmethod(DropdownMenuTrigger.create)
    content = staticmethod(DropdownMenuContent.create)
    sub_trigger = staticmethod(DropdownMenuSubTrigger.create)
    sub = staticmethod(DropdownMenuSub.create)
    sub_content = staticmethod(DropdownMenuSubContent.create)
    item = staticmethod(DropdownMenuItem.create)
    separator = staticmethod(DropdownMenuSeparator.create)


menu = dropdown_menu = DropdownMenu()
