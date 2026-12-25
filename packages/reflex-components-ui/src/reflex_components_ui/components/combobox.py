"""A combobox: the parts of ``@ui-sdk/react/combobox``, in the look of Radix Themes.

The value is an option of the list, or several with ``multiple``: typing
only filters the list. UI SDK opens the list beside the field, moves the
highlight with the keys while the focus stays in the input, chooses, shows
chips for several values, and keeps the value in an input a form submits.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.function import ArgsFunctionOperation
from reflex_base.vars.sequence import map_array_operation
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.cond import cond

from reflex_components_ui.base import UIComponent
from reflex_components_ui.components._collection import (
    CHECK,
    CROSS,
    DASH,
    FIELD_LOOK,
    HIGHLIGHT,
    OPEN_CHANGE,
    SELECTION_CHANGE,
    STUB_IMPORTS,
    TEXT_CHANGE,
    CollectionPart,
    ElementlessRoot,
    FieldButton,
    FieldClear,
    FieldControl,
    FieldInput,
    FieldLabel,
    FieldTrigger,
    ListArrow,
    ListGroup,
    ListGroupLabel,
    ListItemIcon,
    ListItemIndicator,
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
    StatePart,
    dismiss_event,
    icon,
    list_contents,
)
from reflex_components_ui.components._group import literal
from reflex_components_ui.components._sdk import element, entry
from reflex_components_ui.components.async_options import AsyncOptions
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.collection import (
    CHIP,
    CHIP_REMOVE,
    CHIPS,
    CHIPS_OVERFLOW,
    ITEM,
    ITEM_ICON,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("combobox")


class ComboboxRoot(ElementlessRoot):
    """Search a list of options and choose one, or several with ``multiple``.

    It renders no element: its parts do, and take its size, variant, color
    and radius where they are not given their own.
    """

    _is_form_control: ClassVar[bool] = True

    _pyi_imports: ClassVar[dict[str, list[str]]] = STUB_IMPORTS

    library = _LIBRARY

    tag = "Combobox"

    _look: ClassVar[tuple[str, ...]] = (
        "size",
        "variant",
        "color_scheme",
        "radius",
        "high_contrast",
    )

    size: Var[Responsive[LiteralSize]] = field(
        doc='The size of the field and of its list: `"1"`, `"2"` (the default) or `"3"`.'
    )

    variant: Var[LiteralFieldVariant] = field(
        doc='The look of the field: `"surface"` (the default), `"classic"` or `"soft"`.'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the field and of the highlighted option."
    )

    radius: Var[LiteralRadius] = field(doc="The radius of the corners of the field.")

    high_contrast: Var[bool] = field(
        doc="Whether the highlighted option is marked in the highest contrast."
    )

    value: Var[str | Sequence[str] | None] = field(
        doc="The selected value, or the list of values with `multiple`. Pass it with `on_value_change` to control the combobox; `None` selects nothing."
    )

    default_value: Var[str | Sequence[str] | None] = field(
        doc="The value selected at first, when the combobox is not controlled. A form reset returns to it."
    )

    multiple: Var[bool] = field(
        doc="Whether several options can be selected. The value is then a list, the list stays open as options toggle, and the input empties after each choice."
    )

    max_selected: Var[int] = field(
        doc="With `multiple`, how many options can be selected. Once reached, the others are disabled."
    )

    query: Var[str] = field(
        doc="The text of the input, which filters the list. Pass it with `on_query_change` to control it."
    )

    default_query: Var[str] = field(
        doc="The text of the input at first, when it is not controlled. Defaults to the label of the selected option."
    )

    open: Var[bool] = field(
        doc="Whether the list is open. Pass it with `on_open_change` to control it."
    )

    default_open: Var[bool] = field(doc="Whether the list starts open.")

    items: Var[Sequence[str | Mapping[str, Any]]] = field(
        doc="The options as data: strings, or dicts of a `value`, a `label` and maybe `keywords` and `disabled`. UI SDK filters them without rendering each, and `rx.ui.combobox.list` renders them when it has no children."
    )

    empty_items: Var[Sequence[str | Mapping[str, Any]]] = field(
        doc='Options shown instead of `items` while the input is empty, such as recent choices. A group is a dict of a `type` of `"group"`, a `label` and its `items`.'
    )

    filter: Var[Literal["contains", "startsWith", False]] = field(
        doc='How typing narrows the list: `"contains"` (the default) or `"startsWith"`, or `False` to keep every option, for results the server filtered.'
    )

    auto_highlight: Var[Literal["always", "selected"] | bool] = field(
        doc='Whether the first matching option is highlighted while typing, so Enter chooses it. `"always"` also highlights the selected option, or the first, when the list opens; `"selected"` only the selected one.'
    )

    keep_query: Var[bool] = field(
        doc="With `multiple`, whether the input keeps its text after an option is chosen."
    )

    allow_custom_value: Var[bool] = field(
        doc="Whether text that matches no option becomes the value, when Enter is pressed with nothing highlighted, or, without `multiple`, when the list closes."
    )

    status: Var[LiteralStatus] = field(
        doc='Whether results are `"loading"` or failed (`"error"`), for the status and empty parts. The list is busy to screen readers while loading.'
    )

    pending_announcement: Var[str] = field(
        doc="What screen readers hear once the create option's action has been pending for a second."
    )

    loop: Var[bool] = field(
        doc="Whether the arrow keys wrap from the last option to the first."
    )

    modal: Var[Literal["pointer"] | bool] = field(
        doc='`False` (the default): the page stays usable while the list is open. `"pointer"`: a press outside only closes the list. `True`: also locks the scroll and makes the rest of the page inert.'
    )

    presentation: Var[LiteralPresentation] = field(
        doc='How the list presents: `"popover"` (the default), `"sheet"`, which slides it up from the bottom of the screen, or `"auto"`, a sheet on small touch screens.'
    )

    dismissible: Var[bool] = field(
        doc="Whether Escape, a press outside or the focus leaving can close the list. The trigger always can."
    )

    disabled: Var[bool] = field(
        doc="Whether the combobox is disabled: it cannot be focused or changed, and its value is not submitted."
    )

    read_only: Var[bool] = field(
        doc="Whether the combobox keeps its value and stays focusable, but refuses changes."
    )

    required: Var[bool] = field(
        doc="Whether a form cannot be submitted until a value is selected."
    )

    name: Var[str] = field(
        doc="The name the value submits under in a form. Without it, the combobox submits nothing."
    )

    form: Var[str] = field(
        doc="The id of the form the combobox belongs to, when it is not inside it."
    )

    debug: Var[bool] = field(
        doc="Whether every change of the state is logged to the console, in development."
    )

    on_value_change: EventHandler[SELECTION_CHANGE] = field(
        doc='Fired when the value changes: the new value (a string, a list with `multiple`, or `None`), then why, such as `"item-press"`, `"clear-press"` or `"remove-press"`.'
    )

    on_query_change: EventHandler[TEXT_CHANGE] = field(
        doc='Fired when the text of the input changes: the new text, then why, such as `"input-change"` or `"item-press"`. Bind it to a handler that loads results for a list of `filter=False`.'
    )

    on_open_change: EventHandler[OPEN_CHANGE] = field(
        doc='Fired when the list opens or closes: whether it is open, then why, such as `"trigger-press"` or `"escape-key"`.'
    )

    on_open_change_complete: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Fired once the list has finished opening or closing, after its animation: whether it is open."
    )

    on_highlight: EventHandler[HIGHLIGHT] = field(
        doc="Fired when the highlight moves: the value of the highlighted option, or `None`, then its row among the options that show."
    )

    on_load_more: EventHandler[no_args_event_spec] = field(
        doc="Fired when the highlight or the scroll reaches the last option, so the next page can load. Not again for the same options."
    )

    on_dismiss_attempt: EventHandler[dismiss_event] = field(
        doc='Fired when `dismissible=False` refused a dismissal made on purpose: why, such as `"escape-key"` or `"outside-press"`.'
    )


class ComboboxLabel(FieldLabel):
    """The visible label of the combobox, which names its input."""

    library = _LIBRARY

    tag = "ComboboxLabel"


class ComboboxControl(FieldControl):
    """The box of the field, around the input and its buttons, as a text field's."""

    _data_slot: ClassVar[str] = "combobox-control"


