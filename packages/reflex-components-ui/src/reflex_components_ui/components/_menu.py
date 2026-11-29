"""What the menus share: a popover of items, its sub-menus, and its script."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, ClassVar

from reflex_base.components.component import Component
from reflex_base.components.tags import CommonTag
from reflex_base.vars.base import LiteralVar, Var
from reflex_components_core.base.fragment import Fragment

from reflex_components_ui.base import Part, UIComponent
from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._popup import (
    PopupContent,
    PopupPart,
    PopupRoot,
    PopupTrigger,
)
from reflex_components_ui.components._script import listen, script
from reflex_components_ui.components.select import (
    _CHECK,
    _icon,  # pyright: ignore[reportAttributeAccessIssue]
)
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.menu import (
    MENU_GROUP,
    MENU_ITEM,
    MENU_LABEL,
    MENU_SEPARATOR,
    MENU_SUB_CONTENT,
)

# The chevron of an item that opens a sub-menu, as Radix Themes draws it.
_CHEVRON = (
    "M3.23826 0.201711C3.54108 -0.0809141 4.01567 -0.0645489 4.29829 0.238264"
    "L7.79829 3.98826C8.06724 4.27642 8.06724 4.72359 7.79829 5.01174"
    "L4.29829 8.76174C4.01567 9.06455 3.54108 9.08092 3.23826 8.79829"
    "C2.93545 8.51567 2.91909 8.04108 3.20171 7.73826L6.22409 4.5"
    "L3.20171 1.26174C2.91909 0.958928 2.93545 0.484337 3.23826 0.201711Z"
)


class MenuTrigger(PopupTrigger):
    """What opens a menu: its child, a button the browser opens the menu from."""

    _haspopup: ClassVar[str] = "menu"

    def _exclude_props(self) -> list[str]:
        """Keep ``as_child`` off the element: the trigger is always its child.

        Returns:
            The props read as styles, and ``as_child``.
        """
        return [*super()._exclude_props(), "as_child"]

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the trigger, its script included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        yield script("menu", "menuTrigger")

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the trigger.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: its child, which opens its menu with a press, and with
            Enter, Space and the down arrow on the first item.
        """
        return listen(
            super()._render(props), script("menu", "menuTrigger"), "onKeyDown"
        )


class MenuArea(PopupTrigger):
    """What a context menu opens on: its child, where the pointer asks for it."""

    def _join(self, root: Any, name: Any, on_open_change: Any) -> None:
        """Take the id of the menu the element opens.

        Args:
            root: The context menu.
            name: The id of the menu.
            on_open_change: What the menu does when it opens or closes.
        """
        self._popup = {"data-rx-opens": name}

    def _exclude_props(self) -> list[str]:
        """Keep ``disabled`` off the element, which says it otherwise.

        Returns:
            The props read as styles, and ``disabled``.
        """
        return [*super()._exclude_props(), "disabled"]

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the element, its script included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        yield script("menu", "menuContext")

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the element.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: its child, which opens its menu where the pointer or
            the keyboard asks for one, unless it is disabled.
        """
        tag = UIComponent._render(self, props).add_props(**{
            "data-state": "closed",
            **self._popup,
        })
        disabled = getattr(self, "disabled", None)
        if disabled is not None:
            disabled = LiteralVar.create(disabled)
            tag = tag.add_props(**{
                "data-disabled": Var(
                    f'({disabled!s} ? "" : undefined)',
                    _var_data=disabled._get_all_var_data(),
                )
            })
        return listen(tag, script("menu", "menuContext"), "onContextMenu")


class MenuItem(UIComponent):
    """An item of a menu, which its menu gives its look."""

    tag = "div"

    styles: ClassVar[ComponentStyles] = MENU_ITEM

    # What the item is to assistive technology.
    _role: ClassVar[str] = "menuitem"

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
        return super().create(*children, *cls._after(shortcut), **props)

    @classmethod
    def _after(cls, shortcut: Any) -> list[Component]:
        """Create what comes after what the item shows.

        Args:
            shortcut: The shortcut the item names, or None.

        Returns:
            The shortcut, when it has one.
        """
        if shortcut is None:
            return []
        return [Part.create(shortcut, part="shortcut", tag="div")]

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

    def _join(self, menu: MenuContent) -> None:
        """Take the look of the menu the item is in.

        Args:
            menu: The content of the menu.
        """
        self._variant, self._contrast = menu._look
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]

    def _exclude_props(self) -> list[str]:
        """Keep the props that are no attributes off the element.

        Returns:
            The props read as styles, and the ones the item renders itself.
        """
        return [
            *super()._exclude_props(),
            "shortcut",
            "text_value",
            "disabled",
            "as_child",
        ]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the item.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: an item its menu moves the focus to, which says when it
            is disabled and what it is found by.
        """
        disabled = getattr(self, "disabled", None)
        text = getattr(self, "text_value", None)
        attributes: dict[str, Any] = {"role": self._role, "tabIndex": -1}
        if disabled is not None:
            attributes["aria-disabled"] = disabled
        if text is not None:
            attributes["data-text-value"] = text
        tag = super()._render(props)
        rendered = dict(tag.props)
        # A choice is a press on the item, or Enter or Space on it.
        if "onSelect" in rendered:
            rendered["onClick"] = rendered.pop("onSelect")
        return tag.set(props=rendered).add_props(**attributes)


