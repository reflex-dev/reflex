---
components:
  - rx.ui.image_cropper.root
  - rx.ui.image_cropper.viewport
  - rx.ui.image_cropper.image
  - rx.ui.image_cropper.selection
  - rx.ui.image_cropper.grid
  - rx.ui.image_cropper.handle
  - rx.ui.image_cropper.zoom
  - rx.ui.image_cropper.rotate
  - rx.ui.image_cropper.flip
---
```python exec
import reflex as rx

PHOTO = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='640' "
    "height='420'%3E%3Crect width='640' height='420' fill='%23e5e5e5'/%3E"
    "%3Ccircle cx='460' cy='150' r='56' fill='%23fafafa'/%3E%3Cpath d='M0 280 "
    "120 170l110 100 120-130 130 125 90-60 70 40v175H0z' fill='%23a3a3a3'/%3E"
    "%3Cpath d='M0 330l160-80 120 70 150-80 210 85v95H0z' fill='%23525252'/%3E%3C/svg%3E"
)
HANDLES = ["nw", "n", "ne", "e", "se", "s", "sw", "w"]
```

# Image Cropper

`rx.ui.image_cropper` chooses the part of an image to keep, like a profile picture or a cover image, by moving and resizing a selection or by panning and zooming the image under it. It renders the parts of a UI SDK image cropper, whose styles are compiled at build time: UI SDK loads the image, moves the selection with the pointer and the arrow keys (with Shift to move further), resizes it from its handles, zooms with Plus and Minus, the wheel or a pinch, turns the image with R, and says the crop in words as a slider does. [rx.ui](/rx-ui/overview/) covers installing the package.

The crop is a box in the image's own pixels, as a dict: `{"x", "y", "width", "height", "rotation", "flipX", "flipY"}`. `rx.ui.image_cropper.crop_image` cuts it out of the image in the browser.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.image_cropper.root` | a `div`, a group | Holds the crop and the image's `src`. Name it with `aria_label`. |
| `rx.ui.image_cropper.viewport` | a `div` | The area the image shows in, as tall as the image at its width. |
| `rx.ui.image_cropper.image` | an `img` | The image, turned and flipped. Give it `alt`. |
| `rx.ui.image_cropper.selection` | a `div`, a slider | The crop over the image, outlined in the accent color, the image outside it dimmed. |
| `rx.ui.image_cropper.grid` | a `div` | Lines across the selection in thirds, shown while it is dragged. Put it inside the selection. |
| `rx.ui.image_cropper.handle` | a `div`, a slider | Resizes the selection from its `position`, an edge or a corner. Put it beside the selection. |
| `rx.ui.image_cropper.zoom` | an `input` of type range | Zooms from 1, the largest crop, to `max_zoom`. |
| `rx.ui.image_cropper.rotate` | a `button` | Turns the image a quarter clockwise. Shows "Rotate" unless it is given children. |
| `rx.ui.image_cropper.flip` | a `button` | Mirrors the image, left to right or with `direction="vertical"` top to bottom. |

The viewport, the image and the selection are needed; the rest are optional.

## Basic Example

```python demo
rx.ui.image_cropper.root(
    rx.ui.image_cropper.viewport(
        rx.ui.image_cropper.image(alt="Mountains at sunset"),
        rx.ui.image_cropper.selection(rx.ui.image_cropper.grid()),
        *[rx.ui.image_cropper.handle(position=position) for position in HANDLES],
    ),
    rx.ui.flex(
        rx.ui.image_cropper.rotate(),
        rx.ui.image_cropper.flip(),
        rx.ui.image_cropper.flip(direction="vertical"),
        spacing="2",
    ),
    src=PHOTO,
    aria_label="Photo",
    width="360px",
)
```

