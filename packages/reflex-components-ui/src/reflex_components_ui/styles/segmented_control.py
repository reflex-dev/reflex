"""The look of a segmented control: a row of items and what marks the chosen one."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.tokens import Step9

gray, focus = tokens.gray, tokens.focus

_RADIUS = "--segmented-control-border-radius"
_DURATION = "100ms"
_FADE = "80ms"

# What the control hands its items and its indicator, which a class on
# either cannot ask of the other: how many items there are and which one is
# chosen, and the size of the labels.
COUNT = "--rx-segmented-count"
INDEX = "--rx-segmented-index"
# The index of the chosen item of a control whose items are not counted
# while compiling, from its value.
INDEX_OF_VALUE = "--rx-segmented-index-of-value"
_SHOWN = "--rx-segmented-indicator"
_FONT_SIZE = "--rx-segmented-font-size"
_LETTER_SPACING = "--rx-segmented-letter-spacing"
_PADDING = "--rx-segmented-padding"
_GAP = "--rx-segmented-gap"
_SEPARATOR_DURATION = "--rx-segmented-separator-duration"
# What an item hands the elements inside it: whether it is chosen.
_ACTIVE = "--rx-segmented-active-opacity"
_INACTIVE = "--rx-segmented-inactive-opacity"
_ACTIVE_EASING = "--rx-segmented-active-easing"
_INACTIVE_EASING = "--rx-segmented-inactive-easing"
_HOVER = "--rx-segmented-hover"
# How the one text of an item is written, chosen or not.
_WEIGHT = "--rx-segmented-text-weight"
_TEXT_LETTERS = "--rx-segmented-text-letter-spacing"
_TEXT_WORDS = "--rx-segmented-text-word-spacing"

# The state of an item, which its radio button has.
_ON = ":has(> :checked)"
_FOCUSED = ":has(> :focus-visible)"

# How many items the table places the indicator for. A control with more
# literal items is given the further conditions as its own style.
PLACED = 10


def chosen(position: int) -> str:
    """Make the condition of a control whose chosen item is at a position.

    Args:
        position: The position of the item among the children, from 1.

    Returns:
        The condition.
    """
    return f":has(> label:nth-of-type({position}) > :checked)"


def _size(
    radius: str, height: str, step: Step9, padding: str, gap: str
) -> dict[str, Any]:
    """Make the styles of one size.

    Args:
        radius: The radius of the corners.
        height: The height of the control.
        step: The step of the type scale.
        padding: The room beside the text of an item.
        gap: The gap between what an item holds.

    Returns:
        The styles.
    """
    return {
        _RADIUS: f"max({radius}, {tokens.radius.full})",
        "height": height,
        _FONT_SIZE: tokens.font_size[step],
        _LETTER_SPACING: tokens.letter_spacing[step],
        _PADDING: padding,
        _GAP: gap,
    }


SEGMENTED_CONTROL: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "inline-grid",
        "vertical_align": "top",
        "grid_auto_flow": "column",
        # The items share the width of the control, down to nothing: a
        # narrow container ellipsizes their text.
        "grid_auto_columns": "minmax(0, 1fr)",
        "align_items": "stretch",
        "color": gray[12],
        "background_color": tokens.color.surface,
        "background_image": f"linear-gradient({gray.a[3]}, {gray.a[3]})",
        "position": "relative",
        "font_family": tokens.default.font_family,
        "font_style": "normal",
        "text_align": "center",
        # A stacking context: the indicator is behind the items, inside it.
        "isolation": "isolate",
        "border_radius": f"var({_RADIUS})",
        _SHOWN: {"default": "none", ":has(> label > :checked)": "block"},
        INDEX: {
            "default": f"var({INDEX_OF_VALUE}, 0)",
            **{chosen(position): position - 1 for position in range(1, PLACED + 1)},
        },
        # A separator hidden by the ring of the focus does not fade.
        _SEPARATOR_DURATION: {"default": _FADE, ":has(:focus-visible)": "0ms"},
    }),
    "variants": {
        "size": {
            "1": unchecked(
                _size(
                    tokens.radius[2],
                    tokens.space[5],
                    1,
                    tokens.space[3],
                    tokens.space[1],
                )
            ),
            "2": unchecked(
                _size(
                    tokens.radius[2],
                    tokens.space[6],
                    2,
                    tokens.space[4],
                    tokens.space[2],
                )
            ),
            "3": unchecked(
                _size(
                    tokens.radius[3],
                    tokens.space[7],
                    3,
                    tokens.space[4],
                    tokens.space[3],
                )
            ),
        },
    },
    "defaults": {"size": "2", "variant": "surface"},
    "parts": {
        # What marks the chosen item: as wide as one, and moved to it.
        "indicator": {
            "base": unchecked({
                "display": f"var({_SHOWN})",
                "position": "absolute",
                "z_index": -1,
                "top": "0",
                "left": "0",
                "height": "100%",
                "width": f"calc(100% / var({COUNT}))",
                "transform": f"translateX(calc(var({INDEX}) * 100%))",
                "pointer_events": "none",
                "transition_property": "transform",
                "transition_timing_function": "cubic-bezier(0.445, 0.05, 0.55, 0.95)",
                "transition_duration": _DURATION,
                "_before": {
                    "inset": "1px",
                    "position": "absolute",
                    "border_radius": f"max(0.5px, calc(var({_RADIUS}) - 1px))",
                    "background_color": (
                        f"light-dark({tokens.color.background}, {gray.a[3]})"
                    ),
                    "content": "''",
                },
            }),
            "variants": {
                "variant": {
                    "surface": {"_before": {"box_shadow": f"0 0 0 1px {gray.a[4]}"}},
                    "classic": {"_before": {"box_shadow": tokens.shadow[2]}},
                },
            },
            "defaults": {"variant": "surface"},
        },
    },
}

# The label of an item: what it shows, between its paddings.
_LABEL: dict[str, Any] = {
    "box_sizing": "border-box",
    "display": "flex",
    "flex_grow": 1,
    "min_width": "0",
    "align_items": "center",
    "justify_content": "center",
    "border_radius": "inherit",
    "font_size": f"var({_FONT_SIZE})",
    "letter_spacing": f"var({_LETTER_SPACING})",
    "padding_left": f"var({_PADDING})",
    "padding_right": f"var({_PADDING})",
    "gap": f"var({_GAP})",
    "background_color": f"var({_HOVER}, transparent)",
}

# An item: a label around its radio button, which covers it.
SEGMENTED_CONTROL_ITEM: ComponentStyles = {
    "base": unchecked({
        "position": "relative",
        "min_width": "0",
        "display": "flex",
        "align_items": "stretch",
        "user_select": "none",
        # As the button an item of Radix Themes is has none.
        "border_style": "none",
        "outline_style": {"default": "none", _FOCUSED: "solid"},
        "cursor": tokens.cursor.button,
        "WebkitTapHighlightColor": "transparent",
        # The items are the labels of the control.
        "border_top_left_radius": {":first-of-type": "inherit", _FOCUSED: "inherit"},
        "border_bottom_left_radius": {
            ":first-of-type": "inherit",
            _FOCUSED: "inherit",
        },
        "border_top_right_radius": {":last-of-type": "inherit", _FOCUSED: "inherit"},
        "border_bottom_right_radius": {
            ":last-of-type": "inherit",
            _FOCUSED: "inherit",
        },
        "outline_width": {_FOCUSED: "2px"},
        "outline_color": {_FOCUSED: focus[8]},
        "outline_offset": {_FOCUSED: "-1px"},
        _ACTIVE: {"default": 0, _ON: 1},
        _INACTIVE: {"default": 1, _ON: 0},
        _ACTIVE_EASING: {"default": "ease-in", _ON: "ease-out"},
        _INACTIVE_EASING: {"default": "ease-out", _ON: "ease-in"},
        _WEIGHT: {
            "default": tokens.font_weight.regular,
            _ON: tokens.font_weight.medium,
        },
        _TEXT_LETTERS: {
            "default": tokens.tab.inactive_letter_spacing,
            _ON: tokens.tab.active_letter_spacing,
        },
        _TEXT_WORDS: {
            "default": tokens.tab.inactive_word_spacing,
            _ON: tokens.tab.active_word_spacing,
        },
        _HOVER: {
            "@media (hover: hover)": {f":hover:not({_ON})": gray.a[2]},
        },
    }),
    "parts": {
        # The line between two items, behind the indicator. A rule of
        # base.css hides it beside the chosen item.
        "separator": {
            "base": unchecked({
                "z_index": -1,
                "margin_top": "3px",
                "margin_bottom": "3px",
                "margin_left": "-0.5px",
                "margin_right": "-0.5px",
                "width": "1px",
                "background_color": gray.a[4],
                "opacity": "var(--rx-segmented-separator-opacity, 1)",
                "transition_property": "opacity",
                "transition_duration": f"var({_SEPARATOR_DURATION})",
                "transition_timing_function": (
                    "var(--rx-segmented-separator-easing, ease-out)"
                ),
            }),
        },
        "label": {"base": unchecked(_LABEL)},
        # The label of an item that shows text alone, which it writes once.
        # A copy of its `data-text` that is neither seen nor read out, in the
        # same cell of a grid, gives the item the width of the medium text,
        # chosen or not, as the medium text gives the item of Radix Themes
        # its width; the copy is cut, so that a narrow item shrinks.
        "text_label": {
            "base": unchecked({
                **_LABEL,
                "display": "grid",
                "grid_auto_columns": "minmax(0, auto)",
                "justify_content": "center",
                "_after": {
                    "content": "attr(data-text)",
                    "grid_area": "1 / 1",
                    "overflow": "hidden",
                    "visibility": "hidden",
                    "white_space": "nowrap",
                    "user_select": "none",
                    "font_weight": tokens.font_weight.medium,
                    "letter_spacing": tokens.tab.active_letter_spacing,
                    "word_spacing": tokens.tab.active_word_spacing,
                },
            }),
        },
        # The text, medium while chosen. It is as wide as the copy, and the
        # room beside it, so that the regular text, which may be wider, is
        # not cut where the item has room; a narrow item ellipsizes it.
        "text": {
            "base": unchecked({
                "grid_area": "1 / 1",
                "width": "0",
                "min_width": f"calc(100% + 2 * var({_PADDING}))",
                "margin_left": f"calc(-1 * var({_PADDING}))",
                "margin_right": f"calc(-1 * var({_PADDING}))",
                "overflow": "hidden",
                "text_overflow": "ellipsis",
                "white_space": "nowrap",
                "text_align": "center",
                "font_weight": f"var({_WEIGHT})",
                "letter_spacing": f"var({_TEXT_LETTERS})",
                "word_spacing": f"var({_TEXT_WORDS})",
            }),
        },
        # The text of an item that holds more than text twice, medium and
        # regular: the chosen item shows the first, and both take the room of
        # the wider.
        "active": {
            "base": unchecked({
                "transition_property": "opacity",
                "transition_duration": _FADE,
                "transition_timing_function": f"var({_ACTIVE_EASING})",
                "font_weight": tokens.font_weight.medium,
                "letter_spacing": tokens.tab.active_letter_spacing,
                "word_spacing": tokens.tab.active_word_spacing,
                "opacity": f"var({_ACTIVE})",
            }),
        },
        "inactive": {
            "base": unchecked({
                "position": "absolute",
                "transition_property": "opacity",
                "transition_duration": _FADE,
                "transition_timing_function": f"var({_INACTIVE_EASING})",
                "font_weight": tokens.font_weight.regular,
                "letter_spacing": tokens.tab.inactive_letter_spacing,
                "word_spacing": tokens.tab.inactive_word_spacing,
                "opacity": f"var({_INACTIVE})",
            }),
        },
    },
}

# The radio button of an item: not seen, over the whole item, so a press
# anywhere on the item is a press on it, as on a native radio button.
SEGMENTED_CONTROL_INPUT: ComponentStyles = {
    "base": {
        "appearance": "none",
        "position": "absolute",
        "inset": "0",
        "margin": "0",
        "opacity": 0,
        "z_index": 1,
        "cursor": "inherit",
    },
}
