"""The look of a file input: a drop zone in a dashed surface, and a list of files."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.styles.typography import ACCENT_SCOPE
from reflex_components_ui.tokens import Step9

accent, gray, focus = tokens.accent, tokens.gray, tokens.focus

# What the file input hands the parts inside it, by its size: an item renders
# in a function UI SDK calls, where no prop of the root reaches it.
_FONT_SIZE = "--rx-file-input-font-size"
_LINE_HEIGHT = "--rx-file-input-line-height"
_LETTER_SPACING = "--rx-file-input-letter-spacing"
_GAP = "--rx-file-input-gap"
_PADDING = "--rx-file-input-padding"
_RADIUS = "--rx-file-input-radius"
_ITEM_HEIGHT = "--rx-file-input-item-height"
ICON_SIZE = "--rx-file-input-icon-size"

# The states UI SDK sets on the drop zone while files are dragged over it.
_DRAGGING = "[data-dragging]"
_ACCEPT = "[data-drag-accept]"
_REJECT = "[data-drag-reject]"
_DISABLED = "[data-disabled]"
_FOCUS = ":focus-visible"

_TEXT: dict[str, Any] = {
    "font_size": f"var({_FONT_SIZE})",
    "line_height": f"var({_LINE_HEIGHT})",
    "letter_spacing": f"var({_LETTER_SPACING})",
}


def _size(
    step: Step9, gap: str, padding: str, radius: str, item: str
) -> dict[str, Any]:
    """Make the custom properties of one size.

    Args:
        step: The step of the type scale.
        gap: The room between the parts.
        padding: The room inside the drop zone.
        radius: The radius of the drop zone.
        item: The height of a row of the list.

    Returns:
        The custom properties the parts read.
    """
    return {
        _FONT_SIZE: tokens.font_size[step],
        _LINE_HEIGHT: tokens.line_height[step],
        _LETTER_SPACING: tokens.letter_spacing[step],
        _GAP: gap,
        _PADDING: padding,
        _RADIUS: f"max({radius}, {tokens.radius.full})",
        _ITEM_HEIGHT: item,
    }


FILE_INPUT: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "flex",
        "flex_direction": "column",
        "gap": f"var({_GAP})",
        "font_family": tokens.default.font_family,
        "font_weight": tokens.font_weight.regular,
        "font_style": "normal",
        "text_align": "start",
        "color": gray[12],
        **_TEXT,
    }),
    "variants": {
        "size": {
            "1": unchecked(
                _size(
                    1,
                    tokens.space[2],
                    tokens.space[4],
                    tokens.radius[3],
                    tokens.space[6],
                )
            ),
            "2": unchecked(
                _size(
                    2,
                    tokens.space[3],
                    tokens.space[5],
                    tokens.radius[4],
                    tokens.space[7],
                )
            ),
            "3": unchecked(
                _size(
                    3,
                    tokens.space[3],
                    tokens.space[6],
                    tokens.radius[5],
                    tokens.space[8],
                )
            ),
        },
        "color_scheme": {"true": unchecked(ACCENT_SCOPE)},
    },
    "defaults": {"size": "2"},
}

# The drop zone: a surface with a dashed edge, which takes the accent while
# files that would be accepted are over it.
FILE_INPUT_DROPZONE: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "flex",
        "flex_direction": "column",
        "align_items": "center",
        "justify_content": "center",
        "gap": f"var({_GAP})",
        "padding": f"var({_PADDING})",
        "border_radius": f"var({_RADIUS})",
        "border_width": "1px",
        "border_style": "dashed",
        "border_color": {
            "default": gray.a[7],
            _DRAGGING: accent[8],
            _ACCEPT: accent[8],
            _REJECT: gray.a[6],
            _DISABLED: gray.a[6],
        },
        "background_color": {
            "default": tokens.color.surface,
            _ACCEPT: accent.a[2],
            _REJECT: gray.a[3],
            _DISABLED: gray.a[2],
        },
        "color": {"default": gray.a[11], _ACCEPT: accent.a[11], _DISABLED: gray.a[8]},
        "cursor": {_REJECT: tokens.cursor.disabled, _DISABLED: tokens.cursor.disabled},
        "text_align": "center",
        "transition_property": "background-color, border-color, color",
        "transition_duration": "120ms",
        ":focus-within": {
            "outline_width": "2px",
            "outline_style": "solid",
            "outline_color": focus[8],
            "outline_offset": "-1px",
        },
    }),
}

# The list of the files: hidden while it holds none.
FILE_INPUT_LIST: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": {"default": "flex", ":empty": "none"},
        "flex_direction": "column",
        "gap": tokens.space[1],
        "margin": "0",
        "padding": "0",
    }),
}

# A row of the list: the arrow keys move between them.
FILE_INPUT_ITEM: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "flex",
        "align_items": "center",
        "gap": tokens.space[2],
        "min_height": f"var({_ITEM_HEIGHT})",
        "padding_left": tokens.space[2],
        "padding_right": tokens.space[1],
        "border_radius": f"max({tokens.radius[2]}, {tokens.radius.full})",
        "color": {"default": gray[12], _DISABLED: gray.a[8]},
        "background_color": gray.a[2],
        "box_shadow": f"inset 0 0 0 1px {gray.a[5]}",
        _FOCUS: {
            "outline_width": "2px",
            "outline_style": "solid",
            "outline_color": focus[8],
            "outline_offset": "-1px",
        },
        **_TEXT,
    }),
}

# The name of a file in the row of the default item, cut short with an
# ellipsis.
FILE_INPUT_NAME: ComponentStyles = {
    "base": {
        "flex_grow": 1,
        "min_width": "0",
        "overflow": "hidden",
        "text_overflow": "ellipsis",
        "white_space": "nowrap",
    },
}

# The size of a file in the row of the default item.
FILE_INPUT_SIZE: ComponentStyles = {
    "base": {"flex_shrink": 0, "color": gray.a[11], "white_space": "nowrap"},
}

# An icon the file input draws: the upload arrow, a file, the cross.
FILE_INPUT_ICON: ComponentStyles = {
    "base": unchecked({
        "flex_shrink": 0,
        "width": f"var({ICON_SIZE}, 15px)",
        "height": f"var({ICON_SIZE}, 15px)",
    }),
}
