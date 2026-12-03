# rx.ui.avatar

An image element with a fallback for representing the user.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/avatar/ui/

## Example

```python
rx.ui.flex(
    rx.ui.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
    ),
    rx.ui.avatar(fallback="RX"),
    rx.ui.avatar(fallback="RX", variant="solid", radius="full"),
    spacing="3",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.avatar` | UI SDK's `Avatar` `[data-slot="avatar"]` |   |

## API Reference

### rx.ui.avatar

An image element with a fallback for representing the user.

- Renders: UI SDK's `Avatar` `[data-slot="avatar"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Avatar` `[data-slot="avatar"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `variant` | `"solid" \| "soft"` | The variant of the avatar |
| `size` | `Responsive["1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | The size of the avatar: "1" - "9" |
| `color_scheme` | `AccentColor` | Color theme of the avatar |
| `high_contrast` | `bool` | Whether to render the avatar with higher contrast color against background |
| `radius` | `"none" \| "small" \| "medium" \| "large" \| "full"` | Override theme radius for avatar: "none" \| "small" \| "medium" \| "large" \| "full" |
| `src` | `str` | The src of the avatar image |
| `alt` | `str` | Alternative text for the avatar image. Use "" for a decorative image whose name is already shown next to it. |
| `fallback` | `str` | The rendered fallback text |

Styling hooks:

- Selector: `[data-slot="avatar"]`
- `data-loading-status` (`idle`, `loading`, `loaded`, `error`): Where the image is: no image yet, loading, loaded, or failed.
- rx.ui's own styles select it by `[data-letters='1']`, `[data-letters='2']`.
