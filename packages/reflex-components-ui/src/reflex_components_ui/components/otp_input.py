"""An OTP input: the parts of ``@ui-sdk/react/otp-input``, a box for each character.

UI SDK keeps the code in one native input, which takes the keys, pastes,
undo and autofill, and the slots show its characters: groups and separators
change how the code reads, not how many fields there are.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.components._group import descendants, literal
from reflex_components_ui.components._icons import icon
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.components.number_input import (
    LiteralFieldSize,
    LiteralFieldVariant,
)
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles, StyleError
from reflex_components_ui.styles.otp_input import (
    OTP_INPUT,
    OTP_INPUT_GROUP,
    OTP_INPUT_SEPARATOR,
    OTP_INPUT_SLOT,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("otp-input")

# The patterns UI SDK names. Any other is the source of a regular expression.
_NAMED_PATTERNS = ("digits", "letters", "alphanumeric")

# How many characters the high-level OTP input has when it is not told.
DEFAULT_LENGTH = 6


def _pattern(pattern: Any) -> Var:
    """Write the pattern of an OTP input as UI SDK takes it.

    Args:
        pattern: A named pattern, the source of a regular expression, or a
            Var holding either.

    Returns:
        The name, or the regular expression.
    """
    value = literal(pattern)
    if isinstance(value, Var):
        return Var(
            f"({json.dumps(list(_NAMED_PATTERNS))}.includes({value!s}) "
            f"? {value!s} : new RegExp({value!s}))",
            _var_data=value._get_all_var_data(),
        )
    if value in _NAMED_PATTERNS:
        return Var.create(value)
    return Var(f"new RegExp({json.dumps(value)})")


class OTPInputRoot(SDKPart):
    """Holds a one-time code, which its slots show a character each of."""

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

    tag = "OTPInput"

    styles: ClassVar[ComponentStyles] = OTP_INPUT

    size: Var[Responsive[LiteralFieldSize]] = field(
        doc='The size of the slots: "1" | "2" | "3".'
    )

    variant: Var[LiteralFieldVariant] = field(
        doc='The look of the slots: "classic" | "surface" | "soft".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the slots: the fill of soft."
    )

    radius: Var[LiteralRadius] = field(
        doc='The radius of the slots: "none" | "small" | "medium" | "large" | "full".'
    )

    value: Var[str] = field(
        doc="The code. Pass it with on_value_change to control the input."
    )

    default_value: Var[str] = field(
        doc="The code at first, when uncontrolled. A form reset returns to it."
    )

    max_length: Var[int] = field(doc="How many characters the code has, one slot each.")

    pattern: Var[str] = field(
        doc='Which characters it accepts: "digits", "letters", "alphanumeric", or the source of a regular expression each character must match, like "[0-9A-F]". Anything else typed or pasted is ignored.'
    )

    input_mode: Var[Literal["decimal", "none", "numeric", "tel", "text"]] = field(
        doc="The keyboard touch screens show."
    )

    text_align: Var[Literal["center", "end", "start"]] = field(
        doc="Where the invisible input keeps its text and caret, which places the browser's own popups, like the paste menu on phones."
    )

    auto_complete: Var[str] = field(
        doc='The autocomplete of the input. "one-time-code" lets phones offer a code from a message.'
    )

    auto_focus: Var[bool] = field(doc="Whether the input takes the focus on load.")

    disabled: Var[bool] = field(
        doc="Disables the input: it can't be focused, and isn't submitted."
    )

    read_only: Var[bool] = field(
        doc="Makes the input read-only: focusable and submitted, but the code can't change."
    )

    required: Var[bool] = field(doc="Requires a code before the form submits.")

    name: Var[str] = field(doc="The name the code submits under.")

    form: Var[str] = field(
        doc="The id of a form the input belongs to, when it isn't inside it."
    )

    on_value_change: EventHandler[with_details(passthrough_event_spec(str))] = field(
        doc="Fired when the code changes: typing, a paste, undo, autofill or a form reset. Receives the code."
    )

    on_value_commit: EventHandler[with_details(passthrough_event_spec(str))] = field(
        doc="Fired when a change fills every slot, with the whole code, like to verify it."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the input, and give its slots its size and variant.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        for slot in descendants(self, OTPInputSlot, OTPInputRoot):
            slot._join(self)

    def _exclude_props(self) -> list[str]:
        """Keep the pattern off the root: it is rendered as UI SDK takes it.

        Returns:
            The props read as styles, and the pattern.
        """
        return [*super()._exclude_props(), "pattern"]

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the input, the pattern included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self.pattern is not None:
            yield _pattern(self.pattern)

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the input, with its pattern as UI SDK takes it.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        tag = super()._render(props)
        if self.pattern is None:
            return tag
        return tag.add_props(pattern=_pattern(self.pattern))


class OTPInputGroup(SDKPart):
    """A run of slots, read as one."""

    library = _LIBRARY

    tag = "OTPInputGroup"

    styles: ClassVar[ComponentStyles] = OTP_INPUT_GROUP


class OTPInputSlot(SDKPart):
    """The box that shows one character of the code."""

    library = _LIBRARY

    tag = "OTPInputSlot"

    styles: ClassVar[ComponentStyles] = OTP_INPUT_SLOT

    index: Var[int] = field(doc="Which character of the code the slot shows, from 0.")

    def _post_init(self, *args, **kwargs):
        """Initialize the slot, with the look of an input without props.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # What the style table reads as variants: the root sets them.
        self._size: Any = None
        self._variant: Any = None
        super()._post_init(*args, **kwargs)

    def _join(self, root: OTPInputRoot) -> None:
        """Take the size and the variant of the input.

        Args:
            root: The input.
        """
        self._size = root.size
        self._variant = root.variant
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]


