"""The look of a date input or a time input: a text field of small inputs.

The box is the one of a text field: the segments UI SDK renders are inputs
directly inside it, so the focus ring, the disabled fill and the variants
follow them as they follow the input of a text field. A segment is as wide
as its digits, and the text between segments is muted.
"""

from __future__ import annotations

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.styles.text_field import INPUT_RESET, SELECTION, TEXT_FIELD

gray, red = tokens.gray, tokens.scale("red")

_INVALID = "[data-invalid]"
_FOCUS_COLOR = "--text-field-focus-color"

DATE_INPUT: ComponentStyles = {
    **TEXT_FIELD,
    "base": unchecked({
        **TEXT_FIELD.get("base", {}),
        "display": "inline-flex",
        "align_items": "center",
        "padding_top": "0",
        "padding_bottom": "0",
        "padding_left": "var(--text-field-padding)",
        "padding_right": "var(--text-field-padding)",
        "cursor": "text",
        "font_variant_numeric": "tabular-nums",
        "white_space": "nowrap",
        # A date out of range or unavailable rings red.
        "box_shadow": {_INVALID: f"inset 0 0 0 1px {red.a[8]}"},
        _FOCUS_COLOR: {_INVALID: red[8]},
    }),
}

_LITERAL = "[data-type='literal']"
_EMPTY = "[data-empty]"
_OFF = ":is([data-disabled], [data-readonly])"
_WIDTHS = {
    "year": "4ch",
    "dayPeriod": "3ch",
}

# A segment: an input as wide as its digits, highlighted while focused, or
# the text between two of them.
DATE_INPUT_SEGMENT: ComponentStyles = {
    "base": unchecked({
        **INPUT_RESET,
        "box_sizing": "content-box",
        "width": {
            "default": "2ch",
            **{f"[data-type='{unit}']": width for unit, width in _WIDTHS.items()},
            _LITERAL: "auto",
        },
        "padding_top": "0",
        "padding_bottom": "0",
        "padding_left": {"default": "1px", _LITERAL: "0"},
        "padding_right": {"default": "1px", _LITERAL: "0"},
        "white_space": "pre",
        "text_align": "center",
        "font_variant_numeric": "tabular-nums",
        "border_radius": tokens.radius[1],
        "caret_color": "transparent",
        "color": {
            "default": "inherit",
            _LITERAL: gray.a[10],
            f":is({_EMPTY}:not({_LITERAL}))": gray.a[10],
            _OFF: gray.a[11],
        },
        "background_color": {
            "default": "transparent",
            f":focus:not({_LITERAL})": f"var({SELECTION})",
        },
        "cursor": {
            "default": "text",
            _LITERAL: "default",
            "[data-disabled]": tokens.cursor.disabled,
        },
        "_placeholder": {"color": gray.a[10], "opacity": 1},
        "_selection": {"background_color": "transparent"},
    }),
}
