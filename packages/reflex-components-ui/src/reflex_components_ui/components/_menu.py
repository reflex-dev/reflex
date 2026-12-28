"""What the menus share: the parts of ``@ui-sdk/react/menu``, in the look of Radix Themes.

UI SDK opens a menu in the top layer, beside its trigger or at the pointer,
moves through its items with the keys and by typing, opens its sub-menus,
checks its checkbox items and closes it on Escape, on a press outside and
on a choice. The content hands its look to its items and its sub-menus,
as Radix does through a context.
"""

from __future__ import annotations

from typing import Any, ClassVar

from reflex_base.components.component import Component
from reflex_base.components.tags import CommonTag
from reflex_base.vars.base import Var, get_unique_variable_name

from reflex_components_ui.base import Part, UIComponent
from reflex_components_ui.components._group import descendants, literal
from reflex_components_ui.components._sdk import (
    COLLISION_PADDING,
    PlacedContent,
    PopupRootPart,
    SDKPart,
    entry,
)
from reflex_components_ui.components.select import (
    _CHECK,
    _icon,  # pyright: ignore[reportAttributeAccessIssue]
)
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.menu import (
    CHECK_STRUCTURE,
    MENU_GROUP,
    MENU_ITEM,
    MENU_LABEL,
    MENU_SEPARATOR,
    MENU_SUB_CONTENT,
)

LIBRARY = entry("menu")

# The chevron of an item that opens a sub-menu, as Radix Themes draws it.
_CHEVRON = (
    "M3.23826 0.201711C3.54108 -0.0809141 4.01567 -0.0645489 4.29829 0.238264"
    "L7.79829 3.98826C8.06724 4.27642 8.06724 4.72359 7.79829 5.01174"
    "L4.29829 8.76174C4.01567 9.06455 3.54108 9.08092 3.23826 8.79829"
    "C2.93545 8.51567 2.91909 8.04108 3.20171 7.73826L6.22409 4.5"
    "L3.20171 1.26174C2.91909 0.958928 2.93545 0.484337 3.23826 0.201711Z"
)


def raised(size: Any) -> int | Var[int]:
    """Get how far up a menu goes for the text of its first item to be level.

    A sub-menu, and a context menu, are as far up as the padding of the menu,
    so that the text of their first item is level with what opens them.

    Args:
        size: The size of the menu.

    Returns:
        The offset along what opens the menu, in pixels: worked out in the
        browser for a size bound to state.
    """
    size = literal(size)
    if isinstance(size, Var):
        return Var(
            f'({size!s} === "1" ? -4 : -8)',
            _var_type=int,
            _var_data=size._get_all_var_data(),
        )
    return -4 if size == "1" else -8


class MenuRoot(PopupRootPart):
    """A menu or a sub-menu: no element, the root of its parts."""

    library = LIBRARY

    # The arrow keys stop at the ends, as in Radix: UI SDK goes round.
    _defaults: ClassVar[dict[str, Any]] = {"loop": False}

    def _exclude_props(self) -> list[str]:
        """Keep the direction off the menu, which is no element.

        Returns:
            The props read as styles, and ``dir``: UI SDK reads the direction
            of the page around the menu.
        """
        return [*super()._exclude_props(), "dir"]


class MenuContent(PlacedContent):
    """The content of a menu or a sub-menu, its items inside what scrolls them."""

    library = LIBRARY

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
        indented = False
        for member in descendants(
            self,
            (MenuItemPart, MenuContent),  # pyright: ignore[reportArgumentType]
            MenuContent,
        ):
            if isinstance(member, MenuSubContent):
                member._inherit(self)
            else:
                member._join(self)
                indented = indented or isinstance(member, MenuCheckboxItem)
        self._indented = indented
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


class MenuSubContent(MenuContent):
    """The content of a sub-menu, which takes the look of the menu it opens from."""

    tag = "MenuSubContent"

    styles: ClassVar[ComponentStyles] = MENU_SUB_CONTENT

    # Where Radix Themes places a sub-menu.
    _placement: ClassVar[dict[str, Any]] = {
        "sideOffset": 1,
        "collisionPadding": COLLISION_PADDING,
    }

    def _inherit(self, menu: MenuContent) -> None:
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
            The tag, as far up as the padding of the menu where it is given no
            offset along its trigger.
        """
        tag = super()._render(props)
        if getattr(self, "align_offset", None) is not None:
            return tag
        return tag.add_props(alignOffset=raised(getattr(self, "size", None)))


class MenuLookPart(SDKPart):
    """A part whose style table reads the look of the menu it is in.

    The content hands it its variant and whether it is high contrast, as
    Radix hands them down, as ``_variant`` and ``_contrast``.
    """

    def _post_init(self, *args, **kwargs):
        """Initialize the part, as one outside a menu.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # The look of the menu the part is in, which Radix hands down.
        self._variant: Any = None
        self._contrast: Any = None
        super()._post_init(*args, **kwargs)

    def _join(self, menu: MenuContent) -> None:
        """Take the look of the menu the part is in.

        Args:
            menu: The content of the menu.
        """
        self._variant, self._contrast = menu._look
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]


