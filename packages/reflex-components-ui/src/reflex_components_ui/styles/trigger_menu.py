"""The look of a trigger menu: a field, and the suggestions at its caret."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.styles.menu import (
    _END,  # pyright: ignore[reportAttributeAccessIssue]
    _FONT_SIZE,  # pyright: ignore[reportAttributeAccessIssue]
    _HEIGHT,  # pyright: ignore[reportAttributeAccessIssue]
    _INDENT,  # pyright: ignore[reportAttributeAccessIssue]
    _LETTER_SPACING,  # pyright: ignore[reportAttributeAccessIssue]
    _LINE_HEIGHT,  # pyright: ignore[reportAttributeAccessIssue]
    HIGHLIGHT_HIGH_CONTRAST,
    HIGHLIGHT_SOFT,
    HIGHLIGHT_SOLID,
)
from reflex_components_ui.tokens import Step9

accent, gray, focus = tokens.accent, tokens.gray, tokens.focus

_FOCUS = ":focus-visible"
_DISABLED = ":disabled"


def _size(step: Step9, y: str, x: str, height: str) -> dict[str, Any]:
    """Make the styles of a field of one size.

    Args:
        step: The step of the type scale.
        y: The room above and below the text.
        x: The room beside it.
        height: The height of the field.

    Returns:
        The styles.
    """
    return {
        "font_size": tokens.font_size[step],
        "line_height": tokens.line_height[step],
        "letter_spacing": tokens.letter_spacing[step],
        "padding_top": y,
        "padding_bottom": y,
        "padding_left": x,
        "padding_right": x,
        "min_height": height,
    }


TRIGGER_MENU_INPUT: ComponentStyles = {
    "base": unchecked({
        # A textarea with nothing of the look of the platform.
        "appearance": "none",
        "margin": "0",
        "border_width": "0",
        "border_style": "none",
        "font_family": tokens.default.font_family,
        "font_weight": tokens.font_weight.regular,
        "color": {"default": gray[12], _DISABLED: gray.a[11]},
        "box_sizing": "border-box",
        "width": "100%",
        "resize": "vertical",
        "border_radius": tokens.radius[2],
        "cursor": {"default": "text", _DISABLED: tokens.cursor.disabled},
        "outline_style": {"default": "none", ":focus": "solid"},
        "outline_width": {":focus": "2px"},
        "outline_color": {":focus": focus[8]},
        "outline_offset": {":focus": "-1px"},
        "::placeholder": {"color": gray.a[10], "opacity": 1},
    }),
    "variants": {
        "size": {
            "1": unchecked(_size(1, tokens.space[1], tokens.space[2], tokens.space[8])),
            "2": unchecked(_size(2, tokens.space[2], tokens.space[3], tokens.space[9])),
            "3": unchecked(
                _size(
                    3,
                    tokens.space[3],
                    tokens.space[4],
                    f"calc({tokens.space[9]} * 1.5)",
                )
            ),
        },
        "variant": {
            "surface": {
                "background_color": {
                    "default": tokens.color.surface,
                    _DISABLED: gray.a[2],
                },
                "box_shadow": f"inset 0 0 0 1px {gray.a[7]}",
            },
            "soft": {
                "background_color": accent.a[3],
                "color": {"default": accent[12], _DISABLED: gray.a[11]},
                "::placeholder": {"color": accent[12], "opacity": 0.6},
            },
        },
    },
    "defaults": {"size": "2", "variant": "surface"},
}

# What says the count and the keys to a screen reader, and to no one else.
TRIGGER_MENU_STATUS: ComponentStyles = {
    "base": unchecked({
        "position": "absolute",
        "width": "1px",
        "height": "1px",
        "padding": "0",
        "margin": "-1px",
        "overflow": "hidden",
        "clip_path": "inset(50%)",
        "white_space": "nowrap",
        "border_width": "0",
    }),
}

# What the list hands the items UI SDK renders in it, which base.css styles
# as the items of a menu: their highlight, by the look of the content.
_HIGHLIGHT_BACKGROUND = "--rx-trigger-menu-highlight-background"
_HIGHLIGHT_COLOR = "--rx-trigger-menu-highlight-color"


def _highlight(highlight: tuple[str, str]) -> Any:
    """Make the highlight the list hands its items: the one of a menu's items.

    Args:
        highlight: The background of the highlighted item, and its text.

    Returns:
        The styles.
    """
    background, color = highlight
    return unchecked({_HIGHLIGHT_BACKGROUND: background, _HIGHLIGHT_COLOR: color})


TRIGGER_MENU_LIST: ComponentStyles = {
    "base": unchecked({
        "display": "flex",
        "flex_direction": "column",
        "outline_style": "none",
        "opacity": {"default": 1, "[aria-busy='true']": 0.6},
    }),
    "variants": {
        "_variant": {
            "solid": _highlight(HIGHLIGHT_SOLID),
            "soft": _highlight(HIGHLIGHT_SOFT),
        },
        "_contrast": {"true": {}, "false": {}},
    },
    "defaults": {"_variant": "solid", "_contrast": "false"},
    "compound": [
        {
            "props": {"_variant": "solid", "_contrast": "true"},
            "style": _highlight(HIGHLIGHT_HIGH_CONTRAST),
        },
    ],
}

# What shows while no suggestion matches, as a label of a menu.
TRIGGER_MENU_EMPTY: ComponentStyles = {
    "base": unchecked({
        "display": "flex",
        "align_items": "center",
        "height": f"var({_HEIGHT})",
        "padding_left": f"var({_INDENT})",
        "padding_right": f"var({_END})",
        "box_sizing": "border-box",
        "color": gray.a[10],
        "font_size": f"var({_FONT_SIZE})",
        "line_height": f"var({_LINE_HEIGHT})",
        "letter_spacing": f"var({_LETTER_SPACING})",
    }),
}

# The ghost text of the arguments still to type, at the caret.
TRIGGER_MENU_HINT: ComponentStyles = {
    "base": {"color": gray.a[10], "pointer_events": "none", "white_space": "pre"},
}
