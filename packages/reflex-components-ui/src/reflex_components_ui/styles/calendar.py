"""The look of a calendar: a heading between two buttons, over grids of days.

Radix Themes has no calendar. This one is drawn in its language: a day is
a ghost button, the selected one is solid in the accent, and a range is a
soft band between its two ends. The root hands its parts its size and the
colors of a selection as custom properties, so a part a template renders
inside a function looks the same as one written out.
"""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.tokens import Step9

accent, gray, focus = tokens.accent, tokens.gray, tokens.focus

# What the root hands its parts.
CELL = "--rx-calendar-cell-size"
_RADIUS = "--rx-calendar-day-radius"
_GAP = "--rx-calendar-gap"
_WEEKDAY_SIZE = "--rx-calendar-weekday-font-size"
_SELECTED = "--rx-calendar-selected-background"
_SELECTED_HOVER = "--rx-calendar-selected-hover-background"
_SELECTED_COLOR = "--rx-calendar-selected-color"
_BAND = "--rx-calendar-range-background"
_BAND_COLOR = "--rx-calendar-range-color"

_POINTER = "@media (hover: hover)"
_FOCUS = ":focus-visible"
_SELECTED_DAY = "[data-selected]"
_MIDDLE = "[data-range-middle]"
# A day selected alone, or at an end of a range: what the accent fills.
_FILLED = f":is({_SELECTED_DAY}:not({_MIDDLE}))"
_OFF = "[data-disabled]"
# The days of a range being picked, before its end is.
_PREVIEW = f":is([data-preview]:not({_SELECTED_DAY}))"


def _size(
    cell: str, step: Step9, weekday: Step9, radius: str, gap: str
) -> dict[str, Any]:
    """Make the styles of a calendar of one size.

    Args:
        cell: The side of a day.
        step: The step of the type scale of its days and heading.
        weekday: The step of the type scale of the weekdays.
        radius: The radius of the corners of a day.
        gap: The room between the heading and the grids, and between grids.

    Returns:
        The styles.
    """
    return {
        CELL: cell,
        _RADIUS: f"max({radius}, {tokens.radius.full})",
        _GAP: gap,
        _WEEKDAY_SIZE: tokens.font_size[weekday],
        "font_size": tokens.font_size[step],
        "line_height": tokens.line_height[step],
        "letter_spacing": tokens.letter_spacing[step],
    }


def _selection(
    background: str, hover: str, color: str, band_color: str
) -> dict[str, Any]:
    """Make the colors of a selection.

    Args:
        background: The fill of a selected day.
        hover: Its fill under the pointer.
        color: Its text.
        band_color: The text of a day inside a range.

    Returns:
        The custom properties the days read.
    """
    return {
        _SELECTED: background,
        _SELECTED_HOVER: hover,
        _SELECTED_COLOR: color,
        _BAND: accent.a[3],
        _BAND_COLOR: band_color,
    }


SOLID = _selection(accent[9], accent[10], accent.contrast, accent.a[11])
_SOFT = _selection(accent.a[5], accent.a[6], accent.a[12], accent.a[11])

# The rows of a calendar: the heading between Previous and Next, and the
# grids of the months shown, side by side.
LAYOUT_PARTS: dict[str, ComponentStyles] = {
    "header": {
        "base": unchecked({
            "display": "flex",
            "align_items": "center",
            "justify_content": "space-between",
            "gap": tokens.space[2],
        }),
    },
    # The grids of the months shown, side by side.
    "months": {
        "base": unchecked({
            "display": "flex",
            "align_items": "flex-start",
            "gap": f"calc(var({_GAP}) * 2)",
        }),
    },
}

# What a calendar is, whatever its props: a column of its rows.
BASE: dict[str, Any] = {
    "display": "inline-flex",
    "flex_direction": "column",
    "gap": f"var({_GAP})",
    "box_sizing": "border-box",
    "font_family": tokens.default.font_family,
    "font_weight": tokens.font_weight.regular,
    "font_style": "normal",
    "color": gray[12],
    "user_select": "none",
    "WebkitTapHighlightColor": "transparent",
}

# The size of the days, the buttons and the text, by the `size` prop.
SIZES: dict[str, Any] = {
    "1": unchecked(_size(tokens.space[5], 1, 1, tokens.radius[1], tokens.space[2])),
    "2": unchecked(_size(tokens.space[6], 2, 1, tokens.radius[2], tokens.space[3])),
    "3": unchecked(_size(tokens.space[7], 3, 2, tokens.radius[3], tokens.space[4])),
}

# The selection of a high-contrast solid calendar.
SOLID_HIGH_CONTRAST: dict[str, Any] = {
    _SELECTED: accent[12],
    _SELECTED_HOVER: accent[12],
    _SELECTED_COLOR: gray[1],
    _BAND_COLOR: accent[12],
}

CALENDAR: ComponentStyles = {
    "base": unchecked(BASE),
    "variants": {
        "size": SIZES,
        "variant": {"solid": unchecked(SOLID), "soft": unchecked(_SOFT)},
    },
    "defaults": {"size": "2", "variant": "solid"},
    "compound": [
        {
            "props": {"variant": "solid", "high_contrast": "true"},
            "style": unchecked(SOLID_HIGH_CONTRAST),
        },
        {
            "props": {"variant": "soft", "high_contrast": "true"},
            "style": unchecked({_SELECTED_COLOR: accent[12], _BAND_COLOR: accent[12]}),
        },
    ],
    "parts": LAYOUT_PARTS,
}

# The icon of a button inside a calendar or a date picker.
ICON: ComponentStyles = {
    "base": unchecked({
        "flex_shrink": 0,
        "width": f"calc(var({CELL}, {tokens.space[6]}) / 2)",
        "height": f"calc(var({CELL}, {tokens.space[6]}) / 2)",
    }),
}

