"""Radix form component."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, ClassVar, Literal

from reflex_base.components.component import (
    BaseComponent,
    Component,
    ComponentNamespace,
    field,
)
from reflex_base.components.memo import MemoComponent
from reflex_base.event import EventHandler, no_args_event_spec
from reflex_base.utils.form import FormData as _FormData
from reflex_base.utils.format import to_snake_case
from reflex_base.vars.base import LiteralVar, Var
from reflex_components_core.core.debounce import DebounceInput
from reflex_components_core.el.elements.forms import BaseInput, Select, Textarea
from reflex_components_core.el.elements.forms import Form as HTMLForm

from .base import RadixPrimitiveComponentWithClassName

# Radix Form.Control composes with native form controls only: an input, select
# or textarea, or a component rendering one. Its other primitives, such as
# Checkbox and Select, do not compose with it.
_FORM_CONTROL_CHILD_TYPES = (BaseInput, Select, Textarea, DebounceInput)


class FormComponent(RadixPrimitiveComponentWithClassName):
    """Base class for all @radix-ui/react-form components."""

    library = "@radix-ui/react-form@0.3.0"


class FormRoot(FormComponent, HTMLForm):
    """The root component of a radix form."""

    tag = "Root"

    alias = "RadixFormRoot"

    on_clear_server_errors: EventHandler[no_args_event_spec] = field(
        doc="Fired when the errors are cleared."
    )

    def add_style(self) -> dict[str, Any] | None:
        """Add style to the component.

        Returns:
            The style of the component.
        """
        return {"width": "100%"}


def _has_name(component: Component) -> bool:
    """Return whether a form component has a name, or may have one at runtime.

    Args:
        component: The form component to inspect.

    Returns:
        False when the name is missing or statically empty, which Radix treats
        as missing.
    """
    # Custom attributes override the props they share a name with.
    name = component.custom_attrs.get("name", getattr(component, "name", None))
    if isinstance(name, LiteralVar):
        name = name._decode()
    return isinstance(name, Var) or bool(name)


def _iter_unnamed_field_parts(component: BaseComponent) -> Iterator[FormComponent]:
    """Yield the parts below a form field that have no name of their own.

    Args:
        component: The component tree to walk.

    Yields:
        Each label, control, message and validity state taking its name from the
        form field, except those of a nested form field or passed to a memo,
        whose body may render them in a form field of its own.
    """
    children = list(component.children)
    if isinstance(component, Component):
        children.extend(component._get_components_in_props())
    for child in children:
        if isinstance(child, (FormField, MemoComponent)):
            continue
        if isinstance(
            child, (FormLabel, FormControl, FormMessage, FormValidityState)
        ) and not _has_name(child):
            yield child
        yield from _iter_unnamed_field_parts(child)


class FormField(FormComponent):
    """A form field component."""

    tag = "Field"

    alias = "RadixFormField"

    # Radix passes the field's name to the control its ``FormControl`` renders.
    _is_form_field = True

    name: Var[str] = field(
        doc="The name of the form field, that is passed down to the control and used to match with validation messages."
    )

    server_invalid: Var[bool] = field(
        doc="Flag to mark the form field as invalid, for server side validation."
    )

    @classmethod
    def create(cls, *children, **props):
        """Create a Form Field component.

        Args:
            *children: The children of the form field.
            **props: The properties of the form field.

        Returns:
            The form field component.

        Raises:
            ValueError: If the form field has no name and a part in it needs one.
        """
        component = super().create(*children, **props)
        # Radix throws while rendering such a part, which takes down the page.
        if not _has_name(component) and (
            part := next(_iter_unnamed_field_parts(component), None)
        ):
            msg = (
                f"rx.form.{to_snake_case(part.tag or '')} takes its `name` from "
                "the enclosing rx.form.field, which has none. Set one, such as "
                '`rx.form.field(..., name="email")`.'
            )
            raise ValueError(msg)
        return component

    def add_style(self) -> dict[str, Any] | None:
        """Add style to the component.

        Returns:
            The style of the component.
        """
        return {"display": "grid", "margin_bottom": "10px"}


class FormLabel(FormComponent):
    """A form label component."""

    tag = "Label"

    alias = "RadixFormLabel"

    name: Var[str] = field(
        doc="The name of the field the label belongs to, in place of the name of the enclosing form field."
    )

    def add_style(self) -> dict[str, Any] | None:
        """Add style to the component.

        Returns:
            The style of the component.
        """
        return {"font_size": "15px", "font_weight": "500", "line_height": "35px"}


class FormControl(FormComponent):
    """A form control component."""

    tag = "Control"

    alias = "RadixFormControl"

    # Renders an input, or its child with ``as_child``, named by the enclosing
    # ``FormField`` unless the control or its child carries a ``name``.
    _is_form_field_control = True

    name: Var[str] = field(
        doc="The name of the control, in place of the name of the enclosing form field."
    )

    @classmethod
    def create(cls, *children, **props):
        """Create a Form Control component.

        The control renders an input, or the native form control its child
        renders, which then takes the enclosing form field's name and
        validation messages.

        Args:
            *children: The control to render, if any.
            **props: The properties of the form control.

        Returns:
            The form control component.

        Raises:
            ValueError: If more than one child is given.
            TypeError: If the child does not render a native form control.
        """
        if len(children) > 1:
            msg = f"FormControl can only have at most one child, got {len(children)} children"
            raise ValueError(msg)
        for child in children:
            if not isinstance(child, _FORM_CONTROL_CHILD_TYPES):
                msg = (
                    "The child of rx.form.control must render a native form "
                    "control: rx.input, rx.text_area, rx.debounce_input, "
                    "rx.el.input, rx.el.select or rx.el.textarea, not "
                    f"{type(child).__name__}. Radix forms do not compose with "
                    "other controls such as rx.checkbox or rx.select; give those "
                    "a `name` and place them under rx.form.root or rx.form.field "
                    "instead."
                )
                raise TypeError(msg)
            # Radix renders the child as the control only with asChild.
            props["as_child"] = True
        return super().create(*children, **props)


LiteralMatcher = Literal[
    "badInput",
    "patternMismatch",
    "rangeOverflow",
    "rangeUnderflow",
    "stepMismatch",
    "tooLong",
    "tooShort",
    "typeMismatch",
    "valid",
    "valueMissing",
]


class FormMessage(FormComponent):
    """A form message component."""

    tag = "Message"

    alias = "RadixFormMessage"

    name: Var[str] = field(
        doc="Used to target a specific field by name when rendering outside of a Field part."
    )

    match: Var[LiteralMatcher] = field(
        doc="Used to indicate on which condition the message should be visible."
    )

    force_match: Var[bool] = field(
        doc="Forces the message to be shown. This is useful when using server-side validation."
    )

    def add_style(self) -> dict[str, Any] | None:
        """Add style to the component.

        Returns:
            The style of the component.
        """
        return {"font_size": "13px", "opacity": "0.8", "color": "white"}

    def _exclude_props(self) -> list[str]:
        """Exclude force_match when match is not set.

        Radix only reads forceMatch together with match. Without match it passes
        forceMatch through to the DOM element, and React logs an unknown prop.

        Returns:
            The props to exclude.
        """
        if self.match is None:
            return [*super()._exclude_props(), "force_match"]
        return super()._exclude_props()


class FormValidityState(FormComponent):
    """A form validity state component."""

    tag = "ValidityState"
    alias = "RadixFormValidityState"

    name: Var[str] = field(
        doc="The name of the field to read the validity of, in place of the name of the enclosing form field."
    )


class FormSubmit(FormComponent):
    """A form submit component."""

    tag = "Submit"
    alias = "RadixFormSubmit"


# This class is created mainly for reflex-web docs.
class Form(FormRoot):
    """The Form component."""


class FormNamespace(ComponentNamespace):
    """Form components."""

    # Stubbed as a class so ``rx.form.FormData`` works in type annotations.
    _stub_as_class: ClassVar[bool] = True

    root = staticmethod(FormRoot.create)
    control = staticmethod(FormControl.create)
    field = staticmethod(FormField.create)
    label = staticmethod(FormLabel.create)
    message = staticmethod(FormMessage.create)
    submit = staticmethod(FormSubmit.create)
    validity_state = staticmethod(FormValidityState.create)
    FormData = _FormData
    __call__ = staticmethod(Form.create)


form = FormNamespace()
