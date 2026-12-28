"""The look of a navigation menu: a row of ghost triggers and links, with panels."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, StyleProps, unchecked
from reflex_components_ui.styles.popup import POPUP, placed
from reflex_components_ui.tokens import Step9

accent, gray = tokens.accent, tokens.gray

_POINTER = "@media (hover: hover)"
_MOTION = "@media (prefers-reduced-motion: no-preference)"
_FOCUS = ":focus-visible"
_DISABLED = "[data-disabled]"
_OPEN = "[data-open]"
_CURRENT = "[data-current]"
_VERTICAL = "[data-orientation='vertical']"

# What the root hands its parts.
_HEIGHT = "--navigation-menu-item-height"
_PADDING = "--navigation-menu-item-padding"
_RADIUS = "--navigation-menu-item-radius"
_PANEL_PADDING = "--navigation-menu-panel-padding"
_PANEL_RADIUS = "--navigation-menu-panel-radius"
# What a trigger hands its chevron: it turns over while the panel is open.
_TURN = "--rx-navigation-menu-turn"

# Where a panel comes from and goes to while another item takes over.
_FROM = "--rx-navigation-menu-from"
_TO = "--rx-navigation-menu-to"

_EASING = "cubic-bezier(0.16, 1, 0.3, 1)"


def _size(
    step: Step9, height: str, padding: str, radius: str, panel: str, panel_radius: str
) -> StyleProps:
    """Make the styles of a navigation menu of one size.

    Args:
        step: The step of the type scale.
        height: The height of a trigger and of a link of the list.
        padding: The room beside the text of a trigger.
        radius: The radius of a trigger and of a link.
        panel: The room around what a panel holds.
        panel_radius: The radius of the corners of a panel.

    Returns:
        The styles.
    """
    return unchecked({
        "font_size": tokens.font_size[step],
        "line_height": tokens.line_height[step],
        "letter_spacing": tokens.letter_spacing[step],
        _HEIGHT: height,
        _PADDING: padding,
        _RADIUS: radius,
        _PANEL_PADDING: panel,
        _PANEL_RADIUS: panel_radius,
    })


NAVIGATION_MENU: ComponentStyles = {
    "base": {
        "position": "relative",
        "box_sizing": "border-box",
        "font_family": tokens.default.font_family,
        "color": gray[12],
    },
    "variants": {
        "size": {
            "1": _size(
                1,
                tokens.space[5],
                tokens.space[2],
                tokens.radius[1],
                tokens.space[2],
                tokens.radius[3],
            ),
            "2": _size(
                2,
                tokens.space[6],
                tokens.space[3],
                tokens.radius[2],
                tokens.space[3],
                tokens.radius[4],
            ),
        },
    },
    "defaults": {"size": "2"},
}

NAVIGATION_MENU_LIST: ComponentStyles = {
    "base": {
        "display": "flex",
        "flex_wrap": "wrap",
        "flex_direction": {"default": "row", _VERTICAL: "column"},
        "align_items": {"default": "center", _VERTICAL: "stretch"},
        "gap": tokens.space[1],
        "margin": "0",
        "padding": "0",
        "list_style": "none",
    },
}

NAVIGATION_MENU_ITEM: ComponentStyles = {
    "base": {"display": "flex", "flex_direction": "column", "margin": "0"},
}

# A trigger, or a link of the list: a ghost button of rx.ui.
_BUTTON: dict[str, Any] = {
    "appearance": "none",
    "margin": "0",
    "border_width": "0",
    "border_style": "none",
    "font_family": "inherit",
    "font_size": "inherit",
    "line_height": "inherit",
    "letter_spacing": "inherit",
    "font_weight": tokens.font_weight.medium,
    "text_decoration_line": "none",
    "white_space": "nowrap",
    "WebkitTapHighlightColor": "transparent",
    "user_select": "none",
    "box_sizing": "border-box",
    "display": "inline-flex",
    "align_items": "center",
    "gap": tokens.space[2],
    "height": f"var({_HEIGHT})",
    "padding_top": "0",
    "padding_bottom": "0",
    "padding_left": f"var({_PADDING})",
    "padding_right": f"var({_PADDING})",
    "border_radius": f"var({_RADIUS})",
    "cursor": {"default": tokens.cursor.button, _DISABLED: tokens.cursor.disabled},
    "color": {"default": gray[12], _CURRENT: accent.a[11], _DISABLED: gray.a[8]},
    "background_color": {
        "default": "transparent",
        _OPEN: gray.a[3],
        _POINTER: {f":hover:not({_DISABLED})": gray.a[3]},
    },
    "outline_style": {"default": "none", _FOCUS: "solid"},
    "outline_width": {_FOCUS: "2px"},
    "outline_color": {_FOCUS: tokens.focus[8]},
    "outline_offset": {_FOCUS: "-2px"},
}

NAVIGATION_MENU_TRIGGER: ComponentStyles = {
    "base": unchecked({**_BUTTON, _TURN: {"default": "none", _OPEN: "rotate(180deg)"}}),
    "parts": {
        "icon": {
            "base": unchecked({
                "flex_shrink": 0,
                "width": "9px",
                "height": "9px",
                "color": gray.a[11],
                "transform": f"var({_TURN})",
                "transition_property": "transform",
                "transition_duration": {"default": "0s", _MOTION: "200ms"},
                "transition_timing_function": _EASING,
            }),
        },
    },
}

# A link is a ghost button in the list, and a row of a panel inside one.
NAVIGATION_MENU_LINK: ComponentStyles = {
    "base": unchecked(_BUTTON),
    "variants": {
        "_in_content": {
            "true": unchecked({
                "display": "flex",
                "flex_direction": "column",
                "align_items": "stretch",
                "gap": "2px",
                "height": "auto",
                "white_space": "normal",
                "padding_top": tokens.space[2],
                "padding_bottom": tokens.space[2],
                "padding_left": tokens.space[3],
                "padding_right": tokens.space[3],
                "border_radius": tokens.radius[2],
                "user_select": "auto",
                "background_color": {
                    "default": "transparent",
                    "[data-highlighted]": gray.a[3],
                    _POINTER: {":hover": gray.a[3]},
                },
            }),
        },
    },
}

NAVIGATION_MENU_LINK_ICON: ComponentStyles = {
    "base": {
        "display": "inline-flex",
        "flex_shrink": 0,
        "align_items": "center",
        "justify_content": "center",
        "color": gray.a[11],
    },
}

# The panel UI SDK opens: a popup of its own, placed beside its trigger.
_PANEL: dict[str, Any] = {
    "color": "inherit",
    "background_color": tokens.color.panel_solid,
    "box_shadow": tokens.shadow[5],
    "border_radius": f"var({_PANEL_RADIUS})",
    "outline_style": "none",
}

NAVIGATION_MENU_CONTENT: ComponentStyles = placed({
    "base": {
        "box_sizing": "border-box",
        "padding": f"var({_PANEL_PADDING})",
        "outline_style": "none",
        "overflow_y": "auto",
    },
    "variants": {
        "_viewport": {
            # A popup of its own, beside its trigger.
            "false": unchecked({
                **POPUP,
                **_PANEL,
                "padding": f"var({_PANEL_PADDING})",
            }),
            # In a viewport, which is the popup: the content sits at its
            # corner, slides in from the side of the item that took over, and
            # scrolls.
            "true": unchecked({
                "position": "absolute",
                "top": "0",
                "inset_inline_start": "0",
                "width": "max-content",
                "max_width": "calc(100vw - 20px)",
                "max_height": "var(--rx-navigation-menu-panel-height)",
                "opacity": {
                    "default": 1,
                    "[data-starting-style]": 0,
                    "[data-ending-style]": 0,
                },
                _FROM: {
                    "[data-motion='from-end']": "translateX(48px)",
                    "[data-motion='from-start']": "translateX(-48px)",
                },
                _TO: {
                    "[data-motion='to-end']": "translateX(48px)",
                    "[data-motion='to-start']": "translateX(-48px)",
                },
                "transform": {
                    "default": "none",
                    "[data-starting-style]": f"var({_FROM}, none)",
                    "[data-ending-style]": f"var({_TO}, none)",
                },
                "transition_property": "opacity, transform",
                "transition_duration": {"default": "0s", _MOTION: "200ms"},
                "transition_timing_function": _EASING,
            }),
        },
    },
    "defaults": {"_viewport": "false"},
})

NAVIGATION_MENU_VIEWPORT: ComponentStyles = placed({
    "base": unchecked({
        **POPUP,
        **_PANEL,
        "overflow": "hidden",
        "--rx-navigation-menu-panel-height": "var(--available-height)",
        "width": "var(--viewport-width)",
        "height": "var(--viewport-height)",
        "transition_property": "opacity, transform, width, height, left, top",
    }),
})

NAVIGATION_MENU_INDICATOR: ComponentStyles = {
    "base": {
        "position": "absolute",
        "left": "var(--active-item-left)",
        "top": "calc(var(--active-item-top) + var(--active-item-height))",
        "width": "var(--active-item-width)",
        "height": "2px",
        "background_color": accent.indicator,
        "border_radius": tokens.radius.full,
        "pointer_events": "none",
        "opacity": {"default": 0, "[data-visible]": 1},
        "transition_property": "left, width, top, opacity",
        "transition_duration": {"default": "0s", _MOTION: "200ms"},
        "transition_timing_function": _EASING,
    },
}
