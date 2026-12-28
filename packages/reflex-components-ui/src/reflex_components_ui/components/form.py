"""A form: the native element, and its fields: the parts of ``@ui-sdk/react/field``.

UI SDK links a field's label and messages to its control, and shows the
messages of what is not valid once a submit finds the control invalid,
as Radix does.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, ClassVar, Literal

from reflex_base.components.component import (
    BaseComponent,
    Component,
    ComponentNamespace,
    field,
)
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, no_args_event_spec
from reflex_base.utils.form import FormData as _FormData
from reflex_base.vars.base import LiteralVar, Var
from reflex_components_core.core.debounce import DebounceInput
from reflex_components_core.el.elements.forms import BaseInput, Select, Textarea
from reflex_components_core.el.elements.forms import Form as HTMLForm

from reflex_components_ui.base import UIComponent, own_scope, scope_ids
from reflex_components_ui.components._group import literal
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.form import FORM, FORM_FIELD, FORM_LABEL, FORM_MESSAGE

# A form control composes with native form controls only: an input, select
# or textarea, or a component rendering one.
_FORM_CONTROL_CHILD_TYPES = (BaseInput, Select, Textarea, DebounceInput)

_LIBRARY = entry("field")

# What follows the id of a field in the id of a control given none.
_CONTROL = "-control"

# The ref of a field the server finds invalid: the first control of the form
# that is not valid takes the focus, as in Radix.
_FOCUS_INVALID = (
    "((field) => { const form = field?.closest('form'); if (!form) return;"
    " const control = [...form.elements].find((element) =>"
    " element.matches?.('input, select, textarea') &&"
    " (element.ariaInvalid === 'true' || !element.validity.valid));"
    " control?.focus(); })"
)


def _find(component: BaseComponent, kind: type | tuple[type, ...]) -> Iterator[Any]:
    """Find the components of a kind below another, at any depth.

    Args:
        component: Where to look.
        kind: The class of what is looked for.

    Yields:
        Each one, in the order of the tree.
    """
    for child in component.children:
        if isinstance(child, kind):
            yield child
        yield from _find(child, kind)


def _native(control: Component) -> Component:
    """Find the native control a component renders.

    Args:
        control: A form control, or a component that draws a box around one.

    Returns:
        The component that renders the input, the select or the textarea.
    """
    if isinstance(control, UIComponent) and control.tag in ("div", "InputGroup"):
        return control.children[0]  # pyright: ignore[reportReturnType]
    return control


def _give(control: Component, prop: str, value: Any) -> Any:
    """Give a control an attribute, unless it has it already.

    Args:
        control: The component that renders the control.
        prop: The attribute.
        value: Its value.

    Returns:
        The value the control has now.
    """
    if prop in control.get_fields():
        current = getattr(control, prop)
        if current is None:
            setattr(control, prop, value)
            return value
        return current
    return control.custom_attrs.setdefault(prop, value)


class FormRoot(HTMLForm, UIComponent):
    """A form: a ``form`` element that hands the values of its controls to a handler.

    The form element of Reflex comes first: it renders the submit it handles
    over what an rx.ui element renders.
    """

    tag = "form"

    styles: ClassVar[ComponentStyles] = FORM

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child."
    )

    on_clear_server_errors: EventHandler[no_args_event_spec] = field(
        doc="Fired when the errors are cleared."
    )

    def _set_slot(self) -> None:
        """Render the form itself: it is the element that submits."""

    def _render(self) -> CommonTag:
        """Render the form.

        Returns:
            The tag. Server errors are cleared where Radix clears them: on a
            submit and on a reset.
        """
        tag = super()._render()
        clear = tag.props.get("onClearServerErrors")
        tag = tag.remove_props("onClearServerErrors")
        if clear is None:
            return tag
        clear = LiteralVar.create(clear)
        handler = Var(
            f"((event) => {{ ({clear!s})(event); }})",
            _var_data=clear._get_all_var_data(),
        )
        return tag.add_props(onReset=handler, onSubmitCapture=handler)


class FormField(SDKPart):
    """A form field component."""

    library = _LIBRARY

    tag = "Field"

    styles: ClassVar[ComponentStyles] = FORM_FIELD

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child."
    )

    name: Var[str] = field(
        doc="The name of the form field, that is passed down to the control and used to match with validation messages."
    )

    server_invalid: Var[bool] = field(
        doc="Flag to mark the form field as invalid, for server side validation."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the field: name its control, and point its labels at it.

        The link is in the page the server sends, so that a label gives its
        control the focus without JavaScript, as in Radix.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        control_id: Any = None
        scoped = False
        for control in _find(self, Component):
            if not getattr(control, "_is_field_control", False):
                continue
            if self.name is not None:
                _give(control, "name", self.name)
            if control_id is None and not scoped:
                control_id = control.id
                if control_id is None:
                    # The id of a scope the field owns, one for each field
                    # rendered, each row of a list included.
                    own_scope(self)
                    scope_ids(control, {"id": _CONTROL})
                    scoped = True
            if self.server_invalid is not None:
                control.custom_attrs.setdefault(
                    "aria-invalid",
                    Var(
                        f"({self.server_invalid!s} || undefined)",
                        _var_data=self.server_invalid._get_all_var_data(),
                    ),
                )
        for label in _find(self, FormLabel):
            if "htmlFor" in label.custom_attrs:
                continue
            if scoped:
                scope_ids(label, {"htmlFor": _CONTROL})
            elif control_id is not None:
                label.custom_attrs["htmlFor"] = control_id

    def _exclude_props(self) -> list[str]:
        """Keep what UI SDK is given otherwise off the field.

        Returns:
            The props read as styles, ``as_child`` and ``server_invalid``.
        """
        return [*super()._exclude_props(), "as_child", "server_invalid"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the field.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: invalid while the server says so, and the browser's
            validity otherwise. The control takes the focus when the server
            finds the field invalid, as in Radix.
        """
        tag = super()._render(props)
        invalid = self.server_invalid
        if invalid is None or literal(invalid) is False:
            return tag
        if literal(invalid) is True:
            return tag.add_props(invalid=True, ref=Var(_FOCUS_INVALID))
        var_data = invalid._get_all_var_data()
        return tag.add_props(
            invalid=Var(f"({invalid!s} || undefined)", _var_data=var_data),
            # A ref that is new when the server finds the field invalid, so
            # that React calls it then.
            ref=Var(
                f"({invalid!s} ? {_FOCUS_INVALID} : undefined)", _var_data=var_data
            ),
        )


