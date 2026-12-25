"""The look of a password input: a text field box, and the button that shows the password."""

from __future__ import annotations

from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.number_input import field_button, field_icon
from reflex_components_ui.styles.text_field import TEXT_FIELD

# What the toggle hands its icons, which a class on either cannot ask of
# the other: which one shows, by whether the password is shown.
_SHOW = "--rx-password-input-show"
_HIDE = "--rx-password-input-hide"

_VISIBLE = "[data-visible]"

# The root is the box of a text field.
PASSWORD_INPUT: ComponentStyles = TEXT_FIELD


# The toggle: an eye while the password is hidden, a crossed eye while it
# shows.
PASSWORD_INPUT_TOGGLE: ComponentStyles = field_button(
    {
        _SHOW: {"default": "block", _VISIBLE: "none"},
        _HIDE: {"default": "none", _VISIBLE: "block"},
    },
    {"show": field_icon(_SHOW), "hide": field_icon(_HIDE)},
)
