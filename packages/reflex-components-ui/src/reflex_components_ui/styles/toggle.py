"""The look of a toggle: a button that stays pressed, and a group of them."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, CompoundStyle, unchecked
from reflex_components_ui.tokens import Step9

accent, gray = tokens.accent, tokens.gray

_HEIGHT = "--toggle-height"

# The states, as UI SDK says them. Under the pointer only where there is one,
# and only a toggle at rest: a pressed toggle keeps its fill.
_PRESSED = "[data-pressed]"
_DISABLED = "[data-disabled]"
_POINTER = "@media (hover: hover)"
_HOVER = f":hover:not({_PRESSED}, {_DISABLED})"
_FOCUS = ":focus-visible"


def _ring(offset: str) -> dict[str, Any]:
    """Make the ring of the keyboard's focus.

    Args:
        offset: How far from the edge of the toggle it is.

    Returns:
        The outline.
    """
    return {
        "outline_width": "2px",
        "outline_style": "solid",
        "outline_color": tokens.focus[8],
        "outline_offset": offset,
    }


def _states(rest: Any, hover: Any, pressed: Any, disabled: Any) -> dict[str, Any]:
    """Make the value of a property of a toggle, by its state.

    Args:
        rest: The value of a toggle that is not pressed.
        hover: The value under the pointer.
        pressed: The value while pressed.
        disabled: The value while disabled, pressed or not.

    Returns:
        The value under a condition for each state.
    """
    return {
        "default": rest,
        _POINTER: {_HOVER: hover},
        _PRESSED: pressed,
        _DISABLED: disabled,
    }


# Each variant at rest is gray, and pressed in the accent.
_VARIANTS: dict[str, dict[str, Any]] = {
    "soft": {
        "color": _states(gray.a[11], gray.a[12], accent.a[11], gray.a[8]),
        "background_color": _states(gray.a[3], gray.a[4], accent.a[4], gray.a[3]),
        _FOCUS: _ring("-1px"),
    },
    "surface": {
        "color": _states(gray.a[11], gray.a[12], accent.a[11], gray.a[8]),
        "background_color": _states(
            tokens.color.surface, tokens.color.surface, accent.surface, gray.a[2]
        ),
        "box_shadow": _states(
            f"inset 0 0 0 1px {gray.a[7]}",
            f"inset 0 0 0 1px {gray.a[8]}",
            f"inset 0 0 0 1px {accent.a[7]}",
            f"inset 0 0 0 1px {gray.a[6]}",
        ),
        _FOCUS: _ring("-1px"),
    },
    "outline": {
        "color": _states(gray.a[11], gray.a[12], accent.a[11], gray.a[8]),
        "background_color": _states(
            "transparent", gray.a[2], accent.a[3], "transparent"
        ),
        "box_shadow": _states(
            f"inset 0 0 0 1px {gray.a[7]}",
            f"inset 0 0 0 1px {gray.a[8]}",
            f"inset 0 0 0 1px {accent.a[8]}",
            f"inset 0 0 0 1px {gray.a[6]}",
        ),
        _FOCUS: _ring("-1px"),
    },
    "ghost": {
        "color": _states(gray.a[11], gray.a[12], accent.a[11], gray.a[8]),
        "background_color": _states(
            "transparent", gray.a[3], accent.a[4], "transparent"
        ),
        _FOCUS: _ring("-1px"),
    },
}

# The height, the radius, the padding on each side and the step of the type
# scale of each size, as a button of that size.
_SIZES: dict[str, tuple[str, str, str, Step9]] = {
    "1": (tokens.space[5], tokens.radius[1], tokens.space[2], 1),
    "2": (tokens.space[6], tokens.radius[2], tokens.space[3], 2),
    "3": (tokens.space[7], tokens.radius[3], tokens.space[4], 3),
}

_GAPS = {"1": tokens.space[1], "2": tokens.space[2], "3": tokens.space[3]}

_COMPOUND: list[CompoundStyle] = [
    {
        "props": {"variant": variant, "high_contrast": "true"},
        "style": unchecked({"color": {_PRESSED: accent[12]}}),
    }
    for variant in _VARIANTS
]

TOGGLE: ComponentStyles = {
    "base": unchecked({
        "margin": "0",
        "border_width": "0",
        "border_style": "none",
        "appearance": "none",
        "box_sizing": "border-box",
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "user_select": "none",
        "vertical_align": "top",
        "font_family": tokens.default.font_family,
        "font_style": "normal",
        "font_weight": tokens.font_weight.medium,
        "text_align": "center",
        "height": f"var({_HEIGHT})",
        "min_width": f"var({_HEIGHT})",
        "background_image": "none",
        "outline_style": "none",
        "WebkitTapHighlightColor": "transparent",
        "cursor": {
            "default": tokens.cursor.button,
            _DISABLED: tokens.cursor.disabled,
        },
    }),
    "variants": {
        "size": {
            size: unchecked({
                _HEIGHT: height,
                "border_radius": f"max({radius}, {tokens.radius.full})",
                "padding_left": padding,
                "padding_right": padding,
                "gap": _GAPS[size],
                "font_size": tokens.font_size[step],
                "line_height": tokens.line_height[step],
                "letter_spacing": tokens.letter_spacing[step],
            })
            for size, (height, radius, padding, step) in _SIZES.items()
        },
        "variant": {variant: unchecked(style) for variant, style in _VARIANTS.items()},
        # A toggle that holds an icon alone is as wide as it is tall.
        "_icon_only": {
            "true": {"padding_left": "0", "padding_right": "0"},
        },
    },
    "defaults": {"size": "2", "variant": "soft"},
    "compound": _COMPOUND,
}

# The icon beside the text of a toggle, which UI SDK hides from screen readers.
TOGGLE_ICON: ComponentStyles = {
    "base": {
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "transform": {"default": "none", ":dir(rtl)[data-mirror]": "scaleX(-1)"},
    },
}

TOGGLE_GROUP: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "display": "inline-flex",
        "align_items": "center",
        "gap": tokens.space[1],
    },
    "variants": {
        "orientation": {
            "horizontal": {"flex_direction": "row"},
            "vertical": {"flex_direction": "column", "align_items": "stretch"},
        },
    },
    "defaults": {"orientation": "horizontal"},
}
