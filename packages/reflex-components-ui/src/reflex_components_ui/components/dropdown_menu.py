"""A dropdown menu: the parts of ``@ui-sdk/react/menu``, in the look of Radix Themes.

UI SDK opens the menu in the top layer beside its trigger, places it,
moves through its items with the keys and by typing, opens its sub-menus
and closes it on Escape, on a press outside and on a choice.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import ComponentNamespace, field
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui._ui_sdk_parts import MenuVars
from reflex_components_ui.components._menu import (
    LIBRARY,
    MenuContent,
    MenuGroup,
    MenuItem,
    MenuLabel,
    MenuRoot,
    MenuSeparator,
    MenuSubContent,
    MenuSubTrigger,
)
from reflex_components_ui.components._sdk import COLLISION_PADDING, SDKPart
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.menu import MENU_CONTENT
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


class DropdownMenuRoot(MenuRoot):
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

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the open state changes."
    )


class DropdownMenuTrigger(SDKPart):
    """The button that toggles the dropdown menu."""

    library = LIBRARY

    tag = "MenuTrigger"

    _renders_child: ClassVar[bool] = True

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )


class DropdownMenuContent(MenuContent):
    """The Dropdown Menu Content component that pops out when the dropdown menu is open."""

    tag = "MenuContent"

    # Where Radix Themes places a dropdown menu.
    _placement: ClassVar[dict[str, Any]] = {
        "side": "bottom",
        "align": "start",
        "sideOffset": 4,
        "collisionPadding": COLLISION_PADDING,
    }

    styles: ClassVar[ComponentStyles] = MENU_CONTENT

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


class DropdownMenuSubTrigger(MenuSubTrigger):
    """An item that opens a submenu."""

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )

    disabled: Var[bool] = field(
        doc="When true, prevents the user from interacting with the item."
    )

    text_value: Var[str] = field(
        doc="Optional text used for typeahead purposes. By default the typeahead behavior will use the .textContent of the item. Use this when the content is complex, or you have non-textual content inside."
    )


class DropdownMenuSub(MenuRoot):
    """Contains all the parts of a submenu."""

    tag = "MenuSub"

    open: Var[bool] = field(
        doc="The controlled open state of the submenu. Must be used in conjunction with `on_open_change`."
    )

    default_open: Var[bool] = field(
        doc="The open state of the submenu when it is initially rendered. Use when you do not need to control its open state."
    )

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the open state changes."
    )


class DropdownMenuSubContent(MenuSubContent):
    """The component that pops out when a submenu is open. Must be rendered inside DropdownMenuSub."""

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


class DropdownMenuItem(MenuItem):
    """The Dropdown Menu Item Component."""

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


class DropdownMenuSeparator(MenuSeparator):
    """Dropdown Menu Separator Component. Used to visually separate items in the dropdown menu."""


class DropdownMenuLabel(MenuLabel):
    """A label in a dropdown menu, which cannot be chosen."""

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )


class DropdownMenuGroup(MenuGroup):
    """A group of items in a dropdown menu."""

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )


class DropdownMenu(ComponentNamespace):
    """DropdownMenu components namespace."""

    # The CSS variables UI SDK sets on the parts, as values of a style.
    vars = MenuVars

    root = staticmethod(DropdownMenuRoot.create)
    trigger = staticmethod(DropdownMenuTrigger.create)
    content = staticmethod(DropdownMenuContent.create)
    sub_trigger = staticmethod(DropdownMenuSubTrigger.create)
    sub = staticmethod(DropdownMenuSub.create)
    sub_content = staticmethod(DropdownMenuSubContent.create)
    item = staticmethod(DropdownMenuItem.create)
    separator = staticmethod(DropdownMenuSeparator.create)
    label = staticmethod(DropdownMenuLabel.create)
    group = staticmethod(DropdownMenuGroup.create)


menu = dropdown_menu = DropdownMenu()
