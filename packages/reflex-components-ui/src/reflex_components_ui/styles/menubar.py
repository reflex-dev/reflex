"""The look of a menubar: a row of triggers, each opening a menu."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.styles.control import FOCUS_RING
from reflex_components_ui.styles.menu import (
    _ICON,  # pyright: ignore[reportAttributeAccessIssue]
    _INDENT,  # pyright: ignore[reportAttributeAccessIssue]
    _SHORTCUT,  # pyright: ignore[reportAttributeAccessIssue]
)
from reflex_components_ui.tokens import Step9

accent, gray = tokens.accent, tokens.gray

_POINTER = "@media (hover: hover)"
_FOCUS = ":focus-visible"
_DISABLED = "[aria-disabled='true']"
_OPEN = "[data-open]"
_VERTICAL = "[data-orientation='vertical']"

# What the bar hands its triggers, by its size.
_HEIGHT = "--menubar-trigger-height"
_PADDING_X = "--menubar-trigger-padding-x"
_RADIUS = "--menubar-trigger-radius"


def _size(step: Step9, height: str, padding: str, radius: str) -> dict[str, Any]:
    """Make the styles of a bar of one size.

    Args:
        step: The step of the type scale of a trigger.
        height: The height of a trigger.
        padding: The room beside the text of a trigger, and around the bar.
        radius: The radius of the corners of a trigger.

    Returns:
        The styles.
    """
    return {
        "font_size": tokens.font_size[step],
        "line_height": tokens.line_height[step],
        "letter_spacing": tokens.letter_spacing[step],
        _HEIGHT: height,
        _PADDING_X: padding,
        _RADIUS: radius,
    }


MENUBAR: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "flex",
        "flex_direction": {"default": "row", _VERTICAL: "column"},
        "align_items": {"default": "center", _VERTICAL: "stretch"},
        "gap": tokens.space[1],
        "width": {"default": "max-content", _VERTICAL: "auto"},
        "padding": tokens.space[1],
        "font_family": tokens.default.font_family,
        "color": gray[12],
    }),
    "variants": {
        "size": {
            "1": unchecked(
                _size(1, tokens.space[5], tokens.space[2], tokens.radius[1])
            ),
            "2": unchecked(
                _size(2, tokens.space[6], tokens.space[3], tokens.radius[2])
            ),
            "3": unchecked(
                _size(3, tokens.space[7], tokens.space[4], tokens.radius[3])
            ),
        },
        "variant": {
            "surface": {
                "border_radius": tokens.radius[3],
                "background_color": tokens.color.surface,
                "box_shadow": f"inset 0 0 0 1px {gray.a[5]}",
            },
            "soft": {
                "border_radius": tokens.radius[3],
                "background_color": gray.a[2],
            },
            "ghost": {},
        },
    },
    "defaults": {"size": "2", "variant": "surface"},
}

MENUBAR_TRIGGER: ComponentStyles = {
    "base": unchecked({
        # A button with nothing of the look of the platform.
        "appearance": "none",
        "margin": "0",
        "border_width": "0",
        "border_style": "none",
        "font_family": "inherit",
        "font_size": "inherit",
        "line_height": "inherit",
        "letter_spacing": "inherit",
        "font_weight": tokens.font_weight.medium,
        "text_align": "start",
        "WebkitTapHighlightColor": "transparent",
        "user_select": "none",
        "box_sizing": "border-box",
        "display": "inline-flex",
        "align_items": "center",
        "gap": tokens.space[2],
        "height": f"var({_HEIGHT})",
        "padding_top": "0",
        "padding_bottom": "0",
        "padding_left": f"var({_PADDING_X})",
        "padding_right": f"var({_PADDING_X})",
        "border_radius": f"var({_RADIUS})",
        "cursor": {"default": tokens.cursor.button, _DISABLED: tokens.cursor.disabled},
        "color": {"default": "inherit", _OPEN: accent.a[11], _DISABLED: gray.a[8]},
        "background_color": {
            "default": "transparent",
            _POINTER: {f":hover:not({_DISABLED})": gray.a[3]},
            _OPEN: accent.a[4],
        },
        "outline_style": {"default": "none", _FOCUS: FOCUS_RING["outline_style"]},
        "outline_width": {_FOCUS: FOCUS_RING["outline_width"]},
        "outline_color": {_FOCUS: FOCUS_RING["outline_color"]},
        "outline_offset": {_FOCUS: "-2px"},
    }),
}

# The check of a checkbox or a radio item, before the text of its item.
MENUBAR_ITEM_INDICATOR: ComponentStyles = {
    "base": unchecked({
        "position": "absolute",
        "left": "0",
        "width": f"var({_INDENT})",
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
    }),
}

MENUBAR_ITEM_ICON: ComponentStyles = {
    "base": unchecked({
        "display": "inline-flex",
        "flex_shrink": 0,
        "align_items": "center",
        "justify_content": "center",
        "min_width": f"var({_ICON})",
        "color": "inherit",
    }),
}

# The keys of an item's shortcut, after its text.
MENUBAR_SHORTCUT: ComponentStyles = {
    "base": unchecked({
        "display": "flex",
        "align_items": "center",
        "margin_left": "auto",
        "padding_left": tokens.space[4],
        "color": f"var({_SHORTCUT})",
    }),
}
