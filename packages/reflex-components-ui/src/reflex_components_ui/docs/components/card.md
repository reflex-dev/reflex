# rx.ui.card

Container that groups related content and actions.

Human docs, with live demos: https://reflex.dev/docs/library/layout/card/ui/

## Example

```python
rx.ui.card(
    rx.ui.flex(
        rx.ui.avatar(fallback="RX", size="3"),
        rx.ui.box(
            rx.ui.heading("Quick Start", size="3", as_="h3"),
            rx.ui.text(
                "Get started with Reflex in 5 minutes.", size="2", color_scheme="gray"
            ),
        ),
        spacing="3",
        align="center",
    ),
    style={"max_width": "360px"},
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.card` | `<div>` |   |

## API Reference

### rx.ui.card

Container that groups related content and actions.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4" \| "5"]` | Card size: "1" - "5" |
| `variant` | `"surface" \| "classic" \| "ghost"` | Variant of Card: "surface" \| "classic" \| "ghost" |

Styling hooks:

- rx.ui's own styles select it by `:disabled`, `[data-disabled]`, `:any-link`, `:focus-visible`, `[data-state='open']`, `[data-open]`, `:active`, `:hover`.
