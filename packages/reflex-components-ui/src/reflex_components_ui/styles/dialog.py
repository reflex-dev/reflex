"""The look of a dialog: an overlay over the page, and the panel over it."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.styles.heading import HEADING
from reflex_components_ui.styles.popup import ENDING
from reflex_components_ui.styles.text import TEXT

_PADDING = "--dialog-content-padding"

MOTION = "@media (prefers-reduced-motion: no-preference)"
_EASING = "cubic-bezier(0.16, 1, 0.3, 1)"

# The room a dialog leaves around its panel, as the padding of the overlay of
# Radix Themes around it.
_ROOM_TOP = tokens.space[6]
_ROOM_BOTTOM = f"max({tokens.space[6]}, 6vh)"
_ROOM_SIDE = tokens.space[4]


def _size(padding: str, radius: str) -> dict[str, Any]:
    """Make the styles of a panel of one size.

    Args:
        padding: The room around what the panel holds.
        radius: The radius of its corners.

    Returns:
        The styles.
    """
    return {_PADDING: padding, "border_radius": radius}


# What is drawn over the page behind a dialog.
DIALOG_BACKDROP: ComponentStyles = {
    "base": unchecked({
        "position": "fixed",
        "inset": "0",
        "background_color": tokens.color.overlay,
        "opacity": {"default": 1, "@starting-style": 0, ENDING: 0},
        "transition_property": "opacity",
        "transition_duration": {
            "default": "0s",
            MOTION: {"default": "200ms", ENDING: "160ms"},
        },
        "transition_timing_function": _EASING,
    }),
}

# The panel of a dialog: a popover in the top layer, in the middle of the
# room the overlay of Radix Themes leaves. A panel taller than that room
# scrolls.
DIALOG_CONTENT: ComponentStyles = {
    "base": unchecked({
        "margin": "auto",
        "max_width": "600px",
        "box_sizing": "border-box",
        "overflow": "auto",
        "--inset-padding-top": f"var({_PADDING})",
        "--inset-padding-right": f"var({_PADDING})",
        "--inset-padding-bottom": f"var({_PADDING})",
        "--inset-padding-left": f"var({_PADDING})",
        "padding": f"var({_PADDING})",
        "background_color": tokens.color.panel_solid,
        "box_shadow": tokens.shadow[6],
        "outline_style": "none",
        "transition_property": "opacity, transform",
        "transition_duration": {
            "default": "0s",
            MOTION: {"default": "200ms", ENDING: "100ms"},
        },
        "transition_timing_function": _EASING,
        "position": "fixed",
        "top": _ROOM_TOP,
        "bottom": _ROOM_BOTTOM,
        "left": "0",
        "right": "0",
        "width": f"calc(100% - {_ROOM_SIDE} * 2)",
        "height": "fit-content",
        "max_height": f"calc(100% - {_ROOM_TOP} - {_ROOM_BOTTOM})",
        # No border, of the style of the panel of Radix Themes.
        "border_width": "0",
        "border_style": "solid",
        "color": "inherit",
        "user_select": "auto",
        "::backdrop": {"background_color": "transparent"},
        "opacity": {"default": 1, "@starting-style": 0, ENDING: 0},
        "transform": {
            "default": "none",
            "@starting-style": "translateY(5px) scale(0.97)",
            ENDING: "translateY(5px) scale(0.99)",
        },
    }),
    "variants": {
        "size": {
            "1": unchecked(_size(tokens.space[3], tokens.radius[4])),
            "2": unchecked(_size(tokens.space[4], tokens.radius[4])),
            "3": unchecked(_size(tokens.space[5], tokens.radius[5])),
            "4": unchecked(_size(tokens.space[6], tokens.radius[5])),
        },
    },
    "defaults": {"size": "3"},
}

# A heading of size 5 that keeps its distance from what is under it, and
# whose first line starts at the top of its box.
DIALOG_TITLE: ComponentStyles = {
    **HEADING,
    "base": unchecked({**HEADING.get("base", {}), "margin_bottom": tokens.space[3]}),
    "defaults": {"size": "5", "trim": "start"},
}

DIALOG_DESCRIPTION: ComponentStyles = {**TEXT, "defaults": {"size": "3"}}
