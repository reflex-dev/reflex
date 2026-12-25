"""The look of a date picker: a text field with a calendar button, and a calendar in a popover.

The root hands the calendar in its popup the size and the colors of a
calendar, as a calendar's root does: the popup renders in place, in the top
layer, so it inherits them. The field around the inputs is a text field's
box.
"""

from __future__ import annotations

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.styles.calendar import (
    BASE,
    ICON,
    LAYOUT_PARTS,
    SIZES,
    SOLID,
    SOLID_HIGH_CONTRAST,
)
from reflex_components_ui.styles.popover import POPOVER_CONTENT
from reflex_components_ui.styles.popup import placed
from reflex_components_ui.styles.text_field import TEXT_FIELD, TEXT_FIELD_INPUT

accent, gray, focus, red = tokens.accent, tokens.gray, tokens.focus, tokens.scale("red")

_POINTER = "@media (hover: hover)"
_FOCUS = ":focus-visible"
_OFF = "[data-disabled]"
_INVALID = "[data-invalid]"

DATE_PICKER: ComponentStyles = {
    "base": unchecked({
        **BASE,
        **SOLID,
        "gap": tokens.space[1],
        "user_select": "auto",
    }),
    "variants": {
        "size": SIZES,
        "variant": {variant: {} for variant in ("classic", "surface", "soft")},
        "high_contrast": {"true": unchecked(SOLID_HIGH_CONTRAST)},
    },
    "defaults": {"size": "2", "variant": "surface"},
    "parts": {
        # The box of a text field around the inputs and the buttons.
        "field": {
            **TEXT_FIELD,
            "base": unchecked({
                **TEXT_FIELD.get("base", {}),
                "align_items": "center",
                "box_shadow": {_INVALID: f"inset 0 0 0 1px {red.a[8]}"},
                "--text-field-focus-color": {_INVALID: red[8]},
            }),
        },
        # The dash between the inputs of a range.
        "separator": {
            "base": unchecked({"flex_shrink": 0, "color": gray.a[10]}),
        },
    },
}

# The input of a date, or of an end of a range.
DATE_PICKER_INPUT: ComponentStyles = {
    **TEXT_FIELD_INPUT,
    "base": unchecked({
        **TEXT_FIELD_INPUT.get("base", {}),
        # Room for a date in any locale's format, such as 10/16/2026.
        "width": "13ch",
        "flex_grow": 1,
        "min_width": "0",
        "height": "100%",
        "color": {"default": "inherit", _INVALID: red.a[11]},
    }),
}

# The trigger and Clear: ghost icon buttons inside the field.
DATE_PICKER_BUTTON: ComponentStyles = {
    "base": unchecked({
        "appearance": "none",
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "box_sizing": "border-box",
        "width": f"calc(var(--text-field-height) - {tokens.space[2]})",
        "height": f"calc(var(--text-field-height) - {tokens.space[2]})",
        "margin_top": "0",
        "margin_bottom": "0",
        "margin_left": "0",
        "margin_right": tokens.space[1],
        "padding": "0",
        "border_width": "0",
        "border_style": "none",
        "border_radius": f"max({tokens.radius[1]}, {tokens.radius.full})",
        "font_family": "inherit",
        "font_size": "inherit",
        "color": {"default": gray.a[11], _OFF: gray.a[8]},
        "background_color": {
            "default": "transparent",
            _POINTER: {f":hover:not({_OFF})": gray.a[3]},
            f":active:not({_OFF})": gray.a[4],
        },
        # Clear leaves the field while there is nothing to clear.
        "visibility": {"default": "visible", "[data-empty]": "hidden"},
        "cursor": {"default": tokens.cursor.button, _OFF: tokens.cursor.disabled},
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {"default": "medium", _FOCUS: "2px"},
        "outline_color": {"default": "currentcolor", _FOCUS: focus[8]},
        "outline_offset": {"default": "0", _FOCUS: "-1px"},
    }),
    "parts": {"icon": ICON},
}

DATE_PICKER_HINT: ComponentStyles = {
    "base": unchecked({
        "font_size": tokens.font_size[1],
        "line_height": tokens.line_height[1],
        "letter_spacing": tokens.letter_spacing[1],
        "color": gray.a[11],
    }),
}

# The popover the calendar opens in.
DATE_PICKER_CONTENT: ComponentStyles = placed({
    "base": unchecked({
        **POPOVER_CONTENT.get("base", {}),
        "min_width": "auto",
        "display": {"default": "flex", "[hidden]": "none"},
        "flex_direction": "column",
        "gap": "var(--rx-calendar-gap)",
        "padding": tokens.space[3],
        "border_radius": tokens.radius[4],
        "user_select": "none",
    }),
    "parts": {
        **LAYOUT_PARTS,
        # The row of presets below the calendar.
        "presets": {
            "base": unchecked({
                "display": "flex",
                "flex_wrap": "wrap",
                "gap": tokens.space[1],
            }),
        },
    },
})

# A preset: a small soft button, solid while its value is the one selected.
DATE_PICKER_PRESET: ComponentStyles = {
    "base": unchecked({
        "appearance": "none",
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "box_sizing": "border-box",
        "height": tokens.space[5],
        "margin": "0",
        "padding_top": "0",
        "padding_bottom": "0",
        "padding_left": tokens.space[2],
        "padding_right": tokens.space[2],
        "border_width": "0",
        "border_style": "none",
        "border_radius": f"max({tokens.radius[1]}, {tokens.radius.full})",
        "font_family": "inherit",
        "font_size": tokens.font_size[1],
        "line_height": tokens.line_height[1],
        "letter_spacing": tokens.letter_spacing[1],
        "font_weight": tokens.font_weight.medium,
        "color": {
            "default": accent.a[11],
            "[data-selected]": accent.contrast,
            _OFF: gray.a[8],
        },
        "background_color": {
            "default": accent.a[3],
            _POINTER: {f":hover:not({_OFF}, [data-selected])": accent.a[4]},
            "[data-selected]": accent[9],
            _OFF: gray.a[3],
        },
        "cursor": {"default": tokens.cursor.button, _OFF: tokens.cursor.disabled},
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {"default": "medium", _FOCUS: "2px"},
        "outline_color": {"default": "currentcolor", _FOCUS: focus[8]},
        "outline_offset": {"default": "0", _FOCUS: "2px"},
    }),
}
