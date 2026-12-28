"""The look of a resizable group: panels side by side, and the handles between them."""

from __future__ import annotations

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked

accent, gray = tokens.accent, tokens.gray

_VERTICAL = "[data-orientation='vertical']"
_DISABLED = "[data-disabled]"
_FOCUS = ":focus-visible"
# A handle that is moved, or that the pointer is on: UI SDK's hit area is
# wider than the line, and says so in `data-hovering`.
_DRAGGING = "[data-dragging]"
_HOVERING = "[data-hovering]"

RESIZABLE: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "width": "100%",
        "height": "100%",
        "font_family": tokens.default.font_family,
        "color": gray[12],
    },
    "variants": {
        "variant": {
            "ghost": {},
            "surface": {
                "border_width": "1px",
                "border_style": "solid",
                "border_color": gray.a[6],
                "border_radius": tokens.radius[3],
                "background_color": tokens.color.panel_solid,
                "overflow": "hidden",
            },
        },
    },
    "defaults": {"variant": "ghost"},
}

RESIZABLE_PANEL: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "min_width": "0",
        "min_height": "0",
        "overflow": "auto",
    },
}

# A line across the group, in the accent color while it is moved, hovered or
# focused.
RESIZABLE_HANDLE: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "position": "relative",
        "display": "flex",
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "flex_grow": 0,
        "width": {"default": "1px", _VERTICAL: "auto"},
        "height": {"default": "auto", _VERTICAL: "1px"},
        "background_color": {
            "default": gray.a[6],
            _HOVERING: accent[8],
            _DRAGGING: accent[9],
            _FOCUS: accent[9],
        },
        "cursor": {
            "default": "col-resize",
            _VERTICAL: "row-resize",
            _DISABLED: tokens.cursor.disabled,
        },
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {_FOCUS: "2px"},
        "outline_color": {_FOCUS: tokens.focus[8]},
        "outline_offset": {_FOCUS: "1px"},
        "touch_action": "none",
        "user_select": "none",
        "WebkitTapHighlightColor": "transparent",
    }),
}
