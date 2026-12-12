"""The look of a meter: a label and a value over a track, as a progress bar draws one.

The meter hands its parts what its props select through custom properties,
so a part looks the same wherever it sits below the meter.
"""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.tokens import Step9

accent, gray, white = tokens.accent, tokens.gray, tokens.white

_HEIGHT = "--rx-meter-height"
_TRACK_COLOR = "--rx-meter-track-color"
_TRACK_IMAGE = "--rx-meter-track-image"
_TRACK_SHADOW = "--rx-meter-track-shadow"
_FILL_COLOR = "--rx-meter-fill-color"
_FILL_IMAGE = "--rx-meter-fill-image"
_FONT_SIZE = "--rx-meter-font-size"
_LINE_HEIGHT = "--rx-meter-line-height"
_LETTER_SPACING = "--rx-meter-letter-spacing"

# The look of the fill of each variant, as the one of a progress bar.
_FILLS: dict[str, dict[str, Any]] = {
    "surface": {_FILL_COLOR: accent.track, _FILL_IMAGE: "none"},
    "classic": {_FILL_COLOR: accent.track, _FILL_IMAGE: "none"},
    "soft": {
        _FILL_COLOR: accent[8],
        _FILL_IMAGE: f"linear-gradient({accent.a[5]}, {accent.a[5]})",
    },
}

_TRACKS: dict[str, dict[str, Any]] = {
    "surface": {
        _TRACK_COLOR: gray.a[3],
        _TRACK_IMAGE: "none",
        _TRACK_SHADOW: f"inset 0 0 0 1px {gray.a[4]}",
    },
    "classic": {
        _TRACK_COLOR: gray.a[3],
        _TRACK_IMAGE: "none",
        _TRACK_SHADOW: tokens.shadow[1],
    },
    "soft": {
        _TRACK_COLOR: gray.a[4],
        # Blended with white, for more contrast in the dark appearance.
        _TRACK_IMAGE: f"linear-gradient({white.a[1]}, {white.a[1]})",
        _TRACK_SHADOW: "none",
    },
}


def _text(step: Step9) -> dict[str, Any]:
    """Make the text of the label and the value of one size.

    Args:
        step: The step of the type scale.

    Returns:
        The custom properties the label and the value read.
    """
    return {
        _FONT_SIZE: tokens.font_size[step],
        _LINE_HEIGHT: tokens.line_height[step],
        _LETTER_SPACING: tokens.letter_spacing[step],
    }


METER: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "grid",
        "grid_template_columns": "1fr auto",
        "align_items": "baseline",
        "column_gap": tokens.space[3],
        "row_gap": tokens.space[1],
        "flex_grow": 1,
        "font_family": tokens.default.font_family,
    }),
    "variants": {
        "size": {
            "1": unchecked({_HEIGHT: tokens.space[1], **_text(1)}),
            "2": unchecked({
                _HEIGHT: f"calc({tokens.space[2]} * 0.75)",
                **_text(1),
            }),
            "3": unchecked({_HEIGHT: tokens.space[2], **_text(2)}),
        },
        "variant": {
            variant: unchecked({**_TRACKS[variant], **_FILLS[variant]})
            for variant in _TRACKS
        },
        "high_contrast": {"true": unchecked({_FILL_COLOR: accent[12]})},
    },
    "defaults": {"size": "2", "variant": "surface"},
}

_TEXT: dict[str, Any] = {
    "font_size": f"var({_FONT_SIZE}, {tokens.font_size[1]})",
    "line_height": f"var({_LINE_HEIGHT}, {tokens.line_height[1]})",
    "letter_spacing": f"var({_LETTER_SPACING}, {tokens.letter_spacing[1]})",
}

# What names the meter, at the start of the line above the track.
METER_LABEL: ComponentStyles = {
    "base": unchecked({
        **_TEXT,
        "grid_column": "1",
        "color": gray[12],
        "font_weight": tokens.font_weight.medium,
    }),
}

# The value as text, at the end of the line above the track.
METER_VALUE: ComponentStyles = {
    "base": unchecked({
        **_TEXT,
        "grid_column": "2",
        "color": gray.a[11],
        "font_variant_numeric": "tabular-nums",
    }),
}

METER_TRACK: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "grid_column": "1 / -1",
        "position": "relative",
        "overflow": "hidden",
        "width": "100%",
        "height": f"var({_HEIGHT}, calc({tokens.space[2]} * 0.75))",
        "border_radius": (
            f"max(calc({tokens.radius.factor} * var({_HEIGHT}) / 3), "
            f"calc({tokens.radius.factor} * {tokens.radius.thumb}))"
        ),
        "background_color": f"var({_TRACK_COLOR}, {gray.a[3]})",
        "background_image": f"var({_TRACK_IMAGE}, none)",
        # Over the indicator, for the shadows of a variant.
        "_after": {
            "box_sizing": "border-box",
            "position": "absolute",
            "inset": "0",
            "content": "''",
            "pointer_events": "none",
            "border_radius": "inherit",
            "box_shadow": f"var({_TRACK_SHADOW}, none)",
        },
    }),
}

# The filled part of the track, as wide as UI SDK says, in its inline style.
METER_INDICATOR: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "height": "100%",
        "background_color": f"var({_FILL_COLOR}, {accent.track})",
        "background_image": f"var({_FILL_IMAGE}, none)",
        "transition_property": "width",
        "transition_duration": "120ms",
    }),
}
