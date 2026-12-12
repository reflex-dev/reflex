"""A listbox: the parts of ``@ui-sdk/react/listbox``, in the look of Radix Themes.

An always-visible list to choose one option from, or several. UI SDK moves
the focus between the options with one tab stop, finds them by typing,
selects ranges with Shift, and keeps the value in an input a form submits.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.components._collection import (
    HIGHLIGHT,
    SELECTION_CHANGE,
    STUB_IMPORTS,
    CollectionRoot,
    ListGroup,
    ListGroupLabel,
    ListItem,
    ListItemIcon,
    ListItemIndicator,
    ListSeparator,
    LiteralSize,
    render_items,
)
from reflex_components_ui.components._sdk import entry
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.collection import LISTBOX
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("listbox")

# The props of an option given as data, beside its value and its label: an
# option is found by its text, so it has no keywords.
OPTION_FIELDS: dict[str, Any] = {"disabled": bool}


class ListboxRoot(CollectionRoot):
    """An always-visible list to choose one option from, or several with ``multiple``."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
    )

    _is_form_control: ClassVar[bool] = True

    _pyi_imports: ClassVar[dict[str, list[str]]] = STUB_IMPORTS

    library = _LIBRARY

    tag = "Listbox"

    styles: ClassVar[ComponentStyles] = LISTBOX

    size: Var[Responsive[LiteralSize]] = field(
        doc='The size of the options: `"1"`, `"2"` (the default) or `"3"`.'
    )

    variant: Var[Literal["surface", "classic", "soft", "ghost"]] = field(
        doc='The look of the list: `"surface"` (the default) and `"classic"` boxed as a text field, `"soft"` tinted, or `"ghost"` with no box.'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the focused and the selected options."
    )

    radius: Var[LiteralRadius] = field(doc="The radius of the corners of the list.")

    high_contrast: Var[bool] = field(
        doc="Whether the focused option is marked in the highest contrast."
    )

    value: Var[str | Sequence[str] | None] = field(
        doc="The selected value, or the list of values with `multiple`. Pass it with `on_value_change` to control the listbox; `None` selects nothing."
    )

    default_value: Var[str | Sequence[str] | None] = field(
        doc="The value selected at first, when the listbox is not controlled. A form reset returns to it."
    )

    multiple: Var[bool] = field(
        doc="Whether several options can be selected. The value is then a list, Shift selects ranges, and Ctrl or ⌘ with A selects every option."
    )

    activation: Var[Literal["automatic", "manual"]] = field(
        doc='Whether the selection follows the focus. `"automatic"`: the arrow keys, Home, End and typing select the option they move to. `"manual"`: the keys only move the focus, and Space, Enter or a press selects.'
    )

    deselectable: Var[bool] = field(
        doc="Whether pressing the selected option of a single listbox unselects it."
    )

    orientation: Var[Literal["vertical", "horizontal"]] = field(
        doc='Which arrow keys move between the options: Up and Down for `"vertical"` (the default), Left and Right for `"horizontal"`, which lays them in a row.'
    )

    loop: Var[bool] = field(
        doc="Whether the arrow keys wrap from the last option to the first."
    )

    virtual_focus: Var[bool] = field(
        doc="Whether the focus stays on the list itself, which points at the highlighted option, instead of moving onto the options."
    )

    keep_in_view: Var[bool] = field(
        doc="Whether the list scrolls the option the keys move to into view, and the selected one when it first shows."
    )

    items: Var[Sequence[str | Mapping[str, Any]]] = field(
        doc="The options as data: strings, or dicts of a `value`, a `label` and maybe `disabled`. The listbox renders them, unstyled, when it has no children, and typing finds options a long list has not rendered."
    )

    disabled: Var[bool] = field(
        doc="Whether the listbox is disabled: its options cannot be focused or chosen, and its value is not submitted."
    )

    read_only: Var[bool] = field(
        doc="Whether the listbox keeps its value and stays focusable, but refuses changes."
    )

    required: Var[bool] = field(
        doc="Whether a form cannot be submitted until a value is selected."
    )

    name: Var[str] = field(
        doc="The name the value submits under in a form. Without it, the listbox submits nothing."
    )

    form: Var[str] = field(
        doc="The id of the form the listbox belongs to, when it is not inside it."
    )

    debug: Var[bool] = field(
        doc="Whether every change of the state is logged to the console, in development."
    )

    on_value_change: EventHandler[SELECTION_CHANGE] = field(
        doc='Fired when the value changes: the new value (a string, a list with `multiple`, or `None`), then why, such as `"item-press"` or `"list-navigation"`.'
    )

    on_highlight: EventHandler[HIGHLIGHT] = field(
        doc="Fired when the focus moves to another option: its value, then its row."
    )

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the listbox, which UI SDK gives the orientation its style reads too.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        tag = super()._render(props)
        if self.orientation is None:
            return tag
        return tag.add_props(orientation=self.orientation)


class ListboxItemIndicator(ListItemIndicator):
    """The check of a selected option. Without children, the check of Radix Themes."""

    library = _LIBRARY

    tag = "ListboxItemIndicator"


class ListboxItem(ListItem):
    """An option. Pressing it selects it, or toggles it with ``multiple``.

    It holds the check of a selected option before its text, unless it is
    given its own ``rx.ui.listbox.item_indicator``.
    """

    library = _LIBRARY

    tag = "ListboxItem"

    _indicator: ClassVar[type[ListItemIndicator] | None] = ListboxItemIndicator


class ListboxItemIcon(ListItemIcon):
    """An icon at the start of an option, which typing skips."""

    library = _LIBRARY

    tag = "ListboxItemIcon"


class ListboxGroup(ListGroup):
    """A group of options, named by its label."""

    library = _LIBRARY

    tag = "ListboxGroup"


class ListboxGroupLabel(ListGroupLabel):
    """The heading of a group, which names it."""

    library = _LIBRARY

    tag = "ListboxGroupLabel"


class ListboxSeparator(ListSeparator):
    """A line between options or groups."""

    library = _LIBRARY

    tag = "ListboxSeparator"


def _option(**props: Any) -> Component:
    """Create an option that shows its label.

    Args:
        **props: The props of the option, its ``label`` included.

    Returns:
        The option.
    """
    return ListboxItem.create(props["label"], **props)


class HighLevelListbox(ListboxRoot):
    """A listbox of the options given, in one call."""

    @classmethod
    def create(
        cls,
        items: Sequence[str | Mapping[str, Any]] | Var[Sequence[Any]],
        **props: Any,
    ) -> Component:
        """Create a listbox of the options given.

        Args:
            items: The options: strings, or dicts of a ``value``, a ``label``
                and maybe ``disabled``, or a Var of either.
            **props: The props of the root, such as ``value``, ``multiple``,
                ``aria_label`` and ``on_value_change``.

        Returns:
            The listbox.
        """
        return ListboxRoot.create(*render_items(items, _option, OPTION_FIELDS), **props)


class Listbox(ComponentNamespace):
    """Choose one or several options from an always-visible list."""

    root = staticmethod(ListboxRoot.create)
    item = staticmethod(ListboxItem.create)
    item_indicator = staticmethod(ListboxItemIndicator.create)
    item_icon = staticmethod(ListboxItemIcon.create)
    group = staticmethod(ListboxGroup.create)
    group_label = staticmethod(ListboxGroupLabel.create)
    separator = staticmethod(ListboxSeparator.create)
    __call__ = staticmethod(HighLevelListbox.create)


listbox = Listbox()
