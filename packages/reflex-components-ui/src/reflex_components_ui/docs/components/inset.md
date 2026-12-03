# rx.ui.inset

Applies a negative margin to allow content to bleed into the surrounding container.

Human docs, with live demos: https://reflex.dev/docs/library/layout/inset/ui/

## Example

```python
rx.ui.card(
    rx.ui.inset(
        rx.image(
            src="https://web.reflex-assets.dev/other/reflex_banner.png",
            alt="Reflex banner image",
            width="100%",
            height="auto",
        ),
        side="top",
        pb="current",
    ),
    rx.ui.text(
        "Reflex is a web framework for building full-stack apps in Python.", size="2"
    ),
    style={"max_width": "320px"},
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.inset` | `<div>` |   |

## API Reference

### rx.ui.inset

Applies a negative margin to allow content to bleed into the surrounding container.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `side` | `Responsive["x" \| "y" \| "top" \| "bottom" \| "right" \| "left"]` | The side |
| `clip` | `Responsive["border-box" \| "padding-box"]` | How to clip the element's content: "border-box" \| "padding-box" |
| `p` | `Responsive[int \| str]` | Padding |
| `px` | `Responsive[int \| str]` | Padding on the x axis |
| `py` | `Responsive[int \| str]` | Padding on the y axis |
| `pt` | `Responsive[int \| str]` | Padding on the top |
| `pr` | `Responsive[int \| str]` | Padding on the right |
| `pb` | `Responsive[int \| str]` | Padding on the bottom |
| `pl` | `Responsive[int \| str]` | Padding on the left |
