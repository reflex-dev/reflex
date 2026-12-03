# rx.ui.text

A foundational text primitive: a ``p``, or the element ``as_`` names.

Human docs, with live demos: https://reflex.dev/docs/library/typography/text/ui/

## Example

```python
rx.ui.text("The quick brown fox jumps over the lazy dog.")
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.text` | `<p>` |   |
| `rx.ui.text.em` | `<em>` |   |
| `rx.ui.text.kbd` | `<kbd>` |   |
| `rx.ui.text.quote` | `<q>` |   |
| `rx.ui.text.strong` | `<strong>` |   |
| `rx.ui.text.span` | `<span>` |   |

## API Reference

### rx.ui.text

A foundational text primitive: a ``p``, or the element ``as_`` names.

- Renders: `<p>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<p>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `truncate` | `bool` | Whether to cut the text off at the end of one line, with an ellipsis |
| `wrap` | `Responsive["balance" \| "nowrap" \| "pretty" \| "wrap"]` | How the text wraps: "wrap" \| "nowrap" \| "pretty" \| "balance" |
| `as_` | `"abbr" \| "b" \| "cite" \| "del" \| "div" \| "em" \| "i" \| "ins" \| "kbd" \| "label" \| "mark" \| "p" \| "s" \| "samp" \| "span" \| "sub" \| "sup" \| "u"` | Change the default rendered element into a semantically appropriate alternative (cannot be used with asChild) |
| `size` | `Responsive["1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Text size: "1" - "9" |
| `weight` | `Responsive["bold" \| "light" \| "medium" \| "regular"]` | Thickness of text: "light" \| "regular" \| "medium" \| "bold" |
| `align` | `Responsive["center" \| "left" \| "right"]` | Alignment of text in element: "left" \| "center" \| "right" |
| `trim` | `Responsive["both" \| "end" \| "normal" \| "start"]` | Removes the leading trim space: "normal" \| "start" \| "end" \| "both" |
| `color_scheme` | `AccentColor` | Overrides the accent color inherited from the Theme. |
| `high_contrast` | `bool` | Whether to render the text with higher contrast color |
| `html_for` | `str` | The id of the control a label names, when as_ is "label". |
| `form` | `str` | Associates a label with a form (by id), when as_ is "label". |

Styling hooks:

- rx.ui's own styles select it by `:active`.

### rx.ui.text.em

Marks text to stress emphasis.

- Renders: `<em>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<em>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `truncate` | `bool` | Whether to cut the text off at the end of one line, with an ellipsis |
| `wrap` | `Responsive["balance" \| "nowrap" \| "pretty" \| "wrap"]` | How the text wraps: "wrap" \| "nowrap" \| "pretty" \| "balance" |

### rx.ui.text.kbd

Represents keyboard input or a hotkey.

- Renders: `<kbd>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<kbd>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `"1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"` | Text size: "1" - "9" |

### rx.ui.text.quote

A short inline quotation.

- Renders: `<q>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<q>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `cite` | `str` | Specifies the source URL of the quote. |
| `truncate` | `bool` | Whether to cut the text off at the end of one line, with an ellipsis |
| `wrap` | `Responsive["balance" \| "nowrap" \| "pretty" \| "wrap"]` | How the text wraps: "wrap" \| "nowrap" \| "pretty" \| "balance" |

### rx.ui.text.strong

Marks text to signify strong importance.

- Renders: `<strong>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<strong>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `truncate` | `bool` | Whether to cut the text off at the end of one line, with an ellipsis |
| `wrap` | `Responsive["balance" \| "nowrap" \| "pretty" \| "wrap"]` | How the text wraps: "wrap" \| "nowrap" \| "pretty" \| "balance" |

### rx.ui.text.span

A variant of text rendering as a ``span`` element.

- Renders: `<span>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<span>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `truncate` | `bool` | Whether to cut the text off at the end of one line, with an ellipsis |
| `wrap` | `Responsive["balance" \| "nowrap" \| "pretty" \| "wrap"]` | How the text wraps: "wrap" \| "nowrap" \| "pretty" \| "balance" |
| `as_` | `"abbr" \| "b" \| "cite" \| "del" \| "div" \| "em" \| "i" \| "ins" \| "kbd" \| "label" \| "mark" \| "p" \| "s" \| "samp" \| "span" \| "sub" \| "sup" \| "u"` |   |
| `size` | `Responsive["1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Text size: "1" - "9" |
| `weight` | `Responsive["bold" \| "light" \| "medium" \| "regular"]` | Thickness of text: "light" \| "regular" \| "medium" \| "bold" |
| `align` | `Responsive["center" \| "left" \| "right"]` | Alignment of text in element: "left" \| "center" \| "right" |
| `trim` | `Responsive["both" \| "end" \| "normal" \| "start"]` | Removes the leading trim space: "normal" \| "start" \| "end" \| "both" |
| `color_scheme` | `AccentColor` | Overrides the accent color inherited from the Theme. |
| `high_contrast` | `bool` | Whether to render the text with higher contrast color |
| `html_for` | `str` | The id of the control a label names, when as_ is "label". |
| `form` | `str` | Associates a label with a form (by id), when as_ is "label". |

Styling hooks:

- rx.ui's own styles select it by `:active`.
