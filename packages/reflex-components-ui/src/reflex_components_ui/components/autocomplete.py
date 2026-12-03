"""An autocomplete: the parts of ``@ui-sdk/react/autocomplete``, in the look of Radix Themes.

The value is the text: suggestions help fill it in, and anything typed is
valid. UI SDK opens the suggestions beside the field, filters them, moves
the highlight with the keys while the focus stays in the input, and can
complete the text inline.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.components._collection import (
    HIGHLIGHT,
    OPEN_CHANGE,
    STUB_IMPORTS,
    TEXT_CHANGE,
    ElementlessRoot,
    FieldClear,
    FieldControl,
    FieldInput,
    FieldLabel,
    FieldTrigger,
    ListArrow,
    ListGroup,
    ListGroupLabel,
    ListItemIcon,
    ListItems,
    ListItemText,
    ListMessage,
    ListSeparator,
    LiteralFieldVariant,
    LiteralPresentation,
    LiteralSize,
    LiteralStatus,
    PopupList,
    SearchItem,
    dismiss_event,
    list_contents,
)
from reflex_components_ui.components._sdk import entry
from reflex_components_ui.components.async_options import AsyncOptions
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("autocomplete")


class AutocompleteRoot(ElementlessRoot):
    """Suggest text while someone types, without limiting what they can enter.

    It renders no element: its parts do, and take its size, variant, color
    and radius where they are not given their own.
    """

    _is_form_control: ClassVar[bool] = True

    library = _LIBRARY

    tag = "Autocomplete"

    _query_trigger: ClassVar[str] = "on_value_change"

    _pyi_imports: ClassVar[dict[str, list[str]]] = STUB_IMPORTS

    _look: ClassVar[tuple[str, ...]] = (
        "size",
        "variant",
        "color_scheme",
        "radius",
        "high_contrast",
    )

    size: Var[Responsive[LiteralSize]] = field(
        doc='The size of the field and of its suggestions: `"1"`, `"2"` (the default) or `"3"`.'
    )

    variant: Var[LiteralFieldVariant] = field(
        doc='The look of the field: `"surface"` (the default), `"classic"` or `"soft"`.'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the field and of the highlighted suggestion."
    )

    radius: Var[LiteralRadius] = field(doc="The radius of the corners of the field.")

    high_contrast: Var[bool] = field(
        doc="Whether the highlighted suggestion is marked in the highest contrast."
    )

    value: Var[str] = field(
        doc="The text. Pass it with `on_value_change` to control the autocomplete."
    )

    default_value: Var[str] = field(
        doc="The text at first, when it is not controlled. A form reset returns to it."
    )

    open: Var[bool] = field(
        doc="Whether the suggestions are open. Pass it with `on_open_change` to control them."
    )

    default_open: Var[bool] = field(doc="Whether the suggestions start open.")

    items: Var[Sequence[str | Mapping[str, Any]]] = field(
        doc="The suggestions as data: strings, or dicts of a `value`, a `label` and maybe `keywords` and `disabled`. UI SDK filters them without rendering each, and `rx.ui.autocomplete.list` renders them when it has no children."
    )

    empty_items: Var[Sequence[str | Mapping[str, Any]]] = field(
        doc="Suggestions shown instead of `items` while the field is empty, such as recent searches, with `open_on_focus`."
    )

    filter: Var[Literal["contains", "startsWith", "fuzzy"] | bool] = field(
        doc='How typing narrows the suggestions: `"contains"` (the default), `"startsWith"` or `"fuzzy"`, or `False` to keep every one, for results the server filtered.'
    )

    inline_complete: Var[bool] = field(
        doc="Whether typing completes the text with the first suggestion that starts with it, the rest selected after the caret: ArrowRight or End accepts it, Backspace and Escape take it back."
    )

    auto_highlight: Var[bool] = field(
        doc="Whether the first suggestion is highlighted while typing, so Enter chooses it."
    )

    open_on_focus: Var[bool] = field(
        doc="Whether the suggestions open when the field takes the focus, before anything is typed."
    )

    submit_on_select: Var[bool] = field(
        doc="Whether choosing a suggestion submits, like a search box: `on_submit` fires, then the form submits."
    )

    status: Var[LiteralStatus] = field(
        doc='Whether results are `"loading"` or failed (`"error"`), for the status and empty parts.'
    )

    loop: Var[bool] = field(
        doc="Whether the arrow keys wrap from the last suggestion to the first."
    )

    modal: Var[Literal["pointer"] | bool] = field(
        doc='`False` (the default): the page stays usable while the suggestions are open. `"pointer"`: a press outside only closes them. `True`: also locks the scroll and makes the rest of the page inert.'
    )

    presentation: Var[LiteralPresentation] = field(
        doc='How the suggestions present: `"popover"` (the default), `"sheet"` or `"auto"`, a sheet on small touch screens.'
    )

    dismissible: Var[bool] = field(
        doc="Whether Escape, a press outside or the focus leaving can close the suggestions."
    )

    disabled: Var[bool] = field(
        doc="Whether the field is disabled: it cannot be focused or changed, and its text is not submitted."
    )

    read_only: Var[bool] = field(
        doc="Whether the field keeps its text and stays focusable, but refuses changes."
    )

    required: Var[bool] = field(
        doc="Whether a form cannot be submitted while the field is empty."
    )

    name: Var[str] = field(doc="The name the text submits under in a form.")

    form: Var[str] = field(
        doc="The id of the form the field belongs to, when it is not inside it."
    )

    debug: Var[bool] = field(
        doc="Whether every change of the state is logged to the console, in development."
    )

    on_value_change: EventHandler[TEXT_CHANGE] = field(
        doc='Fired when the text changes: the new text, then why, such as `"input-change"`, `"item-press"` or `"clear-press"`.'
    )

    on_open_change: EventHandler[OPEN_CHANGE] = field(
        doc="Fired when the suggestions open or close: whether they are open, then why."
    )

    on_open_change_complete: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Fired once the suggestions have finished opening or closing, after their animation."
    )

    on_submit: EventHandler[passthrough_event_spec(str)] = field(
        doc="Fired with the text when Enter is pressed with no suggestion highlighted, or after choosing one with `submit_on_select`."
    )

    on_highlight: EventHandler[HIGHLIGHT] = field(
        doc="Fired when the highlight moves: the highlighted suggestion, or `None`, then its row."
    )

    on_load_more: EventHandler[no_args_event_spec] = field(
        doc="Fired when the highlight or the scroll reaches the last suggestion, so the next page can load."
    )

    on_dismiss_attempt: EventHandler[dismiss_event] = field(
        doc="Fired when `dismissible=False` refused a dismissal made on purpose: why."
    )


class AutocompleteLabel(FieldLabel):
    """The visible label of the field, tied to its input."""

    library = _LIBRARY

    tag = "AutocompleteLabel"


class AutocompleteControl(FieldControl):
    """The box of the field, around the input and its buttons, as a text field's."""

    _data_slot: ClassVar[str] = "autocomplete-control"


