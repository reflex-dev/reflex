"""The look of the theme panel: a fixed card of radio buttons beside the page."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked

THEME_PANEL: ComponentStyles = {
    "base": unchecked({
        # A column of rx.ui.flex.
        "box_sizing": "border-box",
        "display": "flex",
        "justify_content": "flex-start",
        "flex_direction": "column",
        "position": "fixed",
        "top": "0",
        "right": "0",
        "margin_right": tokens.space[4],
        "margin_top": tokens.space[4],
        "z_index": 9999,
        "overflow": "hidden",
        "max_height": f"calc(100vh - {tokens.space[4]} - {tokens.space[4]})",
        "border_radius": tokens.radius[4],
        "background_color": tokens.color.panel_solid,
        "transform_origin": "top center",
        "transition_property": "transform, box-shadow",
        "transition_duration": "200ms",
        # The panel is hidden while it is inert, out of the viewport.
        "transition_timing_function": {"default": "ease-out", "[inert]": "ease-in"},
        "transform": {"default": "none", "[inert]": "translateX(105%)"},
        "box_shadow": {"default": tokens.shadow[5], "[inert]": tokens.shadow[2]},
    }),
}

# The key that shows and hides the panel, a button: Radix Themes unsets all
# of the look of the platform under the styles of the key, which keep theirs.
SHORTCUT: Any = unchecked({
    "appearance": "none",
    "margin": "0",
    "border_style": "none",
    "text_align": "start",
    "text_indent": "initial",
    "cursor": tokens.cursor.button,
    "WebkitTapHighlightColor": "transparent",
    "outline_style": "none",
    ":focus-visible": {
        "outline_style": "solid",
        "outline_width": "2px",
        "outline_offset": "2px",
        "outline_color": tokens.accent[9],
    },
})

# A swatch and a card hold a radio button that covers them.
_CHOICE: dict[str, Any] = {"position": "relative"}

_SWATCH: dict[str, Any] = {
    **_CHOICE,
    "width": tokens.space[5],
    "height": tokens.space[5],
    "border_radius": "100%",
}

SWATCH: ComponentStyles = {"base": unchecked(_SWATCH)}

# A swatch of a gray centers what it holds.
GRAY_SWATCH: ComponentStyles = {
    "base": unchecked({
        **_SWATCH,
        "display": "flex",
        "box_sizing": "border-box",
        "align_items": "center",
        "justify_content": "center",
    }),
}

CARD: ComponentStyles = {
    "base": unchecked({
        **_CHOICE,
        "border_radius": tokens.radius[1],
        "box_shadow": f"0 0 0 1px {tokens.gray[7]}",
    }),
}

# The radio button over a swatch or a card: no look of its own but its
# outline, and as large as what it is in, on iOS Safari too.
_INPUT: dict[str, Any] = {
    "appearance": "none",
    "margin": "0",
    "outline_style": "none",
    "outline_width": "2px",
    "position": "absolute",
    "inset": "0",
    "border_radius": "inherit",
    "width": "100%",
    "height": "100%",
}

SWATCH_INPUT: ComponentStyles = {
    "base": unchecked({
        **_INPUT,
        "outline_offset": "2px",
        # The focus outline wins over the one of the checked swatch.
        "outline_style": {
            "default": "none",
            ":checked": "solid",
            ":focus-visible": "solid",
        },
        "outline_color": {
            ":checked:not(:focus-visible)": tokens.gray[12],
            ":focus-visible": tokens.accent[9],
        },
    }),
}

CARD_INPUT: ComponentStyles = {
    "base": unchecked({
        **_INPUT,
        "outline_offset": "-1px",
        "outline_style": {
            "default": "none",
            ":checked": "solid",
            ":focus-visible": "solid",
        },
        "outline_color": {
            ":checked:not(:focus-visible)": tokens.gray[12],
            ":focus-visible": tokens.accent[9],
        },
        "background_color": {":focus-visible": tokens.accent.a[3]},
    }),
}

# An icon of the panel, drawn a pixel or two into the space around it.
GLYPH: ComponentStyles = {
    "variants": {
        "_inset": {"1": {"margin": "0 -1px"}, "2": {"margin": "0 -2px"}},
    },
}

# What only assistive technology reads.
VISUALLY_HIDDEN: ComponentStyles = {
    "base": {
        "position": "absolute",
        "border_width": "0",
        "width": "1px",
        "height": "1px",
        "padding": "0",
        "margin": "-1px",
        "overflow": "hidden",
        "clip": "rect(0, 0, 0, 0)",
        "white_space": "nowrap",
        "word_wrap": "normal",
    },
}