```python test
def test_ui_image_cropper_box(demo, page):
    cropper = demo.get_by_role("group", name="Photo")
    expect(cropper.get_by_role("img", name="Mountains at sunset")).to_be_visible()
    selection = cropper.get_by_role("slider", name="Crop")
    expect(selection).to_have_attribute(
        "aria-valuetext", "512 by 336 pixels, at 64, 42"
    )
    handles = cropper.locator('[data-slot="image-cropper-handle"]')
    names = handles.evaluate_all("els => els.map(el => el.getAttribute('aria-label'))")
    assert names == [
        "Top left corner",
        "Top edge",
        "Top right corner",
        "Right edge",
        "Bottom right corner",
        "Bottom edge",
        "Bottom left corner",
        "Left edge",
    ]
    expect(cropper.get_by_role("button")).to_have_text([
        "Rotate",
        "Flip",
        "Flip vertically",
    ])
    selection.focus()
    page.keyboard.press("ArrowLeft")
    expect(selection).to_have_attribute(
        "aria-valuetext", "512 by 336 pixels, at 62, 42"
    )
    # Shift moves ten times as far.
    page.keyboard.press("Shift+ArrowUp")
    expect(selection).to_have_attribute(
        "aria-valuetext", "512 by 336 pixels, at 62, 22"
    )
    right = cropper.get_by_role("slider", name="Right edge")
    right.focus()
    page.keyboard.press("ArrowLeft")
    expect(right).to_have_attribute("aria-valuetext", "510 by 336 pixels")
    expect(selection).to_have_attribute(
        "aria-valuetext", "510 by 336 pixels, at 62, 22"
    )
    image = cropper.get_by_role("img", name="Mountains at sunset")
    cropper.get_by_role("button", name="Rotate").click()
    expect(image).to_have_js_property(
        "style.transform", "translate(-50%, -50%) scale(1, 1) rotate(90deg)"
    )
    cropper.get_by_role("button", name="Flip", exact=True).click()
    expect(image).to_have_js_property(
        "style.transform", "translate(-50%, -50%) scale(-1, 1) rotate(90deg)"
    )
    cropper.get_by_role("button", name="Flip vertically").click()
    expect(image).to_have_js_property(
        "style.transform", "translate(-50%, -50%) scale(-1, -1) rotate(90deg)"
    )
```

## An Avatar Editor

`mode="frame"` keeps the selection still and as large as it fits, and pans and zooms the image under it. `shape="circle"` rounds the selection; the crop is still its box. `crop_image` cuts the crop out of the image in the browser, and hands the new image to an event handler as a data URL: pass the same `shape` to keep the corners transparent.

```python demo exec
class UIAvatarState(rx.State):
    crop: dict = {}
    avatar: str = ""

    @rx.event
    def set_crop(self, crop: dict):
        self.crop = crop

    @rx.event
    def set_avatar(self, avatar: str):
        self.avatar = avatar


def ui_avatar_editor():
    return rx.ui.flex(
        rx.ui.image_cropper.root(
            rx.ui.image_cropper.viewport(
                rx.ui.image_cropper.image(alt="Mountains at sunset"),
                rx.ui.image_cropper.selection(),
            ),
            rx.ui.image_cropper.zoom(aria_label="Zoom"),
            src=PHOTO,
            mode="frame",
            shape="circle",
            aspect_ratio=1,
            max_zoom=4,
            on_crop_commit=UIAvatarState.set_crop,
            aria_label="Profile photo",
            width="300px",
        ),
        rx.ui.button(
            "Save Avatar",
            on_click=rx.ui.image_cropper.crop_image(
                PHOTO,
                UIAvatarState.crop,
                UIAvatarState.set_avatar,
                width=128,
                shape="circle",
            ),
        ),
        rx.cond(
            UIAvatarState.avatar,
            rx.image(src=UIAvatarState.avatar, alt="Your new avatar", width="64px"),
        ),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_image_cropper_avatar_editor(demo):
    cropper = demo.get_by_role("group", name="Profile photo")
    expect(cropper).to_have_attribute("data-mode", "frame")
    expect(cropper).to_have_attribute("data-shape", "circle")
    selection = cropper.get_by_role("slider", name="Crop")
    expect(selection).to_have_attribute(
        "aria-valuetext", "420 by 420 pixels, at 110, 0"
    )
    zoom = cropper.get_by_role("slider", name="Zoom")
    expect(zoom).to_have_attribute("aria-valuetext", "100%")
    zoom.fill("2")
    expect(zoom).to_have_attribute("aria-valuetext", "200%")
    expect(selection).to_have_attribute(
        "aria-valuetext", "210 by 210 pixels, at 215, 105"
    )
    avatar = demo.get_by_role("img", name="Your new avatar")
    expect(avatar).to_have_count(0)
    demo.get_by_role("button", name="Save Avatar").click()
    expect(avatar).to_have_attribute(
        "src", re.compile(r"^data:image/png;base64,[\w+/=]+$")
    )
    expect(avatar).to_have_js_property("naturalWidth", 128)
    expect(avatar).to_have_js_property("naturalHeight", 128)
```

## Aspect Ratio and Limits

`aspect_ratio` keeps the crop's width over its height, like `1` for a square or `16 / 9`. Without one the crop is free, and Shift while dragging a handle keeps its ratio. `min_width` and `min_height` stop it getting too small, in image pixels.

```python demo
rx.ui.image_cropper.root(
    rx.ui.image_cropper.viewport(
        rx.ui.image_cropper.image(alt="Mountains at sunset"),
        rx.ui.image_cropper.selection(rx.ui.image_cropper.grid()),
        rx.ui.image_cropper.handle(position="nw"),
        rx.ui.image_cropper.handle(position="se"),
    ),
    src=PHOTO,
    aspect_ratio=16 / 9,
    min_width=64,
    min_height=36,
    aria_label="Cover photo",
    width="360px",
)
```

