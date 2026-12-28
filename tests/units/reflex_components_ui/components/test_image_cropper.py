"""Tests for reflex_components_ui.components.image_cropper."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

IMAGE_CROPPER = "@ui-sdk/react@0.1.0-beta.17/image-cropper"
IMAGE = "@ui-sdk/react@0.1.0-beta.17/image"

STATE = (
    "reflex___state____state.tests___units___reflex_components_ui___"
    "components___test_image_cropper____image_cropper_state"
)
# The same state, as a value bound to it reads it.
BOUND = (
    "reflex___state____state__tests___units___reflex_components_ui___"
    "components___test_image_cropper____image_cropper_state"
)


class ImageCropperState(rx.State):
    """What an image cropper is bound to."""

    crop: dict[str, float] = {"x": 0, "y": 0, "width": 10, "height": 10}
    avatar: str = ""
    direction: str = "vertical"

    @rx.event
    def set_crop(self, crop: dict[str, Any]):
        """Follow the cropper.

        Args:
            crop: The crop, in the image's own pixels.
        """
        self.crop = crop

    @rx.event
    def set_avatar(self, avatar: str):
        """Keep the image cut out of the photo.

        Args:
            avatar: The image, as a data URL.
        """
        self.avatar = avatar


def _text(name: str, class_name: str, text: str, *props: str) -> dict[str, Any]:
    """The render of a button of the cropper that shows text.

    Args:
        name: The name of the part.
        class_name: The prop of its class names.
        text: What it shows.
        *props: Its other props, in order.

    Returns:
        The render.
    """
    return {
        "name": name,
        "props": [class_name, *props],
        "children": [{"contents": f'"{text}"'}],
    }


def test_image_cropper(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The parts are those of UI SDK, with its props under its names.

    ``direction`` reaches UI SDK rather than the flex direction, and the
    buttons say what they do when they are given nothing.
    """
    cropper = rx.ui.image_cropper
    component = cropper.root(
        cropper.viewport(
            cropper.image(alt="Mountains"),
            cropper.selection(cropper.grid()),
            cropper.handle(position="se"),
        ),
        cropper.zoom(aria_label="Zoom"),
        cropper.rotate(),
        cropper.flip("Mirror", size="1", variant="outline"),
        cropper.flip(direction="vertical"),
        src="/photo.png",
        default_crop={"x": 10, "y": 20, "width": 300, "height": 300},
        aspect_ratio=1,
        min_width=64,
        min_height=64,
        max_zoom=4,
        shape="circle",
        mode="frame",
        disabled=False,
    )
    assert component.render() == {
        "name": "UISDKImageCropper",
        "props": [
            "aspectRatio:1",
            "className:sx_ab3ee3217d_c",
            'defaultCrop:({ ["x"] : 10, ["y"] : 20, ["width"] : 300, ["height"] : 300 })',
            "disabled:false",
            "maxZoom:4",
            "minHeight:64",
            "minWidth:64",
            'mode:"frame"',
            'shape:"circle"',
            'src:"/photo.png"',
        ],
        "children": [
            {
                "name": "UISDKImageCropperViewport",
                "props": ["className:sx_e1bd0dd42f_c"],
                "children": [
                    {
                        "name": "UISDKImageCropperImage",
                        "props": ['alt:"Mountains"', "className:sx_e3a0783adf_c"],
                        "children": [],
                    },
                    {
                        "name": "UISDKImageCropperSelection",
                        "props": ["className:sx_f3c2577ef8_c"],
                        "children": [
                            {
                                "name": "UISDKImageCropperGrid",
                                "props": ["className:sx_04a7369491_c"],
                                "children": [],
                            }
                        ],
                    },
                    {
                        "name": "UISDKImageCropperHandle",
                        "props": ["className:sx_0f439edd00_c", 'position:"se"'],
                        "children": [],
                    },
                ],
            },
            {
                "name": "UISDKImageCropperZoom",
                "props": ['"aria-label":"Zoom"', "className:sx_2c937a47c1_c"],
                "children": [],
            },
            _text("UISDKImageCropperRotate", "className:sx_fe2149b2a6_c", "Rotate"),
            _text("UISDKImageCropperFlip", "className:sx_27269ba848_c", "Mirror"),
            _text(
                "UISDKImageCropperFlip",
                "className:sx_fe2149b2a6_c",
                "Flip vertically",
                'direction:"vertical"',
            ),
        ],
    }
    styles = declared_styles(component)
    viewport, selection, grid, handle, rotate = (
        styles[1],
        styles[3],
        styles[4],
        styles[5],
        styles[7],
    )
    assert (
        viewport["aspectRatio"],
        selection["borderTopColor"],
        selection["borderTopLeftRadius"],
        selection["boxShadow"],
        grid["opacity"],
        handle["translate"],
        rotate["backgroundColor"]["default"],
    ) == (
        "var(--image-cropper-aspect-ratio, 3 / 2)",
        "var(--accent-9)",
        {"default": "0", "[data-shape='circle']": "50%"},
        "0 0 0 9999px var(--black-a8)",
        {"default": "0", "[data-dragging]": "1"},
        "-50% -50%",
        "var(--accent-a3)",
    )


