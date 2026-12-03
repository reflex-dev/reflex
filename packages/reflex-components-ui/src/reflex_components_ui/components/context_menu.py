"""A context menu: the parts of ``@ui-sdk/react/menu``, at the pointer that asks for it.

UI SDK opens the menu on a right click, a long press, Shift+F10 or the
context-menu key over its area, beside the pointer, and does the rest of
what a dropdown menu does.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui._ui_sdk_parts import MenuVars
from reflex_components_ui.components._menu import (
    LIBRARY,
    MenuCheckboxItem,
    MenuContent,
    MenuGroup,
    MenuItem,
    MenuLabel,
    MenuRoot,
    MenuSeparator,
    MenuSubContent,
    MenuSubTrigger,
    raised,
)
from reflex_components_ui.components._sdk import COLLISION_PADDING, SDKPart
from reflex_components_ui.components.radio_group import HighLevelRadioGroup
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

LiteralCheckboxSize = Literal["1", "2", "3"]

LiteralCheckboxVariant = Literal["classic", "surface", "soft"]


class ContextMenuRoot(MenuRoot):
    """Menu representing a set of actions, displayed at the origin of a pointer right-click or long-press."""

    tag = "Menu"

    modal: Var[bool] = field(
        doc="The modality of the context menu. When set to true, interaction with outside elements will be disabled and only menu content will be visible to screen readers."
    )

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the open state changes."
    )

    dir: Var[LiteralDirType] = field(
        doc="The reading direction of submenus when applicable. If omitted, inherits globally from DirectionProvider or assumes LTR (left-to-right) reading mode."
    )


class ContextMenuTrigger(SDKPart):
    """Wraps the element that will open the context menu: it is rendered as it."""

    library = LIBRARY

    tag = "MenuContextTrigger"

    _renders_child: ClassVar[bool] = True

    disabled: Var[bool] = field(doc="Whether the trigger is disabled")


class ContextMenuContent(MenuContent):
    """The component that pops out when the context menu is open."""

    tag = "MenuContent"

    styles: ClassVar[ComponentStyles] = MENU_CONTENT

    # Where Radix Themes places a context menu: beside the pointer.
    _placement: ClassVar[dict[str, Any]] = {
        "side": "right",
        "align": "start",
        "sideOffset": 2,
        "collisionPadding": COLLISION_PADDING,
    }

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
        doc="The preferred side of the trigger to render against when open. Will be reversed when collisions occur and `avoid_collisions` is enabled."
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
        doc="Fired when focus moves back after closing."
    )

    on_escape_key_down: EventHandler[no_args_event_spec] = field(
        doc="Fired when the escape key is pressed."
    )

    on_pointer_down_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when a pointer down event happens outside the context menu."
    )

    on_focus_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when focus moves outside the context menu."
    )

    on_interact_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when the pointer interacts outside the context menu."
    )

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the menu, placed as Radix Themes places a context menu.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, as far up as the padding of the menu where it is given no
            offset along the pointer, so that the text of its first item is at
            the pointer.
        """
        tag = super()._render(props)
        if self.align_offset is not None:
            return tag
        return tag.add_props(alignOffset=raised(self.size))


class ContextMenuSub(MenuRoot):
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


class ContextMenuSubTrigger(MenuSubTrigger):
    """An item that opens a submenu."""

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )

    disabled: Var[bool] = field(doc="Whether the trigger is disabled")

    text_value: Var[str] = field(
        doc="Optional text used for typeahead purposes. By default the typeahead behavior will use the .textContent of the item. Use this when the content is complex, or you have non-textual content inside."
    )


class ContextMenuSubContent(MenuSubContent):
    """The component that pops out when a submenu is open."""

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
        doc="Fired when a pointer down event happens outside the context menu."
    )

    on_focus_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when focus moves outside the context menu."
    )

    on_interact_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when interacting outside the context menu."
    )


