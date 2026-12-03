"""A trigger menu: suggestions at the caret when a trigger such as @ or / is typed.

The parts are those of ``@ui-sdk/react/trigger-menu``: UI SDK matches the
trigger in the field, opens the list at the caret, narrows it as the query
is typed, moves the highlight with the arrow keys while the focus stays in
the field, asks for a command's arguments, and inserts the choice. The list
has the look of ``rx.ui.dropdown_menu``.
"""

from __future__ import annotations

import functools
from collections.abc import Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var, VarData
from reflex_base.vars.object import ObjectVar
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._menu import MenuContent, MenuItemPart
from reflex_components_ui.components._sdk import (
    COLLISION_PADDING,
    SDKPart,
    element,
    entry,
)
from reflex_components_ui.components.menubar import dismiss_attempt
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.menu import (
    MENU_CONTENT,
    MENU_GROUP,
    MENU_LABEL,
    MENU_SEPARATOR,
)
from reflex_components_ui.styles.menubar import MENUBAR_ITEM_ICON
from reflex_components_ui.styles.trigger_menu import (
    TRIGGER_MENU_EMPTY,
    TRIGGER_MENU_HINT,
    TRIGGER_MENU_INPUT,
    TRIGGER_MENU_LIST,
    TRIGGER_MENU_STATUS,
)
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("trigger-menu")

LiteralInputSize = Literal["1", "2", "3"]
LiteralInputVariant = Literal["surface", "soft"]
LiteralContentSize = Literal["1", "2"]
LiteralContentVariant = Literal["solid", "soft"]
LiteralSide = Literal["top", "right", "bottom", "left"]
LiteralAlign = Literal["start", "center", "end"]
LiteralStatus = Literal["idle", "loading", "error"]


def open_change(
    open: Var[bool], details: ObjectVar[dict[str, Any]]
) -> tuple[Var[bool], Var[str | None]]:
    """Read a change of the menu: whether it is open, and for which trigger.

    Args:
        open: Whether the menu is now open.
        details: The details of the change, with the trigger.

    Returns:
        Whether it is open, and the trigger, such as ``"@"``, or None.
    """
    return open, details.trigger.to(str)


def query_change(
    query: Var[str], details: ObjectVar[dict[str, Any]]
) -> tuple[Var[str], Var[str], Var[str | None]]:
    """Read a change of the query: the text after the trigger, which trigger, and argument.

    Args:
        query: The text after the trigger.
        details: The details of the change.

    Returns:
        The query, the trigger, and the argument being typed or None.
    """
    return query, details.trigger.to(str), details.argument.to(str)


def select(
    value: Var[str], details: ObjectVar[dict[str, Any]]
) -> tuple[Var[str], Var[dict[str, str]]]:
    """Read a choice: the value of the item, and the arguments typed for it.

    Args:
        value: The value of the chosen item.
        details: The details of the choice.

    Returns:
        The value, and the arguments by their names.
    """
    return value, details.arguments.to(dict)


