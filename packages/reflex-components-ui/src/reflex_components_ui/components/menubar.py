"""A menubar: a row of menus with one tab stop, as in a desktop application.

The bar is ``Menubar`` of ``@ui-sdk/react/menubar``, and each menu in it the
parts of ``@ui-sdk/react/menu``, which join the bar on their own. UI SDK
moves between the triggers with the arrow keys, opens a menu with Enter,
Space or the arrow towards it, switches the open menu when the pointer goes
to another trigger, and does the rest of what a menu does. The menus have
the look of ``rx.ui.dropdown_menu``.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_base.vars.object import ObjectVar
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.base import Part
from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._menu import (
    LIBRARY,
    MenuCheckboxItem,
    MenuContent,
    MenuItemPart,
    MenuRoot,
    MenuSeparator,
    MenuSubContent,
    MenuSubTrigger,
)
from reflex_components_ui.components._sdk import COLLISION_PADDING, SDKPart, entry
from reflex_components_ui.components.select import (
    _CHECK,  # pyright: ignore[reportAttributeAccessIssue]
    _icon,  # pyright: ignore[reportAttributeAccessIssue]
)
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.menu import MENU_CONTENT, MENU_GROUP, MENU_LABEL
from reflex_components_ui.styles.menubar import (
    MENUBAR,
    MENUBAR_ITEM_ICON,
    MENUBAR_ITEM_INDICATOR,
    MENUBAR_SHORTCUT,
    MENUBAR_TRIGGER,
)
from reflex_components_ui.themes import LiteralAccentColor

LiteralMenubarSize = Literal["1", "2", "3"]
LiteralMenubarVariant = Literal["surface", "soft", "ghost"]
LiteralOrientation = Literal["horizontal", "vertical"]
LiteralContentSize = Literal["1", "2"]
LiteralContentVariant = Literal["solid", "soft"]
LiteralSide = Literal["top", "right", "bottom", "left"]
LiteralAlign = Literal["start", "center", "end"]


def checked_change(
    checked: Var[bool], details: ObjectVar[dict[str, Any]]
) -> tuple[Var[bool], Var[str]]:
    """Read a change of a checkbox item of a menu: whether it is checked, and which.

    Args:
        checked: Whether the item is now checked.
        details: The details of the change, with the value of the item.

    Returns:
        Whether it is checked, and the value of the item.
    """
    return checked, details.value.to(str)


def value_change(
    value: Var[str], details: ObjectVar[dict[str, Any]]
) -> tuple[Var[str], Var[str]]:
    """Read a change of a radio group of a menu: the value, and which group.

    Args:
        value: The value now selected.
        details: The details of the change, with the name of the group.

    Returns:
        The value, and the name of the group.
    """
    return value, details.group.to(str)


def dismiss_attempt(details: ObjectVar[dict[str, Any]]) -> tuple[Var[str]]:
    """Read a dismissal that was refused: why it was asked for.

    Args:
        details: The details, with the reason.

    Returns:
        The reason, such as ``"escape-key"``.
    """
    return (details.reason.to(str),)


class MenubarRoot(SDKPart):
    """A row of menus with one tab stop, which sizes their triggers."""

    library = entry("menubar")

    tag = "Menubar"

    styles: ClassVar[ComponentStyles] = MENUBAR

    orientation: Var[LiteralOrientation] = field(
        doc='Which arrow keys move between the menus: "horizontal" (left and right) or "vertical" (up and down). A vertical bar opens its menus to the side.'
    )

    loop: Var[bool] = field(
        doc="Whether the arrow keys wrap from the last menu to the first. Defaults to True."
    )

    disabled: Var[bool] = field(
        doc="Stops every menu from opening. The triggers stay focusable with aria-disabled."
    )

    modal: Var[bool | Literal["pointer"]] = field(
        doc='The modal setting of every menu that sets none: "pointer" (the default) makes an outside press only close the menu, True also makes the rest of the page inert, False lets outside presses reach what they hit.'
    )

    size: Var[Responsive[LiteralMenubarSize]] = field(
        doc='The size of the bar and its triggers: "1" - "3".'
    )

    variant: Var[LiteralMenubarVariant] = field(
        doc='The look of the bar: "surface" (the default), "soft" or "ghost".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the trigger whose menu is open."
    )


class MenubarMenu(MenuRoot):
    """A menu of the bar: no element, the root of its trigger and its content."""

    tag = "Menu"

    # UI SDK's own defaults: a menu of a bar is no Radix menu.
    _defaults: ClassVar[dict[str, Any]] = {}

    open: Var[bool] = field(
        doc="Whether the menu is open. Pass it with on_open_change to control the menu."
    )

    default_open: Var[bool] = field(
        doc="Whether the menu is open at first, when uncontrolled."
    )

    loop: Var[bool] = field(
        doc="Whether the arrow keys wrap from the last item to the first."
    )

    delay: Var[int] = field(
        doc="Milliseconds the pointer rests on a submenu trigger before its submenu opens."
    )

    modal: Var[bool | Literal["pointer"]] = field(
        doc="The modal setting of this menu, over the one of the bar."
    )

    dismissible: Var[bool] = field(
        doc="Whether Escape, an outside press or focus leaving can close the menu. Pass False while it holds unsaved work, and ask in on_dismiss_attempt."
    )

    pending_announcement: Var[str] = field(
        doc="What screen readers hear once an item has been pending for a second."
    )

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the menu opens or closes, with whether it is open."
    )

    on_open_change_complete: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Fired once the menu has finished opening or closing, after its animation."
    )

    on_action: EventHandler[passthrough_event_spec(str)] = field(
        doc="Fired when a plain item of the menu or its submenus is chosen, with the value of the item."
    )

    on_checked_change: EventHandler[checked_change] = field(
        doc="Fired when a checkbox item of the menu or its submenus toggles, with whether it is checked and, to a handler that takes two, the value of the item."
    )

    on_value_change: EventHandler[value_change] = field(
        doc="Fired when a radio group of the menu or its submenus changes, with the value and, to a handler that takes two, the name of the group."
    )

    on_dismiss_attempt: EventHandler[dismiss_attempt] = field(
        doc="Fired when dismissible refused a dismissal made on purpose, with its reason."
    )


class MenubarTrigger(SDKPart):
    """The button of the bar that opens its menu."""

    library = LIBRARY

    tag = "MenuTrigger"

    styles: ClassVar[ComponentStyles] = MENUBAR_TRIGGER

    disabled: Var[bool] = field(
        doc="Stops the trigger from opening its menu. In a menubar it stays focusable with aria-disabled."
    )

    focusable_when_disabled: Var[bool] = field(
        doc="Keeps a disabled trigger in the tab order with aria-disabled instead of the native attribute."
    )

    shortcut: Var[str] = field(
        doc='A keyboard shortcut that opens the menu from anywhere, like "mod+j". mod is Command on Apple platforms and Control elsewhere.'
    )


class MenubarContent(MenuContent):
    """The popup of a menu, which holds its items, beside its trigger."""

    tag = "MenuContent"

    styles: ClassVar[ComponentStyles] = MENU_CONTENT

    # Where a menu of the bar opens: lined up with the start of its trigger,
    # on the side UI SDK chooses for the orientation of the bar.
    _placement: ClassVar[dict[str, Any]] = {
        "align": "start",
        "sideOffset": 4,
        "collisionPadding": COLLISION_PADDING,
    }

    size: Var[Responsive[LiteralContentSize]] = field(
        doc='The size of the menu: "1" or "2".'
    )

    variant: Var[LiteralContentVariant] = field(
        doc='How a highlighted item looks: "solid" (the default) or "soft".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of a highlighted item."
    )

    high_contrast: Var[bool] = field(
        doc="Whether a highlighted item has higher contrast."
    )

    side: Var[LiteralSide] = field(
        doc="Which side of the trigger the menu opens on. Flips when there is no room."
    )

    align: Var[LiteralAlign] = field(
        doc='How the menu lines up with its trigger along that side. Defaults to "start".'
    )

    side_offset: Var[float | int] = field(
        doc="The gap between the trigger and the menu, in pixels. Defaults to 4."
    )

    align_offset: Var[float | int] = field(
        doc="The shift along the trigger, in pixels."
    )

    collision_padding: Var[float | int] = field(
        doc="The space to keep from the edges of the viewport, in pixels. Defaults to 10."
    )

    arrow_padding: Var[float | int] = field(
        doc="The space to keep between an arrow and the corners of the menu, in pixels."
    )

    anchor: Var[str] = field(
        doc="A CSS selector of the element to place the menu against, instead of its trigger."
    )

    final_focus: Var[str] = field(
        doc='Where the focus goes when the menu closes with the focus inside it: "trigger", "none" or a CSS selector.'
    )

    keep_mounted: Var[bool] = field(
        doc="Whether the menu stays in the page, hidden, while closed."
    )

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the content, with the side it is given.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: the side is a variant of the style table, so not
            rendered by it.
        """
        tag = super()._render(props)
        if self.side is not None:
            tag = tag.add_props(side=self.side)
        return tag


