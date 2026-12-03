"""A command list: the parts of ``@ui-sdk/react/command``, in the look of Radix Themes.

A search field over an always-open list of commands. UI SDK ranks the
commands as the user types, moves the highlight with the keys while the
focus stays in the field, runs a command on Enter, a press or its shortcut,
and opens pages of more commands. Put it in a dialog for a command palette.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.components._collection import (
    HIGHLIGHT_CHANGE,
    SEARCH_FIELDS,
    STUB_IMPORTS,
    TEXT_CHANGE,
    CollectionPart,
    ListGroup,
    ListGroupLabel,
    ListItemIcon,
    ListItems,
    ListItemText,
    ListMessage,
    ListSeparator,
    LiteralSize,
    LiteralStatus,
    SearchItem,
    TypedRoot,
    change_events,
    item_props,
    list_contents,
    render_items,
)
from reflex_components_ui.components._sdk import entry
from reflex_components_ui.components.async_options import AsyncOptions
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.collection import (
    COMMAND,
    COMMAND_INPUT,
    COMMAND_LIST,
    SHORTCUT,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("command")

PAGES_CHANGE = change_events(list[str])

# The props of a command given as data, beside its value and its label.
COMMAND_FIELDS: dict[str, Any] = {**SEARCH_FIELDS, "shortcut": str}


class CommandRoot(TypedRoot):
    """A search field over an always-open list of commands, in a panel."""

    _pyi_imports: ClassVar[dict[str, list[str]]] = STUB_IMPORTS

    library = _LIBRARY

    tag = "Command"

    styles: ClassVar[ComponentStyles] = COMMAND

    size: Var[Responsive[LiteralSize]] = field(
        doc='The size of the field and of the commands: `"1"`, `"2"` (the default) or `"3"`.'
    )

    variant: Var[Literal["surface", "solid", "ghost"]] = field(
        doc='The look of the panel: `"surface"` (the default) with a border, `"solid"` with a shadow and the highlight in the accent color, or `"ghost"`, no panel, for a command list in a dialog or a popover.'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the highlighted command."
    )

    radius: Var[LiteralRadius] = field(doc="The radius of the corners of the panel.")

    high_contrast: Var[bool] = field(
        doc='With `variant="solid"`, whether the highlighted command is marked in the highest contrast.'
    )

    value: Var[str | None] = field(
        doc="The value of the highlighted command. Pass it with `on_value_change` to control the highlight; `None` highlights nothing."
    )

    default_value: Var[str | None] = field(
        doc="The command highlighted at first, when the highlight is not controlled."
    )

    query: Var[str] = field(
        doc="The search text, which filters the commands. Pass it with `on_query_change` to control it."
    )

    default_query: Var[str] = field(doc="The search text at first.")

    pages: Var[Sequence[str]] = field(
        doc="The stack of open pages, from the first opened to the current one. Pass it with `on_pages_change` to control it."
    )

    default_pages: Var[Sequence[str]] = field(doc="The pages open at first.")

    items: Var[Sequence[str | Mapping[str, Any]]] = field(
        doc="The commands as data: dicts of a `value`, a `label` and maybe `keywords`, `disabled`, `shortcut` and `items`, a page of their own. `rx.ui.command.list` renders them when it has no children."
    )

    empty_items: Var[Sequence[str | Mapping[str, Any]]] = field(
        doc="Commands shown instead of `items` on the first page while the search is empty, such as recent ones."
    )

    filter: Var[Literal["fuzzy", "contains", "startsWith"] | bool] = field(
        doc='How typing narrows the list: `"fuzzy"` (the default) keeps commands with the letters of the text in order, best first; `"contains"` and `"startsWith"` match the text itself; `False` keeps every command, for results the server filtered.'
    )

    auto_highlight: Var[bool] = field(
        doc="Whether the first command is highlighted while nothing else is, and the best match as the user types. Defaults to `True`."
    )

    loop: Var[bool] = field(
        doc="Whether the arrow keys wrap from the last command to the first."
    )

    status: Var[LiteralStatus] = field(
        doc='Whether results are `"loading"` or failed (`"error"`), for the status and empty parts.'
    )

    pending_announcement: Var[str] = field(
        doc="What screen readers hear once a command has been pending for a second."
    )

    debug: Var[bool] = field(
        doc="Whether every change of the state is logged to the console, in development."
    )

    on_action: EventHandler[passthrough_event_spec(str)] = field(
        doc="Fired with the value of the command that runs: on Enter, a press or its shortcut. Perform the action here, and close the dialog of a palette."
    )

    on_value_change: EventHandler[HIGHLIGHT_CHANGE] = field(
        doc='Fired when the highlight moves: the value of the highlighted command, or `None`, then why, such as `"list-navigation"` or `"item-hover"`.'
    )

    on_query_change: EventHandler[TEXT_CHANGE] = field(
        doc="Fired when the search text changes: the new text, then why."
    )

    on_pages_change: EventHandler[PAGES_CHANGE] = field(
        doc='Fired when a page opens or the user goes back: the new stack, then why, such as `"item-press"` or `"back"`.'
    )

    on_load_more: EventHandler[no_args_event_spec] = field(
        doc="Fired when the highlight or the scroll reaches the last command, so the next page can load."
    )


class CommandInput(CollectionPart):
    """The search field, which keeps the focus while the keys move the highlight. Name it with ``aria_label``."""

    library = _LIBRARY

    tag = "CommandInput"

    styles: ClassVar[ComponentStyles] = COMMAND_INPUT

    placeholder: Var[str] = field(doc="What the field shows while it is empty.")

    auto_focus: Var[bool] = field(doc="Whether the field takes the focus on load.")


class CommandStatus(ListMessage):
    """A polite live region for loading and failures.

    Its child can be a function of its state: ``status``, ``loading`` and
    ``count``.
    """

    library = _LIBRARY

    tag = "CommandStatus"


class CommandEmpty(ListMessage):
    """Shown while no command matches. Place it outside the list.

    Its child can be a function of its state: ``loading``, ``empty`` and
    ``query``.
    """

    library = _LIBRARY

    tag = "CommandEmpty"


class CommandList(ListItems):
    """The listbox of the commands, always shown.

    Without children it renders the root's ``items``, unstyled. Its child
    can be a function of its state, whose ``items`` are the commands that
    show.
    """

    library = _LIBRARY

    tag = "CommandList"

    styles: ClassVar[ComponentStyles] = COMMAND_LIST


class CommandPage(CollectionPart):
    """The commands shown while this page is on top. It renders no element.

    Without a ``value`` it is the first page.
    """

    library = _LIBRARY

    tag = "CommandPage"

    value: Var[str] = field(
        doc="The name of the page, which the `page` of a command opens. Leave it out for the first page."
    )


class CommandGroup(ListGroup):
    """A group of commands, hidden while none of them matches."""

    library = _LIBRARY

    tag = "CommandGroup"


class CommandGroupLabel(ListGroupLabel):
    """The heading of a group, which names it."""

    library = _LIBRARY

    tag = "CommandGroupLabel"


class CommandItem(SearchItem):
    """A command. Pressing it, Enter while it is highlighted or its shortcut runs it."""

    library = _LIBRARY

    tag = "CommandItem"

    shortcut: Var[str] = field(
        doc='A keyboard shortcut that runs the command while it is in the page, such as `"mod+p"`: ⌘P on Apple platforms, Ctrl+P elsewhere. A `rx.ui.command.shortcut` inside shows it.'
    )

    page: Var[str] = field(
        doc="The page choosing the command opens, by the `value` of a `rx.ui.command.page`."
    )

    on_select: EventHandler[no_args_event_spec] = field(
        doc="Fired when the command runs, before the root's `on_action`."
    )


class CommandItemIcon(ListItemIcon):
    """An icon at the start of a command, which filtering skips."""

    library = _LIBRARY

    tag = "CommandItemIcon"


class CommandItemText(ListItemText):
    """The text of a command, with what the search matched marked."""

    library = _LIBRARY

    tag = "CommandItemText"


class CommandShortcut(CollectionPart):
    """The keys of the command's shortcut, formatted for the platform, at the end of its row."""

    library = _LIBRARY

    tag = "CommandShortcut"

    styles: ClassVar[ComponentStyles] = SHORTCUT

    shortcut: Var[str] = field(
        doc='The keys to show, such as `"mod+p"`. Inside a command, its `shortcut`.'
    )