class ComboboxInput(FieldInput):
    """The text field that filters the list and shows the chosen option's label."""

    library = _LIBRARY

    tag = "ComboboxInput"


class ComboboxTrigger(FieldTrigger):
    """The button that opens and closes the list. Without children, a chevron."""

    library = _LIBRARY

    tag = "ComboboxTrigger"


class ComboboxClear(FieldClear):
    """The button that empties the input and selects nothing. Without children, a cross."""

    library = _LIBRARY

    tag = "ComboboxClear"


class ComboboxChips(CollectionPart):
    """The field of a combobox of several values: its chips, then its input and buttons."""

    library = _LIBRARY

    tag = "ComboboxChips"

    styles: ClassVar[ComponentStyles] = CHIPS

    _inherits: ClassVar[dict[str, str]] = FIELD_LOOK

    size: Var[Responsive[LiteralSize]] = field(
        doc="The size of the field. The root gives it its own."
    )

    variant: Var[LiteralFieldVariant] = field(
        doc="The look of the field. The root gives it its own."
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the field and of its chips."
    )

    radius: Var[LiteralRadius] = field(doc="The radius of the corners of the field.")


class ComboboxChipRemove(FieldButton):
    """The button inside a chip that removes its value. Without children, a cross."""

    library = _LIBRARY

    tag = "ComboboxChipRemove"

    styles: ClassVar[ComponentStyles] = CHIP_REMOVE

    _icon_path: ClassVar[str] = CROSS
    _default_name: ClassVar[str] = "Remove"