class AutocompleteInput(FieldInput):
    """The text field, which has the combobox role."""

    library = _LIBRARY

    tag = "AutocompleteInput"


class AutocompleteTrigger(FieldTrigger):
    """An optional button that opens and closes the suggestions. Without children, a chevron."""

    library = _LIBRARY

    tag = "AutocompleteTrigger"


class AutocompleteClear(FieldClear):
    """The button that empties the field. Without children, a cross."""

    library = _LIBRARY

    tag = "AutocompleteClear"


class AutocompleteContent(PopupList):
    """The popup that holds the suggestions, placed against the field."""

    library = _LIBRARY

    tag = "AutocompleteContent"


class AutocompleteArrow(ListArrow):
    """An arrow on the edge of the popup that points at the field."""

    library = _LIBRARY

    tag = "AutocompleteArrow"


class AutocompleteStatus(ListMessage):
    """A polite live region for loading and the count of results.

    Its child can be a function of its state: ``status``, ``loading`` and
    ``count``.
    """

    library = _LIBRARY

    tag = "AutocompleteStatus"


class AutocompleteEmpty(ListMessage):
    """Shown while no suggestion matches.

    Its child can be a function of its state: ``loading``, ``empty`` and
    ``query``.
    """

    library = _LIBRARY

    tag = "AutocompleteEmpty"


class AutocompleteList(ListItems):
    """The listbox that holds the suggestions.

    Without children it renders the root's ``items``, unstyled. Its child
    can be a function of its state, whose ``items`` are the suggestions that
    show.
    """

    library = _LIBRARY

    tag = "AutocompleteList"


class AutocompleteGroup(ListGroup):
    """A group of related suggestions."""

    library = _LIBRARY

    tag = "AutocompleteGroup"


