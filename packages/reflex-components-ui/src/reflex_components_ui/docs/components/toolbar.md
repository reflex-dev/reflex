# rx.ui.toolbar

A row of controls with one tab stop and arrow keys between them.

Human docs, with live demos: https://reflex.dev/docs/library/forms/toolbar/ui/

## Example

```python
rx.ui.toolbar.root(
    rx.ui.toolbar.group(
        rx.ui.toolbar.button("Bold"),
        rx.ui.toolbar.button("Italic"),
        rx.ui.toolbar.button("Underline"),
        aria_label="Format",
    ),
    rx.ui.toolbar.separator(),
    rx.ui.toolbar.button("Undo", color_scheme="gray"),
    rx.ui.toolbar.button("Redo", color_scheme="gray"),
    rx.ui.toolbar.separator(),
    rx.ui.toolbar.link("Help", href="#"),
    aria_label="Editor",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.toolbar` | UI SDK's `Toolbar` `[data-slot="toolbar"]` |   |
| `rx.ui.toolbar.root` | UI SDK's `Toolbar` `[data-slot="toolbar"]` |   |
| `rx.ui.toolbar.button` | UI SDK's `ToolbarButton` `[data-slot="toolbar-button"]` |   |
| `rx.ui.toolbar.link` | UI SDK's `ToolbarLink` `[data-slot="toolbar-link"]` |   |
| `rx.ui.toolbar.input` | UI SDK's `ToolbarInput` `[data-slot="toolbar-input"]` |   |
| `rx.ui.toolbar.group` | UI SDK's `ToolbarGroup` `[data-slot="toolbar-group"]` |   |
| `rx.ui.toolbar.separator` | UI SDK's `ToolbarSeparator` `[data-slot="toolbar-separator"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_focus` | `rx.ui.toolbar.input` | `str` | Fired when the input gains focus |
| `on_blur` | `rx.ui.toolbar.input` | `str` | Fired when the input loses focus |
| `on_key_down` | `rx.ui.toolbar.input` | `str`, `KeyInputInfo` | Fired when a key is pressed down |
| `on_key_up` | `rx.ui.toolbar.input` | `str`, `KeyInputInfo` | Fired when a key is released |
| `on_change` | `rx.ui.toolbar.input` | `str` | Fired when the input value changes |

## API Reference

### rx.ui.toolbar

A row of controls with one tab stop and arrow keys between them.

- Renders: UI SDK's `Toolbar` `[data-slot="toolbar"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Toolbar` `[data-slot="toolbar"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `orientation` | `"horizontal" \| "vertical"` | Which arrow keys move between items: left and right, or up and down. |
| `loop` | `bool` | Whether arrow keys wrap from the last item to the first. |
| `disabled` | `bool` | Stops every item from being used. Items stay focusable with aria-disabled. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the toolbar and of the items not given one: "1" - "3". |
| `variant` | `"ghost" \| "soft" \| "surface"` | The panel the items sit on: "surface" (a raised panel), "soft" (a gray fill) or "ghost" (none). |

Styling hooks:

- Selector: `[data-slot="toolbar"]`
- `data-orientation` (`horizontal`, `vertical`): The toolbar's orientation. On a separator, which way the line runs: across the toolbar.
- `data-disabled`: Present when disabled, by the item itself, its group or the toolbar.
- rx.ui's own styles select it by `[data-orientation='vertical']`.

### rx.ui.toolbar.root

A row of controls with one tab stop and arrow keys between them.

- Renders: UI SDK's `Toolbar` `[data-slot="toolbar"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Toolbar` `[data-slot="toolbar"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `orientation` | `"horizontal" \| "vertical"` | Which arrow keys move between items: left and right, or up and down. |
| `loop` | `bool` | Whether arrow keys wrap from the last item to the first. |
| `disabled` | `bool` | Stops every item from being used. Items stay focusable with aria-disabled. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the toolbar and of the items not given one: "1" - "3". |
| `variant` | `"ghost" \| "soft" \| "surface"` | The panel the items sit on: "surface" (a raised panel), "soft" (a gray fill) or "ghost" (none). |

Styling hooks:

- Selector: `[data-slot="toolbar"]`
- `data-orientation` (`horizontal`, `vertical`): The toolbar's orientation. On a separator, which way the line runs: across the toolbar.
- `data-disabled`: Present when disabled, by the item itself, its group or the toolbar.
- rx.ui's own styles select it by `[data-orientation='vertical']`.

