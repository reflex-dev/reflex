# rx.ui.link

A semantic element for navigation between pages.

Human docs, with live demos: https://reflex.dev/docs/library/typography/link/ui/

## Example

```python
rx.ui.flex(
    rx.ui.link("Reflex docs", href="/getting-started/introduction/"),
    rx.ui.link("GitHub", href="https://github.com/reflex-dev/reflex", is_external=True),
    spacing="4",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.link` | `<a>` |   |

## API Reference

### rx.ui.link

A semantic element for navigation between pages.

- Renders: `<a>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<a>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `download` | `str \| bool` | Specifies that the target (the file specified in the href attribute) will be downloaded when a user clicks on the hyperlink. |
| `href` | `str` | Specifies the URL of the page the link goes to |
| `href_lang` | `str` | Specifies the language of the linked document |
| `media` | `str` | Specifies what media/device the linked document is optimized for |
| `ping` | `str` | Specifies which referrer is sent when fetching the resource |
| `referrer_policy` | `"" \| "no-referrer" \| "no-referrer-when-downgrade" \| "origin" \| "origin-when-cross-origin" \| "same-origin" \| "strict-origin" \| "strict-origin-when-cross-origin" \| "unsafe-url"` | Specifies the relationship between the current document and the linked document |
| `rel` | `str` | Specifies the relationship between the linked document and the current document |
| `target` | `str \| "_self" \| "_blank" \| "_parent" \| "_top"` | Specifies where to open the linked document |
| `size` | `Responsive["1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Text size: "1" - "9" |
| `weight` | `Responsive["light" \| "regular" \| "medium" \| "bold"]` | Thickness of text: "light" \| "regular" \| "medium" \| "bold" |
| `trim` | `Responsive["normal" \| "start" \| "end" \| "both"]` | Removes the leading trim space: "normal" \| "start" \| "end" \| "both" |
| `underline` | `"auto" \| "hover" \| "always" \| "none"` | Sets the visibility of the underline affordance: "auto" \| "hover" \| "always" \| "none" |
| `color_scheme` | `AccentColor` | Overrides the accent color inherited from the Theme. |
| `high_contrast` | `bool` | Whether to render the text with higher contrast color |
| `is_external` | `bool` | If True, the link will open in a new tab |

Styling hooks:

- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `[data-variant]`, `[data-variant="ghost"]`, `:focus-visible`, `:active`, `[data-state='open']`, `:hover`.
