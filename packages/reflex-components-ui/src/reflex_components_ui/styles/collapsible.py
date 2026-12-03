"""The look of a collapsible: a trigger that shows and hides one panel."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.styles.control import FOCUS_RING
from reflex_components_ui.tokens import Step9

accent, gray = tokens.accent, tokens.gray

_POINTER = "@media (hover: hover)"
_MOTION = "@media (prefers-reduced-motion: no-preference)"
_FOCUS = ":focus-visible"
_DISABLED = "[data-disabled]"
_OPEN = "[data-open]"

# What the trigger hands its icon: it turns over while the panel is open.
_TURN = "--rx-collapsible-turn"

# What the root hands its parts: the room inside the trigger and the panel.
_PADDING_X = "--collapsible-padding-x"
_PADDING_Y = "--collapsible-padding-y"


def _size(step: Step9, padding_y: str, padding_x: str) -> dict[str, Any]:
    """Make the styles of a collapsible of one size.

    Args:
        step: The step of the type scale.
        padding_y: The room above and below the text of the trigger.
        padding_x: The room beside the text of the trigger and the panel.

    Returns:
        The styles.
    """
    return unchecked({
        "font_size": tokens.font_size[step],
        "line_height": tokens.line_height[step],
        "letter_spacing": tokens.letter_spacing[step],
        _PADDING_Y: padding_y,
        _PADDING_X: padding_x,
    })


COLLAPSIBLE: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "font_family": tokens.default.font_family,
        "color": gray[12],
    },
    "variants": {
        "size": {
            "1": _size(1, tokens.space[1], tokens.space[2]),
            "2": _size(2, tokens.space[2], tokens.space[3]),
            "3": _size(3, tokens.space[3], tokens.space[4]),
        },
        "variant": {
            "ghost": {},
            "surface": {
                "border_width": "1px",
                "border_style": "solid",
                "border_color": gray.a[6],
                "border_radius": tokens.radius[3],
                "background_color": gray.surface,
                "overflow": "hidden",
            },
            "soft": {
                "border_radius": tokens.radius[3],
                "background_color": accent.a[3],
                "overflow": "hidden",
            },
        },
    },
    "defaults": {"size": "2", "variant": "ghost"},
}

COLLAPSIBLE_TRIGGER: ComponentStyles = {
    "base": unchecked({
        # A button with nothing of the look of the platform.
        "appearance": "none",
        "margin": "0",
        "border_width": "0",
        "border_style": "none",
        "background_color": {
            "default": "transparent",
            _POINTER: {f":hover:not({_DISABLED})": gray.a[3]},
        },
        "font_family": "inherit",
        "font_size": "inherit",
        "line_height": "inherit",
        "letter_spacing": "inherit",
        "font_weight": tokens.font_weight.medium,
        "text_align": "start",
        "color": {"default": "inherit", _DISABLED: gray.a[8]},
        "cursor": {"default": tokens.cursor.button, _DISABLED: tokens.cursor.disabled},
        "WebkitTapHighlightColor": "transparent",
        "box_sizing": "border-box",
        "display": "flex",
        "align_items": "center",
        "justify_content": "space-between",
        "gap": tokens.space[2],
        "width": "100%",
        "padding_top": f"var({_PADDING_Y})",
        "padding_bottom": f"var({_PADDING_Y})",
        "padding_left": f"var({_PADDING_X})",
        "padding_right": f"var({_PADDING_X})",
        "border_radius": tokens.radius[2],
        "outline_style": {"default": "none", _FOCUS: FOCUS_RING["outline_style"]},
        "outline_width": {_FOCUS: FOCUS_RING["outline_width"]},
        "outline_color": {_FOCUS: FOCUS_RING["outline_color"]},
        "outline_offset": {_FOCUS: "-2px"},
        _TURN: {"default": "none", _OPEN: "rotate(180deg)"},
    }),
    "variants": {
        "_variant": {
            "soft": unchecked({
                "border_radius": "0",
                "color": {"default": accent.a[11], _DISABLED: gray.a[8]},
                "background_color": {
                    "default": "transparent",
                    _POINTER: {f":hover:not({_DISABLED})": accent.a[4]},
                },
            }),
            "surface": {"border_radius": "0"},
        },
    },
    "parts": {
        # The chevron after the text, which turns over while the panel is open.
        "icon": {
            "base": unchecked({
                "flex_shrink": 0,
                "width": "9px",
                "height": "9px",
                "color": gray.a[11],
                "transform": f"var({_TURN})",
                "transition_property": "transform",
                "transition_duration": {"default": "0s", _MOTION: "200ms"},
                "transition_timing_function": "cubic-bezier(0.87, 0, 0.13, 1)",
            }),
        },
    },
}

COLLAPSIBLE_PANEL: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "overflow": "hidden",
        # As tall as UI SDK measures what it holds, from nothing as it opens
        # and to nothing as it closes, for whoever has not asked for less
        # motion.
        "height": {
            "default": "var(--collapsible-panel-height, auto)",
            "[data-starting-style]": "0",
            "[data-ending-style]": "0",
        },
        "transition_property": "height",
        "transition_duration": {"default": "0s", _MOTION: "200ms"},
        "transition_timing_function": "cubic-bezier(0.87, 0, 0.13, 1)",
        "padding_left": f"var({_PADDING_X})",
        "padding_right": f"var({_PADDING_X})",
        # Room above and below what the panel holds, which opens with it.
        "_before": {
            "content": "''",
            "display": "block",
            "height": f"var({_PADDING_Y})",
        },
        "_after": {"content": "''", "display": "block", "height": f"var({_PADDING_Y})"},
    }),
    "variants": {
        "_variant": {
            "surface": {
                "border_top_width": "1px",
                "border_top_style": "solid",
                "border_top_color": gray.a[6],
            },
        },
    },
}