### rx.ui.toolbar.button

A button in the toolbar. Render a menu or select trigger through it with as_child.

- Renders: UI SDK's `ToolbarButton` `[data-slot="toolbar-button"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ToolbarButton` `[data-slot="toolbar-button"]`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `auto_focus` | `bool` | Automatically focuses the button when the page loads |
| `disabled` | `bool` | Stops the item from being used. It stays focusable with aria-disabled. |
| `form` | `str` | Associates the button with a form (by id) |
| `form_action` | `str` | URL to send the form data to (for type="submit" buttons) |
| `form_enc_type` | `str` | How the form data should be encoded when submitting to the server (for type="submit" buttons) |
| `form_method` | `str` | HTTP method to use for sending form data (for type="submit" buttons) |
| `form_no_validate` | `bool` | Bypasses form validation when submitting (for type="submit" buttons) |
| `form_target` | `str` | Specifies where to display the response after submitting the form (for type="submit" buttons) |
| `name` | `str` | Name of the button, used when sending form data |
| `type` | `"button" \| "reset" \| "submit"` | Type of the button (submit, reset, or button) |
| `value` | `float \| int \| str` | Value of the button, used when sending form data |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | The size of the item: "1" - "4". The toolbar's by default. |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | The look of the item, as the one of rx.ui.button: "ghost" by default. |
| `color_scheme` | `AccentColor` | The accent color of the item. |
| `high_contrast` | `bool` | Whether the item has a higher contrast color against its background. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the item's corners. |
| `focusable_when_disabled` | `bool` | Whether a disabled item stays reachable with arrow keys. Turn it off to skip it, natively disabled. |

Styling hooks:

- Selector: `[data-slot="toolbar-button"]`
- `data-disabled`: Present when disabled, by the item itself, its group or the toolbar.
- `data-orientation` (`horizontal`, `vertical`): The toolbar's orientation. On a separator, which way the line runs: across the toolbar.
- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.

### rx.ui.toolbar.link

A link in the toolbar.

- Renders: UI SDK's `ToolbarLink` `[data-slot="toolbar-link"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ToolbarLink` `[data-slot="toolbar-link"]`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `download` | `bool \| str` | Specifies that the target (the file specified in the href attribute) will be downloaded when a user clicks on the hyperlink. |
| `href` | `str` | Specifies the URL of the page the link goes to |
| `href_lang` | `str` | Specifies the language of the linked document |
| `media` | `str` | Specifies what media/device the linked document is optimized for |
| `ping` | `str` | Specifies which referrer is sent when fetching the resource |
| `referrer_policy` | `"" \| "no-referrer" \| "no-referrer-when-downgrade" \| "origin" \| "origin-when-cross-origin" \| "same-origin" \| "strict-origin" \| "strict-origin-when-cross-origin" \| "unsafe-url"` | Specifies the relationship between the current document and the linked document |
| `rel` | `str` | Specifies the relationship between the linked document and the current document |
| `target` | `"_blank" \| "_parent" \| "_self" \| "_top" \| str` | Specifies where to open the linked document |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | The size of the item: "1" - "4". The toolbar's by default. |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | The look of the item, as the one of rx.ui.button: "ghost" by default. |
| `color_scheme` | `AccentColor` | The accent color of the item. |
| `high_contrast` | `bool` | Whether the item has a higher contrast color against its background. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the item's corners. |

Styling hooks:

- Selector: `[data-slot="toolbar-link"]`
- `data-disabled`: Present when disabled, by the item itself, its group or the toolbar.
- `data-orientation` (`horizontal`, `vertical`): The toolbar's orientation. On a separator, which way the line runs: across the toolbar.
- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.

### rx.ui.toolbar.input

A text field. Arrows move its caret, and leave it only from the end they point at.

