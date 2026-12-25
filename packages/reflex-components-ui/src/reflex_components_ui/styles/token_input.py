"""The look of a token input: a text area box, with tokens as small soft badges."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.tokens import Step9

accent, gray, focus = tokens.accent, tokens.gray, tokens.focus

_BORDER = "--rx-token-input-border-width"
# What the editor hands the tokens inside it, by its size: a token renders in a
# function UI SDK calls, where no prop of the editor reaches it.
_TOKEN_HEIGHT = "--rx-token-input-token-height"
_TOKEN_PADDING = "--rx-token-input-token-padding"
_TOKEN_RADIUS = "--rx-token-input-token-radius"
_TOKEN_FONT_SIZE = "--rx-token-input-token-font-size"

# The states UI SDK sets on the editor and on each token.
_EMPTY = "[data-empty]"
_DISABLED = "[data-disabled]"
_READ_ONLY = "[data-readonly]"
_OFF = ":is([data-disabled], [data-readonly])"
_FOCUSED = ":focus"
_SELECTED = "[data-selected]"
_PENDING = "[data-pending]"
_UNRESOLVED = "[data-unresolved]"


def _size(y: str, x: str, step: Step9, height: str, radius: str) -> dict[str, Any]:
    """Make the styles of the editor of one size.

    Args:
        y: The room above and below the text.
        x: The room beside it.
        step: The step of the type scale.
        height: The least height of the box.
        radius: The radius of its corners.

    Returns:
        The styles, and the custom properties the tokens read.
    """
    token_step = 1 if step == 1 else step - 1
    return {
        "padding": f"calc({y} - var({_BORDER})) calc({x} - var({_BORDER}))",
        "min_height": height,
        "border_radius": f"max({radius}, {tokens.radius.full})",
        "font_size": tokens.font_size[step],
        "line_height": tokens.line_height[step],
        "letter_spacing": tokens.letter_spacing[step],
        _TOKEN_HEIGHT: f"calc({tokens.line_height[step]} - 2px)",
        _TOKEN_PADDING: tokens.space[1],
        _TOKEN_RADIUS: f"max({tokens.radius[1]}, {tokens.radius.full})",
        _TOKEN_FONT_SIZE: tokens.font_size[token_step],
    }


def _ring(color: str) -> dict[str, Any]:
    """Make the ring of a focused editor.

    Args:
        color: The color of the ring around an editor that takes text.

    Returns:
        The outline, gray while the editor takes no text.
    """
    return {
        "outline_color": {
            f"{_FOCUSED}:not({_OFF})": color,
            f"{_FOCUSED}{_OFF}": gray[8],
        },
    }


_PLACEHOLDER = "attr(aria-placeholder)"

TOKEN_INPUT_EDITOR: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "block",
        "width": "100%",
        "font_family": tokens.default.font_family,
        "font_weight": tokens.font_weight.regular,
        "font_style": "normal",
        "text_align": "start",
        "white_space": "pre-wrap",
        "overflow_wrap": "anywhere",
        "cursor": {"default": "text", _DISABLED: tokens.cursor.disabled},
        _FOCUSED: {
            "outline_width": "2px",
            "outline_style": "solid",
            "outline_offset": "-1px",
        },
        "_before": {
            _EMPTY: {
                "content": _PLACEHOLDER,
                "pointer_events": "none",
                "user_select": "none",
                "float": "left",
                "height": "0",
            },
        },
    }),
    "variants": {
        "size": {
            "1": unchecked(
                _size(
                    tokens.space[1],
                    f"{tokens.space[1]} * 1.5",
                    1,
                    tokens.space[8],
                    tokens.radius[2],
                )
            ),
            "2": unchecked(
                _size(
                    f"{tokens.space[1]} * 1.5",
                    tokens.space[2],
                    2,
                    tokens.space[9],
                    tokens.radius[2],
                )
            ),
            "3": unchecked(
                _size(tokens.space[2], tokens.space[3], 3, "80px", tokens.radius[3])
            ),
        },
        "variant": {
            "surface": unchecked({
                _BORDER: "1px",
                "background_color": {
                    "default": tokens.color.surface,
                    _DISABLED: gray.a[2],
                },
                "box_shadow": {
                    "default": f"inset 0 0 0 1px {gray.a[7]}",
                    _OFF: f"inset 0 0 0 1px {gray.a[6]}",
                },
                "color": {"default": gray[12], _OFF: gray.a[11]},
                "_before": {_EMPTY: {"color": gray.a[10]}},
                **_ring(focus[8]),
            }),
            "classic": unchecked({
                _BORDER: "1px",
                "background_color": {
                    "default": tokens.color.surface,
                    _DISABLED: gray.a[2],
                },
                "box_shadow": tokens.shadow[1],
                "color": {"default": gray[12], _OFF: gray.a[11]},
                "_before": {_EMPTY: {"color": gray.a[10]}},
                **_ring(focus[8]),
            }),
            "soft": unchecked({
                _BORDER: "0px",
                "background_color": {"default": accent.a[3], _DISABLED: gray.a[3]},
                "color": {"default": accent[12], _OFF: gray.a[11]},
                "_before": {_EMPTY: {"color": accent[12], "opacity": 0.6}},
                **_ring(accent[8]),
            }),
        },
    },
    "defaults": {"size": "2", "variant": "surface"},
}

# A token: a small soft badge in the line of text, outlined while selected.
TOKEN_INPUT_TOKEN: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "inline-flex",
        "align_items": "center",
        "gap": "2px",
        "vertical_align": "baseline",
        "height": f"var({_TOKEN_HEIGHT})",
        "padding_left": f"var({_TOKEN_PADDING})",
        "padding_right": f"var({_TOKEN_PADDING})",
        "border_radius": f"var({_TOKEN_RADIUS})",
        "font_size": f"var({_TOKEN_FONT_SIZE})",
        "line_height": "1",
        "font_weight": tokens.font_weight.medium,
        "white_space": "nowrap",
        "color": {"default": accent.a[11], _DISABLED: gray.a[11]},
        "background_color": {
            "default": accent.a[3],
            _SELECTED: accent.a[5],
            _DISABLED: gray.a[3],
        },
        "box_shadow": {
            _SELECTED: f"inset 0 0 0 1px {accent.a[8]}",
            _UNRESOLVED: f"inset 0 0 0 1px {gray.a[8]}",
        },
        "outline_style": {_UNRESOLVED: "dashed"},
        "outline_width": {_UNRESOLVED: "1px"},
        "outline_color": {_UNRESOLVED: accent.a[8]},
        "outline_offset": {_UNRESOLVED: "-1px"},
        "opacity": {_PENDING: 0.6},
    }),
}

# The cross that removes a token.
TOKEN_INPUT_TOKEN_REMOVE: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": {"default": "inline-flex", _OFF: "none"},
        "align_items": "center",
        "justify_content": "center",
        "margin_right": "-2px",
        "border_radius": f"var({_TOKEN_RADIUS})",
        "cursor": "default",
        "opacity": {"default": 0.7, ":hover": 1},
        "background_color": {":hover": accent.a[4]},
    }),
}

# The icon of the cross.
TOKEN_INPUT_ICON: ComponentStyles = {
    "base": {"width": "1em", "height": "1em", "flex_shrink": 0},
}
