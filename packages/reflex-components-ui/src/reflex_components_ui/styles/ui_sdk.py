"""The look of rx.ui's own elements under UI SDK's look.

UI SDK's stylesheet draws its components by their `data-slot` and the state
UI SDK says, such as `data-checked`. A native control of rx.ui, which works
before the page's javascript loads, says its state as the browser does, with
`:checked`, and a component UI SDK lacks has no rule there: these tables draw
them as the stylesheet draws its own, from the same `--ui-*` tokens, so that
the theme of the app applies to both.
"""

from __future__ import annotations

from typing import Any

from reflex_components_ui.style import ComponentStyles, unchecked

# The tokens of UI SDK's look.
_BACKGROUND = "var(--ui-background)"
_FOREGROUND = "var(--ui-foreground)"
_MUTED = "var(--ui-muted)"
_MUTED_FOREGROUND = "var(--ui-muted-foreground)"
_BORDER = "var(--ui-border)"
_INPUT = "var(--ui-input)"
_PRIMARY = "var(--ui-primary)"
_PRIMARY_FOREGROUND = "var(--ui-primary-foreground)"
_RING = "var(--ui-ring)"
_RADIUS = "var(--ui-radius)"
_SPACING = "var(--ui-spacing)"
_FONT_SIZE = "var(--ui-font-size)"


def _space(steps: float) -> str:
    """Get a length of UI SDK's spacing scale.

    Args:
        steps: How many steps.

    Returns:
        The length.
    """
    return f"calc({_SPACING} * {steps:g})"


# What a control shows while the keyboard is on it, as UI SDK's do.
_FOCUS: dict[str, Any] = {
    "outline_style": {":focus-visible": "solid"},
    "outline_width": {":focus-visible": "4px"},
    "outline_color": {":focus-visible": _RING},
    "outline_offset": {":focus-visible": "0"},
}

# A native box that is checked or not: no look of the browser's, the box of
# UI SDK's checkbox and radio button.
_BOX: dict[str, Any] = {
    "appearance": "none",
    "display": "inline-flex",
    "flex_shrink": 0,
    "align_items": "center",
    "justify_content": "center",
    "box_sizing": "border-box",
    "width": "1rem",
    "height": "1rem",
    "margin": "0",
    "border_width": "1px",
    "border_style": "solid",
    "border_color": {"default": _INPUT, ":checked": _PRIMARY},
    "background_color": _BACKGROUND,
    "cursor": {"default": "pointer", ":disabled": "not-allowed"},
    "opacity": {":disabled": 0.5},
    **_FOCUS,
}

CHECKBOX: ComponentStyles = {
    "base": unchecked({
        **_BOX,
        "border_radius": f"calc({_RADIUS} / 2)",
        "background_color": {
            "default": _BACKGROUND,
            ":is(:checked, :indeterminate)": _PRIMARY,
        },
        "border_color": {
            "default": _INPUT,
            ":is(:checked, :indeterminate)": _PRIMARY,
        },
        # The check, UI SDK's icon, in the color of text on the primary.
        "_after": {
            "content": {":is(:checked, :indeterminate)": "''"},
            "width": "0.75rem",
            "height": "0.75rem",
            "background_color": _PRIMARY_FOREGROUND,
            "mask_image": {
                ":checked": "var(--ui-icon-check)",
                ":indeterminate": "var(--ui-icon-minus)",
            },
            "mask_size": "100% 100%",
            "mask_repeat": "no-repeat",
        },
    }),
}

RADIO: ComponentStyles = {
    "base": unchecked({
        **_BOX,
        "border_radius": "50%",
        "_after": {
            "content": {":checked": "''"},
            "width": "0.5rem",
            "height": "0.5rem",
            "border_radius": "50%",
            "background_color": _PRIMARY,
        },
    }),
}

RADIO_GROUP: ComponentStyles = {
    "base": {
        "display": "flex",
        "flex_direction": "column",
        "gap": _space(2),
    },
}

