"""The look of a waterfall: spans as bars on one time axis, in rows like a table's."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.tokens import Step9

accent, gray = tokens.accent, tokens.gray

_POINTER = "@media (hover: hover)"
_MOTION = "@media (prefers-reduced-motion: no-preference)"
_FOCUS = ":focus-visible"
_SELECTED = "[data-selected]"
_OUTSIDE = "[data-outside]"

# What the root hands its rows and cells, as a table's root does.
_PADDING_X = "--waterfall-cell-padding-x"
_PADDING_Y = "--waterfall-cell-padding-y"
_HEIGHT = "--waterfall-row-height"
_BAR_INSET = "--waterfall-bar-inset"
_INDENT = "--waterfall-indent"
_HEADER_BACKGROUND = "--rx-waterfall-header-background"
# What a bar hands the bar it draws: its fill, deeper while its span is selected.
_BAR_FILL = "--rx-waterfall-bar-fill"

_LINE = f"inset 0 -1px {gray.a[5]}"


def _size(step: Step9, padding_x: str, padding_y: str, height: str, inset: str) -> Any:
    """Make the styles of a waterfall of one size.

    Args:
        step: The step of the type scale.
        padding_x: The room beside the text of a cell.
        padding_y: The room above and below it.
        height: The least height of a row.
        inset: The room above and below a bar.

    Returns:
        The styles.
    """
    return unchecked({
        "font_size": tokens.font_size[step],
        "line_height": tokens.line_height[step],
        "letter_spacing": tokens.letter_spacing[step],
        _PADDING_X: padding_x,
        _PADDING_Y: padding_y,
        _HEIGHT: height,
        _BAR_INSET: inset,
        _INDENT: tokens.space[4],
    })


WATERFALL: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "grid",
        # The name, then the bars; a waterfall with more columns sets its own.
        "grid_template_columns": "minmax(max-content, 12rem) minmax(8rem, 1fr)",
        "position": "relative",
        "overflow": "hidden",
        "font_family": tokens.default.font_family,
        "color": gray[12],
    }),
    "variants": {
        "size": {
            "1": _size(1, tokens.space[2], tokens.space[1], "28px", "6px"),
            "2": _size(2, tokens.space[3], tokens.space[2], "36px", "9px"),
            "3": _size(3, tokens.space[4], tokens.space[2], "44px", "11px"),
        },
        "variant": {
            "ghost": unchecked({}),
            "surface": unchecked({
                "border_width": "1px",
                "border_style": "solid",
                "border_color": f"color-mix(in oklab, {gray.a[5]}, {gray[6]})",
                "border_radius": tokens.radius[4],
                "background_color": tokens.color.panel,
                "background_clip": "padding-box",
                _HEADER_BACKGROUND: gray.a[2],
            }),
        },
    },
    "defaults": {"size": "2", "variant": "ghost"},
}

# A row of the waterfall's grid: it lines its cells up with the columns of
# the waterfall, under a line.
_ROW: dict[str, Any] = {
    "box_sizing": "border-box",
    "display": "grid",
    "grid_column": "1 / -1",
    "grid_template_columns": "subgrid",
    "box_shadow": _LINE,
    "min_height": f"var({_HEIGHT})",
}

_FOCUS_RING: dict[str, Any] = {
    "outline_style": {"default": "none", _FOCUS: "solid"},
    "outline_width": {_FOCUS: "2px"},
    "outline_color": {_FOCUS: tokens.focus[8]},
    "outline_offset": {_FOCUS: "-2px"},
}

WATERFALL_HEADER_ROW: ComponentStyles = {
    "base": unchecked({
        **_ROW,
        "font_weight": tokens.font_weight.bold,
        "background_color": f"var({_HEADER_BACKGROUND}, transparent)",
    }),
}

_CELL: dict[str, Any] = {
    "box_sizing": "border-box",
    "display": "flex",
    "align_items": "center",
    "min_width": "0",
    "padding_top": f"var({_PADDING_Y})",
    "padding_bottom": f"var({_PADDING_Y})",
    "padding_left": f"var({_PADDING_X})",
    "padding_right": f"var({_PADDING_X})",
    **_FOCUS_RING,
}

WATERFALL_COLUMN_HEADER: ComponentStyles = {
    "base": unchecked({**_CELL, "position": "relative"}),
}

WATERFALL_AXIS: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "position": "relative",
        "align_self": "stretch",
        "flex_grow": 1,
        "min_height": "1lh",
        "font_size": tokens.font_size[1],
        "font_weight": tokens.font_weight.regular,
        "font_variant_numeric": "tabular-nums",
        "color": gray.a[11],
    },
}

# A time on the axis, at its place: a line down its left, its time after it.
TICK: dict[str, Any] = {
    "box_sizing": "border-box",
    "position": "absolute",
    "top": "0",
    "bottom": "0",
    "inset_inline_start": "var(--waterfall-tick)",
    "display": "flex",
    "align_items": "center",
    "padding_inline_start": tokens.space[1],
    "border_inline_start_width": "1px",
    "border_inline_start_style": "solid",
    "border_inline_start_color": gray.a[6],
    "white_space": "nowrap",
}

WATERFALL_TICK: ComponentStyles = {
    "base": unchecked({**TICK, "display": {"default": "flex", _OUTSIDE: "none"}}),
}

WATERFALL_MARK: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "position": "absolute",
        "top": "0",
        "bottom": "0",
        "inset_inline_start": "var(--waterfall-mark)",
        "display": {"default": "flex", _OUTSIDE: "none"},
        "align_items": "flex-start",
        "padding_inline_start": tokens.space[1],
        "font_size": tokens.font_size[1],
        "font_weight": tokens.font_weight.medium,
        "color": accent.a[11],
        "white_space": "nowrap",
        "pointer_events": "none",
        "z_index": 1,
        # A line down from the header across every row; the waterfall clips it.
        "_before": {
            "content": "''",
            "position": "absolute",
            "top": "0",
            "inset_inline_start": "-1px",
            "width": "1px",
            "height": "100vh",
            "background_color": accent[9],
        },
    }),
}

WATERFALL_ROW: ComponentStyles = {
    "base": unchecked({
        **_ROW,
        "cursor": "default",
        "background_color": {
            "default": "transparent",
            _POINTER: {":hover": gray.a[2]},
            _SELECTED: accent.a[3],
        },
        **_FOCUS_RING,
    }),
}

WATERFALL_ROW_HEADER: ComponentStyles = {
    "base": unchecked({
        **_CELL,
        "gap": tokens.space[1],
        "white_space": "nowrap",
        # Indented by the depth of its span.
        "padding_left": (
            f"calc(var({_PADDING_X}) + (var(--waterfall-level, 1) - 1) * var({_INDENT}))"
        ),
        "font_weight": {"default": "inherit", _SELECTED: tokens.font_weight.medium},
    }),
}

# What an indicator keeps under every look: the chevron of a span without
# children keeps its room unseen.
INDICATOR_STRUCTURE: ComponentStyles = {
    "base": {"visibility": {"default": "hidden", "[data-branch]": "visible"}},
}

WATERFALL_INDICATOR: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "width": "16px",
        "height": "16px",
        "border_radius": tokens.radius[1],
        "color": gray.a[11],
        "cursor": tokens.cursor.button,
        "visibility": INDICATOR_STRUCTURE["base"]["visibility"],
        "background_color": {
            "default": "transparent",
            _POINTER: {":hover": gray.a[4]},
        },
        "transform": {"default": "none", "[data-expanded]": "rotate(90deg)"},
        "transition_property": "transform",
        "transition_duration": {"default": "0s", _MOTION: "150ms"},
    }),
    "parts": {"icon": {"base": {"width": "9px", "height": "9px"}}},
}

WATERFALL_CELL: ComponentStyles = {
    "base": unchecked({**_CELL, "color": gray.a[11]}),
}

WATERFALL_BAR: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "position": "relative",
        "min_width": "0",
        # As wide as the axis above it, inside the padding of its header.
        "margin_left": f"var({_PADDING_X})",
        "margin_right": f"var({_PADDING_X})",
        **_FOCUS_RING,
        # The span's bar, placed on the axis by what its row says.
        "_before": {
            "content": "''",
            "position": "absolute",
            "top": f"var({_BAR_INSET})",
            "bottom": f"var({_BAR_INSET})",
            "inset_inline_start": "var(--waterfall-start)",
            "width": "max(var(--waterfall-size), 2px)",
            "border_radius": tokens.radius[1],
            "background_color": f"var({_BAR_FILL})",
        },
        _BAR_FILL: {"default": accent[9], _SELECTED: accent[10]},
    }),
}
