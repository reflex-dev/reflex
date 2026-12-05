"""A password input: the parts of ``@ui-sdk/react/password-input``, drawn as a text field.

UI SDK switches the input between a password and text, keeps the focus in
the input when the toggle is pressed with a pointer, hides the password
again before a form is submitted or the page is left, and says whether Caps
Lock is on.
"""

from __future__ import annotations

from typing import Any, ClassVar

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.components._icons import icon
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.components.number_input import (
    FieldPart,
    LiteralFieldSize,
    LiteralFieldVariant,
    join_parts,
)
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.number_input import FIELD_INPUT
from reflex_components_ui.styles.password_input import (
    PASSWORD_INPUT,
    PASSWORD_INPUT_TOGGLE,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("password-input")


class PasswordInputRoot(SDKPart):
    """The box of a password field, which holds its value and whether it shows."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
        (
            "visible",
            "visible",
            "onVisibleChange",
            "on_visible_change",
        ),
    )

    # A form finds the name this submits under, for a handler that types it.
    _is_form_control: ClassVar[bool] = True

    library = _LIBRARY

    tag = "PasswordInput"

    styles: ClassVar[ComponentStyles] = PASSWORD_INPUT

    size: Var[Responsive[LiteralFieldSize]] = field(
        doc='The size of the field: "1" | "2" | "3".'
    )

    variant: Var[LiteralFieldVariant] = field(
        doc='The look of the field: "classic" | "surface" | "soft".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the field: its focus ring, and the fill of soft."
    )

    radius: Var[LiteralRadius] = field(
        doc='The radius of the field: "none" | "small" | "medium" | "large" | "full".'
    )

    value: Var[str] = field(
        doc="The password. Pass it with on_value_change to control the field."
    )

    default_value: Var[str] = field(
        doc="The password at first, when uncontrolled. A form reset returns to it."
    )

    visible: Var[bool] = field(
        doc="Whether the password is shown. Pass it with on_visible_change to control it."
    )

    default_visible: Var[bool] = field(
        doc="Whether the password is shown at first, when uncontrolled."
    )

    auto_complete: Var[str] = field(
        doc='What the browser and password managers fill in: "current-password" to sign in, "new-password" to sign up or change it, or "off".'
    )

    name: Var[str] = field(doc="The name the password submits under.")

    form: Var[str] = field(
        doc="The id of a form the field belongs to, when it isn't inside it."
    )

    required: Var[bool] = field(
        doc="Whether a password is required to submit the form."
    )

    disabled: Var[bool] = field(doc="Disables the field and the toggle.")

    read_only: Var[bool] = field(
        doc="Makes the field read-only. The toggle still shows and hides it."
    )

    on_value_change: EventHandler[with_details(passthrough_event_spec(str))] = field(
        doc="Fired when the password changes: typing, a form reset. Receives the password."
    )

    on_visible_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the password is shown or hidden: by the toggle, or hidden when its form is submitted or reset, or the page is left. Receives whether it shows."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the field, and give its parts its size and variant.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        join_parts(self, PasswordInputRoot)


class PasswordInputControl(FieldPart):
    """The native input the password is typed in."""

    library = _LIBRARY

    tag = "PasswordInputControl"

    styles: ClassVar[ComponentStyles] = FIELD_INPUT

    placeholder: Var[str] = field(doc="What the input shows while it is empty.")

    auto_focus: Var[bool] = field(doc="Whether the input takes the focus on load.")

    max_length: Var[int] = field(doc="The most characters the password can have.")

    min_length: Var[int] = field(doc="The fewest characters the password can have.")

    pattern: Var[str] = field(
        doc="A regular expression the password must match to submit."
    )


class PasswordInputToggle(FieldPart):
    """The button that shows and hides the password."""

    library = _LIBRARY

    tag = "PasswordInputToggle"

    styles: ClassVar[ComponentStyles] = PASSWORD_INPUT_TOGGLE

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the toggle: an eye, crossed while the password shows, without children.

        Its name says what it does and stays the same: ``aria-pressed``
        says whether the password shows.

        Args:
            *children: What the toggle shows in place of the eyes.
            **props: The props of the toggle.

        Returns:
            The toggle.
        """
        props.setdefault("aria_label", "Show password")
        if not children:
            children = (icon("eye", "show"), icon("eye_off", "hide"))
        return super().create(*children, **props)

    def _render(self, props: dict[str, Any] | None = None):
        """Render the toggle, on the right of the box as a slot of a text field.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with the side the box leaves no room on for the input.
        """
        return super()._render(props).add_props(**{"data-side": "right"})


# The props of the high-level password input that are the input's.
_CONTROL_PROPS = frozenset((
    "id",
    "placeholder",
    "auto_focus",
    "max_length",
    "min_length",
    "pattern",
    "custom_attrs",
    "on_focus",
    "on_blur",
    "on_key_down",
    "on_key_up",
))


class HighLevelPasswordInput(PasswordInputRoot):
    """A password field with the toggle that shows the password."""

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a password input: the box, its input and the toggle.

        The look, the value and the form options are the root's; ``id``,
        ``placeholder``, ``aria_*`` and the handlers of the keys and the
        focus go to the input, which a label names. ``class_name`` and
        ``style`` are the box's.

        Args:
            *children: More slots of the box, after the toggle.
            **props: The props of the password input.

        Returns:
            The password input.
        """
        control = {
            key: props.pop(key)
            for key in list(props)
            if key in _CONTROL_PROPS or key.startswith("aria_")
        }
        return PasswordInputRoot.create(
            PasswordInputControl.create(**control),
            PasswordInputToggle.create(),
            *children,
            **props,
        )


class PasswordInput(ComponentNamespace):
    """A password field with a button that shows the password."""

    root = staticmethod(PasswordInputRoot.create)
    control = staticmethod(PasswordInputControl.create)
    toggle = staticmethod(PasswordInputToggle.create)
    __call__ = staticmethod(HighLevelPasswordInput.create)


password_input = PasswordInput()
