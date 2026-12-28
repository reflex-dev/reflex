"""The look of a number input: a text field box around its input and step buttons."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, StyleProps, unchecked
from reflex_components_ui.styles.text_field import (
    _BORDER,
    _HEIGHT,
    _RADIUS,
    _SLOT_COLOR,
    _SLOT_PADDING,
    TEXT_FIELD,
    TEXT_FIELD_INPUT,
)

gray, focus = tokens.gray, tokens.focus

_DISABLED = "[data-disabled]"
# A part of the number input that stands in its box.
_IN_BOX = ":where([data-slot='number-input-group'] > *)"
_POINTER = "@media (hover: hover)"
_HOVER = ":hover:not(:active)"

# How far a button inside the box sits from its edge, by the size of the box.
_INSETS = {"1": "3px", "2": "4px", "3": "5px"}
# The side of the icon of a button, by the size of the box.
ICON_SIZES = {"1": "12px", "2": "15px", "3": "16px"}


def private(table: ComponentStyles) -> ComponentStyles:
    """Read the variants of a table from what the root of a component gives a part.

    Args:
        table: A table that reads ``size`` and ``variant``.

    Returns:
        The same table, reading ``_size`` and ``_variant``.
    """
    names = {"size": "_size", "variant": "_variant"}
    return {
        **table,
        "variants": {
            names.get(prop, prop): values
            for prop, values in table.get("variants", {}).items()
        },
        "defaults": {
            names.get(prop, prop): value
            for prop, value in table.get("defaults", {}).items()
        },
    }


# The size and the variant of a field, which its root hands its parts: they
# change nothing of the root itself.
FIELD_LOOK: dict[str, dict[str, StyleProps]] = {
    "size": {"1": {}, "2": {}, "3": {}},
    "variant": {"classic": {}, "surface": {}, "soft": {}},
}

# A text field box, whose size and variant its root gives it.
FIELD_BOX: ComponentStyles = private(TEXT_FIELD)

# The input inside the box, as the one of a text field.
FIELD_INPUT: ComponentStyles = TEXT_FIELD_INPUT


def _button_size(size: str) -> dict[str, Any]:
    """Make the styles of a button inside a box of one size.

    Args:
        size: The size of the box.

    Returns:
        A square as high as the box less its inset, kept off the edges.
    """
    inset = _INSETS[size]
    side = f"calc(var({_HEIGHT}) - 2 * {inset})"
    return {
        "width": side,
        "height": side,
        "margin_left": f"calc({inset} - var({_BORDER}))",
        "margin_right": f"calc({inset} - var({_BORDER}))",
        "border_radius": f"max(calc(var({_RADIUS}) - {inset}), 0px)",
    }


# What a ghost icon button inside a text field box is, such as a step button
# or the toggle of a password: the color of a slot, a fill under the pointer.
_FIELD_BUTTON_BASE: dict[str, Any] = {
    "box_sizing": "border-box",
    "flex_shrink": 0,
    "align_self": "center",
    "display": "inline-flex",
    "align_items": "center",
    "justify_content": "center",
    "margin_top": "0",
    "margin_bottom": "0",
    "padding": "0",
    "border_width": "0",
    "border_style": "none",
    "appearance": "none",
    "background_color": {
        "default": "transparent",
        _POINTER: {_HOVER: gray.a[3]},
        ":active": gray.a[4],
        _DISABLED: "transparent",
    },
    "color": {"default": f"var({_SLOT_COLOR})", _DISABLED: gray.a[8]},
    "font": "inherit",
    "cursor": {"default": tokens.cursor.button, _DISABLED: tokens.cursor.disabled},
    "user_select": "none",
    "outline_style": {"default": "none", ":focus-visible": "solid"},
    "outline_width": "2px",
    "outline_color": focus[8],
    "outline_offset": "-1px",
    "WebkitTapHighlightColor": "transparent",
}


def field_icon(display: str | None = None) -> ComponentStyles:
    """Make the styles of the icon of a button inside a text field box.

    Args:
        display: The custom property that says whether it shows, for a
            button with an icon for each of its states.

    Returns:
        The styles: a square as large as the box's size calls for.
    """
    base: dict[str, Any] = {"flex_shrink": 0}
    if display is not None:
        base["display"] = f"var({display})"
    return {
        "base": unchecked(base),
        "variants": {
            "_size": {
                size: {"width": side, "height": side}
                for size, side in ICON_SIZES.items()
            },
        },
        "defaults": {"_size": "2"},
    }


def field_button(
    states: dict[str, Any], parts: dict[str, ComponentStyles]
) -> ComponentStyles:
    """Make the styles of a ghost icon button inside a text field box.

    Args:
        states: More of its styles, such as what it hands its icons.
        parts: Its icons.

    Returns:
        The styles.
    """
    return {
        "base": unchecked({**_FIELD_BUTTON_BASE, **states}),
        "variants": {
            "_size": {size: unchecked(_button_size(size)) for size in _INSETS},
        },
        "defaults": {"_size": "2"},
        "parts": parts,
    }


# A step button: its icon is the minus or the plus.
FIELD_BUTTON: ComponentStyles = field_button({}, {"icon": field_icon()})

# The number input: the box and anything beside it, such as a scrub area
# that is its label.
NUMBER_INPUT: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "display": "flex",
        "flex_direction": "column",
        "gap": tokens.space[1],
    },
    # Read by the parts: listed for the values they take.
    "variants": FIELD_LOOK,
}

# What a drag changes the value on.
NUMBER_INPUT_SCRUB_AREA: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "inline-flex",
        "align_items": "center",
        "flex_shrink": 0,
        "align_self": {"default": "flex-start", _IN_BOX: "center"},
        # Inside the box, it is a slot of a text field.
        "padding_left": {_IN_BOX: f"var({_SLOT_PADDING})"},
        "padding_right": {_IN_BOX: f"var({_SLOT_PADDING})"},
        "gap": tokens.space[1],
        "color": {"default": gray.a[11], _DISABLED: gray.a[8]},
        "user_select": "none",
        "touch_action": "none",
        "cursor": {
            "default": "ew-resize",
            "[data-orientation='vertical']": "ns-resize",
            ":is([data-disabled], [data-readonly])": tokens.cursor.disabled,
        },
    }),
    "variants": {
        "_size": {
            "1": unchecked({
                "font_size": tokens.font_size[1],
                "line_height": tokens.line_height[1],
            }),
            "2": unchecked({
                "font_size": tokens.font_size[2],
                "line_height": tokens.line_height[2],
            }),
            "3": unchecked({
                "font_size": tokens.font_size[3],
                "line_height": tokens.line_height[3],
            }),
        },
    },
    "defaults": {"_size": "2"},
}

# The cursor drawn while the pointer is locked to a scrub.
NUMBER_INPUT_SCRUB_AREA_CURSOR: ComponentStyles = {
    "base": {
        "display": "flex",
        "pointer_events": "none",
        "color": gray[12],
        "filter": f"drop-shadow(0 0 1px {tokens.color.background})",
    },
}