class MenuCheckboxItem(MenuItem):
    """An item of a menu that is checked or not."""

    _role: ClassVar[str] = "menuitemcheckbox"

    @classmethod
    def _after(cls, shortcut: Any) -> list[Component]:
        """Create what comes after what the item shows.

        Args:
            shortcut: The shortcut the item names, or None.

        Returns:
            The check, shown while the item is checked, and the shortcut.
        """
        return [
            Part.create(
                _icon("check", _CHECK, fillRule="evenodd", clipRule="evenodd"),
                part="indicator",
                tag="span",
            ),
            *super()._after(shortcut),
        ]

    def _exclude_props(self) -> list[str]:
        """Keep the state of the item off the element, which says it otherwise.

        Returns:
            The props read as styles, and the ones the item renders itself.
        """
        return [
            *super()._exclude_props(),
            "checked",
            "default_checked",
            "size",
            "variant",
            "high_contrast",
            "required",
            "name",
            "value",
        ]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the item.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: an item that says whether it is checked, and that its
            script checks and unchecks.
        """
        checked = getattr(self, "checked", None)
        if checked is None:
            checked = getattr(self, "default_checked", None)
        if checked is None:
            checked = LiteralVar.create(False)
        checked = LiteralVar.create(checked)
        tag = super()._render(props)
        rendered = dict(tag.props)
        change = rendered.pop("onChange", None)
        tag = tag.set(props=rendered).add_props(**{
            "aria-checked": checked,
            "data-state": Var(f'({checked!s} ? "checked" : "unchecked")'),
        })
        return listen(
            tag,
            script("menu", "menuCheck"),
            "onClick",
            arguments=(change, getattr(self, "checked", None) is not None),
        )

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the item, its script included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        yield script("menu", "menuCheck")


class MenuSubTrigger(PopupPart, MenuItem):
    """An item that opens a sub-menu."""

    @classmethod
    def _after(cls, shortcut: Any) -> list[Component]:
        """Create what comes after what the item shows.

        Args:
            shortcut: Nothing: the item has none.

        Returns:
            The chevron that says it opens a sub-menu.
        """
        return [Part.create(_icon("chevron", _CHEVRON), part="shortcut", tag="div")]

    def _join(self, root: Any, name: Any = None, on_open_change: Any = None) -> None:
        """Take the look of its menu, or the id of the sub-menu it opens.

        Args:
            root: The content of the menu the item is in, or its sub-menu.
            name: The id of the sub-menu.
            on_open_change: What the sub-menu does when it opens or closes.
        """
        if isinstance(root, MenuContent):
            MenuItem._join(self, root)
            return
        self._popup = {
            "data-rx-opens": name,
            "aria-controls": name,
            "aria-haspopup": "menu",
            "aria-expanded": False,
            "data-state": "closed",
        }

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the item.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: an item that says which sub-menu it opens.
        """
        return super()._render(props).add_props(**self._popup)


class MenuLabel(UIComponent):
    """A label of a group of items, which cannot be chosen."""

    tag = "div"

    styles: ClassVar[ComponentStyles] = MENU_LABEL

    def _exclude_props(self) -> list[str]:
        """Keep the props that are no attributes off the element.

        Returns:
            The props read as styles, and ``as_child``.
        """
        return [*super()._exclude_props(), "as_child"]


