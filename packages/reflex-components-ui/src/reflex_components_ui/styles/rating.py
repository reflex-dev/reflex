"""The look of a rating: a row of stars, filled in the accent color up to the score."""

from __future__ import annotations

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked

accent, gray = tokens.accent, tokens.gray

# What the rating hands its stars: how large they are, and the color of the
# part of a star the score covers.
_SIZE = "--rx-rating-size"
_ACCENT = "--rx-rating-accent"
# What a star hands its two icons, by its own state.
_EMPTY = "--rx-rating-empty-color"
_FILLED = "--rx-rating-filled-color"
# How much of the star the shown score covers, from 0 to 1: set by UI SDK.
_FILL = "--rating-fill"

_DISABLED = "[data-disabled]"
_READ_ONLY = "[data-readonly]"
# The stars up to the score a pointer previews.
_HIGHLIGHTED = "[data-highlighted]"

RATING: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "inline-flex",
        "align_items": "center",
        "vertical_align": "top",
        _ACCENT: accent[9],
    }),
    "variants": {
        "size": {
            "1": unchecked({_SIZE: tokens.space[4]}),
            "2": unchecked({_SIZE: f"calc({tokens.space[4]} * 1.25)"}),
            "3": unchecked({_SIZE: tokens.space[5]}),
        },
        "high_contrast": {"true": unchecked({_ACCENT: accent[12]})},
    },
    "defaults": {"size": "2"},
}

# An icon of a star, which fills the star it is in.
_ICON = {
    "grid_area": "1 / 1",
    "width": "100%",
    "height": "100%",
    "pointer_events": "none",
}

RATING_ITEM: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "content-box",
        "display": "inline-grid",
        "width": f"var({_SIZE}, {tokens.space[4]})",
        "height": f"var({_SIZE}, {tokens.space[4]})",
        "padding": "2px",
        "border_radius": tokens.radius[1],
        "cursor": {
            "default": tokens.cursor.button,
            _READ_ONLY: "default",
            _DISABLED: tokens.cursor.disabled,
        },
        _EMPTY: {
            "default": gray.a[6],
            _HIGHLIGHTED: accent.a[7],
            _DISABLED: gray.a[4],
        },
        _FILLED: {"default": f"var({_ACCENT}, {accent[9]})", _DISABLED: gray.a[8]},
        # The radios UI SDK lays over the star take the keyboard's focus.
        ":has(:focus-visible)": {
            "outline_width": "2px",
            "outline_style": "solid",
            "outline_color": tokens.focus[8],
            "outline_offset": "0",
        },
    }),
    "parts": {
        # The whole star, under the part of it the score covers.
        "star": {"base": unchecked({**_ICON, "color": f"var({_EMPTY})"})},
        # The star again, cut where the score ends: from the start of the
        # line, which is the right in right-to-left text.
        "fill": {
            "base": unchecked({
                **_ICON,
                "color": f"var({_FILLED})",
                "clip_path": {
                    "default": f"inset(0 calc(100% - var({_FILL}, 0) * 100%) 0 0)",
                    ":dir(rtl)": f"inset(0 0 0 calc(100% - var({_FILL}, 0) * 100%))",
                },
            })
        },
    },
}
