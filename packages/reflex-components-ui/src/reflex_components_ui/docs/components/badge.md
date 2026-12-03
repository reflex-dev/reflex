# rx.ui.badge

A stylized badge element.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/badge/ui/

## Example

```python
rx.ui.badge("New")
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.badge` | `<span>` |   |

## API Reference

### rx.ui.badge

A stylized badge element.

- Renders: `<span>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<span>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `variant` | `"solid" \| "soft" \| "surface" \| "outline"` | The variant of the badge |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the badge |
| `color_scheme` | `AccentColor` | Color theme of the badge |
| `high_contrast` | `bool` | Whether to render the badge with higher contrast color against background |
| `radius` | `"none" \| "small" \| "medium" \| "large" \| "full"` | Override theme radius for badge: "none" \| "small" \| "medium" \| "large" \| "full" |
