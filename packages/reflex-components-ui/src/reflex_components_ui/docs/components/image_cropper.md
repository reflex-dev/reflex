# rx.ui.image_cropper

The cropper: holds the crop and the image's ``src``, and groups its parts.

Human docs, with live demos: https://reflex.dev/docs/library/media/image_cropper/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.image_cropper` | UI SDK's `ImageCropper` `[data-slot="image-cropper"]` |   |
| `rx.ui.image_cropper.root` | UI SDK's `ImageCropper` `[data-slot="image-cropper"]` |   |
| `rx.ui.image_cropper.viewport` | UI SDK's `ImageCropperViewport` `[data-slot="image-cropper-viewport"]` |   |
| `rx.ui.image_cropper.image` | UI SDK's `ImageCropperImage` `[data-slot="image-cropper-image"]` |   |
| `rx.ui.image_cropper.selection` | UI SDK's `ImageCropperSelection` `[data-slot="image-cropper-selection"]` |   |
| `rx.ui.image_cropper.grid` | UI SDK's `ImageCropperGrid` `[data-slot="image-cropper-grid"]` |   |
| `rx.ui.image_cropper.handle` | UI SDK's `ImageCropperHandle` `[data-slot="image-cropper-handle"]` |   |
| `rx.ui.image_cropper.zoom` | UI SDK's `ImageCropperZoom` `[data-slot="image-cropper-zoom"]` |   |
| `rx.ui.image_cropper.rotate` | UI SDK's `ImageCropperRotate` `[data-slot="image-cropper-rotate"]` |   |
| `rx.ui.image_cropper.flip` | UI SDK's `ImageCropperFlip` `[data-slot="image-cropper-flip"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_crop_change` | `rx.ui.image_cropper`, `rx.ui.image_cropper.root` | `dict[str, Any]`, `ChangeDetails` | Fired while the crop changes, on every step of a drag, a key or the wheel, and once the image loads, with the crop. |
| `on_crop_commit` | `rx.ui.image_cropper`, `rx.ui.image_cropper.root` | `dict[str, Any]`, `ChangeDetails` | Fired once an interaction that changed the crop ends, with the crop. For saving. |

## API Reference

### rx.ui.image_cropper

The cropper: holds the crop and the image's ``src``, and groups its parts.

