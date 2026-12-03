"""An image cropper: choose the part of an image to keep.

The parts are those of ``@ui-sdk/react/image-cropper``: UI SDK loads the
image, moves and resizes the selection with the pointer and the arrow keys,
pans and zooms the image in a frame, turns and mirrors it, and says the crop
in words as a slider does. The crop is a box in the image's own pixels, as
``{"x", "y", "width", "height", "rotation", "flipX", "flipY"}``.
"""

from __future__ import annotations

import json
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.constants.base import Dirs
from reflex_base.event import EventHandler, EventSpec, EventType, call_function
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.components._group import choose, literal
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.constants import UI_SDK_CORE
from reflex_components_ui.event import with_details
from reflex_components_ui.props import LiteralVariant
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.image_cropper import (
    IMAGE_CROPPER,
    IMAGE_CROPPER_BUTTON,
    IMAGE_CROPPER_GRID,
    IMAGE_CROPPER_HANDLE,
    IMAGE_CROPPER_IMAGE,
    IMAGE_CROPPER_SELECTION,
    IMAGE_CROPPER_VIEWPORT,
    IMAGE_CROPPER_ZOOM,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("image-cropper")
# The entry of UI SDK's helpers for images, which crop_image imports.
_IMAGE = entry("image")

LiteralImageCropperMode = Literal["box", "frame"]
LiteralImageCropperShape = Literal["rectangle", "circle"]
LiteralImageCropperHandlePosition = Literal["n", "e", "s", "w", "ne", "nw", "se", "sw"]
LiteralImageCropperFlipDirection = Literal["horizontal", "vertical"]
LiteralImageCropperButtonSize = Literal["1", "2", "3", "4"]


def crop_event(crop: Var[dict[str, Any]]) -> tuple[Var[dict[str, Any]]]:
    """Hand over a crop: its box in the image's own pixels, its rotation and its flips.

    Args:
        crop: The crop, as ``{"x", "y", "width", "height", "rotation", "flipX", "flipY"}``.

    Returns:
        The crop.
    """
    return (crop,)


# UI SDK's `cropImage`, imported, and where a cropper leaves it for an event a
# handler of the backend returns, which runs where no module can import it.
_CROP_IMAGE_IMPORT = Var(
    "UISDKcropImage",
    _var_data=VarData(
        imports={
            UI_SDK_CORE: [ImportVar(tag=None, render=False)],
            _IMAGE: [ImportVar(tag="cropImage", alias="UISDKcropImage")],
        }
    ),
)
_CROP_IMAGE = Var(
    _js_expr=f"refs[{json.dumps('__ui_sdk_crop_image')}]",
    _var_data=VarData(imports={f"$/{Dirs.REFS_PATH}": [ImportVar(tag="refs")]}),
)


class ImageCropperRoot(SDKPart):
    """The cropper: holds the crop and the image's ``src``, and groups its parts."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "crop",
            "crop",
            "onCropChange",
            "on_crop_change",
        ),
    )

    library = _LIBRARY

    tag = "ImageCropper"

    styles: ClassVar[ComponentStyles] = IMAGE_CROPPER

    src: Var[str] = field(
        doc="The image's URL, like the URL of an upload or a data URL."
    )

    crop: Var[dict[str, Any]] = field(
        doc='The crop, in the image\'s own pixels: {"x", "y", "width", "height"}, with "rotation" (0, 90, 180 or 270), "flipX" and "flipY". Pass it with on_crop_change to control the cropper.'
    )

    default_crop: Var[dict[str, Any]] = field(
        doc="The crop at first, when uncontrolled. Left out, it starts in the middle at aspect_ratio, four fifths as large as the image allows."
    )

    mode: Var[LiteralImageCropperMode] = field(
        doc='"box" moves and resizes a selection over the whole image; "frame" keeps the selection still and pans and zooms the image under it, like an avatar editor.'
    )

    aspect_ratio: Var[float] = field(
        doc="Keeps the crop's width over its height, like 1 for a square or 16 / 9."
    )

    shape: Var[LiteralImageCropperShape] = field(
        doc="The selection's shape. A circle is still a box to the crop."
    )

    min_width: Var[float] = field(doc="The narrowest the crop gets, in image pixels.")

    min_height: Var[float] = field(doc="The shortest the crop gets, in image pixels.")

    max_zoom: Var[float] = field(
        doc="How far the crop magnifies the image, where 1 is the largest crop the image allows."
    )

    disabled: Var[bool] = field(
        doc="Stops every change: the selection cannot be focused, and the buttons and zoom are disabled."
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the selection and its handles."
    )

    on_crop_change: EventHandler[with_details(crop_event)] = field(
        doc="Fired while the crop changes, on every step of a drag, a key or the wheel, and once the image loads, with the crop."
    )

    on_crop_commit: EventHandler[with_details(crop_event)] = field(
        doc="Fired once an interaction that changed the crop ends, with the crop. For saving."
    )

    def add_hooks(self) -> list[str | Var]:
        """Leave UI SDK's ``cropImage`` where an event of the backend finds it.

        Returns:
            The hook.
        """
        return [
            Var(
                f"{_CROP_IMAGE!s} = {_CROP_IMAGE_IMPORT!s};",
                _var_data=VarData.merge(
                    _CROP_IMAGE._get_all_var_data(),
                    _CROP_IMAGE_IMPORT._get_all_var_data(),
                ),
            )
        ]


class ImageCropperViewport(SDKPart):
    """The area the image shows in, as tall as the image at its width once it loads."""

    library = _LIBRARY

    tag = "ImageCropperViewport"

    styles: ClassVar[ComponentStyles] = IMAGE_CROPPER_VIEWPORT


class ImageCropperImage(SDKPart):
    """The image, turned and flipped."""

    library = _LIBRARY

    tag = "ImageCropperImage"

    styles: ClassVar[ComponentStyles] = IMAGE_CROPPER_IMAGE

    alt: Var[str] = field(doc="What the image shows, for assistive technology.")


class ImageCropperSelection(SDKPart):
    """The crop over the image: a slider to drag or move with the arrow keys."""

    library = _LIBRARY

    tag = "ImageCropperSelection"

    styles: ClassVar[ComponentStyles] = IMAGE_CROPPER_SELECTION


class ImageCropperGrid(SDKPart):
    """Lines across the selection in thirds, shown while it is dragged."""

    library = _LIBRARY

    tag = "ImageCropperGrid"

    styles: ClassVar[ComponentStyles] = IMAGE_CROPPER_GRID


class ImageCropperHandle(SDKPart):
    """Resizes the selection from one edge or corner: it goes beside the selection, not in it."""

    library = _LIBRARY

    tag = "ImageCropperHandle"

    styles: ClassVar[ComponentStyles] = IMAGE_CROPPER_HANDLE

    position: Var[LiteralImageCropperHandlePosition] = field(
        doc='The edge or corner it resizes, like "nw" for the top left corner.'
    )


class ImageCropperZoom(SDKPart):
    """A range input from 1, the largest crop, to max_zoom."""

    library = _LIBRARY

    tag = "ImageCropperZoom"

    styles: ClassVar[ComponentStyles] = IMAGE_CROPPER_ZOOM


class ImageCropperButton(SDKPart):
    """A button of the cropper, which takes the look of an rx.ui button."""

    library = _LIBRARY

    styles: ClassVar[ComponentStyles] = IMAGE_CROPPER_BUTTON

    # What the button shows when it is given nothing.
    _text: ClassVar[str]

    size: Var[Responsive[LiteralImageCropperButtonSize]] = field(
        doc='The size of the button: "1" - "4".'
    )

    variant: Var[LiteralVariant] = field(
        doc='The variant of the button: "classic" | "solid" | "soft" | "surface" | "outline" | "ghost". Soft by default.'
    )

    color_scheme: Var[LiteralAccentColor] = field(doc="The color of the button.")

    high_contrast: Var[bool] = field(
        doc="Whether the button has a higher contrast color against the background."
    )

    radius: Var[LiteralRadius] = field(doc="The radius of the button.")

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the button, which says what it does unless it is given children.

        Args:
            *children: What the button shows.
            **props: The properties of the button.

        Returns:
            The button.
        """
        return super().create(*(children or (cls._text,)), **props)


class ImageCropperRotate(ImageCropperButton):
    """Turns the image a quarter clockwise."""

    tag = "ImageCropperRotate"

    _text: ClassVar[str] = "Rotate"


class ImageCropperFlip(ImageCropperButton):
    """Mirrors the image left to right, or top to bottom."""

    tag = "ImageCropperFlip"

    _text: ClassVar[str] = "Flip"

    styles: ClassVar[ComponentStyles] = {
        **IMAGE_CROPPER_BUTTON,
        # Read by UI SDK: a variant so that it is not the direction of a
        # flex container.
        "variants": {
            **IMAGE_CROPPER_BUTTON.get("variants", {}),
            "direction": {"horizontal": {}, "vertical": {}},
        },
    }

    direction: Var[LiteralImageCropperFlipDirection] = field(
        doc='Which way it mirrors the image: "horizontal" (left to right) or "vertical".'
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the button, which says which way it mirrors unless it is given children.

        Args:
            *children: What the button shows.
            **props: The properties of the button.

        Returns:
            The button.
        """
        if not children:
            # Bound to state, the label follows the direction in the browser.
            vertical = literal(props.get("direction")) == "vertical"
            children = (choose(vertical, "Flip vertically", cls._text),)
        return super().create(*children, **props)

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the button, with which way it mirrors the image.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with the direction UI SDK reads.
        """
        tag = super()._render(props)
        if self.direction is not None:
            tag = tag.add_props(direction=self.direction)
        return tag


def crop_image(
    src: str | Var[str],
    crop: dict[str, Any] | Var[dict[str, Any]],
    callback: EventType[str],
    *,
    type: str | Var[str] | None = None,
    quality: float | Var[float] | None = None,
    width: int | Var[int] | None = None,
    height: int | Var[int] | None = None,
    shape: LiteralImageCropperShape | Var[str] | None = None,
) -> EventSpec:
    """Cut a crop out of an image in the browser, and hand the new image to a handler.

    UI SDK's ``cropImage`` draws the crop, turned and flipped as the cropper
    hands it, into a new file; the handler receives it as a data URL.

    Args:
        src: The image's URL, the one the cropper shows.
        crop: The crop, as ``on_crop_change`` hands it.
        callback: The event handler that receives the image, as a data URL.
        type: The image's type, like ``"image/webp"``: PNG by default, or when
            the browser cannot write the type.
        quality: From 0 to 1, for JPEG and WebP.
        width: The output's width in pixels. Left out, it follows ``height``
            at the crop's ratio, or the crop's own width.
        height: The output's height in pixels.
        shape: ``"circle"`` keeps the ellipse inside the crop and leaves the
            corners transparent.

    Returns:
        The event that crops the image.
    """
    options = {
        name: value
        for name, value in (
            ("type", type),
            ("quality", quality),
            ("width", width),
            ("height", height),
            ("shape", shape),
        )
        if value is not None
    }
    values = [LiteralVar.create(value) for value in (src, crop, options)]
    source, area, given = values
    # The import on a page that sends the event itself; from a handler of the
    # backend, the one the cropper on the page left in `refs`.
    cropped = Var(
        f"({_CROP_IMAGE!s} ?? {_CROP_IMAGE_IMPORT!s})",
        _var_data=VarData.merge(
            _CROP_IMAGE._get_all_var_data(), _CROP_IMAGE_IMPORT._get_all_var_data()
        ),
    )
    function = Var(
        f"(async () => {{ const file = await {cropped!s}({source!s}, {area!s}, "
        f"{given!s}); return await new Promise((resolve, reject) => {{ "
        "const reader = new FileReader(); "
        "reader.onload = () => resolve(reader.result); "
        "reader.onerror = () => reject(reader.error); "
        "reader.readAsDataURL(file); }); })",
        _var_data=VarData.merge(
            cropped._get_all_var_data(),
            *(value._get_all_var_data() for value in values),
        ),
    )
    return call_function(function, callback=callback)


class ImageCropper(ComponentNamespace):
    """Choose the part of an image to keep."""

    root = __call__ = staticmethod(ImageCropperRoot.create)
    viewport = staticmethod(ImageCropperViewport.create)
    image = staticmethod(ImageCropperImage.create)
    selection = staticmethod(ImageCropperSelection.create)
    grid = staticmethod(ImageCropperGrid.create)
    handle = staticmethod(ImageCropperHandle.create)
    zoom = staticmethod(ImageCropperZoom.create)
    rotate = staticmethod(ImageCropperRotate.create)
    flip = staticmethod(ImageCropperFlip.create)
    crop_image = staticmethod(crop_image)


image_cropper = ImageCropper()