class CommandSeparator(ListSeparator):
    """A line between groups, hidden while the list is filtered."""

    library = _LIBRARY

    tag = "CommandSeparator"


def _command(**props: Any) -> Component:
    """Create a command whose text marks what the search matched.

    Args:
        **props: The props of the command, its ``label`` included.

    Returns:
        The command, with its shortcut at the end when it may have one:
        the one of a command of a Var shows nothing without one.
    """
    return CommandItem.create(
        CommandItemText.create(),
        *([CommandShortcut.create()] if "shortcut" in props else []),
        **props,
    )


def _commands(items: Sequence[Any] | Var) -> list[Component]:
    """Render commands given as data, in their groups.

    Args:
        items: Strings, dicts of the props of each command, groups of a
            ``type`` of ``"group"``, a ``label`` and their ``items``, and
            separators of a ``type`` of ``"separator"``; or a Var of strings
            or dicts of the props of each command.

    Returns:
        The commands.
    """
    if isinstance(items, Var):
        return render_items(items, _command, COMMAND_FIELDS)
    rendered = []
    for item in items:
        kind = item.get("type") if isinstance(item, Mapping) else None
        if kind == "group":
            rendered.append(
                CommandGroup.create(
                    CommandGroupLabel.create(item["label"]),
                    *_commands(item["items"]),
                )
            )
        elif kind == "separator":
            rendered.append(CommandSeparator.create())
        else:
            rendered.append(_command(**item_props(item, COMMAND_FIELDS)))
    return rendered


