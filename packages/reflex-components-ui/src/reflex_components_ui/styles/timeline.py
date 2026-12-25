"""The look of a timeline: dated events along a line, each with a marker."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.tokens import Step9

accent, gray = tokens.accent, tokens.gray

_FOCUS = ":focus-visible"
_HORIZONTAL = "[data-orientation='horizontal']"
_COMPLETE = "[data-complete]"
_CURRENT = "[data-current]"

# What the root hands its parts: the size of a marker, the room between two
# events and the text of each part.
_MARKER = "--timeline-marker-size"
_GAP = "--timeline-gap"
_TITLE_SIZE = "--timeline-title-font-size"
_TITLE_LINE = "--timeline-title-line-height"
_TEXT_SIZE = "--timeline-text-font-size"
_TEXT_LINE = "--timeline-text-line-height"

# What the root hands a marker by its variant: its fill, its edge and the
# color of what it holds, for an event in each state.
_FILL = "--rx-timeline-marker-fill"
_EDGE = "--rx-timeline-marker-edge"
_INK = "--rx-timeline-marker-ink"
_DONE_FILL = "--rx-timeline-marker-done-fill"
_DONE_EDGE = "--rx-timeline-marker-done-edge"
_DONE_INK = "--rx-timeline-marker-done-ink"
_NOW_FILL = "--rx-timeline-marker-now-fill"
_NOW_EDGE = "--rx-timeline-marker-now-edge"
_NOW_INK = "--rx-timeline-marker-now-ink"

# What an item hands its connector: none after the last event.
_CONNECTOR = "--rx-timeline-connector"


def _size(marker: str, gap: str, title: Step9, text: Step9) -> Any:
    """Make the styles of a timeline of one size.

    Args:
        marker: The width and height of a marker.
        gap: The room between two events.
        title: The step of the type scale of a title.
        text: The step of the type scale of a time and a description.

    Returns:
        The styles.
    """
    return unchecked({
        _MARKER: marker,
        _GAP: gap,
        _TITLE_SIZE: tokens.font_size[title],
        _TITLE_LINE: tokens.line_height[title],
        _TEXT_SIZE: tokens.font_size[text],
        _TEXT_LINE: tokens.line_height[text],
    })


def _variant(
    fill: str,
    edge: str,
    ink: str,
    done: tuple[str, str, str],
    now: tuple[str, str, str],
) -> Any:
    """Make the colors of the markers of one variant.

    Args:
        fill: The fill of a marker of an upcoming event, or of one without a status.
        edge: Its edge.
        ink: The color of what it holds.
        done: The fill, the edge and the ink of a complete event.
        now: The same of the current event.

    Returns:
        The styles.
    """
    return unchecked({
        _FILL: fill,
        _EDGE: edge,
        _INK: ink,
        _DONE_FILL: done[0],
        _DONE_EDGE: done[1],
        _DONE_INK: done[2],
        _NOW_FILL: now[0],
        _NOW_EDGE: now[1],
        _NOW_INK: now[2],
    })


TIMELINE: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": {"default": "flex", _HORIZONTAL: "grid"},
        "flex_direction": "column",
        "grid_auto_flow": "column",
        "grid_auto_columns": "minmax(0, 1fr)",
        "margin": "0",
        "padding": "0",
        "font_family": tokens.default.font_family,
        "color": gray[12],
    }),
    "variants": {
        "size": {
            "1": _size("12px", tokens.space[3], 1, 1),
            "2": _size("16px", tokens.space[4], 2, 1),
            "3": _size("20px", tokens.space[5], 3, 2),
        },
        "variant": {
            "solid": _variant(
                tokens.color.background,
                gray.a[7],
                gray.a[11],
                (accent[9], accent[9], accent.contrast),
                (tokens.color.background, accent[9], accent[11]),
            ),
            "soft": _variant(
                gray.a[3],
                "transparent",
                gray.a[11],
                (accent.a[5], "transparent", accent.a[11]),
                (accent.a[3], accent.a[8], accent.a[11]),
            ),
            "outline": _variant(
                "transparent",
                gray.a[7],
                gray.a[11],
                ("transparent", accent.a[8], accent.a[11]),
                ("transparent", accent[9], accent[11]),
            ),
        },
    },
    "defaults": {"size": "2", "variant": "solid"},
}

TIMELINE_ITEM: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "position": "relative",
        "display": "grid",
        "grid_template_columns": {
            "default": f"var({_MARKER}) minmax(0, 1fr)",
            _HORIZONTAL: "minmax(0, 1fr)",
        },
        "align_content": "start",
        "column_gap": tokens.space[3],
        "row_gap": {"default": "0", _HORIZONTAL: tokens.space[1]},
        "padding_bottom": {"default": f"var({_GAP})", _HORIZONTAL: "0"},
        "padding_right": {_HORIZONTAL: f"var({_GAP})"},
        "border_radius": tokens.radius[2],
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {_FOCUS: "2px"},
        "outline_color": {_FOCUS: tokens.focus[8]},
        "outline_offset": {_FOCUS: "2px"},
        _CONNECTOR: {
            "default": "block",
            "[data-last]": "none",
            ":last-child": "none",
        },
    }),
}

_STATE_COLORS: dict[str, Any] = {
    "background_color": {
        "default": f"var({_FILL})",
        _COMPLETE: f"var({_DONE_FILL})",
        _CURRENT: f"var({_NOW_FILL})",
    },
    "border_color": {
        "default": f"var({_EDGE})",
        _COMPLETE: f"var({_DONE_EDGE})",
        _CURRENT: f"var({_NOW_EDGE})",
    },
    "color": {
        "default": f"var({_INK})",
        _COMPLETE: f"var({_DONE_INK})",
        _CURRENT: f"var({_NOW_INK})",
    },
}

TIMELINE_MARKER: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "grid_column": "1",
        "grid_row": {"default": "1 / span 3", _HORIZONTAL: "1"},
        "display": "flex",
        "align_items": "center",
        "justify_content": "center",
        "width": f"var({_MARKER})",
        "height": f"var({_MARKER})",
        # Level with the first line of the title beside it.
        "margin_top": {
            "default": f"calc((var({_TITLE_LINE}) - var({_MARKER})) / 2)",
            _HORIZONTAL: "0",
        },
        "border_width": "2px",
        "border_style": "solid",
        "border_radius": "9999px",
        "font_size": f"calc(var({_MARKER}) * 0.6)",
        "line_height": "1",
        "position": "relative",
        "z_index": 1,
        **_STATE_COLORS,
        # The current event is ringed in the accent color.
        "box_shadow": {"default": "none", _CURRENT: f"0 0 0 3px {accent.a[4]}"},
    }),
}

TIMELINE_CONNECTOR: ComponentStyles = {
    "base": unchecked({
        "display": f"var({_CONNECTOR})",
        "position": "absolute",
        "box_sizing": "border-box",
        "background_color": {"default": gray.a[6], _COMPLETE: accent[9]},
        # Down from below the marker to above the next one, or across to the
        # next one in a row.
        "top": {
            "default": f"calc(var({_MARKER}) + {tokens.space[1]})",
            _HORIZONTAL: f"calc(var({_MARKER}) / 2 - 1px)",
        },
        "bottom": {"default": tokens.space[1], _HORIZONTAL: "auto"},
        "inset_inline_start": {
            "default": f"calc(var({_MARKER}) / 2 - 1px)",
            _HORIZONTAL: f"calc(var({_MARKER}) + {tokens.space[1]})",
        },
        "inset_inline_end": {"default": "auto", _HORIZONTAL: tokens.space[1]},
        "width": {"default": "2px", _HORIZONTAL: "auto"},
        "height": {"default": "auto", _HORIZONTAL: "2px"},
        "border_radius": "9999px",
    }),
}


def _text(size: str, line: str) -> dict[str, Any]:
    """Make the styles of a text part, beside the marker or below it in a row.

    Args:
        size: The custom property of the font size.
        line: The custom property of the line height.

    Returns:
        The styles.
    """
    return unchecked({
        "box_sizing": "border-box",
        "grid_column": {"default": "2", _HORIZONTAL: "1"},
        "margin": "0",
        "font_size": f"var({size})",
        "line_height": f"var({line})",
    })


TIMELINE_TITLE: ComponentStyles = {
    "base": unchecked({
        **_text(_TITLE_SIZE, _TITLE_LINE),
        "font_weight": tokens.font_weight.medium,
        "color": gray[12],
    }),
}

TIMELINE_TIME: ComponentStyles = {
    "base": unchecked({
        **_text(_TEXT_SIZE, _TEXT_LINE),
        "display": "block",
        "color": gray.a[11],
        "font_variant_numeric": "tabular-nums",
    }),
}

TIMELINE_DESCRIPTION: ComponentStyles = {
    "base": unchecked({
        **_text(_TEXT_SIZE, _TEXT_LINE),
        "margin_top": tokens.space[1],
        "color": gray.a[11],
    }),
}
