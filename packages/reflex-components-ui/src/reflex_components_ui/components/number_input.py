"""A number input: the parts of ``@ui-sdk/react/number-input``, drawn as a text field.

UI SDK reads and formats the number in the page's locale, steps it with the
keys, the buttons, the wheel and a drag, clamps and snaps it when it is
committed, and keeps it in an input a form submits.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.event import EventHandler
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.base import Part
from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._icons import icon
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.number_input import (
    FIELD_BOX,
    FIELD_BUTTON,
    FIELD_INPUT,
    NUMBER_INPUT,
    NUMBER_INPUT_SCRUB_AREA,
    NUMBER_INPUT_SCRUB_AREA_CURSOR,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("number-input")

LiteralFieldSize = Literal["1", "2", "3"]
LiteralFieldVariant = Literal["classic", "surface", "soft"]


def float_value_event(value: Var[float | None]) -> tuple[Var[float | None]]:
    """Get the number from a change of a number input.

    Args:
        value: The number UI SDK gives, or null for an empty input.

    Returns:
        The number, or None.
    """
    return (value,)


def int_value_event(value: Var[int | None]) -> tuple[Var[int | None]]:
    """Get the whole number from a change of a number input.

    Args:
        value: The number UI SDK gives, or null for an empty input.

    Returns:
        The number, or None.
    """
    return (value,)


on_number_event_spec = (
    with_details(float_value_event),
    with_details(int_value_event),
)


class FieldPart(SDKPart):
    """A part that takes the size and the variant of the field it is in."""

    def _post_init(self, *args, **kwargs):
        """Initialize the part, with the look of a field without props.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # What the style table reads as variants: the root sets them.
        self._size: Any = None
        self._variant: Any = None
        super()._post_init(*args, **kwargs)

    def _join(self, root: Any) -> None:
        """Take the size and the variant of the field.

        Args:
            root: The root of the field.
        """
        self._size = root.size
        self._variant = root.variant
        # The parts take their styles again: the size is one of theirs.
        for part in descendants(self, Part, type(root)):
            part._merged = None  # pyright: ignore[reportAttributeAccessIssue]
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]


def join_parts(root: Any, root_type: type) -> None:
    """Give the parts below the root of a field its size and variant.

    Args:
        root: The root.
        root_type: The class of the roots, below which another field begins.
    """
    for part in descendants(root, FieldPart, root_type):
        part._join(root)


class NumberInputRoot(SDKPart):
    """Holds a number, which its parts show, type and step."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
    )

    # A form finds the name this submits under, for a handler that types it.
    _is_form_control: ClassVar[bool] = True

    library = _LIBRARY

    tag = "NumberInput"

    styles: ClassVar[ComponentStyles] = NUMBER_INPUT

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

    value: Var[float | int | None] = field(
        doc="The number, or None for an empty field. Pass it with on_value_change to control the field."
    )

    default_value: Var[float | int | None] = field(
        doc="The number at first, when uncontrolled. A form reset returns to it."
    )

    min: Var[float | int] = field(
        doc="The lowest number. A typed number below it is raised to it when committed."
    )

    max: Var[float | int] = field(
        doc="The highest number. A typed number above it is lowered to it when committed."
    )

    step: Var[float | int] = field(
        doc="How far one step moves. Committed numbers snap to steps from min, or from 0 without one."
    )

    large_step: Var[float | int] = field(
        doc="How far Page Up, Page Down, and Shift with an arrow key, a button, the wheel or a scrub move."
    )

    small_step: Var[float | int] = field(
        doc="How far Alt (Option) with an arrow key, the wheel or a scrub moves, for fine changes."
    )

    format: Var[dict[str, Any]] = field(
        doc='How the number shows: Intl.NumberFormat options, like {"style": "currency", "currency": "USD"}. Percents are fractions: 50% is 0.5.'
    )

    locale: Var[str] = field(
        doc="The locale the number is shown and read in. Defaults to the page's lang."
    )

    wheel: Var[bool] = field(
        doc="Whether the mouse wheel steps the number while the input has focus."
    )

    disabled: Var[bool] = field(
        doc="Disables the field: it can't be focused or changed, and isn't submitted."
    )

    read_only: Var[bool] = field(
        doc="Keeps the field focusable and submitted, but stops changes."
    )

    required: Var[bool] = field(doc="Blocks form submission while the field is empty.")

    name: Var[str] = field(
        doc="The name the number submits under, never formatted, like 1234.5."
    )

    form: Var[str] = field(
        doc="The id of a form the field belongs to, when it isn't inside it."
    )

    on_value_change: EventHandler[on_number_event_spec] = field(
        doc="Fired as the number changes: as a typed number becomes valid, and on every step. Receives the number, or None when empty."
    )

    on_value_commit: EventHandler[on_number_event_spec] = field(
        doc="Fired once an interaction that changed the number ends: typing is committed, a key or a button is released, or a scrub ends."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the field, and give its parts its size and variant.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        join_parts(self, NumberInputRoot)


class NumberInputGroup(FieldPart):
    """The box around the input and its step buttons."""

    library = _LIBRARY

    tag = "NumberInputGroup"

    styles: ClassVar[ComponentStyles] = FIELD_BOX


class NumberInputControl(FieldPart):
    """The text input the number is typed in."""

    library = _LIBRARY

    tag = "NumberInputControl"

    styles: ClassVar[ComponentStyles] = FIELD_INPUT

    placeholder: Var[str] = field(doc="What the input shows while it is empty.")

    auto_focus: Var[bool] = field(doc="Whether the input takes the focus on load.")

    spell_check: Var[bool] = field(
        doc="Whether the browser checks the spelling. Off unless it is asked for."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the input, without the spell check of the browser.

        Args:
            *children: Nothing: an input has no children.
            **props: The props of the input.

        Returns:
            The input.
        """
        props.setdefault("spell_check", False)
        return super().create(*children, **props)


