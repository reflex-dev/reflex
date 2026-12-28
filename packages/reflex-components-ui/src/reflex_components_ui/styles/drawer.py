"""The look of a drawer: a panel UI SDK slides in from an edge of the page."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked

# What continues a panel past the edge it comes from, on each side: when it
# is dragged further out than it rests, the page behind shows no gap.
_BEYOND: dict[str, dict[str, Any]] = {
    "bottom": {"top": "100%", "left": "0", "right": "0", "height": "200%"},
    "top": {"bottom": "100%", "left": "0", "right": "0", "height": "200%"},
    "left": {"right": "100%", "top": "0", "bottom": "0", "width": "200%"},
    "right": {"left": "100%", "top": "0", "bottom": "0", "width": "200%"},
}

# The corner a panel rounds where it meets the page, on the side away from
# its edge.
_RADIUS = tokens.radius[5]

# The size of a panel and its rounded corners, by the edge it comes from: one
# from the top or the bottom is as wide as the page and as tall as what it
# holds; one from a side is as tall as the page.
_PANEL: dict[str, dict[str, Any]] = {
    "bottom": {
        "width": "100%",
        "max_height": "96vh",
        "border_top_left_radius": _RADIUS,
        "border_top_right_radius": _RADIUS,
    },
    "top": {
        "width": "100%",
        "max_height": "96vh",
        "border_bottom_left_radius": _RADIUS,
        "border_bottom_right_radius": _RADIUS,
    },
    "left": {
        "height": "100%",
        "width": "min(400px, 90vw)",
        "border_top_right_radius": _RADIUS,
        "border_bottom_right_radius": _RADIUS,
    },
    "right": {
        "height": "100%",
        "width": "min(400px, 90vw)",
        "border_top_left_radius": _RADIUS,
        "border_bottom_left_radius": _RADIUS,
    },
}

# The panel, which UI SDK places at its edge and slides with `translate`: a
# panel of Radix Themes, as a dialog's is, sized and rounded by its edge. An
# app's own style goes over it.
DRAWER_CONTENT: ComponentStyles = {
    "base": unchecked({
        "position": "relative",
        "display": "flex",
        "flex_direction": "column",
        "box_sizing": "border-box",
        "padding": tokens.space[4],
        "background_color": tokens.color.panel_solid,
        "box_shadow": tokens.shadow[5],
        "touch_action": "none",
        "outline_style": "none",
        "@media (hover: hover) and (pointer: fine)": {"user_select": "none"},
        # The panel goes on past the edge it came from, in its own color.
        "_after": {
            "content": "''",
            "position": "absolute",
            "background_color": "inherit",
            "background_image": "inherit",
        },
    }),
    "variants": {
        "_direction": {
            side: unchecked({**_PANEL[side], "_after": beyond})
            for side, beyond in _BEYOND.items()
        },
    },
    "defaults": {"_direction": "bottom"},
}

# What is drawn over the page behind a drawer: UI SDK fades it as the panel
# slides.
DRAWER_OVERLAY: ComponentStyles = {
    "base": unchecked({
        "position": "fixed",
        "inset": "0",
        "background_color": "rgba(0, 0, 0, 0.5)",
    }),
    # A drawer that is not modal has no overlay, as in vaul.
    "variants": {"_modal": {"true": {}, "false": {"display": "none"}}},
    "defaults": {"_modal": "true"},
}

DRAWER_TITLE: ComponentStyles = {
    "base": {
        "margin": "0",
        "font_size": "1.125rem",
        "font_weight": "600",
        "line_height": "1",
        "letter_spacing": "-0.05em",
    },
}

DRAWER_DESCRIPTION: ComponentStyles = {
    "base": {"margin": "0", "font_size": "0.875rem"},
}

DRAWER_HANDLE: ComponentStyles = {
    "base": {
        "display": "block",
        "position": "relative",
        "opacity": {"default": 0.7, ":hover": 1, ":active": 1},
        "background_color": "#e2e2e4",
        "margin_left": "auto",
        "margin_right": "auto",
        "height": "5px",
        "width": "32px",
        "border_radius": "1rem",
        "touch_action": "pan-y",
    },
    "parts": {
        "hitarea": {
            "base": {
                "position": "absolute",
                "left": "50%",
                "top": "50%",
                "transform": "translate(-50%, -50%)",
                "width": "max(100%, 2.75rem)",
                "height": "max(100%, 2.75rem)",
                "touch_action": "inherit",
            },
        },
    },
}
