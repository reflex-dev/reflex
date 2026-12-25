"""The look of a popup of UI SDK, which places it beside what opens it."""

from __future__ import annotations

from typing import Any

from reflex_components_ui.style import ComponentStyles

# The element that opens a popup, which says it has opened it.
OPENS = ":is([data-state='open'], [data-open])"

# How far a popup stays from the edge of the viewport, as in Radix.
_EDGE = "10px"

# Where a popup comes from when it opens, as in Radix Themes.
_FROM = "--rx-popup-from"

_MOTION = "@media (prefers-reduced-motion: no-preference)"

# Where a popup on each side comes from, as in Radix Themes.
_ENTRY = {
    "bottom": "translateY(-4px) scale(0.97)",
    "top": "translateY(4px) scale(0.97)",
    "left": "translateX(4px) scale(0.97)",
    "right": "translateX(-4px) scale(0.97)",
}

# What a popup of UI SDK has while it goes out: UI SDK keeps it open and in
# the page until its transitions end.
ENDING = "[data-ending-style]"

# A popup before a table draws it: nothing of the box the browser gives a
# popover, placed where UI SDK puts it, no taller than the room it measures.
# UI SDK says the side the popup ended up on and the point of its anchor it
# opens from: the popup comes in from that side, and goes out the way it came.
POPUP: dict[str, Any] = {
    "position": "fixed",
    "inset": "auto",
    "margin": "0",
    "padding": "0",
    "border_width": "0",
    "border_style": "solid",
    "box_sizing": "border-box",
    "width": "max-content",
    "height": "auto",
    "max_width": f"calc(100vw - {_EDGE} * 2)",
    "max_height": "var(--available-height)",
    "transform_origin": "var(--transform-origin)",
    _FROM: {f"[data-side='{side}']": entry for side, entry in _ENTRY.items()},
    "opacity": {"default": 1, "@starting-style": 0, ENDING: 0},
    "transform": {
        "default": "none",
        "@starting-style": f"var({_FROM})",
        ENDING: f"var({_FROM})",
    },
    "transition_property": "opacity, transform",
    "transition_duration": {
        "default": "0s",
        _MOTION: {"default": "160ms", ENDING: "100ms"},
    },
    "transition_timing_function": "cubic-bezier(0.16, 1, 0.3, 1)",
}


def placed(styles: ComponentStyles) -> ComponentStyles:
    """Make the side and the alignment variants of a style table of placed content.

    Args:
        styles: The style table.

    Returns:
        The table, with ``side`` and ``align`` as variants without styles.
    """
    return {
        **styles,
        "variants": {
            **styles.get("variants", {}),
            "side": {side: {} for side in ("top", "right", "bottom", "left")},
            "align": {align: {} for align in ("start", "center", "end")},
        },
    }