```python test
def test_ui_image_cropper_aspect_ratio(demo, page):
    cropper = demo.get_by_role("group", name="Cover photo")
    selection = cropper.get_by_role("slider", name="Crop")
    expect(selection).to_have_attribute(
        "aria-valuetext", "512 by 288 pixels, at 64, 66"
    )
    handles = cropper.locator('[data-slot="image-cropper-handle"]')
    names = handles.evaluate_all("els => els.map(el => el.getAttribute('aria-label'))")
    assert names == ["Top left corner", "Bottom right corner"]
    corner = cropper.get_by_role("slider", name="Bottom right corner")
    corner.focus()
    page.keyboard.press("ArrowLeft")
    # The crop keeps its 16 / 9 as it shrinks.
    expect(corner).to_have_attribute("aria-valuetext", "510 by 287 pixels")
    expect(selection).to_have_attribute(
        "aria-valuetext", "510 by 287 pixels, at 64, 66"
    )
```

## Props and Events

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `src` | root | `str` | The image's URL. |
| `crop` | root | `dict` | The crop, with `on_crop_change`. |
| `default_crop` | root | `dict` | The crop at first. Left out, it starts in the middle, four fifths as large as the image allows. |
| `mode` | root | `"box"`, `"frame"` | Move a selection over the image, or pan and zoom the image under a still one. |
| `aspect_ratio` | root | `float` | The crop's width over its height. |
| `shape` | root | `"rectangle"`, `"circle"` | The selection's shape. |
| `min_width`, `min_height` | root | `float` | The smallest the crop gets, in image pixels. |
| `max_zoom` | root | `float` | How far the crop magnifies the image. |
| `disabled` | root | `bool` | Stops every change. |
| `color_scheme` | root | an accent color | The color of the selection and its handles. |
| `alt` | image | `str` | What the image shows. |
| `position` | handle | `"n"`, `"e"`, `"s"`, `"w"`, `"ne"`, `"nw"`, `"se"`, `"sw"` | The edge or corner it resizes. |
| `direction` | flip | `"horizontal"`, `"vertical"` | Which way it mirrors the image. |
| `size`, `variant`, `color_scheme`, `high_contrast`, `radius` | rotate, flip | as `rx.ui.button` | Their look. Soft by default. |

| Event | On | Receives |
| --- | --- | --- |
| `on_crop_change` | root | the crop, on every step of a drag, a key or the wheel, and once the image loads |
| `on_crop_commit` | root | the crop, once the interaction ends: for saving |

`rx.ui.image_cropper.crop_image(src, crop, callback, type=None, quality=None, width=None, height=None, shape=None)` is an event that cuts `crop` out of `src` with UI SDK's `cropImage` and calls `callback` with the image as a data URL. `type` is the image's type, PNG by default; `quality` goes from 0 to 1 for JPEG and WebP; `width` and `height` size the output. A page sends it from an event trigger, and a handler of the backend can return it too, on a page that has a cropper: the cropper is where the backend's event finds `cropImage`.

## Styling

Each part keeps UI SDK's `data-slot` (`image-cropper`, `image-cropper-viewport`, `image-cropper-selection` and so on) and its state attributes: `data-mode`, `data-shape`, `data-loading` until the image loads, `data-error` if it fails, `data-disabled`, and `data-dragging` while a pointer drags; a handle has `data-position`, and a flip button `data-direction`. The viewport's `--image-cropper-aspect-ratio` is the image's ratio once it loads.

```python demo
rx.ui.image_cropper.root(
    rx.ui.image_cropper.viewport(
        rx.ui.image_cropper.image(alt="Mountains at sunset"),
        rx.ui.image_cropper.selection(
            style={
                "border_style": "dashed",
                "box_shadow": "0 0 0 9999px rgba(0, 0, 0, 0.3)",
            }
        ),
    ),
    src=PHOTO,
    color_scheme="grass",
    aria_label="Photo",
    width="360px",
)
```

```python test
def test_ui_image_cropper_styled_selection(demo):
    cropper = demo.get_by_role("group", name="Photo")
    selection = cropper.get_by_role("slider", name="Crop")
    expect(selection).to_have_attribute(
        "aria-valuetext", "512 by 336 pixels, at 64, 42"
    )
    expect(selection).to_have_css("border-top-style", "dashed")
    expect(selection).to_have_css("box-shadow", "rgba(0, 0, 0, 0.3) 0px 0px 0px 9999px")
    expect(cropper.locator('[data-slot="image-cropper-handle"]')).to_have_count(0)
```
