# rx.ui.callout

Groups Icon and Text parts of a Callout.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/callout/ui/

## Example

```python
rx.ui.callout(
    "You will need admin privileges to install and access this application.",
    icon="info",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.callout` | `<div>` |   |
| `rx.ui.callout.root` | `<div>` |   |
| `rx.ui.callout.icon` | `<div>` |   |
| `rx.ui.callout.text` | `<p>` |   |

## API Reference

### rx.ui.callout

A short message to attract user's attention.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | Size "1" - "3" |
| `variant` | `"soft" \| "surface" \| "outline"` | Variant of button: "soft" \| "surface" \| "outline" |
| `color_scheme` | `AccentColor` | Override theme color for button |
| `high_contrast` | `bool` | Whether to render the button with higher contrast color against background |
| `text` | `str` | The text of the callout. |
| `icon` | `Component \| str` | The icon of the callout: a Lucide icon name or a component. |

### rx.ui.callout.root

Groups Icon and Text parts of a Callout.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | Size "1" - "3" |
| `variant` | `"soft" \| "surface" \| "outline"` | Variant of button: "soft" \| "surface" \| "outline" |
| `color_scheme` | `AccentColor` | Override theme color for button |
| `high_contrast` | `bool` | Whether to render the button with higher contrast color against background |

### rx.ui.callout.icon

Provides width and height for the icon associated with the callout.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.callout.text

Renders the callout text. This component is based on the p element.

- Renders: `<p>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<p>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