class MenuItemPart(MenuLookPart):
    """An item of a menu, which its menu gives its look."""

    library = LIBRARY

    styles: ClassVar[ComponentStyles] = MENU_ITEM

    _sdk_names: ClassVar[dict[str, str]] = {"textValue": "label"}

    def _exclude_props(self) -> list[str]:
        """Keep the props UI SDK has no use for off the item.

        Returns:
            The props read as styles, ``as_child`` and the shortcut, which is
            shown: a shortcut of UI SDK is a key it binds.
        """
        return [*super()._exclude_props(), "as_child", "shortcut"]


def _shortcut(shortcut: Any) -> list[Component]:
    """Create the shortcut an item shows after what it shows.

    Args:
        shortcut: The shortcut the item names, or None.

    Returns:
        The shortcut, when it has one.
    """
    if shortcut is None:
        return []
    return [Part.create(shortcut, part="shortcut", tag="div")]


class MenuItem(MenuItemPart):
    """An item of a menu, which runs when it is chosen."""

    tag = "MenuItem"

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create an item, with its shortcut after what it shows.

        Args:
            *children: What the item shows.
            **props: The properties of the item.

        Returns:
            The item.
        """
        return super().create(*children, *_shortcut(props.get("shortcut")), **props)


class MenuCheckboxItem(MenuItemPart):
    """An item of a menu that is checked or not."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "checked",
            "checked",
            "onCheckedChange",
            "on_change",
        ),
    )

    tag = "MenuCheckboxItem"

    _structure: ClassVar[ComponentStyles | None] = CHECK_STRUCTURE

    _sdk_names: ClassVar[dict[str, str]] = {
        "textValue": "label",
        "onChange": "onCheckedChange",
    }

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a checkbox item: the check, what it shows and its shortcut.

        Args:
            *children: What the item shows.
            **props: The properties of the item.

        Returns:
            The item.
        """
        return super().create(
            Part.create(
                _icon("check", _CHECK, fillRule="evenodd", clipRule="evenodd"),
                part="indicator",
                tag="span",
            ),
            *children,
            *_shortcut(props.get("shortcut")),
            **props,
        )

    def _post_init(self, *args, **kwargs):
        """Initialize the item, with the value UI SDK keeps its state under.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        # UI SDK keeps whether an item is checked under its value, at the
        # root of the menu, while the item unmounts with the closed menu: an
        # item given none has one of its own that stays the same when it
        # mounts again, as each item of Radix is checked alone.
        self._key = get_unique_variable_name()

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the item, which closes its menu when it is chosen, as in Radix.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: UI SDK keeps a menu open on a checkbox item by default.
        """
        tag = super()._render(props).add_props(closeOnSelect=True)
        if getattr(self, "value", None) is not None:
            return tag
        if self.key is None:
            return tag.add_props(value=self._key)
        # The item of a list: its key, the index of its row, tells it apart
        # from the items the other rows render.
        key = Var.create(self.key)
        return tag.add_props(
            value=Var(
                _js_expr=f'("{self._key}-" + {key!s})',
                _var_type=str,
                _var_data=key._get_all_var_data(),
            )
        )

    def _exclude_props(self) -> list[str]:
        """Keep the props of a checkbox that an item has no use for off it.

        Returns:
            The props read as styles, and those of a form control.
        """
        return [
            *super()._exclude_props(),
            "size",
            "variant",
            "high_contrast",
            "required",
            "name",
        ]


class MenuSubTrigger(MenuItemPart):
    """An item that opens a sub-menu, with the chevron that says so."""

    tag = "MenuSubTrigger"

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
        """Keep ``text_value`` off the item: UI SDK finds it by its text.

        Returns:
            The props read as styles, and ``text_value``.
        """
        return [*super()._exclude_props(), "text_value"]


class MenuSeparator(SDKPart):
    """A line between items."""

    library = LIBRARY

    tag = "MenuSeparator"

    styles: ClassVar[ComponentStyles] = MENU_SEPARATOR


class MenuLabel(UIComponent):
    """A label of a group of items, which cannot be chosen.

    It is an element of its own, as in Radix, and may be anywhere in a menu:
    UI SDK's label names a group, and must be inside it.
    """

    tag = "div"

    styles: ClassVar[ComponentStyles] = MENU_LABEL

    def _exclude_props(self) -> list[str]:
        """Keep ``as_child`` off the label.

        Returns:
            The props read as styles, and ``as_child``.
        """
        return [*super()._exclude_props(), "as_child"]


class MenuGroup(SDKPart):
    """A group of items, named by its label."""

    library = LIBRARY

    tag = "MenuGroup"

    styles: ClassVar[ComponentStyles] = MENU_GROUP

    def _exclude_props(self) -> list[str]:
        """Keep ``as_child`` and a value off the group.

        Returns:
            The props read as styles, ``as_child`` and ``value``.
        """
        return [*super()._exclude_props(), "as_child", "value"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the group.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag. A value it changes is the business of its items, so a
            change inside it says nothing.
        """
        tag = super()._render(props)
        return tag.set(
            props={
                name: value for name, value in tag.props.items() if name != "onChange"
            }
        )