class MenubarItem(MenuItemPart):
    """An action of a menu, which runs when it is chosen."""

    tag = "MenuItem"

    value: Var[str] = field(doc="Handed to the menu's on_action when the item runs.")

    label: Var[str] = field(
        doc="The text typeahead matches, when what the item shows is not plain text."
    )

    disabled: Var[bool] = field(
        doc="Keeps the item focusable but stops it from running."
    )

    destructive: Var[bool] = field(
        doc="Marks the item as dangerous, like Delete, with data-destructive."
    )

    shortcut: Var[str] = field(
        doc='A keyboard shortcut like "mod+n", shown after the item\'s text as ⌘N or Ctrl+N and said in aria-keyshortcuts.'
    )

    close_on_select: Var[bool] = field(
        doc="Whether running the item closes the menu. Defaults to True."
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the item, such as red for a destructive one."
    )

    on_select: EventHandler[no_args_event_spec] = field(
        doc="Fired when the item is chosen, by the pointer or the keyboard."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create an item, whose shortcut UI SDK shows after its text.

        The item is marked for the rule of the base stylesheet that places
        the keys UI SDK renders, an element no class of rx.ui reaches.

        Args:
            *children: What the item shows.
            **props: The properties of the item.

        Returns:
            The item.
        """
        props.setdefault("custom_attrs", {}).setdefault("data-rx-menu-item", "")
        return super().create(*children, **props)

    def _exclude_props(self) -> list[str]:
        """Hand the shortcut to UI SDK, which binds it and says it.

        Returns:
            The props read as styles and ``as_child``.
        """
        return [prop for prop in super()._exclude_props() if prop != "shortcut"]


class _CheckedItem(MenuCheckboxItem):
    """An item that is checked or not, with a check before its text."""

    label: Var[str] = field(
        doc="The text typeahead matches, when what the item shows is not plain text."
    )

    disabled: Var[bool] = field(
        doc="Keeps the item focusable but stops it from being chosen."
    )

    close_on_select: Var[bool] = field(
        doc="Whether choosing the item closes the menu. Defaults to False."
    )

    color_scheme: Var[LiteralAccentColor] = field(doc="The accent color of the item.")

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the item, with a check before its text unless it has an indicator.

        Args:
            *children: What the item shows.
            **props: The properties of the item.

        Returns:
            The item.
        """
        own = any(
            isinstance(child, MenubarItemIndicator)
            or next(descendants(child, MenubarItemIndicator, _CheckedItem), None)
            is not None
            for child in children
            if isinstance(child, Component)
        )
        check = (
            []
            if own
            else [
                Part.create(
                    _icon("check", _CHECK, fillRule="evenodd", clipRule="evenodd"),
                    part="indicator",
                    tag="span",
                )
            ]
        )
        return super(MenuCheckboxItem, cls).create(*check, *children, **props)

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the item, which closes its menu only when it is told to.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with UI SDK's default of keeping the menu open.
        """
        tag = super()._render(props)
        rendered = {
            name: value for name, value in tag.props.items() if name != "closeOnSelect"
        }
        if self.close_on_select is not None:
            rendered["closeOnSelect"] = self.close_on_select
        return tag.set(props=rendered)


class MenubarCheckboxItem(_CheckedItem):
    """An item that checks and unchecks an option."""

    tag = "MenuCheckboxItem"

    value: Var[str] = field(
        doc="Identifies the item in the menu's on_checked_change. One of its own is given where it has none."
    )

    checked: Var[bool] = field(
        doc="Whether the item is checked. Pass it with on_checked_change to control it."
    )

    default_checked: Var[bool] = field(
        doc="Whether the item is checked at first, when uncontrolled."
    )

    on_checked_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the item toggles, with whether it is checked."
    )


class MenubarRadioItem(_CheckedItem):
    """An item of a radio group: choosing it selects its value."""

    tag = "MenuRadioItem"

    value: Var[str] = field(doc="Selected in the group when the item is chosen.")


class MenubarRadioGroup(SDKPart):
    """Radio items that share one value."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
    )

    library = LIBRARY

    tag = "MenuRadioGroup"

    styles: ClassVar[ComponentStyles] = MENU_GROUP

    value: Var[str | None] = field(
        doc="The selected value. Pass it with on_value_change to control the group. None selects nothing."
    )

    default_value: Var[str | None] = field(
        doc="The value selected at first, when uncontrolled."
    )

    name: Var[str] = field(doc="Identifies the group in the menu's on_value_change.")

    on_value_change: EventHandler[with_details(passthrough_event_spec(str))] = field(
        doc="Fired when the selection changes, with the selected value."
    )


