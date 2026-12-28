"""The look of an image cropper: an image, the selection over it and the controls around it."""

from __future__ import annotations

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, unchecked
from reflex_components_ui.styles.button import BUTTON

accent, gray, black, white = tokens.accent, tokens.gray, tokens.black, tokens.white

_FOCUS = ":focus-visible"
_DISABLED = "[data-disabled]"
_DRAGGING = "[data-dragging]"
_CIRCLE = "[data-shape='circle']"
_FRAME = "[data-mode='frame']"

IMAGE_CROPPER: ComponentStyles = {
    "base": {
        "box_sizing": "border-box",
        "display": "flex",
        "flex_direction": "column",
        "align_items": "flex-start",
        "gap": tokens.space[3],
        "width": "100%",
        "font_family": tokens.default.font_family,
        "color": gray[12],
    },
}

# As wide as the cropper, and as tall as the image it fits once it loads.
IMAGE_CROPPER_VIEWPORT: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "width": "100%",
        "aspect_ratio": "var(--image-cropper-aspect-ratio, 3 / 2)",
        "border_radius": tokens.radius[3],
        "background_color": gray.a[3],
        "touch_action": "none",
        "user_select": "none",
        "opacity": {"default": "1", _DISABLED: "0.6"},
    }),
}

IMAGE_CROPPER_IMAGE: ComponentStyles = {
    "base": {
        "display": "block",
        "max_width": "none",
        "pointer_events": "none",
        "user_select": "none",
    },
}

# An accent outline, and a wide shadow that dims the image outside it.
IMAGE_CROPPER_SELECTION: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "border_width": "2px",
        "border_style": "solid",
        "border_color": accent[9],
        "border_radius": {"default": "0", _CIRCLE: "50%"},
        "box_shadow": f"0 0 0 9999px {black.a[8]}",
        "cursor": {
            "default": "move",
            _FRAME: "grab",
            _DISABLED: tokens.cursor.disabled,
        },
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {_FOCUS: "2px"},
        "outline_color": {_FOCUS: tokens.focus[8]},
        "outline_offset": {_FOCUS: "2px"},
    }),
}

# Lines across the selection in thirds, while it is dragged.
_THIRD = ", ".join(
    f"transparent calc({at} - 0.5px), {white.a[8]} calc({at} - 0.5px), "
    f"{white.a[8]} calc({at} + 0.5px), transparent calc({at} + 0.5px)"
    for at in ("33.333%", "66.666%")
)

IMAGE_CROPPER_GRID: ComponentStyles = {
    "base": {
        "position": "absolute",
        "inset": "0",
        "pointer_events": "none",
        "border_radius": "inherit",
        "background_image": (
            f"linear-gradient(to right, {_THIRD}), linear-gradient(to bottom, {_THIRD})"
        ),
        "opacity": {"default": "0", _DRAGGING: "1"},
        "transition_property": "opacity",
        "transition_duration": "150ms",
    },
}

# A small white square on an edge or a corner, centred on its place.
IMAGE_CROPPER_HANDLE: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "width": tokens.space[3],
        "height": tokens.space[3],
        "translate": "-50% -50%",
        "border_width": "1px",
        "border_style": "solid",
        "border_color": accent[9],
        "border_radius": tokens.radius[1],
        "background_color": "white",
        "box_shadow": f"0 1px 3px {black.a[4]}",
        "cursor": {
            "default": "nwse-resize",
            "[data-position='ne']": "nesw-resize",
            "[data-position='sw']": "nesw-resize",
            "[data-position='n']": "ns-resize",
            "[data-position='s']": "ns-resize",
            "[data-position='e']": "ew-resize",
            "[data-position='w']": "ew-resize",
            _DISABLED: tokens.cursor.disabled,
        },
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {_FOCUS: "2px"},
        "outline_color": {_FOCUS: tokens.focus[8]},
        "outline_offset": {_FOCUS: "2px"},
    }),
}

# A native range input, drawn in the accent color.
IMAGE_CROPPER_ZOOM: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "width": "100%",
        "margin": "0",
        "accent_color": accent[9],
        "cursor": {
            "default": tokens.cursor.slider_thumb,
            _DISABLED: tokens.cursor.disabled,
        },
    }),
}

# Rotate and flip: buttons, soft unless they are told otherwise.
IMAGE_CROPPER_BUTTON: ComponentStyles = {
    **BUTTON,
    "defaults": {"size": "2", "variant": "soft"},
}