- Renders: UI SDK's `ToolbarInput` `[data-slot="toolbar-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ToolbarInput` `[data-slot="toolbar-input"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `accept` | `str` | Accepted types of files when the input is file type |
| `alt` | `str` | Alternate text for input type="image" |
| `auto_complete` | `str` | Whether the input should have autocomplete enabled |
| `auto_focus` | `bool` | Automatically focuses the input when the page loads |
| `capture` | `"environment" \| "user" \| bool` | Captures media from the user (camera or microphone) |
| `checked` | `bool` | Indicates whether the input is checked (for checkboxes and radio buttons) |
| `default_checked` | `bool` | The initial value (for checkboxes and radio buttons) |
| `default_value` | `float \| int \| str` | The initial value for a text field |
| `disabled` | `bool` | Disables the input |
| `form` | `str` | Associates the input with a form (by id) |
| `form_action` | `str` | URL to send the form data to (for type="submit" buttons) |
| `form_enc_type` | `str` | How the form data should be encoded when submitting to the server (for type="submit" buttons) |
| `form_method` | `str` | HTTP method to use for sending form data (for type="submit" buttons) |
| `form_no_validate` | `bool` | Bypasses form validation when submitting (for type="submit" buttons) |
| `form_target` | `str` | Specifies where to display the response after submitting the form (for type="submit" buttons) |
| `list` | `str` | References a datalist for suggested options |
| `max` | `float \| int \| str` | Specifies the maximum value for the input |
| `max_length` | `float \| int` | Specifies the maximum number of characters allowed in the input |
| `min_length` | `float \| int` | Specifies the minimum number of characters required in the input |
| `min` | `float \| int \| str` | Specifies the minimum value for the input |
| `multiple` | `bool` | Indicates whether multiple values can be entered in an input of the type email or file |
| `name` | `str` | Name of the input, used when sending form data |
| `pattern` | `str` | Regex pattern the input's value must match to be valid |
| `placeholder` | `str` | Placeholder text in the input |
| `read_only` | `bool` | Indicates whether the input is read-only |
| `required` | `bool` | Indicates that the input is required |
| `size` | `float \| int \| str` | Specifies the visible width of a text control |
| `src` | `str` | URL for image inputs |
| `step` | `float \| int \| str` | Specifies the legal number intervals for an input |
| `type` | `"button" \| "checkbox" \| "color" \| "date" \| "datetime-local" \| "email" \| "file" \| "hidden" \| "image" \| "month" \| "number" \| "password" \| "radio" \| "range" \| "reset" \| "search" \| "submit" \| "tel" \| "text" \| "time" \| "url" \| "week"` | Specifies the type of input |
| `value` | `float \| int \| str` | Value of the input |
| `focusable_when_disabled` | `bool` | Whether a disabled field stays reachable with arrow keys. Turn it off to skip it, natively disabled. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_focus` | `str` | Fired when the input gains focus |
| `on_blur` | `str` | Fired when the input loses focus |
| `on_key_down` | `str`, `KeyInputInfo` | Fired when a key is pressed down |
| `on_key_up` | `str`, `KeyInputInfo` | Fired when a key is released |
| `on_change` | `str` | Fired when the input value changes |

Styling hooks:

- Selector: `[data-slot="toolbar-input"]`
- `data-disabled`: Present when disabled, by the item itself, its group or the toolbar.
- `data-orientation` (`horizontal`, `vertical`): The toolbar's orientation. On a separator, which way the line runs: across the toolbar.
- rx.ui's own styles select it by `[data-disabled]`, `:focus-visible`.

### rx.ui.toolbar.group

A group of related items. Name it with aria_label.

- Renders: UI SDK's `ToolbarGroup` `[data-slot="toolbar-group"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ToolbarGroup` `[data-slot="toolbar-group"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `disabled` | `bool` | Disables every item in the group. They stay focusable with aria-disabled. |

Styling hooks:

- Selector: `[data-slot="toolbar-group"]`
- `data-disabled`: Present when disabled, by the item itself, its group or the toolbar.
- `data-orientation` (`horizontal`, `vertical`): The toolbar's orientation. On a separator, which way the line runs: across the toolbar.
- rx.ui's own styles select it by `[data-orientation='vertical']`.

### rx.ui.toolbar.separator

A line between groups of items, across the toolbar.

- Renders: UI SDK's `ToolbarSeparator` `[data-slot="toolbar-separator"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ToolbarSeparator` `[data-slot="toolbar-separator"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="toolbar-separator"]`
- `data-orientation` (`horizontal`, `vertical`): The toolbar's orientation. On a separator, which way the line runs: across the toolbar.
- rx.ui's own styles select it by `[data-orientation='horizontal']`.