class AutocompleteGroupLabel(ListGroupLabel):
    """The heading of a group, which names it."""

    library = _LIBRARY

    tag = "AutocompleteGroupLabel"


class AutocompleteItem(SearchItem):
    """A suggestion. Choosing it fills the field with its label, or its value."""

    library = _LIBRARY

    tag = "AutocompleteItem"


class AutocompleteItemIcon(ListItemIcon):
    """An icon at the start of a suggestion, which filtering skips."""

    library = _LIBRARY

    tag = "AutocompleteItemIcon"


class AutocompleteItemText(ListItemText):
    """The text of a suggestion, with what the field matched marked."""

    library = _LIBRARY

    tag = "AutocompleteItemText"


class AutocompleteSeparator(ListSeparator):
    """A line between suggestions or groups."""

    library = _LIBRARY

    tag = "AutocompleteSeparator"


def _suggestion(**props: Any) -> Component:
    """Create a suggestion whose text marks what the field matched.

    Args:
        **props: The props of the suggestion, its ``label`` included.

    Returns:
        The suggestion.
    """
    return AutocompleteItem.create(AutocompleteItemText.create(), **props)


class HighLevelAutocomplete(AutocompleteRoot):
    """An autocomplete of a list of suggestions, in one call."""

    @classmethod
    def create(
        cls,
        items: Sequence[str | Mapping[str, Any]] | Var[Sequence[Any]] | AsyncOptions,
        *,
        label: str | Var[str] | None = None,
        placeholder: str | Var[str] | None = None,
        empty: str | Var[str] | None = None,
        clearable: bool = False,
        **props: Any,
    ) -> Component:
        """Create an autocomplete of the suggestions given.

        Args:
            items: The suggestions: strings, or dicts of a ``value``, a
                ``label`` and maybe ``keywords`` and ``disabled``, a Var of
                either, or the suggestions ``rx.ui.async_options`` loads as
                the user types.
            label: The label of the field.
            placeholder: What the input shows while it is empty.
            empty: What the list says while no suggestion matches. Without
                it, the list closes.
            clearable: Whether the field has a button that clears it.
            **props: The props of the root, such as ``value`` and
                ``on_value_change``.

        Returns:
            The autocomplete: a label, the field and its suggestions, each
            marking what the field matched.
        """
        suggestions, loaded = list_contents(items, _suggestion)
        input_props: dict[str, Any] = {}
        if placeholder is not None:
            input_props["placeholder"] = placeholder
        content_props = {
            prop: props.pop(prop)
            for prop in ("side", "align", "side_offset", "align_offset")
            if prop in props
        }
        field_props = {
            prop: props.pop(prop)
            for prop in ("id", "width", "min_width", "max_width", "flex_grow")
            if prop in props
        }
        return AutocompleteRoot.create(
            *([] if label is None else [AutocompleteLabel.create(label)]),
            AutocompleteControl.create(
                AutocompleteInput.create(**input_props),
                *([AutocompleteClear.create()] if clearable else []),
                **field_props,
            ),
            AutocompleteContent.create(
                *([] if empty is None else [AutocompleteEmpty.create(empty)]),
                AutocompleteList.create(*suggestions),
                **content_props,
            ),
            **loaded,
            **props,
        )


class Autocomplete(ComponentNamespace):
    """Suggest text while someone types."""

    root = staticmethod(AutocompleteRoot.create)
    label = staticmethod(AutocompleteLabel.create)
    control = staticmethod(AutocompleteControl.create)
    input = staticmethod(AutocompleteInput.create)
    trigger = staticmethod(AutocompleteTrigger.create)
    clear = staticmethod(AutocompleteClear.create)
    content = staticmethod(AutocompleteContent.create)
    arrow = staticmethod(AutocompleteArrow.create)
    status = staticmethod(AutocompleteStatus.create)
    empty = staticmethod(AutocompleteEmpty.create)
    list = staticmethod(AutocompleteList.create)
    group = staticmethod(AutocompleteGroup.create)
    group_label = staticmethod(AutocompleteGroupLabel.create)
    item = staticmethod(AutocompleteItem.create)
    item_icon = staticmethod(AutocompleteItemIcon.create)
    item_text = staticmethod(AutocompleteItemText.create)
    separator = staticmethod(AutocompleteSeparator.create)
    __call__ = staticmethod(HighLevelAutocomplete.create)


autocomplete = Autocomplete()
