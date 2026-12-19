"""The look of a slider: a track, the part of it that is filled, and its thumbs."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.styles.appearance import by_appearance

accent, gray, white, black = tokens.accent, tokens.gray, tokens.white, tokens.black

_TRACK = "--slider-track-size"
_THUMB = "--slider-thumb-size"
# What UI SDK sets on a disabled slider and each of its parts.
_DISABLED = "[data-disabled]"
# The side of the thumb that is drawn: larger than the one that says how far
# a thumb travels, so that it reaches a little past the filled part.
_DRAWN = f"calc(var({_THUMB}) + var({_TRACK}) * 0.5)"
# Where the middle of a thumb travels: half a thumb in from either end of the
# track, as in Radix Themes.
_TRAVEL = f"calc(var({_THUMB}) / 2)"

_THUMB_SHADOWS = {
    "surface": f"0 0 0 1px {black.a[4]}",
    "classic": (
        f"0 0 0 1px {black.a[3]}, 0 1px 3px {black.a[1]}, 0 2px 4px -1px {black.a[1]}"
    ),
    "soft": (
        f"0 0 0 1px {black.a[3]}, 0 0 0 1px {gray.a[2]}, 0 0 0 1px {accent.a[2]}, "
        f"0 1px 2px {gray.a[4]}, 0 1px 3px -0.5px {gray.a[3]}"
    ),
}
_THUMB_DISABLED = {"surface": gray[6], "classic": gray[6], "soft": gray[5]}

# What darkens the filled part of a high contrast slider, where it is light.
_HIGH_CONTRAST = by_appearance(f"linear-gradient({black.a[8]}, {black.a[8]})", "none")


def _thumb(variant: str) -> dict[str, Any]:
    """Make the shadow of a thumb, in one variant.

    Args:
        variant: The variant.

    Returns:
        The shadow of the thumb, for every state of its range input.
    """
    shadow = _THUMB_SHADOWS[variant]
    return {
        "box_shadow": {
            "default": shadow,
            ":has(:focus-visible)": (
                f"{shadow}, 0 0 0 3px {accent[3]}, 0 0 0 5px {tokens.focus[8]}"
            ),
            _DISABLED: f"0 0 0 1px {_THUMB_DISABLED[variant]}",
        },
    }


def _range(fill: dict[str, Any], disabled: bool) -> dict[str, Any]:
    """Make the filled part of a track.

    Args:
        fill: Its styles in a slider that can be moved.
        disabled: Whether the slider is disabled, which empties it.

    Returns:
        The styles.
    """
    if not disabled:
        return fill
    return {
        "background_color": "transparent",
        "background_image": "none",
        "box_shadow": "none",
    }


_CLASSIC_RANGE = (
    f"inset 0 0 0 1px {gray.a[3]}, inset 0 0 0 1px {accent.a[4]}, "
    f"inset 0 0 0 1px {black.a[1]}, inset 0 1.5px 2px 0 {black.a[2]}"
)
_CLASSIC_RANGE_HIGH_CONTRAST = (
    f"inset 0 0 0 1px {gray.a[3]}, inset 0 0 0 1px {black.a[2]}, "
    f"inset 0 1.5px 2px 0 {black.a[2]}"
)


def _fill(variant: str, high_contrast: bool) -> dict[str, Any]:
    """Make the filled part of the track of one variant.

    Args:
        variant: The variant.
        high_contrast: Whether the slider is high contrast.

    Returns:
        The styles of the filled part of a slider that can be moved.
    """
    overlay = _HIGH_CONTRAST if high_contrast else "none"
    if variant == "soft":
        tint = f"linear-gradient({accent.a[5]}, {accent.a[5]})"
        return {
            "background_color": accent[6],
            "background_image": f"{tint}, {overlay}",
        }
    shadow = f"inset 0 0 0 1px {gray.a[5]}"
    if variant == "classic":
        shadow = _CLASSIC_RANGE_HIGH_CONTRAST if high_contrast else _CLASSIC_RANGE
    return {
        "background_color": accent.track,
        "background_image": overlay,
        "box_shadow": shadow,
    }


_VARIANTS = ("classic", "surface", "soft")

_TRACKS: dict[str, dict[str, Any]] = {
    "surface": {
        "background_color": gray.a[3],
        "box_shadow": f"inset 0 0 0 1px {gray.a[5]}",
    },
    "classic": {
        "background_color": gray.a[3],
        "_before": {
            "content": "''",
            "inset": "0",
            "position": "absolute",
            "border_radius": "inherit",
            "box_shadow": tokens.shadow[1],
        },
    },
    "soft": {
        "background_color": gray.a[4],
        # Blended with white for more contrast in the dark.
        "background_image": f"linear-gradient({white.a[1]}, {white.a[1]})",
    },
}
_TRACKS_DISABLED: dict[str, dict[str, Any]] = {
    "surface": {"box_shadow": f"inset 0 0 0 1px {gray.a[4]}"},
    "classic": {"_before": {"opacity": 0.5}},
    "soft": {"background_image": "none"},
}

SLIDER: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        _THUMB: f"calc(var({_TRACK}) + {tokens.space[1]})",
        "position": "relative",
        "display": "flex",
        "align_items": "center",
        "flex_grow": 1,
        "border_radius": (
            f"max(calc({tokens.radius.factor} * var({_TRACK}) / 3), "
            f"calc({tokens.radius.factor} * {tokens.radius.thumb}))"
        ),
        "user_select": "none",
        "touch_action": "none",
        "cursor": {_DISABLED: tokens.cursor.disabled},
        "mix_blend_mode": {_DISABLED: by_appearance("multiply", "screen")},
    }),
    "variants": {
        "size": {
            "1": unchecked({_TRACK: f"calc({tokens.space[2]} * 0.75)"}),
            "2": unchecked({_TRACK: tokens.space[2]}),
            "3": unchecked({_TRACK: f"calc({tokens.space[2]} * 1.25)"}),
        },
        "orientation": {
            "horizontal": {"width": "stretch", "height": f"var({_TRACK})"},
            "vertical": {
                "height": "stretch",
                "flex_direction": "column",
                "width": f"var({_TRACK})",
            },
        },
    },
    "defaults": {"size": "2", "variant": "surface", "orientation": "horizontal"},
    "parts": {
        # What UI SDK hears the pointer on: the track, and the thumbs over it.
        "control": {
            "base": {
                "position": "relative",
                "display": "flex",
                "align_items": "center",
                "flex_grow": 1,
                "align_self": "stretch",
                "border_radius": "inherit",
            },
            "variants": {
                "orientation": {"vertical": {"flex_direction": "column"}},
            },
        },
        "track": {
            "base": {
                "overflow": "hidden",
                "position": "relative",
                "flex_grow": 1,
                "border_radius": "inherit",
            },
            "variants": {
                "orientation": {
                    "horizontal": {"height": f"var({_TRACK})"},
                    "vertical": {"width": f"var({_TRACK})"},
                },
                "variant": {
                    variant: unchecked(_TRACKS[variant]) for variant in _VARIANTS
                },
            },
            "defaults": {"variant": "surface", "orientation": "horizontal"},
            "compound": [
                {
                    "props": {"variant": variant, "disabled": "true"},
                    "style": unchecked(_TRACKS_DISABLED[variant]),
                }
                for variant in _VARIANTS
            ],
        },
        # The filled part: between the first thumb and the last, or from the
        # start of the track to the only one.
        "range": {
            "base": {"border_radius": "inherit"},
            "variants": {
                "variant": {
                    variant: unchecked(_fill(variant, False)) for variant in _VARIANTS
                },
            },
            "defaults": {"variant": "surface", "orientation": "horizontal"},
            "compound": [
                *(
                    {
                        "props": {"variant": variant, "high_contrast": "true"},
                        "style": unchecked(_fill(variant, True)),
                    }
                    for variant in _VARIANTS
                ),
                {
                    "props": {"disabled": "true"},
                    "style": unchecked(_range({}, True)),
                },
            ],
        },
        # Where the thumbs travel, which the pointer goes through.
        "thumbs": {
            "base": {"position": "absolute", "pointer_events": "none"},
            "variants": {
                "orientation": {
                    "horizontal": unchecked({
                        "top": "0",
                        "bottom": "0",
                        "left": _TRAVEL,
                        "right": _TRAVEL,
                    }),
                    "vertical": unchecked({
                        "left": "0",
                        "right": "0",
                        "top": _TRAVEL,
                        "bottom": _TRAVEL,
                    }),
                },
            },
            "defaults": {"orientation": "horizontal"},
        },
        # A thumb, which UI SDK places, around the range input that takes the
        # focus.
        "thumb": {
            "base": unchecked({
                "box_sizing": "border-box",
                "width": _DRAWN,
                "height": _DRAWN,
                "pointer_events": "auto",
                "background_color": {"default": "white", _DISABLED: gray[1]},
                "border_radius": f"max({tokens.radius[1]}, {tokens.radius.thumb})",
                "cursor": {
                    "default": tokens.cursor.slider_thumb,
                    ":active": tokens.cursor.slider_thumb_active,
                    _DISABLED: tokens.cursor.disabled,
                },
            }),
            "variants": {
                "variant": {
                    variant: unchecked(_thumb(variant)) for variant in _VARIANTS
                },
            },
            "defaults": {"variant": "surface"},
        },
    },
}


# What a slider does under every look, which a look's table draws: UI SDK
# places a thumb in the box around the track, so the box of the control,
# with the thumbs over it.
STRUCTURE: ComponentStyles = {
    "parts": {
        "control": {"base": {"position": "relative"}},
        "thumbs": {
            "base": {"position": "absolute", "inset": "0", "pointer_events": "none"}
        },
        "thumb": {"base": {"pointer_events": "auto"}},
    },
}
