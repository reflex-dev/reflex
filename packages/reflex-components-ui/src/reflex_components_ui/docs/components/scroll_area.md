# rx.ui.scroll_area

Custom styled, cross-browser scrollable area using native functionality.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/scroll_area/ui/

## Example

```python
rx.ui.scroll_area(
    rx.ui.flex(
        *[
            rx.ui.text(
                "Three fundamental aspects of typography are legibility, readability, and aesthetics. "
                "Legibility describes how easily individual characters can be distinguished from one another."
            )
            for _ in range(4)
        ],
        direction="column",
        spacing="4",
    ),
    scrollbars="vertical",
    style={"height": "180px", "max_width": "420px"},
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.scroll_area` | `<div>` |   |

## API Reference

### rx.ui.scroll_area

Custom styled, cross-browser scrollable area using native functionality.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `scrollbars` | `"both" \| "horizontal" \| "vertical"` | The alignment of the scroll area |
| `type` | `"always" \| "auto" \| "hover" \| "scroll"` | Describes the nature of scrollbar visibility, similar to how the scrollbar preferences in MacOS control visibility of native scrollbars. "auto" \| "always" \| "scroll" \| "hover" |
| `scroll_hide_delay` | `int` | If type is set to either "scroll" or "hover", this prop determines the length of time, in milliseconds, before the scrollbars are hidden after the user stops interacting with scrollbars. |

Styling hooks:

- rx.ui's own styles select it by `:focus-visible`.