class ContextMenuItem(MenuItem):
    """The component that contains the context menu items."""

    color_scheme: Var[LiteralAccentColor] = field(doc="Override theme color for button")

    shortcut: Var[str] = field(doc="Shortcut to render a menu item as a link")

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )

    disabled: Var[bool] = field(
        doc="When true, prevents the user from interacting with the item."
    )

    text_value: Var[str] = field(
        doc="Optional text used for typeahead purposes. By default the typeahead behavior will use the content of the item. Use this when the content is complex, or you have non-textual content inside."
    )

    on_select: EventHandler[no_args_event_spec] = field(
        doc="Fired when the item is selected."
    )


class ContextMenuSeparator(MenuSeparator):
    """Separates items in a context menu."""


class ContextMenuCheckbox(MenuCheckboxItem):
    """The component that contains the checkbox."""

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior."
    )

    size: Var[Responsive[LiteralCheckboxSize]] = field(doc='Checkbox size "1" - "3"')

    variant: Var[LiteralCheckboxVariant] = field(
        doc='Variant of checkbox: "classic" | "surface" | "soft"'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="Override theme color for checkbox"
    )

    high_contrast: Var[bool] = field(
        doc="Whether to render the checkbox with higher contrast color against background"
    )

    default_checked: Var[bool] = field(doc="Whether the checkbox is checked by default")

    checked: Var[bool] = field(doc="Whether the checkbox is checked")

    disabled: Var[bool] = field(doc="Whether the checkbox is disabled")

    required: Var[bool] = field(doc="Whether the checkbox is required")

    name: Var[str] = field(
        doc="The name of the checkbox control when submitting the form."
    )

    value: Var[str] = field(
        doc="The value of the checkbox control when submitting the form."
    )

    on_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the checkbox is checked or unchecked."
    )

    shortcut: Var[str] = field(doc="Text to render as shortcut.")


class ContextMenuLabel(MenuLabel):
    """The component that contains the label."""

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )


class ContextMenuGroup(MenuGroup):
    """The component that contains the group."""

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )


class ContextMenuRadioGroup(MenuGroup):
    """The component that contains context menu radio items."""

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )

    value: Var[str] = field(doc="The value of the selected item in the group.")

    on_change: EventHandler[with_details(passthrough_event_spec(str))] = field(
        doc="Fired when the value of the radio group changes."
    )


class ContextMenuRadioItem(HighLevelRadioGroup):
    """The component that contains context menu radio items."""

    color_scheme: Var[LiteralAccentColor] = field(
        doc="Override theme color for Dropdown Menu Content"
    )

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior. Defaults to False."
    )

    value: Var[str] = field(doc="The unique value of the item.")

    disabled: Var[bool] = field(
        doc="When true, prevents the user from interacting with the item."
    )

    on_select: EventHandler[no_args_event_spec] = field(
        doc="Event handler called when the user selects an item (via mouse or keyboard). Calling event.preventDefault in this handler will prevent the context menu from closing when selecting that item."
    )

    text_value: Var[str] = field(
        doc="Optional text used for typeahead purposes. By default the typeahead behavior will use the .textContent of the item. Use this when the content is complex, or you have non-textual content inside."
    )


class ContextMenu(ComponentNamespace):
    """Menu representing a set of actions, displayed at the origin of a pointer right-click or long-press."""

    # The CSS variables UI SDK sets on the parts, as values of a style.
    vars = MenuVars

    root = staticmethod(ContextMenuRoot.create)
    trigger = staticmethod(ContextMenuTrigger.create)
    content = staticmethod(ContextMenuContent.create)
    sub = staticmethod(ContextMenuSub.create)
    sub_trigger = staticmethod(ContextMenuSubTrigger.create)
    sub_content = staticmethod(ContextMenuSubContent.create)
    item = staticmethod(ContextMenuItem.create)
    separator = staticmethod(ContextMenuSeparator.create)
    checkbox = staticmethod(ContextMenuCheckbox.create)
    label = staticmethod(ContextMenuLabel.create)
    group = staticmethod(ContextMenuGroup.create)
    radio_group = staticmethod(ContextMenuRadioGroup.create)
    radio = staticmethod(ContextMenuRadioItem.create)


context_menu = ContextMenu()
