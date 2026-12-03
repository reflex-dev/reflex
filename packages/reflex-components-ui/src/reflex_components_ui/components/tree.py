"""A tree: the parts of ``@ui-sdk/react/tree``, in the look of Radix Themes.

A hierarchy of items whose branches expand and collapse. UI SDK moves the
focus between the rows with one tab stop and the arrow keys, expands and
collapses branches, selects one item or several, checks items with their
branches, and loads the children of a branch the first time it opens.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_base.vars.object import ObjectVar
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.cond import cond
from reflex_components_core.core.foreach import foreach
from reflex_components_core.el import elements

from reflex_components_ui.components._collection import (
    CHECK,
    CHEVRON_RIGHT,
    DASH,
    HIGHLIGHT,
    SELECTION_CHANGE,
    STUB_IMPORTS,
    CollectionPart,
    CollectionRoot,
    LiteralSize,
    change_events,
    icon,
)
from reflex_components_ui.components._group import literal
from reflex_components_ui.components._sdk import entry
from reflex_components_ui.style import ComponentStyles, StyleError
from reflex_components_ui.styles.collection import (
    TREE,
    TREE_CHECKBOX,
    TREE_GROUP,
    TREE_INDICATOR,
    TREE_ITEM,
    TREE_LABEL,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("tree")

LIST_CHANGE = change_events(list[str])

# How deep the tree of a Var is rendered: its items, their children, and so
# on, this many levels down.
DEFAULT_DEPTH = 6


class TreeRoot(CollectionRoot):
    """A hierarchy of items whose branches expand and collapse. Name it with ``aria_label``."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
    )

    _pyi_imports: ClassVar[dict[str, list[str]]] = STUB_IMPORTS

    library = _LIBRARY

    tag = "Tree"

    styles: ClassVar[ComponentStyles] = TREE

    _sdk_names: ClassVar[dict[str, str]] = {"onLoadChildren": "loadChildren"}

    size: Var[Responsive[LiteralSize]] = field(
        doc='The size of the rows: `"1"`, `"2"` (the default) or `"3"`.'
    )

    variant: Var[Literal["soft", "solid"]] = field(
        doc='How the selected row is marked: `"soft"` (the default) or `"solid"`, in the accent color.'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the selected row and of the checkboxes."
    )

    radius: Var[LiteralRadius] = field(doc="The radius of the corners of the rows.")

    high_contrast: Var[bool] = field(
        doc="Whether the selected row is marked in the highest contrast."
    )

    items: Var[Sequence[Mapping[str, Any]]] = field(
        doc="The items as data: dicts of a `value`, a `label` and, for a branch, its `children`. It gives the tree its whole shape, also where rows are not rendered; without children, the tree renders them unstyled."
    )

    paths: Var[Sequence[str]] = field(
        doc='Items from file paths, such as `["src/index.ts", "README.md"]`: each folder becomes a branch, folders first. A path ending in `/` is an empty folder.'
    )

    mode: Var[Literal["single", "multiple", "none"]] = field(
        doc='How many items can be selected: one (`"single"`, the default), several (`"multiple"`), or none (`"none"`), for a tree of actions or checkboxes alone.'
    )

    value: Var[str | Sequence[str] | None] = field(
        doc='The selected value, or the list of values with `mode="multiple"`. Pass it with `on_value_change` to control the selection.'
    )

    default_value: Var[str | Sequence[str] | None] = field(
        doc="The value selected at first, when the selection is not controlled."
    )

    activation: Var[Literal["automatic", "manual"]] = field(
        doc='Whether moving the focus with the keys selects, with one item selectable: `"automatic"` selects the focused item, `"manual"` waits for Enter, Space or a press.'
    )

    expanded: Var[Sequence[str]] = field(
        doc="The values of the expanded branches. Pass it with `on_expanded_change` to control which are open."
    )

    default_expanded: Var[Sequence[str]] = field(
        doc="The branches expanded at first. The ancestors of `current` are added."
    )

    expand_on_press: Var[bool] = field(
        doc="Whether pressing the row of a branch expands or collapses it. Its chevron always does."
    )

    checkable: Var[bool] = field(
        doc="Whether every item has a three-state checkbox, apart from the selection. Checking a branch checks everything in it; Space checks the focused item."
    )

    checked: Var[Sequence[str]] = field(
        doc="The values of the checked items, as `check_strategy` reports them. Pass it with `on_checked_change` to control the checkboxes."
    )

    default_checked: Var[Sequence[str]] = field(
        doc="The items checked at first. A branch stands for everything in it."
    )

    check_strategy: Var[Literal["leaf", "trunk", "branch", "independent"]] = field(
        doc='Which items the checked value lists: `"leaf"` (the default) the checked leaves, `"trunk"` the outermost fully checked items, `"branch"` every fully checked item, and `"independent"` each item on its own, with no cascading.'
    )

    current: Var[str | None] = field(
        doc="The value of the item of the current page. It is marked for assistive technology, takes the tab stop first, and its ancestors expand."
    )

    disabled: Var[bool] = field(doc="Whether every item is disabled.")

    focusable_when_disabled: Var[bool] = field(
        doc="Whether disabled items take the focus, so a screen reader still finds them. Defaults to `True`."
    )

    keep_mounted: Var[bool] = field(
        doc="Whether collapsed branches keep their groups in the page, hidden."
    )

    hidden_until_found: Var[bool] = field(
        doc="Whether collapsed groups stay in the page so that the browser's find in page matches their text and expands them."
    )

    pending_announcement: Var[str] = field(
        doc="What screen readers hear once an item's action has been pending for a second."
    )

    debug: Var[bool] = field(
        doc="Whether every change of the state is logged to the console, in development."
    )

    on_value_change: EventHandler[SELECTION_CHANGE] = field(
        doc='Fired when the selection changes: the new value (a string, a list with `mode="multiple"`, or `None`), then why, such as `"item-press"` or `"list-navigation"`.'
    )

    on_expanded_change: EventHandler[LIST_CHANGE] = field(
        doc="Fired when branches expand or collapse: the values of the expanded branches, then why."
    )

    on_checked_change: EventHandler[LIST_CHANGE] = field(
        doc="Fired when checkboxes change: the values of the checked items, then why."
    )

    on_action: EventHandler[passthrough_event_spec(str)] = field(
        doc="Fired with the value of an item when it is pressed, or Enter is pressed on it, apart from selecting it, such as to open a file."
    )

    on_load_children: EventHandler[passthrough_event_spec(str)] = field(
        doc="Fired with the value of a branch the first time it expands while it has no children: add them to the items in state. Give such a branch `branch=True`, or `children: []` in its data."
    )

    on_highlight: EventHandler[HIGHLIGHT] = field(
        doc="Fired when the keys move the focus to an item: its value, then its row among the rows that show."
    )