class HighLevelCommand(CommandRoot):
    """A command list of the commands given, in one call."""

    @classmethod
    def create(
        cls,
        items: Sequence[str | Mapping[str, Any]] | Var[Sequence[Any]] | AsyncOptions,
        *,
        placeholder: str | Var[str] | None = "Type a command or search…",
        empty: str | Var[str] | None = "No results found.",
        aria_label: str | Var[str] = "Search commands",
        **props: Any,
    ) -> Component:
        """Create a command list of the commands given.

        Args:
            items: The commands: strings, dicts of a ``value``, a ``label``
                and maybe ``keywords``, ``disabled`` and ``shortcut``, groups
                (``{"type": "group", "label": ..., "items": [...]}``) and
                separators (``{"type": "separator"}``), a Var of strings
                or dicts, or the commands ``rx.ui.async_options`` loads as
                the user types.
            placeholder: What the search field shows while it is empty.
            empty: What the list says while no command matches.
            aria_label: The name of the search field.
            **props: The props of the root, such as ``on_action``.

        Returns:
            The command list: its field, its message while nothing matches,
            and its commands.
        """
        if isinstance(items, AsyncOptions):
            commands, loaded = list_contents(items, _command, COMMAND_FIELDS)
        else:
            commands, loaded = tuple(_commands(items)), {}
        input_props: dict[str, Any] = {"aria_label": aria_label}
        if placeholder is not None:
            input_props["placeholder"] = placeholder
        return CommandRoot.create(
            CommandInput.create(**input_props),
            *([] if empty is None else [CommandEmpty.create(empty)]),
            CommandList.create(*commands),
            **loaded,
            **props,
        )


class Command(ComponentNamespace):
    """Search commands, run actions, and open pages of more choices."""

    root = staticmethod(CommandRoot.create)
    input = staticmethod(CommandInput.create)
    status = staticmethod(CommandStatus.create)
    empty = staticmethod(CommandEmpty.create)
    list = staticmethod(CommandList.create)
    page = staticmethod(CommandPage.create)
    group = staticmethod(CommandGroup.create)
    group_label = staticmethod(CommandGroupLabel.create)
    item = staticmethod(CommandItem.create)
    item_icon = staticmethod(CommandItemIcon.create)
    item_text = staticmethod(CommandItemText.create)
    shortcut = staticmethod(CommandShortcut.create)
    separator = staticmethod(CommandSeparator.create)
    __call__ = staticmethod(HighLevelCommand.create)


command = Command()
