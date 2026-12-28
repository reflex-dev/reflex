"""The look of a toolbar: a row of ghost buttons, fields and lines on a panel."""

from __future__ import annotations

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, StyleProps, unchecked
from reflex_components_ui.styles.button import BUTTON

accent, gray = tokens.accent, tokens.gray

_VERTICAL = "[data-orientation='vertical']"
_HORIZONTAL = "[data-orientation='horizontal']"
_DISABLED = "[data-disabled]"
_FOCUS = ":focus-visible"

# What the toolbar hands its items: the height of a field, and the room
# around and between them.
_HEIGHT = "--toolbar-item-height"
_PADDING = "--toolbar-padding"
_GAP = "--toolbar-gap"


def _size(height: str, padding: str, gap: str, radius: str) -> StyleProps:
    """Make the styles of a toolbar of one size.

    Args:
        height: The height of an item, as a button of the same size.
        padding: The room between the edge of the toolbar and its items.
        gap: The room between two items.
        radius: The radius of the corners of the toolbar.

    Returns:
        The styles.
    """
    return unchecked({
        _HEIGHT: height,
        _PADDING: padding,
        _GAP: gap,
        "border_radius": radius,
    })


TOOLBAR: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "inline-flex",
        "flex_wrap": "wrap",
        "flex_direction": {"default": "row", _VERTICAL: "column"},
        "align_items": {"default": "center", _VERTICAL: "stretch"},
        "gap": f"var({_GAP})",
        "max_width": "100%",
        "padding": f"var({_PADDING})",
        "font_family": tokens.default.font_family,
    }),
    "variants": {
        "size": {
            "1": _size(tokens.space[5], tokens.space[1], "2px", tokens.radius[2]),
            "2": _size(
                tokens.space[6], tokens.space[1], tokens.space[1], tokens.radius[3]
            ),
            "3": _size(
                tokens.space[7], tokens.space[2], tokens.space[1], tokens.radius[4]
            ),
        },
        "variant": {
            "surface": {
                "background_color": tokens.color.panel_solid,
                "box_shadow": f"0 0 0 1px {gray.a[5]}, {tokens.shadow[2]}",
            },
            "soft": {"background_color": gray.a[3]},
            "ghost": {},
        },
    },
    "defaults": {"size": "2", "variant": "surface"},
}

# A button of the toolbar is a button of rx.ui, a ghost unless told otherwise.
TOOLBAR_BUTTON: ComponentStyles = {
    **BUTTON,
    "defaults": {**BUTTON.get("defaults", {}), "variant": "ghost"},
}

TOOLBAR_GROUP: ComponentStyles = {
    "base": {
        "display": "flex",
        "flex_direction": {"default": "row", _VERTICAL: "column"},
        "align_items": {"default": "center", _VERTICAL: "stretch"},
        "gap": f"var({_GAP})",
    },
}

TOOLBAR_SEPARATOR: ComponentStyles = {
    "base": {
        "flex_shrink": 0,
        "align_self": "stretch",
        "background_color": gray.a[6],
        # Across the toolbar: upright in a toolbar that runs along.
        "width": {"default": "1px", _HORIZONTAL: "auto"},
        "height": {"default": "auto", _HORIZONTAL: "1px"},
        "margin": {
            "default": f"{tokens.space[1]} 2px",
            _HORIZONTAL: f"2px {tokens.space[1]}",
        },
    },
}

TOOLBAR_INPUT: ComponentStyles = {
    "base": unchecked({
        "appearance": "none",
        "box_sizing": "border-box",
        "margin": "0",
        "height": f"var({_HEIGHT})",
        "width": "9rem",
        "padding_top": "0",
        "padding_bottom": "0",
        "padding_left": tokens.space[2],
        "padding_right": tokens.space[2],
        "border_width": "0",
        "border_style": "none",
        "border_radius": tokens.radius[2],
        "font_family": "inherit",
        "font_size": tokens.font_size[2],
        "line_height": tokens.line_height[2],
        "letter_spacing": tokens.letter_spacing[2],
        "color": {"default": gray[12], _DISABLED: gray.a[11]},
        "background_color": {"default": tokens.color.surface, _DISABLED: gray.a[2]},
        "box_shadow": f"inset 0 0 0 1px {gray.a[7]}",
        "cursor": {"default": "text", _DISABLED: tokens.cursor.disabled},
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {_FOCUS: "2px"},
        "outline_color": {_FOCUS: tokens.focus[8]},
        "outline_offset": {_FOCUS: "-1px"},
        "_placeholder": {"color": gray.a[10], "opacity": 1},
    }),
}