def _chip(state: Any) -> list[Any]:
    """Render a chip: its label, then the button that removes it, named after it.

    Args:
        state: The state of the chip.

    Returns:
        Its children.
    """
    label = state["label"].to(str)
    return [
        label,
        ComboboxChipRemove.create(aria_label=LiteralVar.create("Remove ") + label),
    ]


class ComboboxChip(StatePart):
    """One selected value, as a soft badge.

    Without children it shows the label of the value and a button that
    removes it. Its child can be a function of its state: ``value``,
    ``label`` and ``disabled``.
    """

    library = _LIBRARY

    tag = "ComboboxChip"

    styles: ClassVar[ComponentStyles] = CHIP

    value: Var[str] = field(doc="The selected value the chip shows.")

    @classmethod
    def _default_render(cls) -> Any:
        """Show the label and the button that removes the value.

        Returns:
            The function that renders the chip.
        """
        return _chip


class ComboboxValue(StatePart):
    """The selected value, as a function of its state. It renders no element.

    Without children, the labels joined with commas. Its child can be a
    function of its state: ``value``, ``labels`` and ``label``, such as
    ``lambda state: rx.foreach(state.value.to(list[str]), lambda value:
    rx.ui.combobox.chip(value=value))`` for a chip per value.
    """

    library = _LIBRARY

    tag = "ComboboxValue"

    max_labels: Var[int] = field(
        doc='With `multiple`, how many labels the `label` of its state shows before the rest are counted, as in "France, Chile and 2 more".'
    )


class ComboboxChipsOverflow(StatePart):
    """How many chips are hidden: rendering it inside the chips makes them collapse to one line.

    Without children, "+2 more". Its child can be a function of its state:
    ``count`` and ``labels``.
    """

    library = _LIBRARY

    tag = "ComboboxChipsOverflow"

    styles: ClassVar[ComponentStyles] = CHIPS_OVERFLOW


class ComboboxValueIcon(CollectionPart):
    """The selected option's icon beside the input, copied from its item icon."""

    library = _LIBRARY

    tag = "ComboboxValueIcon"

    styles: ClassVar[ComponentStyles] = ITEM_ICON


class ComboboxContent(PopupList):
    """The popup that holds the list, placed against the field."""

    library = _LIBRARY

    tag = "ComboboxContent"


class ComboboxArrow(ListArrow):
    """An arrow on the edge of the popup that points at the field."""

    library = _LIBRARY

    tag = "ComboboxArrow"


class ComboboxStatus(ListMessage):
    """A polite live region for loading, errors and the count of results.

    Its child can be a function of its state: ``status``, ``loading`` and
    ``count``.
    """

    library = _LIBRARY

    tag = "ComboboxStatus"