SWITCH: ComponentStyles = {
    "base": unchecked({
        "appearance": "none",
        "display": "inline-flex",
        "flex_shrink": 0,
        "align_items": "center",
        "box_sizing": "border-box",
        "width": "2rem",
        "height": "1.125rem",
        "margin": "0",
        "padding": "2px",
        "border_width": "1px",
        "border_style": "solid",
        "border_color": {"default": _INPUT, ":checked": _PRIMARY},
        "border_radius": f"calc({_RADIUS} * 999)",
        "background_color": {"default": _MUTED, ":checked": _PRIMARY},
        "cursor": {"default": "pointer", ":disabled": "not-allowed"},
        "opacity": {":disabled": 0.5},
        **_FOCUS,
        # The thumb.
        "_before": {
            "content": "''",
            "width": "0.75rem",
            "height": "0.75rem",
            "margin_inline_start": {":checked": "auto"},
            "border_radius": f"calc({_RADIUS} * 999)",
            "background_color": {
                "default": _MUTED_FOREGROUND,
                ":checked": _PRIMARY_FOREGROUND,
            },
        },
    }),
}

# The chosen item is marked by its own background, where UI SDK slides an
# indicator it measures: the indicator of the control has no look here.
SEGMENTED_CONTROL: ComponentStyles = {
    "parts": {"indicator": {"base": {"display": "none"}}},
}

SEGMENTED_CONTROL_ITEM: ComponentStyles = {
    "base": {
        # Its radio button covers it, to be pressed itself.
        "position": "relative",
        "background_color": {
            "default": "transparent",
            ":has(> :checked)": _BACKGROUND,
        },
        "box_shadow": {":has(> :checked)": f"inset 0 0 0 1px {_INPUT}"},
        "outline_style": {":has(> :focus-visible)": "solid"},
        "outline_width": {":has(> :focus-visible)": "2px"},
        "outline_color": {":has(> :focus-visible)": _RING},
    },
    "parts": {
        "separator": {"base": {"display": "none"}},
        # The text twice, of which UI SDK's look shows one.
        "inactive": {"base": {"display": "none"}},
    },
}

BADGE: ComponentStyles = {
    "base": {
        "display": "inline-flex",
        "align_items": "center",
        "gap": _space(1),
        "padding_inline": _space(2),
        "padding_block": "2px",
        "border_width": "1px",
        "border_style": "solid",
        "border_color": _BORDER,
        "border_radius": f"calc({_RADIUS} / 2)",
        "background_color": _MUTED,
        "color": _FOREGROUND,
        "font_size": f"calc({_FONT_SIZE} * 0.92)",
        "font_weight": 500,
        "line_height": "1.5",
        "white_space": "nowrap",
    },
}

CARD: ComponentStyles = {
    "base": {
        "display": "block",
        "padding": _space(4),
        "border_width": "1px",
        "border_style": "solid",
        "border_color": _BORDER,
        "border_radius": _RADIUS,
        "background_color": _BACKGROUND,
        "color": _FOREGROUND,
        "box_shadow": "var(--ui-shadow)",
    },
}

CALLOUT: ComponentStyles = {
    "base": {
        "display": "flex",
        "gap": _space(2),
        "align_items": "center",
        "padding": _space(3),
        "border_width": "1px",
        "border_style": "solid",
        "border_color": _BORDER,
        "border_radius": _RADIUS,
        "background_color": _MUTED,
        "color": _FOREGROUND,
        "font_size": _FONT_SIZE,
    },
}

SKELETON: ComponentStyles = {
    "base": {
        "display": "inline-block",
        "border_radius": f"calc({_RADIUS} / 2)",
        "background_color": _MUTED,
        "color": "transparent",
        "pointer_events": "none",
        "user_select": "none",
    },
}

# A progress bar as UI SDK's track and indicator, which its stylesheet draws
# for its own: rx.ui's bar is its track, not the grid of UI SDK's, around a
# label and a value.
PROGRESS: ComponentStyles = {
    "base": {
        "display": "block",
        "min_width": "0",
        "height": "0.5rem",
        "border_radius": f"calc({_RADIUS} / 2)",
        "background_color": _MUTED,
    },
    "parts": {"indicator": {"base": {"background_color": _PRIMARY}}},
}

# The bold copy of a tab's text, which keeps its width under Radix's look.
TABS_TRIGGER: ComponentStyles = {
    "parts": {"hidden": {"base": {"display": "none"}}},
}
