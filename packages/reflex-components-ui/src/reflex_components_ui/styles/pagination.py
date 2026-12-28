"""The look of a pagination: a row of ghost buttons, the current page filled.

The root says how its pages look through custom properties, which every
part reads: the pages a list renders from UI SDK's range are inside a
function of the browser, out of reach of a root that hands props down.
"""

from __future__ import annotations

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, StyleProps, unchecked
from reflex_components_ui.tokens import Step9

accent, gray = tokens.accent, tokens.gray

_POINTER = "@media (hover: hover)"
_FOCUS = ":focus-visible"
_DISABLED = "[data-disabled]"
_CURRENT = "[data-current]"

_HEIGHT = "--pagination-item-height"
_PADDING = "--pagination-item-padding"
_RADIUS = "--pagination-item-radius"
_GAP = "--pagination-gap"
_CURRENT_COLOR = "--pagination-current-color"
_CURRENT_BACKGROUND = "--pagination-current-background"
_CURRENT_SHADOW = "--pagination-current-shadow"
_CURRENT_HOVER = "--pagination-current-hover"


def _size(step: Step9, height: str, padding: str, radius: str) -> StyleProps:
    """Make the styles of a pagination of one size.

    Args:
        step: The step of the type scale.
        height: The height and least width of a page.
        padding: The room beside the text of a page.
        radius: The radius of the corners of a page.

    Returns:
        The styles.
    """
    return unchecked({
        "font_size": tokens.font_size[step],
        "line_height": tokens.line_height[step],
        "letter_spacing": tokens.letter_spacing[step],
        _HEIGHT: height,
        _PADDING: padding,
        _RADIUS: f"max({radius}, {tokens.radius.full})",
        _GAP: tokens.space[1],
    })


def _current(
    color: str, background: str, hover: str, shadow: str = "none"
) -> StyleProps:
    """Make the look of the current page of a variant.

    Args:
        color: The color of its text.
        background: The color of its fill.
        hover: The color of its fill under the pointer.
        shadow: Its edge.

    Returns:
        The styles.
    """
    return unchecked({
        _CURRENT_COLOR: color,
        _CURRENT_BACKGROUND: background,
        _CURRENT_HOVER: hover,
        _CURRENT_SHADOW: shadow,
    })


_EDGE = f"inset 0 0 0 1px {accent.a[8]}"

PAGINATION: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "font_family": tokens.default.font_family,
    },
    "variants": {
        "size": {
            "1": _size(1, tokens.space[5], tokens.space[1], tokens.radius[1]),
            "2": _size(2, tokens.space[6], tokens.space[2], tokens.radius[2]),
            "3": _size(3, tokens.space[7], tokens.space[3], tokens.radius[3]),
        },
        "variant": {
            "soft": _current(accent.a[11], accent.a[3], accent.a[4]),
            "solid": _current(accent.contrast, accent[9], accent[10]),
            "outline": _current(accent.a[11], "transparent", accent.a[2], _EDGE),
            "surface": _current(
                accent.a[11],
                accent.surface,
                accent.a[3],
                f"inset 0 0 0 1px {accent.a[7]}",
            ),
        },
    },
    "compound": [
        {
            "props": {"variant": "solid", "high_contrast": "true"},
            "style": _current(gray[1], accent[12], accent[12]),
        },
        *(
            {
                "props": {"variant": variant, "high_contrast": "true"},
                "style": unchecked({_CURRENT_COLOR: accent[12]}),
            }
            for variant in ("soft", "outline", "surface")
        ),
    ],
    "defaults": {"size": "2", "variant": "soft"},
}

PAGINATION_LIST: ComponentStyles = {
    "base": unchecked({
        "display": "flex",
        "flex_wrap": "wrap",
        "align_items": "center",
        "gap": f"var({_GAP})",
        "margin": "0",
        "padding": "0",
        "list_style": "none",
    }),
}

PAGINATION_ITEM: ComponentStyles = {
    "base": {"display": "flex", "margin": "0", "padding": "0"},
}

# A page, or a step to the previous, the next, the first or the last one.
PAGINATION_BUTTON: ComponentStyles = {
    "base": unchecked({
        # A button or a link with nothing of the look of the platform.
        "appearance": "none",
        "margin": "0",
        "border_width": "0",
        "border_style": "none",
        "font_family": "inherit",
        "font_size": "inherit",
        "line_height": "inherit",
        "letter_spacing": "inherit",
        "font_weight": tokens.font_weight.medium,
        "font_variant_numeric": "tabular-nums",
        "text_decoration_line": "none",
        "WebkitTapHighlightColor": "transparent",
        "user_select": "none",
        "box_sizing": "border-box",
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "height": f"var({_HEIGHT})",
        "min_width": f"var({_HEIGHT})",
        "padding_top": "0",
        "padding_bottom": "0",
        "padding_left": f"var({_PADDING})",
        "padding_right": f"var({_PADDING})",
        "border_radius": f"var({_RADIUS})",
        "cursor": {"default": tokens.cursor.button, _DISABLED: tokens.cursor.disabled},
        "color": {
            "default": gray[12],
            _CURRENT: f"var({_CURRENT_COLOR})",
            _DISABLED: gray.a[8],
        },
        "background_color": {
            "default": "transparent",
            _CURRENT: f"var({_CURRENT_BACKGROUND})",
            _POINTER: {
                f":hover:not({_DISABLED}, {_CURRENT})": gray.a[3],
                f":hover{_CURRENT}": f"var({_CURRENT_HOVER})",
            },
        },
        "box_shadow": {"default": "none", _CURRENT: f"var({_CURRENT_SHADOW})"},
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {_FOCUS: "2px"},
        "outline_color": {_FOCUS: tokens.focus[8]},
        "outline_offset": {_FOCUS: "2px"},
    }),
    "parts": {
        "icon": {"base": {"flex_shrink": 0, "width": "15px", "height": "15px"}},
    },
}

PAGINATION_ELLIPSIS: ComponentStyles = {
    "base": unchecked({
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "height": f"var({_HEIGHT})",
        "min_width": f"var({_HEIGHT})",
        "color": gray.a[11],
        "user_select": "none",
    }),
}