class ComboboxEmpty(ListMessage):
    """Shown while no option matches, and announced when it appears.

    Its child can be a function of its state: ``loading``, ``empty`` and
    ``query``.
    """

    library = _LIBRARY

    tag = "ComboboxEmpty"


class ComboboxList(ListItems):
    """The listbox that holds the options.

    Without children it renders the root's ``items``, unstyled. Its child
    can be a function of its state, whose ``items`` are the options that
    show.
    """

    library = _LIBRARY

    tag = "ComboboxList"


class ComboboxGroup(ListGroup):
    """A group of options, named by its label, hidden while none of them shows."""

    library = _LIBRARY

    tag = "ComboboxGroup"


class ComboboxGroupLabel(ListGroupLabel):
    """The heading of a group, which names it."""

    library = _LIBRARY

    tag = "ComboboxGroupLabel"


class ComboboxItemIndicator(ListItemIndicator):
    """The check of a selected option. Without children, the check of Radix Themes."""

    library = _LIBRARY

    tag = "ComboboxItemIndicator"


class ComboboxItem(SearchItem):
    """An option. Pressing it selects it, or toggles it with ``multiple``.

    It holds the check of a selected option before its text, unless it is
    given its own ``rx.ui.combobox.item_indicator``.
    """

    library = _LIBRARY

    tag = "ComboboxItem"

    _indicator: ClassVar[type[ListItemIndicator] | None] = ComboboxItemIndicator


class ComboboxItemIcon(ListItemIcon):
    """An icon at the start of an option, which filtering skips."""

    library = _LIBRARY

    tag = "ComboboxItemIcon"


class ComboboxItemText(ListItemText):
    """The text of an option, with what the input matched marked."""

    library = _LIBRARY

    tag = "ComboboxItemText"


class ComboboxSeparator(ListSeparator):
    """A line between options or groups."""

    library = _LIBRARY

    tag = "ComboboxSeparator"


class _SelectAllIndicator(UIComponent):
    """The check of the option that selects all, and its dash while only some are."""

    tag = "span"

    styles: ClassVar[ComponentStyles] = ComboboxItemIndicator.styles

    _named_as: ClassVar[str | None] = "combobox.select_all"


