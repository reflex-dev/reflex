"""A segmented control: a group of native radio buttons, drawn as one control.

Each item is a label around a radio button that is not seen, so the browser
chooses an item, before the page hydrates too: Tab stops at the group once
and the arrow keys move through it, choosing. What marks the chosen item is
placed by the styles of the control, from where the checked radio button is
among its items.
"""

from __future__ import annotations

import functools
import operator
from collections.abc import Sequence
from typing import Any, ClassVar, Literal, cast

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.components.tags.iter_tag import _render_fn_params
from reflex_base.event import EventHandler, input_event
from reflex_base.utils.types import safe_issubclass
from reflex_base.vars.base import Var, VarData, get_unique_variable_name
from reflex_base.vars.function import ArgsFunctionOperation
from reflex_base.vars.sequence import ArrayVar
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.foreach import Foreach

from reflex_components_ui.base import Part, UIComponent, scope_ids
from reflex_components_ui.components._group import (
    GroupInput,
    GroupRoot,
    group_name,
    input_props,
    is_value,
    state_of,
)
from reflex_components_ui.event import with_native_details
from reflex_components_ui.props import style_before
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles import ui_sdk
from reflex_components_ui.styles.segmented_control import (
    COUNT,
    INDEX,
    INDEX_OF_VALUE,
    PLACED,
    SEGMENTED_CONTROL,
    SEGMENTED_CONTROL_INPUT,
    SEGMENTED_CONTROL_ITEM,
    chosen,
)
from reflex_components_ui.themes import LiteralAccentColor


class SegmentedControlRoot(GroupRoot):
    """Root element for a SegmentedControl component."""

    ui_sdk_styles: ClassVar[ComponentStyles | None] = ui_sdk.SEGMENTED_CONTROL

    _ui_slot: ClassVar[str | None] = "segmented-control"

    _agent_control: ClassVar[str | None] = "segmented-control"

    tag = "div"

    styles: ClassVar[ComponentStyles] = SEGMENTED_CONTROL

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc='The size of the segmented control: "1" | "2" | "3"'
    )

    variant: Var[Literal["classic", "surface"]] = field(
        doc='Variant of button: "classic" | "surface"'
    )

    type: Var[Literal["single", "multiple"]] = field(
        doc='The type of the segmented control, either "single" for selecting one option or "multiple" for selecting multiple options.'
    )

    color_scheme: Var[LiteralAccentColor] = field(doc="Override theme color for button")

    radius: Var[Literal["none", "small", "medium", "large", "full"]] = field(
        doc='The radius of the segmented control: "none" | "small" | "medium" | "large" | "full"'
    )

    default_value: Var[str | Sequence[str]] = field(
        doc="The default value of the segmented control."
    )

    value: Var[str | Sequence[str]] = field(
        doc="The current value of the segmented control."
    )

    name: Var[str] = field(
        doc="The name of the control, under which its form submits the value of the chosen item. A control without one is no value of its form."
    )

    on_change: EventHandler[with_native_details(input_event)] = field(
        doc="Handles the `onChange` event for the SegmentedControl component."
    )

    _holds = staticmethod(is_value)

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a SegmentedControlRoot.

        What marks the chosen item is as wide as one item and moved to it,
        so the control counts its items: while compiling when they are its
        children, and in the browser when a ``foreach`` renders them.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The SegmentedControlRoot component.
        """
        placement: dict[str, Any] = {COUNT: len(children)}
        if len(children) == 1 and isinstance(children[0], Foreach):
            foreach = children[0]
            values = cast("ArrayVar", foreach.iterable)
            placement[COUNT] = values.length()
            selected = props.get("value", props.get("default_value"))
            # The element and, when the render function takes it, its index.
            args = [values._element_placeholder()]
            if len(_render_fn_params(foreach.render_fn)) == 2:
                args.append(Var(get_unique_variable_name(), _var_type=int))
            item = foreach.render_fn(*args)
            if selected is not None and isinstance(item, SegmentedControlItem):
                # For the items after the ones the style table places.
                item_value = ArgsFunctionOperation.create(
                    tuple(str(arg) for arg in args), item.value
                )
                index = Var(
                    f"({values._or_empty()!s}.map({item_value!s})"
                    f".indexOf({Var.create(selected)!s}))",
                    _var_type=int,
                    _var_data=VarData.merge(
                        values._get_all_var_data(),
                        item_value._get_all_var_data(),
                        Var.create(selected)._get_all_var_data(),
                    ),
                )
                placement[INDEX_OF_VALUE] = index
        elif len(children) > PLACED:
            placement[INDEX] = {
                chosen(position): position - 1
                for position in range(PLACED + 1, len(children) + 1)
            }
        style_before(props, placement)
        return super().create(
            *children, Part.create(part="indicator", tag="div"), **props
        )

    def _bind(self) -> None:
        """Name the control: the browser takes radio buttons for one group by it."""
        self._name = group_name(self, self.name)

    def _exclude_props(self) -> list[str]:
        """Keep the props that are styles, or the state of the items, off the control.

        Returns:
            The props read as styles, what the control hands its items, and
            the type: as in Radix Themes, one item is chosen whatever it
            says.
        """
        return [
            *super()._exclude_props(),
            "size",
            "variant",
            "type",
            "value",
            "default_value",
            "name",
        ]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the control.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with the role of a group of radio buttons.
        """
        return super()._render(props).add_props(role="radiogroup")