class OTPInputSeparator(SDKPart):
    """What stands between two groups, a dash without children."""

    library = _LIBRARY

    tag = "OTPInputSeparator"

    styles: ClassVar[ComponentStyles] = OTP_INPUT_SEPARATOR

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the separator.

        Args:
            *children: What it shows, a dash without them.
            **props: The props of the separator.

        Returns:
            The separator.
        """
        return super().create(*(children or (icon("minus", "icon"),)), **props)


class HighLevelOTPInput(OTPInputRoot):
    """An OTP input with a slot for each character."""

    @classmethod
    def create(
        cls, *children: Any, groups: Sequence[int] | None = None, **props: Any
    ) -> Component:
        """Create an OTP input: a group of slots, or several between separators.

        Args:
            *children: What comes after the slots.
            groups: How many slots each group has, such as ``[3, 3]``, with a
                separator between two. One group of every slot without it.
            **props: The props of the OTP input.

        Returns:
            The OTP input.

        Raises:
            StyleError: If the length is bound to state, or the groups do not
                add up to it.
        """
        length = literal(
            props.setdefault("max_length", sum(groups or ()) or DEFAULT_LENGTH)
        )
        if not isinstance(length, int) or isinstance(length, bool):
            msg = (
                "rx.ui.otp_input: max_length is bound to state, but its slots "
                "are created at compile time. Give it a number, or build the "
                "slots with rx.ui.otp_input.slot."
            )
            raise StyleError(msg)
        runs = list(groups or (length,))
        if sum(runs) != length:
            msg = (
                f"rx.ui.otp_input: the groups {runs} have {sum(runs)} slots, "
                f"but max_length is {length}."
            )
            raise StyleError(msg)
        parts: list[Component] = []
        start = 0
        for run in runs:
            if parts:
                parts.append(OTPInputSeparator.create())
            parts.append(
                OTPInputGroup.create(
                    *(
                        OTPInputSlot.create(index=index)
                        for index in range(start, start + run)
                    )
                )
            )
            start += run
        return OTPInputRoot.create(*parts, *children, **props)


class OTPInput(ComponentNamespace):
    """A one-time code, a box for each character."""

    root = staticmethod(OTPInputRoot.create)
    group = staticmethod(OTPInputGroup.create)
    slot = staticmethod(OTPInputSlot.create)
    separator = staticmethod(OTPInputSeparator.create)
    __call__ = staticmethod(HighLevelOTPInput.create)


otp_input = OTPInput()