class TreeGroup(CollectionPart):
    """The children of a branch, rendered while it is expanded."""

    library = _LIBRARY

    tag = "TreeGroup"

    styles: ClassVar[ComponentStyles] = TREE_GROUP

    keep_mounted: Var[bool] = field(
        doc="Whether the group stays in the page, hidden, while its branch is collapsed. Overrides the tree's."
    )

    hidden_until_found: Var[bool] = field(
        doc="Whether the group stays findable by the browser's find in page while collapsed. Overrides the tree's."
    )


class TreeItem(CollectionPart):
    """An item: its row, a ``rx.ui.tree.item_label``, and for a branch its children, a ``rx.ui.tree.group``."""

    library = _LIBRARY

    tag = "TreeItem"

    styles: ClassVar[ComponentStyles] = TREE_ITEM

    value: Var[str] = field(doc="The value of the item, unique in the tree.")

    branch: Var[bool] = field(
        doc="Whether it is a branch: set it for one whose children load when it first expands. An item with a group is one already."
    )

    disabled: Var[bool] = field(
        doc="Whether it cannot be selected, checked, expanded or run. It can still take the focus."
    )

    label: Var[str] = field(
        doc="The text typing matches, when its label is not plain text."
    )


class TreeItemIndicator(CollectionPart):
    """The chevron that expands and collapses a branch, turned while it is open. Alt or Option expands everything in it."""

    library = _LIBRARY

    tag = "TreeItemIndicator"

    styles: ClassVar[ComponentStyles] = TREE_INDICATOR

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the chevron.

        Args:
            *children: What it shows, or nothing for the chevron.
            **props: The properties of the chevron.

        Returns:
            The chevron, which keeps its room in the row of a leaf.
        """
        return super().create(*(children or (icon("icon", CHEVRON_RIGHT),)), **props)


class TreeItemCheckbox(CollectionPart):
    """The checkbox of an item, with ``checkable``: checked, unchecked or mixed."""

    library = _LIBRARY

    tag = "TreeItemCheckbox"

    styles: ClassVar[ComponentStyles] = TREE_CHECKBOX

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the checkbox.

        Args:
            *children: What it shows, or nothing for its check and its dash.
            **props: The properties of the checkbox.

        Returns:
            The checkbox.
        """
        return super().create(
            *(children or (icon("check", CHECK, 9), icon("dash", DASH, 9))),
            **props,
        )