class SegmentedControlInput(GroupInput):
    """The radio button of an item, which is not seen and covers the item."""

    # Hidden, which is what it is, not a look.
    _look_free: ClassVar[bool] = True

    styles: ClassVar[ComponentStyles] = SEGMENTED_CONTROL_INPUT

    _type: ClassVar[str] = "radio"

    value: Var[str] = field(doc="The value of the item.")

    def _join(self, group: Any) -> None:
        """Take the name and the state of the radio button from the control.

        Args:
            group: The control the item is in.
        """
        attributes: dict[str, Any] = {}
        if group._name is None:
            scope_ids(self, {"name": ""})
            # A control without a name is no value of a form, as in Radix
            # Themes: an input of no form is in no form's data.
            attributes["form"] = ""
        else:
            attributes["name"] = group._name
        self._group = {**attributes, **state_of(group, self.value)}


class SegmentedControlItem(UIComponent):
    """An item in the SegmentedControl component."""

    ui_sdk_styles: ClassVar[ComponentStyles | None] = ui_sdk.SEGMENTED_CONTROL_ITEM

    _ui_slot: ClassVar[str | None] = "segmented-control-item"

    tag = "label"

    styles: ClassVar[ComponentStyles] = SEGMENTED_CONTROL_ITEM

    value: Var[str] = field(doc="The value of the item.")

    _valid_parents: ClassVar[list[str]] = ["SegmentedControlRoot"]

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create an item: its radio button, the line before it, and its text.

        Args:
            *children: What the item shows.
            **props: The props of the item. Its value, its handlers and its
                aria and data attributes are given to the radio button.

        Returns:
            The item.
        """
        own = input_props(SegmentedControlInput, props)
        text = _text_of(children)
        if text is not None:
            # Written once, so it is found and read out once.
            label = Part.create(
                Part.create(*children, part="text", tag="span"),
                part="text_label",
                tag="span",
                custom_attrs={"data-text": text},
            )
        else:
            label = Part.create(
                Part.create(*children, part="active", tag="span"),
                Part.create(
                    *children,
                    part="inactive",
                    tag="span",
                    custom_attrs={"aria-hidden": True},
                ),
                part="label",
                tag="span",
            )
        return super().create(
            SegmentedControlInput.create(**own),
            Part.create(part="separator", tag="span"),
            label,
            value=own.get("value"),
            **props,
        )

    def _exclude_props(self) -> list[str]:
        """Keep the value, which is the radio button's, off the label.

        Returns:
            The props read as styles, and the value.
        """
        return [*super()._exclude_props(), "value"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the item.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, marked for the rule that hides the line beside the
            chosen item.
        """
        return super()._render(props).add_props(**{"data-rx-segmented-item": ""})


def _text_of(children: tuple[Any, ...]) -> str | Var[str] | None:
    """Read what an item shows as one text, when it shows text alone.

    Args:
        children: The children of the item.

    Returns:
        The text, joined from the children, a Var when one is bound to
        state; or None when the item shows anything else, such as an icon.
    """
    if not children or not all(
        isinstance(child, str)
        or (isinstance(child, Var) and safe_issubclass(child._var_type, str))
        for child in children
    ):
        return None
    if all(isinstance(child, str) for child in children):
        return "".join(children)
    return functools.reduce(
        operator.add, (Var.create(child).to(str) for child in children)
    )


class SegmentedControl(ComponentNamespace):
    """SegmentedControl components namespace."""

    root = staticmethod(SegmentedControlRoot.create)
    item = staticmethod(SegmentedControlItem.create)


segmented_control = SegmentedControl()