class FormLabel(UIComponent):
    """A form label component.

    A native label, which the field points at its control in the page the
    server sends: UI SDK's label points at an id of its own until the page
    hydrates.
    """

    tag = "label"

    styles: ClassVar[ComponentStyles] = FORM_LABEL

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child."
    )

    def _set_slot(self) -> None:
        """Render the label itself."""


class FormControl(SDKPart):
    """A form control component."""

    # A form finds the name this submits under, for a handler that types it.
    _is_form_control: ClassVar[bool] = True

    library = _LIBRARY

    tag = "FieldControl"

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child."
    )

    name: Var[str] = field(
        doc="The name of the control, in place of the name of the enclosing form field."
    )

    # Named by the field around it, which points its labels at it.
    _is_field_control: ClassVar[bool] = True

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
            TypeError: If the child does not render a native form control, or
                props other than its name are given with a child.
        """
        if len(children) > 1:
            msg = f"FormControl can only have at most one child, got {len(children)} children"
            raise ValueError(msg)
        for child in children:
            if not isinstance(child, _FORM_CONTROL_CHILD_TYPES):
                msg = (
                    "The child of rx.ui.form.control must render a native form "
                    "control: rx.ui.input, rx.ui.text_area, rx.debounce_input, "
                    "rx.el.input, rx.el.select or rx.el.textarea, not "
                    f"{type(child).__name__}. Give other controls such as "
                    "rx.ui.checkbox or rx.ui.select a `name` and place them "
                    "under rx.ui.form.root or rx.ui.form.field instead."
                )
                raise TypeError(msg)
            if extra := sorted(props.keys() - {"name", "as_child"}):
                msg = (
                    "rx.ui.form.control renders its child in its place, so give "
                    f"{', '.join(extra)} to the child instead."
                )
                raise TypeError(msg)
            # The child is the control: what the field gives a control goes
            # to the native element it renders.
            native = _native(child)
            native._is_field_control = True  # pyright: ignore[reportAttributeAccessIssue]
            name = props.get("name")
            if name is not None:
                _give(native, "name", LiteralVar.create(name))
            return child
        return super().create(**props)

    def _exclude_props(self) -> list[str]:
        """Keep ``as_child`` off the input.

        Returns:
            The props read as styles, and ``as_child``.
        """
        return [*super()._exclude_props(), "as_child"]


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


class FormMessage(UIComponent):
    """A form message component."""

    tag = "span"

    styles: ClassVar[ComponentStyles] = FORM_MESSAGE

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child."
    )

    name: Var[str] = field(
        doc="Used to target a specific field by name when rendering outside of a Field part."
    )

    match: Var[LiteralMatcher] = field(
        doc="Used to indicate on which condition the message should be visible."
    )

    force_match: Var[bool] = field(
        doc="Forces the message to be shown. This is useful when using server-side validation."
    )

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create a message: one shown always, or the error of a condition.

        Args:
            *children: What the message says.
            **props: The properties of the message.

        Returns:
            The message. One with a condition is an error of UI SDK, which
            shows it when the condition holds, or when it is forced to.
        """
        if cls is FormMessage and props.get("match") is not None:
            return _FormError.create(*children, **props)
        return super().create(*children, **props)

    def _set_slot(self) -> None:
        """Render the message itself."""

    def _exclude_props(self) -> list[str]:
        """Keep the props of the condition off the element.

        Returns:
            The props read as styles, and the ones of the message.
        """
        return [*super()._exclude_props(), "name", "match", "force_match", "as_child"]


class _FormError(SDKPart, FormMessage):
    """A message that shows when a condition holds: an error of UI SDK."""

    library = _LIBRARY

    tag = "FieldError"

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the error, which shows when its condition holds or is forced.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with what UI SDK matches: the condition, or true while
            the message is forced to show.
        """
        tag = super()._render(props)
        match, force = self.match, self.force_match
        if force is None or literal(force) is False:
            return tag.add_props(match=match)
        if literal(force) is True:
            return tag.add_props(match=True)
        return tag.add_props(
            match=Var(
                f"({force!s} ? true : {match!s})",
                _var_data=force._get_all_var_data(),
            )
        )


class FormValidityState(UIComponent):
    """A form validity state component."""

    tag = "span"

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child."
    )

    def _set_slot(self) -> None:
        """Render the element itself."""


class FormSubmit(UIComponent):
    """A form submit component."""

    tag = "button"

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child."
    )

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the button that submits the form.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, or the child rendered in its place, with the type of a
            submit button.
        """
        return super()._render(props).add_props(type="submit")


# This class is created mainly for reflex-web docs.
# Its errors name what an app calls: a prop of the message it created.
_FormError.__name__ = _FormError.__qualname__ = "FormMessage"


class Form(FormRoot):
    """The Form component."""


class FormNamespace(ComponentNamespace):
    """Form components."""

    # Stubbed as a class so ``rx.ui.form.FormData`` works in type annotations.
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