class TriggerMenuRoot(SDKPart):
    """Opens suggestions at the caret when a trigger such as @, / or # is typed.

    No element: the root of the field and the list.
    """

    library = _LIBRARY

    tag = "TriggerMenu"

    triggers: Var[Sequence[dict[str, Any]]] = field(
        doc='The texts that open the menu, and what each lists: dicts with "char" (such as "@"), and optionally "items" (strings, or dicts with "value", "label", "keywords", "disabled", "after" and "arguments"), "boundary" ("start", "line", "word" or "anywhere"), "spaces", "max_length" and "type".'
    )

    open: Var[bool] = field(
        doc="Whether the menu is open. Pass it with on_open_change to control it; it shows only while there is a match."
    )

    status: Var[LiteralStatus] = field(
        doc='Whether items that come from outside are "idle", "loading" or failed ("error"), for the status and the empty part.'
    )

    auto_highlight: Var[bool] = field(
        doc="Whether the first match is highlighted, so Enter and Tab choose it."
    )

    loop: Var[bool] = field(
        doc="Whether the arrow keys wrap from the last item to the first."
    )

    shortcut: Var[str] = field(
        doc="Reopens a match dismissed with Escape. Control+Space by default."
    )

    dismissible: Var[bool] = field(
        doc="Whether Escape, an outside press or focus leaving can close the menu."
    )

    pending_announcement: Var[str] = field(
        doc="What screen readers hear once a choice has been pending for a second."
    )

    on_open_change: EventHandler[open_change] = field(
        doc="Fired when the menu opens or closes, with whether it is open and, to a handler that takes two, the trigger."
    )

    on_open_change_complete: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Fired once the menu has finished opening or closing, after its animation."
    )

    on_query_change: EventHandler[query_change] = field(
        doc="Fired when the text after the trigger changes, with the query and, to a handler that takes more, the trigger and the argument being typed."
    )

    on_select: EventHandler[select] = field(
        doc="Fired when an item is chosen with every required argument, with its value and, to a handler that takes two, the arguments by name. The choice is inserted."
    )

    on_dismiss_attempt: EventHandler[dismiss_attempt] = field(
        doc="Fired when dismissible refused a dismissal made on purpose, with its reason."
    )

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the menu, its triggers in UI SDK's names.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, ``max_length`` and ``allow_custom_value`` written as
            UI SDK spells them where the triggers are known while compiling.
        """
        tag = super()._render(props)
        triggers = self.triggers
        if triggers is None:
            return tag
        value = getattr(triggers, "_var_value", None)
        if isinstance(value, (list, tuple)):
            return tag.add_props(triggers=Var.create(_camel(value)))
        return tag


def _camel(value: Any) -> Any:
    """Spell the keys of the triggers as UI SDK does.

    Args:
        value: The triggers, or a value inside them.

    Returns:
        The same, with ``max_length`` as ``maxLength`` and so on.
    """
    if isinstance(value, dict):
        return {_CAMEL.get(key, key): _camel(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_camel(item) for item in value]
    return value


_CAMEL = {"max_length": "maxLength", "allow_custom_value": "allowCustomValue"}


class TriggerMenuInput(SDKPart, elements.Textarea):
    """The field the menu suggests into: a textarea."""

    library = _LIBRARY

    tag = "TriggerMenuInput"

    styles: ClassVar[ComponentStyles] = TRIGGER_MENU_INPUT

    size: Var[Responsive[LiteralInputSize]] = field(
        doc='The size of the field: "1" - "3".'
    )

    variant: Var[LiteralInputVariant] = field(
        doc='The look of the field: "surface" (the default) or "soft".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the soft variant."
    )

    @classmethod
    @functools.cache
    def _style_props(cls) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Get the props that are read as styles rather than rendered.

        Returns:
            The layout props and the variants. The rows of a textarea are
            its lines, an attribute, and not the rows of a grid.
        """
        layout_props, variants = super()._style_props()  # pyright: ignore[reportAttributeAccessIssue]
        return tuple(prop for prop in layout_props if prop != "rows"), variants


class TriggerMenuStatus(SDKPart):
    """A polite status that says the count and the keys, hidden but to screen readers."""

    library = _LIBRARY

    tag = "TriggerMenuStatus"

    styles: ClassVar[ComponentStyles] = TRIGGER_MENU_STATUS