def test_image_cropper_bound_to_state(ui_plugin: UIPlugin):
    """A cropper bound to state takes its crop, and hands each change to its handlers."""
    component = rx.ui.image_cropper.root(
        crop=ImageCropperState.crop,
        on_crop_change=ImageCropperState.set_crop,
        on_crop_commit=ImageCropperState.set_crop,
    )
    # The details of a change follow the crop.
    event = (
        f'((_ev_0, _ev_1) => (addEvents([(ReflexEvent("{STATE}.set_crop", '
        '({ ["crop"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], ({  }))))'
    )
    assert component.render()["props"] == [
        "className:sx_ab3ee3217d_c",
        (
            "crop:reflex___state____state__tests___units___reflex_components_ui___"
            "components___test_image_cropper____image_cropper_state.crop_rx_state_"
        ),
        f"onCropChange:{event}",
        f"onCropCommit:{event}",
        # Bound to state, it is shown the crop it last reported until state answers.
        "rxAs:UISDKImageCropper",
        'rxChange:"onCropChange"',
        'rxValue:"crop"',
    ]


def test_crop_image_hands_the_image_to_a_handler(ui_plugin: UIPlugin):
    """``crop_image`` calls UI SDK's ``cropImage``, imported from its own entry, and hands a data URL over."""
    button = rx.ui.button(
        "Save",
        on_click=rx.ui.image_cropper.crop_image(
            "/photo.png",
            {"x": 0, "y": 0, "width": 8, "height": 8},
            ImageCropperState.set_avatar,
            type="image/webp",
            quality=0.8,
            width=128,
            height=128,
            shape="circle",
        ),
    )
    assert button.render()["props"][1] == (
        'onClick:((_e) => (addEvents([(ReflexEvent("_call_function", '
        '({ ["function"] : (async () => { const file = await '
        '(refs["__ui_sdk_crop_image"] ?? UISDKcropImage)('
        '"/photo.png", ({ ["x"] : 0, ["y"] : 0, ["width"] : 8, ["height"] : 8 }), '
        '({ ["type"] : "image/webp", ["quality"] : 0.8, ["width"] : 128, '
        '["height"] : 128, ["shape"] : "circle" })); return await new Promise('
        "(resolve, reject) => { const reader = new FileReader(); "
        "reader.onload = () => resolve(reader.result); "
        "reader.onerror = () => reject(reader.error); "
        'reader.readAsDataURL(file); }); }), ["callback"] : "(_result) => '
        '{addEvents([ReflexEvent(\\"'
        f"{STATE}.set_avatar"
        '\\", {avatar:_result})])}" }), ({  })))], [_e], ({  }))))'
    )
    assert {
        module: names
        for module, names in button._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/button": [
            ImportVar(tag="Button", alias="UISDKButton")
        ],
        IMAGE: [ImportVar(tag="cropImage", alias="UISDKcropImage")],
    }
    assert button._get_all_imports()["$/utils/refs"] == [ImportVar(tag="refs")]


def test_image_cropper_leaves_crop_image_for_the_backend(ui_plugin: UIPlugin):
    """A cropper leaves ``cropImage`` in ``refs``, where an event a backend handler returns finds it."""
    component = rx.ui.image_cropper.root(src="/photo.png")
    assert [str(hook) for hook in component._get_all_hooks()] == [
        'refs["__ui_sdk_crop_image"] = UISDKcropImage;'
    ]
    imports = component._get_all_imports()
    assert (imports["$/utils/refs"], imports[IMAGE]) == (
        [ImportVar(tag="refs")],
        [ImportVar(tag="cropImage", alias="UISDKcropImage")],
    )


def test_image_cropper_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a cropper imports the parts it renders from their own entry."""
    cropper = rx.ui.image_cropper
    component = cropper.root(
        cropper.viewport(cropper.image(alt="A"), cropper.selection()), src="/a.png"
    )
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        IMAGE_CROPPER: [
            ImportVar(tag="ImageCropper", alias="UISDKImageCropper"),
            ImportVar(tag="ImageCropperViewport", alias="UISDKImageCropperViewport"),
            ImportVar(tag="ImageCropperImage", alias="UISDKImageCropperImage"),
            ImportVar(tag="ImageCropperSelection", alias="UISDKImageCropperSelection"),
        ],
        # What it leaves for an event of the backend that crops the image.
        IMAGE: [ImportVar(tag="cropImage", alias="UISDKcropImage")],
    }


def test_image_cropper_refuses_a_shape_it_does_not_have(ui_plugin: UIPlugin):
    """A value a variant does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.image_cropper.flip(direction="diagonal")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.image_cropper.flip: unknown direction "diagonal". The values are '
        '"horizontal", "vertical".'
    )


def test_image_cropper_flip_bound_to_state_says_which_way(ui_plugin: UIPlugin):
    """A flip button whose direction is bound to state builds, and its label follows the direction."""
    flip = rx.ui.image_cropper.flip(
        direction=ImageCropperState.direction  # pyright: ignore[reportArgumentType]
    )
    direction = f"{BOUND}.direction_rx_state_"
    assert flip.render() == {
        "name": "UISDKImageCropperFlip",
        "props": [
            "className:sx_fe2149b2a6_c",
            f"direction:{direction}",
        ],
        "children": [
            {
                "contents": (
                    f'(({direction}?.valueOf?.() === "vertical"?.valueOf?.()) '
                    '? "Flip vertically" : "Flip")'
                )
            }
        ],
    }
