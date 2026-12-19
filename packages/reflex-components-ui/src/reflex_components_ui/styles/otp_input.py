"""The look of an OTP input: a box for each character, as a text field draws its box."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, keyframes, unchecked
from reflex_components_ui.styles.number_input import FIELD_LOOK
from reflex_components_ui.tokens import Step9

accent, gray, focus = tokens.accent, tokens.gray, tokens.focus

_SIDE = "--otp-input-slot-size"
_RADIUS = "--otp-input-slot-radius"
_DISABLED = "[data-disabled]"
_ACTIVE = "[data-active]"

_BLINK = keyframes({"0%, 100%": {"opacity": 1}, "50%": {"opacity": 0}})

# The root: the slots and their separators in a row, over the native input
# UI SDK lays across them.
OTP_INPUT: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "position": "relative",
        "display": "flex",
        "align_items": "center",
        "gap": tokens.space[2],
        "width": "fit-content",
        "cursor": {"default": "text", _DISABLED: tokens.cursor.disabled},
    }),
    # Read by the slots: listed for the values they take.
    "variants": FIELD_LOOK,
}

# A run of slots.
OTP_INPUT_GROUP: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "display": "flex",
        "align_items": "center",
        "gap": tokens.space[1],
    },
}

# What stands between two runs: a dash, in the color of a slot of a field.
OTP_INPUT_SEPARATOR: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "display": "flex",
        "align_items": "center",
        "color": {"default": gray.a[11], _DISABLED: gray.a[8]},
    },
    "parts": {"icon": {"base": {"width": "15px", "height": "15px"}}},
}


def _size(side: str, radius: str, step: Step9) -> dict[str, Any]:
    """Make the styles of a slot of one size.

    Args:
        side: The side of the square.
        radius: The radius of its corners.
        step: The step of the type scale of its character.

    Returns:
        The styles.
    """
    return {
        _SIDE: side,
        _RADIUS: f"max({radius}, {tokens.radius.full})",
        "font_size": tokens.font_size[step],
        "line_height": tokens.line_height[step],
    }


_VARIANTS: dict[str, Any] = {
    "surface": {
        "color": {"default": gray[12], _DISABLED: gray.a[11]},
        "background_color": tokens.color.surface,
        "background_image": {
            _DISABLED: f"linear-gradient({gray.a[2]}, {gray.a[2]})",
        },
        "box_shadow": {
            "default": f"inset 0 0 0 1px {gray.a[7]}",
            _DISABLED: f"inset 0 0 0 1px {gray.a[6]}",
        },
    },
    "classic": {
        "color": {"default": gray[12], _DISABLED: gray.a[11]},
        "background_color": tokens.color.surface,
        "background_image": {
            _DISABLED: f"linear-gradient({gray.a[2]}, {gray.a[2]})",
        },
        "box_shadow": tokens.shadow[1],
    },
    "soft": {
        "color": {"default": accent[12], _DISABLED: gray.a[11]},
        "background_color": {"default": accent.a[3], _DISABLED: gray.a[3]},
    },
}

# A slot: a square for one character, ringed where typing goes.
OTP_INPUT_SLOT: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "position": "relative",
        "display": "flex",
        "align_items": "center",
        "justify_content": "center",
        "width": f"var({_SIDE})",
        "height": f"var({_SIDE})",
        "border_radius": f"var({_RADIUS})",
        "font_family": tokens.default.font_family,
        "font_weight": tokens.font_weight.medium,
        "font_variant_numeric": "tabular-nums",
        "user_select": "none",
        "outline_style": {"default": "none", _ACTIVE: "solid"},
        "outline_width": "2px",
        "outline_offset": "-1px",
        "outline_color": focus[8],
        # The caret, drawn while the slot typing goes to is empty: the one of
        # the input is hidden.
        "_after": {
            "[data-fake-caret]": {
                "content": "''",
                "position": "absolute",
                "width": "1px",
                "height": "50%",
                "background_color": "currentcolor",
                "animation_name": _BLINK,
                "animation_duration": "1s",
                "animation_iteration_count": "infinite",
                "animation_timing_function": "steps(1, end)",
                "@media (prefers-reduced-motion: reduce)": {
                    "animation_name": "none",
                },
            },
        },
    }),
    "variants": {
        "_size": {
            "1": unchecked(_size(tokens.space[5], tokens.radius[2], 1)),
            "2": unchecked(_size(tokens.space[6], tokens.radius[2], 2)),
            "3": unchecked(_size(tokens.space[7], tokens.radius[3], 3)),
        },
        "_variant": {variant: unchecked(style) for variant, style in _VARIANTS.items()},
    },
    "defaults": {"_size": "2", "_variant": "surface"},
}