class TriggerMenuContent(MenuContent):
    """The popup of the suggestions, anchored at the caret."""

    library = _LIBRARY

    tag = "TriggerMenuContent"

    styles: ClassVar[ComponentStyles] = MENU_CONTENT

    _sdk_names: ClassVar[dict[str, str]] = {}

    # Where Radix Themes places a menu: below the line, lined up with the
    # trigger, away from the edges of the viewport.
    _placement: ClassVar[dict[str, Any]] = {
        "side": "bottom",
        "align": "start",
        "sideOffset": 4,
        "collisionPadding": COLLISION_PADDING,
    }

    size: Var[Responsive[LiteralContentSize]] = field(
        doc='The size of the list: "1" or "2".'
    )

    variant: Var[LiteralContentVariant] = field(
        doc='How the highlighted item looks: "solid" (the default) or "soft".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the highlighted item."
    )

    high_contrast: Var[bool] = field(
        doc="Whether the highlighted item has higher contrast."
    )

    side: Var[LiteralSide] = field(
        doc='Which side of the caret the list opens on. Flips when there is no room. Defaults to "bottom".'
    )

    align: Var[LiteralAlign] = field(
        doc='How the list lines up with the trigger along that side. Defaults to "start".'
    )

    side_offset: Var[float | int] = field(
        doc="The gap between the line of text and the list, in pixels. Defaults to 4."
    )

    align_offset: Var[float | int] = field(doc="The shift along the text, in pixels.")

    collision_padding: Var[float | int] = field(
        doc="The space to keep from the edges of the viewport, in pixels. Defaults to 10."
    )

    arrow_padding: Var[float | int] = field(
        doc="The space to keep between an arrow and the corners of the list, in pixels."
    )

    anchor: Var[str] = field(
        doc="A CSS selector of the element to place the list against, instead of the caret."
    )

    keep_mounted: Var[bool] = field(
        doc="Whether the list stays in the page, hidden, while closed."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the content, and give the items its lists render its look.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        for found in descendants(self, TriggerMenuList, TriggerMenuContent):
            if found._template is not None:
                found._template._join(self)  # pyright: ignore[reportAttributeAccessIssue]


class TriggerMenuItem(MenuItemPart):
    """A suggestion: choosing it inserts it into the text."""

    library = _LIBRARY

    tag = "TriggerMenuItem"

    _sdk_names: ClassVar[dict[str, str]] = {}

    value: Var[str] = field(doc="What on_select receives when the item is chosen.")

    label: Var[str] = field(
        doc="The text inserted and matched, when what the item shows is not plain text."
    )

    keywords: Var[Sequence[str]] = field(doc="More words filtering matches.")

    disabled: Var[bool] = field(
        doc="Keeps the item from being chosen. It can still be highlighted."
    )

    color_scheme: Var[LiteralAccentColor] = field(doc="The accent color of the item.")

    on_select: EventHandler[select] = field(
        doc="Fired before the menu's on_select, with the value and, to a handler that takes two, the arguments by name."
    )


class TriggerMenuList(SDKPart):
    """The listbox. Without children, it renders the current trigger's items, filtered."""

    library = _LIBRARY

    tag = "TriggerMenuList"

    styles: ClassVar[ComponentStyles] = TRIGGER_MENU_LIST

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the list, which renders the data items of a trigger without children.

        Args:
            *children: The items, or nothing for the data items.
            **props: The properties of the list.

        Returns:
            The list.
        """
        if children:
            return super().create(*children, **props)
        # Each data item UI SDK hands the list, as an item of rx.ui: plain
        # strings are their own value and label, and the items of a group
        # are listed in it.
        value, label = (
            Var("item.value", _var_type=str),
            Var("item.label", _var_type=str),
        )
        template = TriggerMenuItem.create(
            label,
            key=value,
            value=value,
            label=label,
            disabled=Var("item.disabled", _var_type=bool),
        )
        rendered = element(template)
        render = Var(
            "((state) => (state.items ?? [])"
            ".flatMap((entry) => entry?.items ?? [entry])"
            '.filter((entry) => entry?.type !== "separator")'
            '.map((entry) => (typeof entry === "string" ? '
            "{ value: entry, label: entry } : entry))"
            f".map((item) => {rendered!s}))",
            _var_data=VarData.merge(rendered._get_all_var_data()),
        )
        component = super().create(render, **props)
        component._template = template  # pyright: ignore[reportAttributeAccessIssue]
        return component

    def _post_init(self, *args, **kwargs):
        """Initialize the list, as one whose items are written in it.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # The item each data item renders as, which the content gives its look.
        self._template: TriggerMenuItem | None = None
        super()._post_init(*args, **kwargs)


class TriggerMenuItemIcon(SDKPart):
    """An icon inside a suggestion, which screen readers and filtering skip."""

    library = _LIBRARY

    tag = "TriggerMenuItemIcon"

    styles: ClassVar[ComponentStyles] = MENUBAR_ITEM_ICON

    mirror: Var[bool] = field(
        doc="Flips the icon in right-to-left text, for icons that point a way."
    )


class TriggerMenuGroup(SDKPart):
    """A group of items, named by its label."""

    library = _LIBRARY

    tag = "TriggerMenuGroup"

    styles: ClassVar[ComponentStyles] = MENU_GROUP


class TriggerMenuGroupLabel(SDKPart):
    """The heading of a group, which names it."""

    library = _LIBRARY

    tag = "TriggerMenuGroupLabel"

    styles: ClassVar[ComponentStyles] = MENU_LABEL


class TriggerMenuSeparator(SDKPart):
    """A line between items or groups, hidden from screen readers."""

    library = _LIBRARY

    tag = "TriggerMenuSeparator"

    styles: ClassVar[ComponentStyles] = MENU_SEPARATOR


class TriggerMenuEmpty(SDKPart):
    """Shown while no item matches, which keeps the list open."""

    library = _LIBRARY

    tag = "TriggerMenuEmpty"

    styles: ClassVar[ComponentStyles] = TRIGGER_MENU_EMPTY


class TriggerMenuHint(SDKPart):
    """Ghost text at the caret for the arguments still to type, like <status>."""

    library = _LIBRARY

    tag = "TriggerMenuHint"

    styles: ClassVar[ComponentStyles] = TRIGGER_MENU_HINT


# The props of the high-level trigger menu that are its root's, which renders
# no element: the others, those of an element such as `id` among them, are
# the field's.
_ROOT_PROPS = (
    frozenset(TriggerMenuRoot.get_fields()) - frozenset(SDKPart.get_fields())
) | (
    frozenset(TriggerMenuRoot.get_event_triggers())
    - frozenset(SDKPart.get_event_triggers())
)


def _trigger_menu(*children: Any, empty: Any = None, **props: Any) -> Component:
    """Create a trigger menu in one call: its field, its status and its list.

    Args:
        *children: The parts, to compose them yourself. Without them, the
            menu is a field and the list of the data items of its triggers.
        empty: What the list shows while nothing matches, which keeps it
            open. Without it the list closes until something matches.
        **props: The props of the root, such as ``triggers`` and
            ``on_select``. The others are the field's, such as
            ``placeholder``, ``name`` and ``on_change``.

    Returns:
        The trigger menu.
    """
    if children:
        return TriggerMenuRoot.create(*children, **props)
    root = {name: value for name, value in props.items() if name in _ROOT_PROPS}
    field_props = {
        name: value for name, value in props.items() if name not in _ROOT_PROPS
    }
    return TriggerMenuRoot.create(
        TriggerMenuInput.create(**field_props),
        TriggerMenuStatus.create(),
        TriggerMenuContent.create(
            *([] if empty is None else [TriggerMenuEmpty.create(empty)]),
            TriggerMenuList.create(),
        ),
        **root,
    )


class TriggerMenu(ComponentNamespace):
    """Suggestions at the caret when a trigger such as @ or / is typed."""

    root = staticmethod(TriggerMenuRoot.create)
    input = staticmethod(TriggerMenuInput.create)
    status = staticmethod(TriggerMenuStatus.create)
    content = staticmethod(TriggerMenuContent.create)
    list = staticmethod(TriggerMenuList.create)
    item = staticmethod(TriggerMenuItem.create)
    item_icon = staticmethod(TriggerMenuItemIcon.create)
    group = staticmethod(TriggerMenuGroup.create)
    group_label = staticmethod(TriggerMenuGroupLabel.create)
    separator = staticmethod(TriggerMenuSeparator.create)
    empty = staticmethod(TriggerMenuEmpty.create)
    hint = staticmethod(TriggerMenuHint.create)
    __call__ = staticmethod(_trigger_menu)


trigger_menu = TriggerMenu()