class MenuGroup(UIComponent):
    """A group of items."""

    tag = "div"

    styles: ClassVar[ComponentStyles] = MENU_GROUP

    def _exclude_props(self) -> list[str]:
        """Keep the props that are no attributes off the element.

        Returns:
            The props read as styles, ``as_child`` and a value.
        """
        return [*super()._exclude_props(), "as_child", "value"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the group.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: a group, to assistive technology. A value it changes is
            the business of its items, so a change inside it says nothing.
        """
        tag = super()._render(props)
        rendered = {
            name: value for name, value in tag.props.items() if name != "onChange"
        }
        return tag.set(props=rendered).add_props(role="group")


class MenuSeparator(UIComponent):
    """A line between items."""

    tag = "div"

    styles: ClassVar[ComponentStyles] = MENU_SEPARATOR

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the separator.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: a separator, to assistive technology.
        """
        return (
            super()
            ._render(props)
            .add_props(role="separator", **{"aria-orientation": "horizontal"})
        )


class MenuContent(PopupContent):
    """A native popover of items, whose script moves through them."""

    _role: ClassVar[str | None] = "menu"

    _script: ClassVar[tuple[str, ...]] = (
        "menu",
        "menuSync",
        "menuEvent",
        "onBeforeToggle",
        "onToggle",
        "onKeyDown",
        "onClick",
        "onPointerMove",
        "onPointerLeave",
        "onBlur",
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a menu, its items inside the element that scrolls them.

        Args:
            *children: The items.
            **props: The properties of the menu.

        Returns:
            The menu.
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
        """Initialize the menu, and give its items its look.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # Whether the menu has checkbox items, which leave room for a check.
        self._indented: Any = None
        super()._post_init(*args, **kwargs)
        # The look the items of the menu take: its variant and its contrast.
        self._look: tuple[Any, Any] = (
            getattr(self, "variant", None),
            getattr(self, "high_contrast", None),
        )
        self._join_items()

    def _join_items(self) -> None:
        """Give the items of the menu its look, those of its sub-menus too."""
        indented = False
        for member in descendants(self, (MenuItem, MenuContent), MenuContent):  # pyright: ignore[reportArgumentType]
            if isinstance(member, MenuSubContent):
                member._inherit(self)
            elif isinstance(member, MenuItem):
                member._join(self)
                indented = indented or isinstance(member, MenuCheckboxItem)
        self._indented = indented
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]

    def _exclude_props(self) -> list[str]:
        """Keep the props that are no attributes off the element.

        Returns:
            The props read as styles, and the ones the menu renders itself.
        """
        return [*super()._exclude_props(), "loop", "as_child"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the menu.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: a popover with the role of a menu, which says whether
            its arrows go round.
        """
        tag = super()._render(props)
        loop = getattr(self, "loop", None)
        return tag if loop is None else tag.add_props(**{"data-loop": loop})


class MenuSub(PopupRoot):
    """Contains all the parts of a submenu."""

    _prefix: ClassVar[str] = "rx-menu-sub"


class MenuSubContent(MenuContent):
    """The component that pops out when a submenu is open."""

    styles: ClassVar[ComponentStyles] = MENU_SUB_CONTENT

    def _inherit(self, menu: MenuContent) -> None:
        """Take the look of the menu the sub-menu opens from, as in Radix.

        Args:
            menu: The content of that menu.
        """
        self._look = menu._look
        self.size = getattr(menu, "size", None)
        self._join_items()


class MenuPoint(UIComponent):
    """Where a context menu opens: an element of no size its script moves to the pointer."""

    tag = "span"

    styles: ClassVar[ComponentStyles] = {
        "base": {
            "position": "fixed",
            "width": "0",
            "height": "0",
            "pointer_events": "none",
        }
    }

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the point.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: nothing to assistive technology.
        """
        return super()._render(props).add_props(**{"aria-hidden": True})


def at_point(content: Component) -> Component:
    """Put a menu after the point it opens at.

    Args:
        content: The menu.

    Returns:
        The point, then the menu.
    """
    return Fragment.create(MenuPoint.create(), content)