class MenubarItemIndicator(SDKPart):
    """The check or dot of a checkbox or radio item, shown while it is checked."""

    library = LIBRARY

    tag = "MenuItemIndicator"

    styles: ClassVar[ComponentStyles] = MENUBAR_ITEM_INDICATOR

    keep_mounted: Var[bool] = field(
        doc="Whether the indicator stays in the page while its item is unchecked."
    )


class MenubarItemIcon(SDKPart):
    """An icon inside an item, which screen readers and typeahead skip."""

    library = LIBRARY

    tag = "MenuItemIcon"

    styles: ClassVar[ComponentStyles] = MENUBAR_ITEM_ICON

    mirror: Var[bool] = field(
        doc="Flips the icon in right-to-left text, for icons that point a way."
    )


class MenubarShortcut(SDKPart):
    """The keys of a shortcut, like ⌘S, hidden from screen readers.

    An item given a ``shortcut`` shows its keys itself; this part shows keys
    an app writes, after the text of an item without one.
    """

    library = LIBRARY

    tag = "MenuShortcut"

    styles: ClassVar[ComponentStyles] = MENUBAR_SHORTCUT


class MenubarGroup(SDKPart):
    """A group of items, named by its label."""

    library = LIBRARY

    tag = "MenuGroup"

    styles: ClassVar[ComponentStyles] = MENU_GROUP


