"""The look of a color picker: an area, sliders, swatches and text inputs."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.styles.typography import ACCENT_SCOPE
from reflex_components_ui.tokens import Step9

accent, gray, white, black, focus = (
    tokens.accent,
    tokens.gray,
    tokens.white,
    tokens.black,
    tokens.focus,
)

# What UI SDK sets on every part of a disabled or a read-only picker.
_DISABLED = "[data-disabled]"
_READ_ONLY = "[data-readonly]"
_VERTICAL = "[data-orientation='vertical']"
_ALPHA = "[data-channel='alpha']"

# What UI SDK writes on the parts: the color they show, and the gradients of
# the area and of a slider.
COLOR = "var(--color-picker-color)"
_AREA_BACKGROUND = "--color-area-background"
_SLIDER_BACKGROUND = "--color-slider-background"
_THUMB_POSITION = "--color-slider-thumb-position"

# The squares a translucent color is drawn over.
CHECKER = f"repeating-conic-gradient({gray.a[5]} 0 25%, transparent 0 50%)"
_CHECKER_SIZE = "8px 8px"

# The sizes of a picker, by its size: the side of a thumb, the thickness of a
# slider, the height of the area and of a text input, and the space between.
_THUMB = "--rx-color-picker-thumb-size"
_TRACK = "--rx-color-picker-track-size"
_AREA = "--rx-color-picker-area-height"
_CONTROL = "--rx-color-picker-control-height"

_SIZES: dict[str, dict[str, Any]] = {
    "1": {
        _THUMB: tokens.space[3],
        _TRACK: tokens.space[2],
        _AREA: f"calc({tokens.space[9]} * 2)",
        _CONTROL: tokens.space[5],
    },
    "2": {
        _THUMB: tokens.space[4],
        _TRACK: tokens.space[3],
        _AREA: f"calc({tokens.space[9]} * 2.5)",
        _CONTROL: tokens.space[6],
    },
    "3": {
        _THUMB: f"calc({tokens.space[4]} + {tokens.space[1]})",
        _TRACK: tokens.space[4],
        _AREA: f"calc({tokens.space[9]} * 3)",
        _CONTROL: tokens.space[7],
    },
}


def _sized(*names: str) -> dict[str, Any]:
    """Make the variants of a part that reads some of the sizes of its picker.

    Args:
        *names: The custom properties of ``_SIZES`` the part reads.

    Returns:
        The ``_size`` variants, which set them.
    """
    return {
        size: unchecked({name: values[name] for name in names})
        for size, values in _SIZES.items()
    }


COLOR_PICKER: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "display": "flex",
        "flex_direction": "column",
        "gap": tokens.space[3],
        "width": f"calc({tokens.space[9]} * 4)",
        "max_width": "100%",
        "font_family": tokens.default.font_family,
    }),
    "variants": {
        "size": {
            "1": {"gap": tokens.space[2]},
            "2": {"gap": tokens.space[3]},
            "3": {"gap": tokens.space[4]},
        },
        # A variant of the text inputs, which the picker hands them.
        "variant": {"classic": {}, "surface": {}, "soft": {}},
        "color_scheme": {"true": unchecked(ACCENT_SCOPE)},
    },
    "defaults": {"size": "2", "variant": "surface"},
    "parts": {
        # What the high-level picker lays its parts out in.
        "row": {
            "base": {"display": "flex", "align_items": "center", "gap": "inherit"},
        },
        "column": {
            "base": {
                "display": "flex",
                "flex_direction": "column",
                "flex_grow": 1,
                "min_width": "0",
                "gap": "inherit",
            },
        },
    },
}

COLOR_PICKER_AREA: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "position": "relative",
        "display": "block",
        "width": "100%",
        "height": f"var({_AREA})",
        "border_radius": tokens.radius[3],
        # Its gradients, or nothing where a canvas paints the area.
        "background_image": f"var({_AREA_BACKGROUND}, none)",
        "box_shadow": f"inset 0 0 0 1px {gray.a[5]}",
        "cursor": {"default": "crosshair", _DISABLED: tokens.cursor.disabled},
        "opacity": {"default": 1, _DISABLED: 0.5},
        "touch_action": "none",
        "user_select": "none",
    }),
    "variants": {"_size": _sized(_AREA)},
    "defaults": {"_size": "2"},
}

COLOR_PICKER_AREA_CANVAS: ComponentStyles = {
    "base": {
        "position": "absolute",
        "inset": "0",
        "display": "block",
        "width": "100%",
        "height": "100%",
        "border_radius": "inherit",
    },
}


def _thumb(placement: dict[str, Any]) -> ComponentStyles:
    """Make the look of a thumb, which UI SDK places.

    Args:
        placement: What centres the thumb on its point.

    Returns:
        The style table: a ring of white around the color it is on.
    """
    ring = f"0 0 0 1px {black.a[5]}, 0 1px 3px {black.a[3]}"
    return {
        "base": unchecked({
            "box_sizing": "border-box",
            "width": f"var({_THUMB})",
            "height": f"var({_THUMB})",
            "border_width": "2px",
            "border_style": {"default": "solid", "[data-out-of-gamut]": "dashed"},
            "border_color": "white",
            "border_radius": f"max({tokens.radius[1]}, {tokens.radius.thumb})",
            "background_color": COLOR,
            "box_shadow": {
                "default": ring,
                ":focus-visible": f"{ring}, 0 0 0 3px {accent[3]}, 0 0 0 5px {focus[8]}",
            },
            "outline_style": "none",
            "cursor": {
                "default": tokens.cursor.slider_thumb,
                ":active": tokens.cursor.slider_thumb_active,
                _DISABLED: tokens.cursor.disabled,
            },
            **placement,
        }),
        "variants": {"_size": _sized(_THUMB)},
        "defaults": {"_size": "2"},
    }


COLOR_PICKER_AREA_THUMB = _thumb({"translate": "-50% -50%"})

COLOR_PICKER_SLIDER: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "position": "relative",
        "flex_shrink": 0,
        "width": {"default": "100%", _VERTICAL: f"var({_TRACK})"},
        "height": {"default": f"var({_TRACK})", _VERTICAL: f"var({_AREA})"},
        "border_radius": (
            f"max(calc({tokens.radius.factor} * var({_TRACK}) / 3), "
            f"calc({tokens.radius.factor} * {tokens.radius.thumb}))"
        ),
        "background_image": {
            "default": f"var({_SLIDER_BACKGROUND})",
            _ALPHA: f"var({_SLIDER_BACKGROUND}), {CHECKER}",
        },
        "background_size": {"default": "auto", _ALPHA: f"auto, {_CHECKER_SIZE}"},
        "box_shadow": f"inset 0 0 0 1px {gray.a[5]}",
        "opacity": {"default": 1, _DISABLED: 0.5},
        "touch_action": "none",
        "user_select": "none",
    }),
    "variants": {"_size": _sized(_TRACK, _AREA)},
    "defaults": {"_size": "2"},
}

COLOR_PICKER_SLIDER_THUMB = _thumb({
    "top": {"default": "50%", _VERTICAL: "auto"},
    "left": {"default": "auto", _VERTICAL: "50%"},
    "translate": {
        "default": f"calc(var({_THUMB_POSITION}) * -1) -50%",
        _VERTICAL: f"-50% var({_THUMB_POSITION})",
    },
})

_SWATCH_FILL = {
    "background_image": f"linear-gradient({COLOR}, {COLOR}), {CHECKER}",
    "background_size": f"auto, {_CHECKER_SIZE}",
    "box_shadow": f"inset 0 0 0 1px {gray.a[6]}",
}

COLOR_PICKER_SWATCH: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "flex_shrink": 0,
        "width": f"var({_CONTROL})",
        "height": f"var({_CONTROL})",
        "border_radius": tokens.radius[2],
        **_SWATCH_FILL,
    }),
    "variants": {"_size": _sized(_CONTROL)},
    "defaults": {"_size": "2"},
}

COLOR_PICKER_SWATCHES: ComponentStyles = {
    "base": {
        "display": "grid",
        "grid_template_columns": "repeat(8, minmax(0, 1fr))",
        "gap": tokens.space[2],
    },
}

_BUTTON_RESET: dict[str, Any] = {
    "appearance": "none",
    "box_sizing": "border-box",
    "margin": "0",
    "padding": "0",
    "border_width": "0",
    "border_style": "none",
    "font_family": "inherit",
    "WebkitTapHighlightColor": "transparent",
}

_FOCUS_RING = {
    "outline_width": "2px",
    "outline_style": "solid",
    "outline_color": focus[8],
    "outline_offset": "2px",
}

COLOR_PICKER_SWATCH_ITEM: ComponentStyles = {
    "base": unchecked({
        **_BUTTON_RESET,
        "display": "block",
        "width": "100%",
        "aspect_ratio": "1",
        "border_radius": tokens.radius[2],
        **_SWATCH_FILL,
        "cursor": {"default": "pointer", _DISABLED: tokens.cursor.disabled},
        "outline_style": "none",
        "[data-selected]": {
            "outline_width": "2px",
            "outline_style": "solid",
            "outline_color": gray[12],
            "outline_offset": "2px",
        },
        ":focus-visible": _FOCUS_RING,
    }),
}


def _off(color: str) -> dict[str, str]:
    """Make the color of the text of an input, grayed while it can't change.

    Args:
        color: The color of its variant.

    Returns:
        The color, by the state of the input.
    """
    return {"default": color, ":disabled": gray.a[11], _READ_ONLY: gray.a[11]}


_INPUT_VARIANTS: dict[str, dict[str, Any]] = {
    "surface": {
        "color": _off(gray[12]),
        "background_color": {"default": tokens.color.surface, ":disabled": gray.a[2]},
        "box_shadow": {
            "default": f"inset 0 0 0 1px {gray.a[7]}",
            ":disabled": f"inset 0 0 0 1px {gray.a[6]}",
        },
        "outline_color": focus[8],
    },
    "classic": {
        "color": _off(gray[12]),
        "background_color": {"default": tokens.color.surface, ":disabled": gray.a[2]},
        "box_shadow": tokens.shadow[1],
        "outline_color": focus[8],
    },
    "soft": {
        "color": _off(accent[12]),
        "background_color": {"default": accent.a[3], ":disabled": gray.a[3]},
        "outline_color": accent[8],
    },
}


def _input_size(size: str, padding: str, radius: str, step: Step9) -> dict[str, Any]:
    """Make the styles of a text input of a picker of one size.

    Args:
        size: The size of the picker.
        padding: The room between its edge and its text.
        radius: The radius of its corners.
        step: The step of the type scale.

    Returns:
        The styles.
    """
    return {
        _CONTROL: _SIZES[size][_CONTROL],
        "padding_left": padding,
        "padding_right": padding,
        "border_radius": f"max({radius}, {tokens.radius.full})",
        "font_size": tokens.font_size[step],
        "letter_spacing": tokens.letter_spacing[step],
    }


_INPUT_SIZES: dict[str, dict[str, Any]] = {
    "1": _input_size("1", tokens.space[1], tokens.radius[2], 1),
    "2": _input_size("2", tokens.space[2], tokens.radius[2], 2),
    "3": _input_size("3", tokens.space[3], tokens.radius[3], 3),
}


def _input(font: dict[str, Any]) -> ComponentStyles:
    """Make the look of a text input of a picker, a text field without a box.

    Args:
        font: What sets the type it is written in.

    Returns:
        The style table, by the size and the variant of the picker.
    """
    return {
        "base": unchecked({
            "appearance": "none",
            "box_sizing": "border-box",
            "margin": "0",
            "border_width": "0",
            "border_style": "none",
            "width": "100%",
            "min_width": "0",
            "height": f"var({_CONTROL})",
            "line_height": "normal",
            "outline_style": "none",
            ":focus-visible": {
                "outline_width": "2px",
                "outline_style": "solid",
                "outline_offset": "-1px",
            },
            "cursor": {":disabled": tokens.cursor.disabled},
            "::-webkit-inner-spin-button": {"appearance": "none"},
            "[type='number']": {"appearance": "textfield"},
            "_selection": {"background_color": focus.a[5]},
            **font,
        }),
        "variants": {
            "_size": {size: unchecked(style) for size, style in _INPUT_SIZES.items()},
            "_variant": {
                variant: unchecked(style) for variant, style in _INPUT_VARIANTS.items()
            },
        },
        "defaults": {"_size": "2", "_variant": "surface"},
    }


COLOR_PICKER_INPUT = _input({"font_family": tokens.code.font_family})

COLOR_PICKER_CHANNEL_INPUT = _input({
    "font_family": "inherit",
    "font_variant_numeric": "tabular-nums",
})

COLOR_PICKER_EYE_DROPPER: ComponentStyles = {
    "base": unchecked({
        **_BUTTON_RESET,
        "display": {"default": "inline-flex", "[data-unsupported]": "none"},
        "flex_shrink": 0,
        "align_items": "center",
        "justify_content": "center",
        "width": f"var({_CONTROL})",
        "height": f"var({_CONTROL})",
        "border_radius": tokens.radius[2],
        "background_color": {
            "default": "transparent",
            "@media (hover: hover)": {":hover:not(:disabled)": gray.a[3]},
            ":active:not(:disabled)": gray.a[4],
        },
        "color": {"default": gray.a[11], ":disabled": gray.a[8]},
        "cursor": {"default": "pointer", ":disabled": tokens.cursor.disabled},
        "outline_style": "none",
        ":focus-visible": {**_FOCUS_RING, "outline_offset": "-1px"},
    }),
    "variants": {"_size": _sized(_CONTROL)},
    "defaults": {"_size": "2"},
    "parts": {
        "icon": {
            "base": {"flex_shrink": 0},
            "variants": {
                "_size": {
                    "1": {"width": "12px", "height": "12px"},
                    "2": {"width": "15px", "height": "15px"},
                    "3": {"width": "18px", "height": "18px"},
                },
            },
            "defaults": {"_size": "2"},
        },
    },
}
