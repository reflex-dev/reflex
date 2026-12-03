# rx.ui.list

Base class for ordered and unordered lists.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/list/ui/

## Example

```python
rx.ui.flex(
    rx.ui.list.unordered(
        rx.ui.list.item("Example 1"),
        rx.ui.list.item("Example 2"),
        rx.ui.list.item("Example 3"),
    ),
    rx.ui.list.ordered(
        rx.ui.list.item("First"),
        rx.ui.list.item("Second"),
        rx.ui.list.item("Third"),
    ),
    spacing="6",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.list` | `<ul>` |   |
| `rx.ui.list.item` | `<li>` |   |
| `rx.ui.list.ordered` | `<ol>` |   |
| `rx.ui.list.unordered` | `<ul>` |   |

## API Reference

### rx.ui.list

Base class for ordered and unordered lists.

- Renders: `<ul>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<ul>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `list_style_type` | `"armenian" \| "decimal" \| "decimal-leading-zero" \| "georgian" \| "hiragana" \| "katakana" \| "lower-alpha" \| "lower-greek" \| "lower-latin" \| "lower-roman" \| "none" \| "upper-alpha" \| "upper-latin" \| "upper-roman" \| "circle" \| "disc" \| "none" \| "square"` | The style of the list. Default to "none". |
| `items` | `Iterable` | A list of items to add to the list. |

### rx.ui.list.item

Display an item of an ordered or unordered list.

- Renders: `<li>`.
- Also created by `rx.ui.list_item`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<li>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.list.ordered

Display an ordered list.

- Renders: `<ol>`.
- Also created by `rx.ui.ordered_list`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<ol>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `reversed` | `bool` | Reverses the order of the list. |
| `start` | `int` | Specifies the start value of the first list item in an ordered list. |
| `type` | `"1" \| "a" \| "A" \| "i" \| "I"` | Specifies the kind of marker to use in the list (letters or numbers). |
| `list_style_type` | `"armenian" \| "decimal" \| "decimal-leading-zero" \| "georgian" \| "hiragana" \| "katakana" \| "lower-alpha" \| "lower-greek" \| "lower-latin" \| "lower-roman" \| "none" \| "upper-alpha" \| "upper-latin" \| "upper-roman" \| "circle" \| "disc" \| "none" \| "square"` | The style of the list. Default to "none". |
| `items` | `Iterable` | A list of items to add to the list. |

### rx.ui.list.unordered

Display an unordered list.

- Renders: `<ul>`.
- Also created by `rx.ui.unordered_list`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<ul>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `list_style_type` | `"armenian" \| "decimal" \| "decimal-leading-zero" \| "georgian" \| "hiragana" \| "katakana" \| "lower-alpha" \| "lower-greek" \| "lower-latin" \| "lower-roman" \| "none" \| "upper-alpha" \| "upper-latin" \| "upper-roman" \| "circle" \| "disc" \| "none" \| "square"` | The style of the list. Default to "none". |
| `items` | `Iterable` | A list of items to add to the list. |