class MenubarGroupLabel(SDKPart):
    """The heading of a group, which names it."""

    library = LIBRARY

    tag = "MenuGroupLabel"

    styles: ClassVar[ComponentStyles] = MENU_LABEL


class MenubarSeparator(MenuSeparator):
    """A line between items or groups."""


class MenubarSub(MenuRoot):
    """A submenu: no element, the root of its trigger and its content."""

    tag = "MenuSub"

    _defaults: ClassVar[dict[str, Any]] = {}

    open: Var[bool] = field(
        doc="Whether the submenu is open. Pass it with on_open_change to control it."
    )

    default_open: Var[bool] = field(
        doc="Whether the submenu is open at first, when uncontrolled."
    )

    loop: Var[bool] = field(
        doc="Whether the arrow keys wrap from the last item to the first."
    )

    delay: Var[int] = field(
        doc="Milliseconds the pointer rests on the trigger before the submenu opens."
    )

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the submenu opens or closes, with whether it is open."
    )

    on_open_change_complete: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Fired once the submenu has finished opening or closing."
    )


class MenubarSubTrigger(MenuSubTrigger):
    """The item that opens its submenu, with a chevron after its text."""

    disabled: Var[bool] = field(
        doc="Keeps the item focusable but stops it from opening its submenu."
    )


class MenubarSubContent(MenuSubContent):
    """The popup of a submenu, beside its trigger, in the look of its menu."""

    side_offset: Var[float | int] = field(
        doc="The gap between the trigger and the submenu, in pixels."
    )

    align_offset: Var[float | int] = field(
        doc="The shift along the trigger, in pixels. By default its first item lines up with the trigger."
    )

    collision_padding: Var[float | int] = field(
        doc="The space to keep from the edges of the viewport, in pixels."
    )

    arrow_padding: Var[float | int] = field(
        doc="The space to keep between an arrow and the corners of the submenu, in pixels."
    )

    final_focus: Var[str] = field(
        doc='Where the focus goes when the submenu closes with the focus inside it: "trigger", "none" or a CSS selector.'
    )

    keep_mounted: Var[bool] = field(
        doc="Whether the submenu stays in the page, hidden, while closed."
    )


class Menubar(ComponentNamespace):
    """A row of menus with one tab stop."""

    root = __call__ = staticmethod(MenubarRoot.create)
    menu = staticmethod(MenubarMenu.create)
    trigger = staticmethod(MenubarTrigger.create)
    content = staticmethod(MenubarContent.create)
    item = staticmethod(MenubarItem.create)
    checkbox_item = staticmethod(MenubarCheckboxItem.create)
    radio_group = staticmethod(MenubarRadioGroup.create)
    radio_item = staticmethod(MenubarRadioItem.create)
    item_indicator = staticmethod(MenubarItemIndicator.create)
    item_icon = staticmethod(MenubarItemIcon.create)
    shortcut = staticmethod(MenubarShortcut.create)
    group = staticmethod(MenubarGroup.create)
    group_label = staticmethod(MenubarGroupLabel.create)
    separator = staticmethod(MenubarSeparator.create)
    sub = staticmethod(MenubarSub.create)
    sub_trigger = staticmethod(MenubarSubTrigger.create)
    sub_content = staticmethod(MenubarSubContent.create)


menubar = Menubar()
