"""Interactive components provided by @radix-ui/themes."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Annotated, Any, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.event import EventHandler, input_event, key_event
from reflex_base.utils.types import is_optional, safe_issubclass, value_inside_optional
from reflex_base.vars.base import Var
from reflex_base.vars.number import ternary_operation
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.debounce import DebounceInput
from reflex_components_core.el import elements

from reflex_components_radix.themes.base import (
    LiteralAccentColor,
    LiteralRadius,
    RadixThemesComponent,
)

LiteralTextFieldSize = Literal["1", "2", "3"]
LiteralTextFieldVariant = Literal["classic", "surface", "soft"]


# Radix puts hidden and type on the inner input, so a hidden input leaves its
# wrapper on the page as an empty bar. This rule hides the wrapper while the
# rendered input is hidden, so it follows state and scripts too. :where keeps
# the specificity of one class, so a display class from the user still wins.
_HIDDEN_INPUT_WRAPPER = "&:where(:has(> input:is([hidden], [type=hidden i])))"


def _can_hide_wrapper(props: Mapping[str, Any]) -> bool:
    """Check if the TextField.Root wrapper must follow a hidden input.

    Args:
        props: The props of the input.

    Returns:
        True if the input can be hidden and the user sets no display.
    """
    style = props.get("style")
    styles = style if isinstance(style, Sequence) else (style,)
    if "display" in props or any(
        isinstance(s, Mapping) and "display" in s for s in styles
    ):
        return False
    hidden, input_type = props.get("hidden"), props.get("type")
    return (
        (hidden is not None and hidden is not False)
        or isinstance(input_type, Var)
        or (isinstance(input_type, str) and input_type.lower() == "hidden")
    )


class TextFieldRoot(elements.Input, RadixThemesComponent):
    """Captures user input with an optional slot for buttons and icons."""

    tag = "TextField.Root"

    size: Var[Responsive[LiteralTextFieldSize]] = field(doc='Text field size "1" - "3"')

    variant: Var[LiteralTextFieldVariant] = field(
        doc='Variant of text field: "classic" | "surface" | "soft"'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="Override theme color for text field"
    )

    radius: Var[LiteralRadius] = field(
        doc='Override theme radius for text field: "none" | "small" | "medium" | "large" | "full"'
    )

    auto_complete: Var[str] = field(
        doc='The autocomplete hint, e.g. "off", "on" or "email". True and False become "on" and "off".'
    )

    default_value: Var[str | None] = field(
        doc="The value of the input when initially rendered."
    )

    disabled: Var[bool] = field(doc="Disables the input")

    max_length: Var[int] = field(
        doc="Specifies the maximum number of characters allowed in the input"
    )

    min_length: Var[int] = field(
        doc="Specifies the minimum number of characters required in the input"
    )

    name: Var[str] = field(doc="Name of the input, used when sending form data")

    placeholder: Var[str] = field(doc="Placeholder text in the input")

    read_only: Var[bool] = field(doc="Indicates whether the input is read-only")

    required: Var[bool] = field(doc="Indicates that the input is required")

    type: Var[str] = field(doc="Specifies the type of input")

    value: Var[str | int | float] = field(doc="Value of the input")

    list: Var[str] = field(doc="References a datalist for suggested options")

    on_change: Annotated[EventHandler, input_event] = field(
        doc="Fired when the value of the textarea changes."
    )

    on_focus: Annotated[EventHandler, input_event] = field(
        doc="Fired when the textarea is focused."
    )

    on_blur: Annotated[EventHandler, input_event] = field(
        doc="Fired when the textarea is blurred."
    )

    on_key_down: Annotated[EventHandler, key_event] = field(
        doc="Fired when a key is pressed down."
    )

    on_key_up: Annotated[EventHandler, key_event] = field(
        doc="Fired when a key is released."
    )

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create an Input component.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The component.
        """
        # React drops a bool autoComplete, the DOM takes a string
        auto_complete = props.get("auto_complete")
        if isinstance(auto_complete, bool):
            props["auto_complete"] = "on" if auto_complete else "off"
        elif isinstance(auto_complete, Var) and safe_issubclass(
            value_inside_optional(auto_complete._var_type), bool
        ):
            props["auto_complete"] = ternary_operation(
                auto_complete, Var.create("on"), Var.create("off")
            )

        if _can_hide_wrapper(props):
            hide = {_HIDDEN_INPUT_WRAPPER: {"display": "none"}}
            style = props.get("style")
            if isinstance(style, Var):
                # Put a style Var after the rule, so a display in it wins.
                props["style"] = {**hide, "&": style}
            else:
                props.update(hide)

        value = props.get("value")

        # React expects an empty string(instead of null) for controlled inputs.
        if value is not None and is_optional(
            (value_var := Var.create(value))._var_type
        ):
            value_var_is_not_none = value_var != Var.create(None)
            value_var_is_not_undefined = value_var != Var(_js_expr="undefined")
            props["value"] = ternary_operation(
                value_var_is_not_none & value_var_is_not_undefined,
                value,
                Var.create(""),
            )

        component = super().create(*children, **props)
        if props.get("value") is not None and props.get("on_change") is not None:
            # create a debounced input if the user requests full control to avoid typing jank
            return DebounceInput.create(component)
        return component


class TextFieldSlot(RadixThemesComponent):
    """Contains icons or buttons associated with an Input."""

    tag = "TextField.Slot"

    color_scheme: Var[LiteralAccentColor] = field(
        doc="Override theme color for text field slot"
    )

    side: Var[Literal["left", "right"]] = field(
        doc="Which side of the input the slot should be placed on"
    )


class TextField(ComponentNamespace):
    """TextField components namespace."""

    slot = staticmethod(TextFieldSlot.create)
    __call__ = staticmethod(TextFieldRoot.create)


input = text_field = TextField()
