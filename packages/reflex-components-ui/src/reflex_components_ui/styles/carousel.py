"""The look of a carousel: slides in a scrolling viewport, the buttons that page them and the dots of its pages."""

from __future__ import annotations

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.styles.button import BUTTON, ICON_BUTTON

accent, gray = tokens.accent, tokens.gray

_VERTICAL = "[data-orientation='vertical']"
_FOCUS = ":focus-visible"
_POINTER = "@media (hover: hover)"
_SELECTED = "[data-selected]"
_PLAYING = "[data-playing]"

# The room between two slides, which the content hands its slides.
GAP = "--carousel-gap"

CAROUSEL: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "position": "relative",
        "display": "flex",
        "flex_direction": "column",
        "gap": tokens.space[3],
        "min_width": "0",
        "font_family": tokens.default.font_family,
        "color": gray[12],
        GAP: tokens.space[3],
    }),
    # Read by UI SDK, as where a page lines up in the viewport: a variant so
    # that it is not the `align` of a flex container.
    "variants": {"align": {"start": {}, "center": {}, "end": {}}},
}

CAROUSEL_VIEWPORT: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "width": "100%",
        "min_width": "0",
        "border_radius": tokens.radius[3],
        "scrollbar_width": "none",
        "::-webkit-scrollbar": {"display": "none"},
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {_FOCUS: "2px"},
        "outline_color": {_FOCUS: tokens.focus[8]},
        "outline_offset": {_FOCUS: "2px"},
    },
}

CAROUSEL_CONTENT: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "flex",
        "flex_direction": {"default": "row", _VERTICAL: "column"},
        "gap": f"var({GAP})",
        "height": {_VERTICAL: "100%"},
    }),
}

CAROUSEL_ITEM: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "min_width": "0",
        "min_height": "0",
        "flex_basis": "100%",
        "flex_grow": 0,
        "flex_shrink": 0,
    },
}

# Previous and Next: icon buttons, soft unless they are told otherwise.
CAROUSEL_CONTROL: ComponentStyles = {
    **ICON_BUTTON,
    "defaults": {"size": "2", "variant": "soft"},
}

# What the play toggle hands its icons: the one of what pressing it does shows.
_PLAY = "--rx-carousel-play"
_PAUSE = "--rx-carousel-pause"

# The play toggle: a button, soft unless it is told otherwise.
CAROUSEL_PLAY_TOGGLE: ComponentStyles = {
    **BUTTON,
    "base": unchecked({
        **BUTTON.get("base", {}),
        _PLAY: {"default": "block", _PLAYING: "none"},
        _PAUSE: {"default": "none", _PLAYING: "block"},
    }),
    "defaults": {"size": "2", "variant": "soft"},
    "parts": {
        **BUTTON.get("parts", {}),
        "play": {"base": unchecked({"display": f"var({_PLAY})"})},
        "pause": {"base": unchecked({"display": f"var({_PAUSE})"})},
    },
}

CAROUSEL_INDICATOR_GROUP: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "display": "flex",
        "flex_direction": {"default": "row", _VERTICAL: "column"},
        "align_items": "center",
        "justify_content": "center",
        "gap": tokens.space[2],
    },
}

# A dot, which fills with the accent color while its page is shown. UI SDK
# hides the dots past the number of pages.
CAROUSEL_INDICATOR: ComponentStyles = {
    "base": unchecked({
        "appearance": "none",
        "box_sizing": "border-box",
        "display": {"default": "block", "[hidden]": "none"},
        "flex_shrink": 0,
        "width": tokens.space[2],
        "height": tokens.space[2],
        "margin": "0",
        "padding": "0",
        "border_width": "0",
        "border_style": "none",
        "border_radius": "9999px",
        "background_color": {
            "default": gray.a[5],
            _POINTER: {f":hover:not({_SELECTED})": gray.a[7]},
            _SELECTED: accent[9],
        },
        "cursor": tokens.cursor.button,
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {_FOCUS: "2px"},
        "outline_color": {_FOCUS: tokens.focus[8]},
        "outline_offset": {_FOCUS: "2px"},
        "WebkitTapHighlightColor": "transparent",
    }),
}