class _StepButton(FieldPart):
    """A button that steps the number, and repeats while it is held."""

    library = _LIBRARY

    styles: ClassVar[ComponentStyles] = FIELD_BUTTON

    # The side of the box the button stands on, as a slot of a text field.
    _side: ClassVar[str]

    disabled: Var[bool] = field(doc="Turns off this button alone.")

    def _render(self, props: dict[str, Any] | None = None):
        """Render the button, on its side of the box.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with the side the box leaves no room on for the input.
        """
        return super()._render(props).add_props(**{"data-side": self._side})


class NumberInputDecrement(_StepButton):
    """The button that steps the number down."""

    tag = "NumberInputDecrement"

    _side: ClassVar[str] = "left"


class NumberInputIncrement(_StepButton):
    """The button that steps the number up."""

    tag = "NumberInputIncrement"

    _side: ClassVar[str] = "right"


class NumberInputScrubArea(FieldPart):
    """What changes the number as it is dragged, such as a label or a letter."""

    library = _LIBRARY

    tag = "NumberInputScrubArea"

    styles: ClassVar[ComponentStyles] = NUMBER_INPUT_SCRUB_AREA

    orientation: Var[Literal["horizontal", "vertical"]] = field(
        doc="Which way to drag: right and up increase."
    )

    pixels_per_step: Var[float | int] = field(
        doc="How far the pointer moves for one step, in CSS pixels."
    )


class NumberInputScrubAreaCursor(SDKPart):
    """The cursor drawn while a scrub has locked the pointer."""

    library = _LIBRARY

    tag = "NumberInputScrubAreaCursor"

    styles: ClassVar[ComponentStyles] = NUMBER_INPUT_SCRUB_AREA_CURSOR


# The props of the high-level number input that are the input's.
_CONTROL_PROPS = frozenset((
    "id",
    "placeholder",
    "auto_focus",
    "spell_check",
    "custom_attrs",
    "on_focus",
    "on_blur",
    "on_key_down",
    "on_key_up",
))


class HighLevelNumberInput(NumberInputRoot):
    """A number input with step buttons on either side."""

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a number input: a box with a decrement, the input and an increment.

        The look and the value are the root's; ``id``, ``placeholder``,
        ``aria_*`` and the handlers of the keys, the focus and the input go
        to the input, which a label names. ``class_name`` and ``style`` are
        the root's.

        Args:
            *children: What comes before the box, such as a scrub area.
            **props: The props of the number input.

        Returns:
            The number input.
        """
        control = {
            key: props.pop(key)
            for key in list(props)
            if key in _CONTROL_PROPS or key.startswith("aria_")
        }
        return NumberInputRoot.create(
            *children,
            NumberInputGroup.create(
                NumberInputDecrement.create(
                    icon("minus", "icon"), aria_label="Decrease"
                ),
                NumberInputControl.create(**control),
                NumberInputIncrement.create(
                    icon("plus", "icon"), aria_label="Increase"
                ),
            ),
            **props,
        )


class NumberInput(ComponentNamespace):
    """A field for a number, with step buttons, formatting and scrubbing."""

    root = staticmethod(NumberInputRoot.create)
    group = staticmethod(NumberInputGroup.create)
    control = staticmethod(NumberInputControl.create)
    decrement = staticmethod(NumberInputDecrement.create)
    increment = staticmethod(NumberInputIncrement.create)
    scrub_area = staticmethod(NumberInputScrubArea.create)
    scrub_area_cursor = staticmethod(NumberInputScrubAreaCursor.create)
    __call__ = staticmethod(HighLevelNumberInput.create)


number_input = NumberInput()
