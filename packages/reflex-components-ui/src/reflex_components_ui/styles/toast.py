"""The look of toasts: a stack of panels at an edge of the viewport.

UI SDK measures the stack and hands each toast its place in it as custom
properties: ``--toast-index``, ``--toast-offset``, ``--toast-height``, and on
the region ``--toast-front-height`` and ``--toast-stack-height``. The tables
lay the stack out from them, as the CSS of UI SDK's toast page does.
"""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.styles.button import BUTTON, ICON_BUTTON

gray, accent, focus = tokens.gray, tokens.accent, tokens.focus

_MOTION = "@media (prefers-reduced-motion: no-preference)"
_FOCUS = ":focus-visible"

# The room between two toasts, and between the stack and the viewport.
_GAP = "12px"
_EDGE = tokens.space[5]

# What the region hands its toasts: which way the stack grows, and the edge
# a toast sits on.
_DIRECTION = "--rx-toast-direction"
_TOP = "--rx-toast-top"
_BOTTOM = "--rx-toast-bottom"

# Where a toast is moved to in the stack, before a swipe moves it further.
_Y = "--rx-toast-y"

# The types of toast, and what each one hands its icons: the icon of the
# type it is shows.
TYPES = ("success", "error", "warning", "info", "loading")
_SHOWN = {kind: f"--rx-toast-{kind}" for kind in TYPES}

TOAST_REGION: ComponentStyles = {
    "base": unchecked({
        # The region is in the top layer: nothing of the box of a popover.
        "position": "fixed",
        "inset": "auto",
        "margin": "0",
        "padding": "0",
        "border_width": "0",
        "border_style": "none",
        "background_color": "transparent",
        "overflow": "visible",
        "box_sizing": "border-box",
        "width": "356px",
        "max_width": f"calc(100vw - {_EDGE} * 2)",
        "height": {
            "default": "var(--toast-front-height)",
            "[data-expanded]": (
                f"calc(var(--toast-stack-height) + (var(--toast-count) - 1) * {_GAP})"
            ),
        },
        "top": {"[data-side='top']": _EDGE},
        "bottom": {"default": _EDGE, "[data-side='top']": "auto"},
        "left": {
            "[data-align='center']": "50%",
            ":dir(ltr)[data-align='start']": _EDGE,
            ":dir(rtl)[data-align='end']": _EDGE,
        },
        "right": {
            "default": _EDGE,
            ":dir(ltr)[data-align='start']": "auto",
            ":dir(rtl)[data-align='end']": "auto",
            "[data-align='center']": "auto",
        },
        "translate": {"[data-align='center']": "-50% 0"},
        _DIRECTION: {"default": "-1", "[data-side='top']": "1"},
        _TOP: {"default": "auto", "[data-side='top']": "0"},
        _BOTTOM: {"default": "0", "[data-side='top']": "auto"},
        "outline_style": "none",
    }),
    # Read by UI SDK, which says them on the element: listed here so that
    # `align` is not the one of a flex container.
    "variants": {"align": {"start": {}, "center": {}, "end": {}}},
}

_EXPANDED_Y = (
    f"calc(var({_DIRECTION}) * (var(--toast-offset) + var(--toast-index) * {_GAP}))"
)

TOAST: ComponentStyles = {
    "base": unchecked({
        "position": "absolute",
        "left": "0",
        "right": "0",
        "top": f"var({_TOP})",
        "bottom": f"var({_BOTTOM})",
        "z_index": "calc(100 - var(--toast-index))",
        "box_sizing": "border-box",
        "overflow": "hidden",
        "height": {
            "default": "var(--toast-height)",
            ":not([data-front], [data-expanded])": "var(--toast-front-height)",
        },
        _Y: {
            "default": f"calc(var(--toast-index) * {_GAP} * var({_DIRECTION}))",
            "[data-expanded]": _EXPANDED_Y,
            ":is([data-starting-style][data-front])": f"calc(var({_DIRECTION}) * -100%)",
        },
        "translate": (
            f"var(--toast-swipe-x, 0px) calc(var({_Y}) + var(--toast-swipe-y, 0px))"
        ),
        "scale": {
            "default": "calc(1 - var(--toast-index) * 0.05)",
            "[data-expanded]": "1",
        },
        "opacity": {
            "default": "1",
            ":is([data-starting-style]:not([data-front]))": "0",
            "[data-ending-style]": "0",
        },
        "transition_property": {
            "default": "opacity",
            _MOTION: "translate, scale, opacity, height",
        },
        "transition_duration": {
            "default": "400ms",
            "[data-starting-style]": "0s",
            "[data-swiping]": "0s",
        },
        "transition_timing_function": "cubic-bezier(0.16, 1, 0.3, 1)",
        "user_select": "none",
        # A panel, as Radix Themes draws a popup.
        "display": "flex",
        "align_items": "flex-start",
        "gap": tokens.space[3],
        "padding": tokens.space[3],
        "background_color": tokens.color.panel_solid,
        "border_radius": tokens.radius[4],
        "box_shadow": tokens.shadow[5],
        "font_family": tokens.default.font_family,
        "font_size": tokens.font_size[2],
        "line_height": tokens.line_height[2],
        "letter_spacing": tokens.letter_spacing[2],
        "color": gray[12],
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {_FOCUS: "2px"},
        "outline_color": {_FOCUS: focus[8]},
        "outline_offset": {_FOCUS: "-2px"},
        **{
            shown: {"default": "none", f"[data-type='{kind}']": "flex"}
            for kind, shown in _SHOWN.items()
        },
    }),
    "parts": {
        "content": {
            "base": {
                "display": "flex",
                "flex_direction": "column",
                "gap": tokens.space[1],
                "flex_grow": 1,
                "min_width": "0",
                "align_self": "center",
            },
        },
    },
}

# The icon of a type of toast, shown by a toast of that type.
TOAST_ICON: ComponentStyles = {
    "base": {
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "height": tokens.line_height[2],
        "color": accent.a[11],
    },
    "variants": {
        "kind": {
            kind: unchecked({"display": f"var({shown}, none)"})
            for kind, shown in _SHOWN.items()
        },
    },
}

TOAST_TITLE: ComponentStyles = {
    "base": {"font_weight": tokens.font_weight.medium, "color": gray[12]},
}

TOAST_DESCRIPTION: ComponentStyles = {
    "base": {"color": gray[11]},
}


def _button(table: ComponentStyles, **defaults: Any) -> ComponentStyles:
    """Make the look of a button of a toast, from the one of a button.

    Args:
        table: The style table of a button, or of an icon button.
        **defaults: The size and the variant it has unless it is given one.

    Returns:
        The style table.
    """
    return {**table, "defaults": {**table.get("defaults", {}), **defaults}}


TOAST_ACTION: ComponentStyles = _button(BUTTON, size="1", variant="solid")

TOAST_CLOSE: ComponentStyles = _button(BUTTON, size="1", variant="soft")

TOAST_CLOSE_ICON: ComponentStyles = _button(ICON_BUTTON, size="1", variant="ghost")