class ComboboxSelectAll(CollectionPart):
    """An option that selects every matching option with ``multiple``, or clears them.

    It holds a check while all of them are selected and a dash while some
    are, before what it shows.
    """

    library = _LIBRARY

    tag = "ComboboxSelectAll"

    styles: ClassVar[ComponentStyles] = ITEM

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the option, with its check before what it shows.

        Args:
            *children: What it shows.
            **props: The properties of the option.

        Returns:
            The option.
        """
        return super().create(
            _SelectAllIndicator.create(icon("check", CHECK, 9), icon("dash", DASH, 9)),
            *children,
            **props,
        )


class ComboboxCreate(StatePart):
    """An option that creates an item from the text, shown while no option's label matches it.

    Its child can be a function of its state: ``query``, ``highlighted``,
    ``pending`` and ``error``, such as ``lambda state: rx.text("Create ",
    state.query)``.
    """

    library = _LIBRARY

    tag = "ComboboxCreate"

    styles: ClassVar[ComponentStyles] = ITEM

    min_length: Var[int] = field(
        doc="How many characters the text needs before the option shows."
    )

    on_create: EventHandler[passthrough_event_spec(str)] = field(
        doc="Fired with the text when the option is chosen. It does not change the value: add the new option to the list and select it."
    )


def _option(**props: Any) -> Component:
    """Create an option whose text marks what the input matched.

    Args:
        **props: The props of the option, its ``label`` included.

    Returns:
        The option.
    """
    return ComboboxItem.create(ComboboxItemText.create(), **props)


def _chips(state: Any) -> Var:
    """Render a chip for each selected value.

    Args:
        state: The state of the value.

    Returns:
        The chips, each keyed by its value.
    """
    value = Var("chip_value")
    return map_array_operation(
        state["value"].to(list[str])._or_empty(),
        ArgsFunctionOperation.create(
            ("chip_value",), element(ComboboxChip.create(value=value, key=value))
        ),
    )


class HighLevelCombobox(ComboboxRoot):
    """A combobox of a list of options, in one call."""

    @classmethod
    def create(
        cls,
        items: Sequence[str | Mapping[str, Any]] | Var[Sequence[Any]] | AsyncOptions,
        *,
        label: str | Var[str] | None = None,
        placeholder: str | Var[str] | None = None,
        empty: str | Var[str] | None = "No results found.",
        clearable: bool = True,
        **props: Any,
    ) -> Component:
        """Create a combobox of the options given.

        Args:
            items: The options: strings, or dicts of a ``value``, a ``label``
                and maybe ``keywords`` and ``disabled``, a Var of either, or
                the options ``rx.ui.async_options`` loads as the user types.
            label: The label of the field.
            placeholder: What the input shows while it is empty.
            empty: What the list says while no option matches.
            clearable: Whether the field has a button that clears it.
            **props: The props of the root, such as ``value``, ``multiple``
                and ``on_value_change``.

        Returns:
            The combobox: a label, the field with a chip per value when
            ``multiple`` is set, and the list.
        """
        options, loaded = list_contents(items, _option)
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

        def field() -> tuple[Component, list[Component]]:
            """Make the input and the buttons of the field.

            Returns:
                The input, and the clear and trigger buttons.
            """
            input_props: dict[str, Any] = {}
            if placeholder is not None:
                input_props["placeholder"] = placeholder
            buttons = [
                *([ComboboxClear.create()] if clearable else []),
                ComboboxTrigger.create(),
            ]
            return ComboboxInput.create(**input_props), buttons

        def chips() -> Component:
            """Make the field of several values, with a chip each.

            Returns:
                The field.
            """
            input, buttons = field()
            return ComboboxChips.create(
                ComboboxValue.create(_chips), input, *buttons, **field_props
            )

        def control() -> Component:
            """Make the field of one value.

            Returns:
                The field.
            """
            input, buttons = field()
            return ComboboxControl.create(input, *buttons, **field_props)

        multiple = literal(props.get("multiple"))
        if isinstance(multiple, Var):
            # State says whether there are several values: the field follows it.
            box = cond(multiple, chips(), control())
        else:
            box = chips() if multiple else control()
        return ComboboxRoot.create(
            *([] if label is None else [ComboboxLabel.create(label)]),
            box,
            ComboboxContent.create(
                *([] if empty is None else [ComboboxEmpty.create(empty)]),
                ComboboxList.create(*options),
                **content_props,
            ),
            **loaded,
            **props,
        )


class Combobox(ComponentNamespace):
    """Search a list of options and choose one or several."""

    root = staticmethod(ComboboxRoot.create)
    label = staticmethod(ComboboxLabel.create)
    control = staticmethod(ComboboxControl.create)
    input = staticmethod(ComboboxInput.create)
    trigger = staticmethod(ComboboxTrigger.create)
    clear = staticmethod(ComboboxClear.create)
    chips = staticmethod(ComboboxChips.create)
    value = staticmethod(ComboboxValue.create)
    chip = staticmethod(ComboboxChip.create)
    chip_remove = staticmethod(ComboboxChipRemove.create)
    chips_overflow = staticmethod(ComboboxChipsOverflow.create)
    value_icon = staticmethod(ComboboxValueIcon.create)
    content = staticmethod(ComboboxContent.create)
    arrow = staticmethod(ComboboxArrow.create)
    status = staticmethod(ComboboxStatus.create)
    empty = staticmethod(ComboboxEmpty.create)
    list = staticmethod(ComboboxList.create)
    select_all = staticmethod(ComboboxSelectAll.create)
    group = staticmethod(ComboboxGroup.create)
    group_label = staticmethod(ComboboxGroupLabel.create)
    item = staticmethod(ComboboxItem.create)
    item_icon = staticmethod(ComboboxItemIcon.create)
    item_text = staticmethod(ComboboxItemText.create)
    item_indicator = staticmethod(ComboboxItemIndicator.create)
    separator = staticmethod(ComboboxSeparator.create)
    create_option = staticmethod(ComboboxCreate.create)
    __call__ = staticmethod(HighLevelCombobox.create)


combobox = Combobox()