# Previous and Next: ghost icon buttons, as large as a day.
CALENDAR_STEP: ComponentStyles = {
    "base": unchecked({
        "appearance": "none",
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "box_sizing": "border-box",
        "width": f"var({CELL})",
        "height": f"var({CELL})",
        "margin": "0",
        "padding": "0",
        "border_width": "0",
        "border_style": "none",
        "border_radius": f"var({_RADIUS})",
        "font": "inherit",
        "color": {"default": accent.a[11], _OFF: gray.a[8]},
        "background_color": {
            "default": "transparent",
            _POINTER: {f":hover:not({_OFF})": accent.a[3]},
            f":active:not({_OFF})": accent.a[4],
        },
        "cursor": {"default": tokens.cursor.button, _OFF: tokens.cursor.disabled},
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {"default": "medium", _FOCUS: "2px"},
        "outline_color": {"default": "currentcolor", _FOCUS: focus[8]},
        "outline_offset": {"default": "0", _FOCUS: "-1px"},
    }),
    "parts": {"icon": ICON},
}

CALENDAR_HEADING: ComponentStyles = {
    "base": unchecked({
        "flex_grow": 1,
        "margin": "0",
        "font_size": "inherit",
        "line_height": "inherit",
        "letter_spacing": "inherit",
        "font_weight": tokens.font_weight.medium,
        "text_align": "center",
        "white_space": "nowrap",
    }),
}

# The native selects of the month and the year, in the look of a small
# surface select.
CALENDAR_SELECT: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "height": f"var({CELL})",
        "margin": "0",
        "padding_top": "0",
        "padding_bottom": "0",
        "padding_left": tokens.space[2],
        "padding_right": tokens.space[1],
        "border_width": "0",
        "border_style": "none",
        "border_radius": f"var({_RADIUS})",
        "font": "inherit",
        "color": {"default": gray[12], ":disabled": gray.a[11]},
        "background_color": {"default": tokens.color.surface, ":disabled": gray.a[2]},
        "box_shadow": {
            "default": f"inset 0 0 0 1px {gray.a[7]}",
            _POINTER: {":hover:not(:disabled)": f"inset 0 0 0 1px {gray.a[8]}"},
        },
        "cursor": {
            "default": tokens.cursor.button,
            ":disabled": tokens.cursor.disabled,
        },
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {"default": "medium", _FOCUS: "2px"},
        "outline_color": {"default": "currentcolor", _FOCUS: focus[8]},
        "outline_offset": {"default": "0", _FOCUS: "-1px"},
    }),
}

# A month: a table whose cells touch, so a range is one band.
CALENDAR_GRID: ComponentStyles = {
    "base": unchecked({
        "border_collapse": "separate",
        "border_spacing": "0",
        "margin": "0",
        "opacity": {"default": 1, _OFF: 0.6},
    }),
}

CALENDAR_WEEKDAY: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "width": f"var({CELL})",
        "height": f"var({CELL})",
        "padding": "0",
        "text_align": "center",
        "vertical_align": "middle",
        "font_size": f"var({_WEEKDAY_SIZE})",
        "font_weight": tokens.font_weight.regular,
        "color": gray.a[11],
    }),
}

# A day: a ghost button, filled while selected, banded inside a range.
CALENDAR_DAY: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "width": f"var({CELL})",
        "height": f"var({CELL})",
        "padding": "0",
        "text_align": "center",
        "vertical_align": "middle",
        "font_variant_numeric": "tabular-nums",
        "border_radius": {
            "default": f"var({_RADIUS})",
            f":is({_MIDDLE}, {_PREVIEW})": "0",
        },
        "border_top_right_radius": {
            ":is([data-range-start]:not([data-range-end]))": "0",
        },
        "border_bottom_right_radius": {
            ":is([data-range-start]:not([data-range-end]))": "0",
        },
        "border_top_left_radius": {
            ":is([data-range-end]:not([data-range-start]))": "0",
        },
        "border_bottom_left_radius": {
            ":is([data-range-end]:not([data-range-start]))": "0",
        },
        "color": {
            "default": gray[12],
            # A selected day is the selection's colors, today or not.
            f":is([data-outside]:not({_SELECTED_DAY}))": gray.a[10],
            f":is([data-today]:not({_SELECTED_DAY}))": accent.a[11],
            _OFF: gray.a[8],
            f":is({_MIDDLE}, {_PREVIEW})": f"var({_BAND_COLOR})",
            _FILLED: f"var({_SELECTED_COLOR})",
        },
        "font_weight": {
            "default": tokens.font_weight.regular,
            "[data-today]": tokens.font_weight.bold,
        },
        "text_decoration_line": {
            "default": "none",
            "[data-unavailable]": "line-through",
        },
        "background_color": {
            "default": "transparent",
            _POINTER: {
                f":hover:not({_OFF}, {_SELECTED_DAY}, {_PREVIEW})": accent.a[3],
                f":hover{_FILLED}:not({_OFF})": f"var({_SELECTED_HOVER})",
            },
            f":is({_MIDDLE}, {_PREVIEW})": f"var({_BAND})",
            _FILLED: f"var({_SELECTED})",
        },
        "box_shadow": {
            "default": "none",
            f":is([data-today]:not({_SELECTED_DAY}))": f"inset 0 0 0 1px {accent.a[7]}",
        },
        "cursor": {"default": tokens.cursor.button, _OFF: tokens.cursor.disabled},
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {"default": "medium", _FOCUS: "2px"},
        "outline_color": {"default": "currentcolor", _FOCUS: focus[8]},
        "outline_offset": {"default": "0", _FOCUS: "-2px"},
    }),
}