class TreeItemLabel(CollectionPart):
    """The row of an item, which names it, indented by its depth.

    It holds the chevron of a branch first, unless it is given its own
    ``rx.ui.tree.item_indicator``.
    """

    library = _LIBRARY

    tag = "TreeItemLabel"

    styles: ClassVar[ComponentStyles] = TREE_LABEL

    as_child: Var[bool] = field(
        doc="Whether the row renders as its only child, such as an `rx.el.a`, which makes the item a link."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the row, with the chevron of a branch first.

        Args:
            *children: What the row shows, or with ``as_child`` the one
                element it renders as.
            **props: The properties of the row.

        Returns:
            The row.

        Raises:
            StyleError: If a row that renders as its child is not given
                exactly one element.
        """
        if literal(props.pop("as_child", None)) is not True:
            if not any(isinstance(child, TreeItemIndicator) for child in children):
                children = (TreeItemIndicator.create(), *children)
            return super().create(*children, **props)
        if len(children) != 1 or not isinstance(children[0], Component):
            msg = (
                f"{cls._display_name()}: as_child renders the row as its child, "  # pyright: ignore[reportAttributeAccessIssue]
                "so it needs exactly one child that is an element, such as a link."
            )
            raise StyleError(msg)
        # A copy holds the chevron: the app's element stays as it was.
        child = copy.copy(children[0])
        if not any(isinstance(inner, TreeItemIndicator) for inner in child.children):
            child.children = [TreeItemIndicator.create(), *child.children]
        part = super().create(**props)
        part._child = child  # pyright: ignore[reportAttributeAccessIssue]
        return part


def _row(label: Any, checkable: bool, href: Any = None) -> Component:
    """Render the row of an item given as data.

    Args:
        label: What the row shows.
        checkable: Whether the row holds a checkbox.
        href: The address the item links to, or None.

    Returns:
        The row, rendered as a link to the address when it has one.
    """
    shown = (*([TreeItemCheckbox.create()] if checkable else []), label)
    if href is None:
        return TreeItemLabel.create(*shown)
    return TreeItemLabel.create(elements.a(*shown, href=href), as_child=True)


def _branch(item: Mapping[str, Any], checkable: bool) -> Component:
    """Render an item given as data, and its children.

    Args:
        item: A dict of a ``value``, a ``label`` and maybe ``children``,
            ``disabled`` and ``href``.
        checkable: Whether its row holds a checkbox.

    Returns:
        The item.
    """
    children = item.get("children")
    props = {key: item[key] for key in ("disabled",) if key in item}
    if children is not None:
        props["branch"] = True
    return TreeItem.create(
        _row(item.get("label", item["value"]), checkable, item.get("href")),
        *(
            [TreeGroup.create(*[_branch(child, checkable) for child in children])]
            if children
            else []
        ),
        value=item["value"],
        **props,
    )


def _var_branch(item: ObjectVar, checkable: bool, depth: int) -> Component:
    """Render an item of a Var, and its children down to a depth.

    Args:
        item: The Var of a dict of a ``value``, a ``label`` and maybe
            ``children``, ``disabled`` and ``href``.
        checkable: Whether its row holds a checkbox.
        depth: How many levels of children are rendered below it.

    Returns:
        The item.
    """
    children = item["children"].to(list[dict[str, Any]])
    data = item._get_all_var_data()
    # A branch has children, maybe none yet: those load when it first opens.
    is_branch = Var(f"({item!s}?.children != null)", _var_type=bool, _var_data=data)
    has_children = Var(
        f"(({item!s}?.children?.length ?? 0) > 0)", _var_type=bool, _var_data=data
    )
    value = item["value"].to(str)
    label = Var(f"({item['label']!s} ?? {value!s})", _var_type=str, _var_data=data)
    href = item["href"].to(str)
    return TreeItem.create(
        cond(href, _row(label, checkable, href), _row(label, checkable)),
        *(
            [
                cond(
                    has_children,
                    TreeGroup.create(
                        foreach(
                            children,
                            lambda child, child_index: _var_branch(
                                child.to(ObjectVar), checkable, depth - 1
                            ),
                        )
                    ),
                )
            ]
            if depth > 0
            else []
        ),
        value=value,
        branch=is_branch,
        disabled=item["disabled"].to(bool),
    )


class HighLevelTree(TreeRoot):
    """A tree of the items given, in one call."""

    @classmethod
    def create(
        cls,
        items: Sequence[Mapping[str, Any]] | Var[Sequence[Mapping[str, Any]]],
        *,
        depth: int = DEFAULT_DEPTH,
        **props: Any,
    ) -> Component:
        """Create a tree of the items given.

        Args:
            items: The items: dicts of a ``value``, a ``label`` and, for a
                branch, its ``children``, or a Var of them. A branch whose
                children load when it first opens has ``children: []``.
            depth: How many levels below the top a Var of items is rendered.
            **props: The props of the root, such as ``aria_label``,
                ``default_expanded``, ``checkable`` and ``on_value_change``.

        Returns:
            The tree. The root is given the items too, so it knows its whole
            shape.
        """
        checkable = props.get("checkable") is True
        if isinstance(items, Var):
            rows = [
                foreach(
                    items.to(list[dict[str, Any]]),
                    lambda item, item_index: _var_branch(
                        item.to(ObjectVar), checkable, depth
                    ),
                )
            ]
        else:
            rows = [_branch(item, checkable) for item in items]
        return TreeRoot.create(*rows, items=items, **props)


class Tree(ComponentNamespace):
    """Browse a hierarchy of files, pages or choices with expandable branches."""

    root = staticmethod(TreeRoot.create)
    item = staticmethod(TreeItem.create)
    item_label = staticmethod(TreeItemLabel.create)
    item_indicator = staticmethod(TreeItemIndicator.create)
    item_checkbox = staticmethod(TreeItemCheckbox.create)
    group = staticmethod(TreeGroup.create)
    __call__ = staticmethod(HighLevelTree.create)


tree = Tree()