- Renders: UI SDK's `ImageCropper` `[data-slot="image-cropper"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ImageCropper` `[data-slot="image-cropper"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `src` | `str` | The image's URL, like the URL of an upload or a data URL. |
| `crop` | `dict[str, Any]` | The crop, in the image's own pixels: {"x", "y", "width", "height"}, with "rotation" (0, 90, 180 or 270), "flipX" and "flipY". Pass it with on_crop_change to control the cropper. |
| `default_crop` | `dict[str, Any]` | The crop at first, when uncontrolled. Left out, it starts in the middle at aspect_ratio, four fifths as large as the image allows. |
| `mode` | `"box" \| "frame"` | "box" moves and resizes a selection over the whole image; "frame" keeps the selection still and pans and zooms the image under it, like an avatar editor. |
| `aspect_ratio` | `float` | Keeps the crop's width over its height, like 1 for a square or 16 / 9. |
| `shape` | `"circle" \| "rectangle"` | The selection's shape. A circle is still a box to the crop. |
| `min_width` | `float` | The narrowest the crop gets, in image pixels. |
| `min_height` | `float` | The shortest the crop gets, in image pixels. |
| `max_zoom` | `float` | How far the crop magnifies the image, where 1 is the largest crop the image allows. |
| `disabled` | `bool` | Stops every change: the selection cannot be focused, and the buttons and zoom are disabled. |
| `color_scheme` | `AccentColor` | The accent color of the selection and its handles. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_crop_change` | `dict[str, Any]`, `ChangeDetails` | Fired while the crop changes, on every step of a drag, a key or the wheel, and once the image loads, with the crop. |
| `on_crop_commit` | `dict[str, Any]`, `ChangeDetails` | Fired once an interaction that changed the crop ends, with the crop. For saving. |

Styling hooks:

- Selector: `[data-slot="image-cropper"]`
- `data-mode` (`box`, `frame`): How the crop changes.
- `data-shape` (`rectangle`, `circle`): The selection's shape.
- `data-loading`: Present until the image loads, while nothing can change.
- `data-disabled`: Present when the cropper is disabled.
- `data-error`: Present when the image failed to load.
- `data-dragging`: Present while a pointer drags the selection, the image or, on a handle, that handle. Show the grid with it.

### rx.ui.image_cropper.root

The cropper: holds the crop and the image's ``src``, and groups its parts.

- Renders: UI SDK's `ImageCropper` `[data-slot="image-cropper"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ImageCropper` `[data-slot="image-cropper"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `src` | `str` | The image's URL, like the URL of an upload or a data URL. |
| `crop` | `dict[str, Any]` | The crop, in the image's own pixels: {"x", "y", "width", "height"}, with "rotation" (0, 90, 180 or 270), "flipX" and "flipY". Pass it with on_crop_change to control the cropper. |
| `default_crop` | `dict[str, Any]` | The crop at first, when uncontrolled. Left out, it starts in the middle at aspect_ratio, four fifths as large as the image allows. |
| `mode` | `"box" \| "frame"` | "box" moves and resizes a selection over the whole image; "frame" keeps the selection still and pans and zooms the image under it, like an avatar editor. |
| `aspect_ratio` | `float` | Keeps the crop's width over its height, like 1 for a square or 16 / 9. |
| `shape` | `"circle" \| "rectangle"` | The selection's shape. A circle is still a box to the crop. |
| `min_width` | `float` | The narrowest the crop gets, in image pixels. |
| `min_height` | `float` | The shortest the crop gets, in image pixels. |
| `max_zoom` | `float` | How far the crop magnifies the image, where 1 is the largest crop the image allows. |
| `disabled` | `bool` | Stops every change: the selection cannot be focused, and the buttons and zoom are disabled. |
| `color_scheme` | `AccentColor` | The accent color of the selection and its handles. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_crop_change` | `dict[str, Any]`, `ChangeDetails` | Fired while the crop changes, on every step of a drag, a key or the wheel, and once the image loads, with the crop. |
| `on_crop_commit` | `dict[str, Any]`, `ChangeDetails` | Fired once an interaction that changed the crop ends, with the crop. For saving. |

Styling hooks:

- Selector: `[data-slot="image-cropper"]`
- `data-mode` (`box`, `frame`): How the crop changes.
- `data-shape` (`rectangle`, `circle`): The selection's shape.
- `data-loading`: Present until the image loads, while nothing can change.
- `data-disabled`: Present when the cropper is disabled.
- `data-error`: Present when the image failed to load.
- `data-dragging`: Present while a pointer drags the selection, the image or, on a handle, that handle. Show the grid with it.

### rx.ui.image_cropper.viewport

The area the image shows in, as tall as the image at its width once it loads.

- Renders: UI SDK's `ImageCropperViewport` `[data-slot="image-cropper-viewport"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ImageCropperViewport` `[data-slot="image-cropper-viewport"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="image-cropper-viewport"]`
- `data-mode` (`box`, `frame`): How the crop changes.
- `data-shape` (`rectangle`, `circle`): The selection's shape.
- `data-loading`: Present until the image loads, while nothing can change.
- `data-disabled`: Present when the cropper is disabled.
- `data-error`: Present when the image failed to load.
- `data-dragging`: Present while a pointer drags the selection, the image or, on a handle, that handle. Show the grid with it.
- rx.ui's own styles select it by `[data-disabled]`.

### rx.ui.image_cropper.image

The image, turned and flipped.

- Renders: UI SDK's `ImageCropperImage` `[data-slot="image-cropper-image"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ImageCropperImage` `[data-slot="image-cropper-image"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `alt` | `str` | What the image shows, for assistive technology. |

Styling hooks:

- Selector: `[data-slot="image-cropper-image"]`
- `data-mode` (`box`, `frame`): How the crop changes.
- `data-shape` (`rectangle`, `circle`): The selection's shape.
- `data-loading`: Present until the image loads, while nothing can change.
- `data-disabled`: Present when the cropper is disabled.
- `data-error`: Present when the image failed to load.

### rx.ui.image_cropper.selection

The crop over the image: a slider to drag or move with the arrow keys.

- Renders: UI SDK's `ImageCropperSelection` `[data-slot="image-cropper-selection"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ImageCropperSelection` `[data-slot="image-cropper-selection"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="image-cropper-selection"]`
- `data-mode` (`box`, `frame`): How the crop changes.
- `data-shape` (`rectangle`, `circle`): The selection's shape.
- `data-loading`: Present until the image loads, while nothing can change.
- `data-disabled`: Present when the cropper is disabled.
- `data-error`: Present when the image failed to load.
- `data-dragging`: Present while a pointer drags the selection, the image or, on a handle, that handle. Show the grid with it.
- rx.ui's own styles select it by `[data-shape='circle']`, `[data-mode='frame']`, `[data-disabled]`, `:focus-visible`.

### rx.ui.image_cropper.grid

Lines across the selection in thirds, shown while it is dragged.

- Renders: UI SDK's `ImageCropperGrid` `[data-slot="image-cropper-grid"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ImageCropperGrid` `[data-slot="image-cropper-grid"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="image-cropper-grid"]`
- `data-mode` (`box`, `frame`): How the crop changes.
- `data-shape` (`rectangle`, `circle`): The selection's shape.
- `data-loading`: Present until the image loads, while nothing can change.
- `data-disabled`: Present when the cropper is disabled.
- `data-error`: Present when the image failed to load.
- `data-dragging`: Present while a pointer drags the selection, the image or, on a handle, that handle. Show the grid with it.
- rx.ui's own styles select it by `[data-dragging]`.

### rx.ui.image_cropper.handle

Resizes the selection from one edge or corner: it goes beside the selection, not in it.

- Renders: UI SDK's `ImageCropperHandle` `[data-slot="image-cropper-handle"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ImageCropperHandle` `[data-slot="image-cropper-handle"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `position` | `"e" \| "n" \| "ne" \| "nw" \| "s" \| "se" \| "sw" \| "w"` | The edge or corner it resizes, like "nw" for the top left corner. |

Styling hooks:

- Selector: `[data-slot="image-cropper-handle"]`
- `data-position` (`n`, `e`, `s`, `w`, `ne`, `nw`, `se`, `sw`): The edge or corner the handle resizes.
- `data-mode` (`box`, `frame`): How the crop changes.
- `data-shape` (`rectangle`, `circle`): The selection's shape.
- `data-loading`: Present until the image loads, while nothing can change.
- `data-disabled`: Present when the cropper is disabled.
- `data-error`: Present when the image failed to load.
- `data-dragging`: Present while a pointer drags the selection, the image or, on a handle, that handle. Show the grid with it.
- rx.ui's own styles select it by `[data-position='ne']`, `[data-position='sw']`, `[data-position='n']`, `[data-position='s']`, `[data-position='e']`, `[data-position='w']`, `[data-disabled]`, `:focus-visible`.

### rx.ui.image_cropper.zoom

A range input from 1, the largest crop, to max_zoom.

- Renders: UI SDK's `ImageCropperZoom` `[data-slot="image-cropper-zoom"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ImageCropperZoom` `[data-slot="image-cropper-zoom"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="image-cropper-zoom"]`
- `data-mode` (`box`, `frame`): How the crop changes.
- `data-shape` (`rectangle`, `circle`): The selection's shape.
- `data-loading`: Present until the image loads, while nothing can change.
- `data-disabled`: Present when the cropper is disabled.
- `data-error`: Present when the image failed to load.
- rx.ui's own styles select it by `[data-disabled]`.

### rx.ui.image_cropper.rotate

Turns the image a quarter clockwise.

- Renders: UI SDK's `ImageCropperRotate` `[data-slot="image-cropper-rotate"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ImageCropperRotate` `[data-slot="image-cropper-rotate"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | The size of the button: "1" - "4". |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | The variant of the button: "classic" \| "solid" \| "soft" \| "surface" \| "outline" \| "ghost". Soft by default. |
| `color_scheme` | `AccentColor` | The color of the button. |
| `high_contrast` | `bool` | Whether the button has a higher contrast color against the background. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the button. |

Styling hooks:

- Selector: `[data-slot="image-cropper-rotate"]`
- `data-mode` (`box`, `frame`): How the crop changes.
- `data-shape` (`rectangle`, `circle`): The selection's shape.
- `data-loading`: Present until the image loads, while nothing can change.
- `data-disabled`: Present when the cropper is disabled.
- `data-error`: Present when the image failed to load.
- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.

### rx.ui.image_cropper.flip

Mirrors the image left to right, or top to bottom.

- Renders: UI SDK's `ImageCropperFlip` `[data-slot="image-cropper-flip"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ImageCropperFlip` `[data-slot="image-cropper-flip"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | The size of the button: "1" - "4". |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | The variant of the button: "classic" \| "solid" \| "soft" \| "surface" \| "outline" \| "ghost". Soft by default. |
| `color_scheme` | `AccentColor` | The color of the button. |
| `high_contrast` | `bool` | Whether the button has a higher contrast color against the background. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the button. |
| `direction` | `"horizontal" \| "vertical"` | Which way it mirrors the image: "horizontal" (left to right) or "vertical". |

Styling hooks:

- Selector: `[data-slot="image-cropper-flip"]`
- `data-direction` (`horizontal`, `vertical`): Which way the button mirrors the image.
- `data-mode` (`box`, `frame`): How the crop changes.
- `data-shape` (`rectangle`, `circle`): The selection's shape.
- `data-loading`: Present until the image loads, while nothing can change.
- `data-disabled`: Present when the cropper is disabled.
- `data-error`: Present when the image failed to load.
- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.
