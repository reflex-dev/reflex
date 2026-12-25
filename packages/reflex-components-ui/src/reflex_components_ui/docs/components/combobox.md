# rx.ui.combobox

Search a list of options and choose one, or several with ``multiple``.

Human docs, with live demos: https://reflex.dev/docs/library/forms/combobox/ui/

## Example

```python
class UIComboboxState(rx.State):
    fruit: str = ""

    @rx.event
    def set_fruit(self, value: str | None):
        self.fruit = value or ""


def ui_combobox_example():
    return rx.ui.flex(
        rx.ui.combobox(
            ["Apple", "Apricot", "Banana", "Cherry", "Grape", "Mango"],
            label="Fruit",
            placeholder="Pick a fruit",
            value=UIComboboxState.fruit,
            on_value_change=UIComboboxState.set_fruit,
        ),
        rx.ui.badge(rx.cond(UIComboboxState.fruit, UIComboboxState.fruit, "None")),
        direction="column",
        spacing="3",
        max_width="300px",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.combobox` | UI SDK's `Combobox` |   |
| `rx.ui.combobox.root` | UI SDK's `Combobox` |   |
| `rx.ui.combobox.label` | UI SDK's `ComboboxLabel` `[data-slot="combobox-label"]` |   |
| `rx.ui.combobox.control` | `<div>` |   |
| `rx.ui.combobox.input` | UI SDK's `ComboboxInput` `[data-slot="combobox-input"]` |   |
| `rx.ui.combobox.trigger` | UI SDK's `ComboboxTrigger` `[data-slot="combobox-trigger"]` |   |
| `rx.ui.combobox.clear` | UI SDK's `ComboboxClear` `[data-slot="combobox-clear"]` |   |
| `rx.ui.combobox.chips` | UI SDK's `ComboboxChips` `[data-slot="combobox-chips"]` |   |
| `rx.ui.combobox.value` | UI SDK's `ComboboxValue` |   |
| `rx.ui.combobox.chip` | UI SDK's `ComboboxChip` `[data-slot="combobox-chip"]` |   |
| `rx.ui.combobox.chip_remove` | UI SDK's `ComboboxChipRemove` `[data-slot="combobox-chip-remove"]` |   |
| `rx.ui.combobox.chips_overflow` | UI SDK's `ComboboxChipsOverflow` |   |
| `rx.ui.combobox.value_icon` | UI SDK's `ComboboxValueIcon` |   |
| `rx.ui.combobox.content` | UI SDK's `ComboboxContent` `[data-slot="combobox-content"]` |   |
| `rx.ui.combobox.arrow` | UI SDK's `ComboboxArrow` `[data-slot="combobox-arrow"]` |   |
| `rx.ui.combobox.status` | UI SDK's `ComboboxStatus` `[data-slot="combobox-status"]` |   |
| `rx.ui.combobox.empty` | UI SDK's `ComboboxEmpty` `[data-slot="combobox-empty"]` |   |
| `rx.ui.combobox.list` | UI SDK's `ComboboxList` |   |
| `rx.ui.combobox.select_all` | UI SDK's `ComboboxSelectAll` `[data-slot="combobox-select-all"]` |   |
| `rx.ui.combobox.group` | UI SDK's `ComboboxGroup` |   |
| `rx.ui.combobox.group_label` | UI SDK's `ComboboxGroupLabel` |   |
| `rx.ui.combobox.item` | UI SDK's `ComboboxItem` `[data-slot="combobox-item"]` |   |
| `rx.ui.combobox.item_icon` | UI SDK's `ComboboxItemIcon` `[data-slot="combobox-item-icon"]` |   |
| `rx.ui.combobox.item_text` | UI SDK's `ComboboxItemText` `[data-slot="combobox-item-text"]` |   |
| `rx.ui.combobox.item_indicator` | UI SDK's `ComboboxItemIndicator` `[data-slot="combobox-item-indicator"]` |   |
| `rx.ui.combobox.separator` | UI SDK's `ComboboxSeparator` |   |
| `rx.ui.combobox.create_option` | UI SDK's `ComboboxCreate` `[data-slot="combobox-create"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.combobox`, `rx.ui.combobox.root` | `Sequence[str] \| str`, `ChangeDetails` | Fired when the value changes: the new value (a string, a list with `multiple`, or `None`), then why, such as `"item-press"`, `"clear-press"` or `"remove-press"`. |
| `on_query_change` | `rx.ui.combobox`, `rx.ui.combobox.root` | `str`, `ChangeDetails` | Fired when the text of the input changes: the new text, then why, such as `"input-change"` or `"item-press"`. Bind it to a handler that loads results for a list of `filter=False`. |
| `on_open_change` | `rx.ui.combobox`, `rx.ui.combobox.root` | `bool`, `ChangeDetails` | Fired when the list opens or closes: whether it is open, then why, such as `"trigger-press"` or `"escape-key"`. |
| `on_open_change_complete` | `rx.ui.combobox`, `rx.ui.combobox.root` | `bool` | Fired once the list has finished opening or closing, after its animation: whether it is open. |
| `on_highlight` | `rx.ui.combobox`, `rx.ui.combobox.root` | `str`, `int` | Fired when the highlight moves: the value of the highlighted option, or `None`, then its row among the options that show. |
| `on_load_more` | `rx.ui.combobox`, `rx.ui.combobox.root` | nothing | Fired when the highlight or the scroll reaches the last option, so the next page can load. Not again for the same options. |
| `on_dismiss_attempt` | `rx.ui.combobox`, `rx.ui.combobox.root` | `str` | Fired when `dismissible=False` refused a dismissal made on purpose: why, such as `"escape-key"` or `"outside-press"`. |
| `on_create` | `rx.ui.combobox.create_option` | `str` | Fired with the text when the option is chosen. It does not change the value: add the new option to the list and select it. |

## API Reference

### rx.ui.combobox

A combobox of a list of options, in one call.

- Renders: UI SDK's `Combobox`.
- Attributes: `aria_label`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Combobox`. `id` → `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field and of its list: `"1"`, `"2"` (the default) or `"3"`. |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the field: `"surface"` (the default), `"classic"` or `"soft"`. |
| `color_scheme` | `AccentColor` | The accent color of the field and of the highlighted option. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the corners of the field. |
| `high_contrast` | `bool` | Whether the highlighted option is marked in the highest contrast. |
| `value` | `Sequence[str] \| str` | The selected value, or the list of values with `multiple`. Pass it with `on_value_change` to control the combobox; `None` selects nothing. |
| `default_value` | `Sequence[str] \| str` | The value selected at first, when the combobox is not controlled. A form reset returns to it. |
| `multiple` | `bool` | Whether several options can be selected. The value is then a list, the list stays open as options toggle, and the input empties after each choice. |
| `max_selected` | `int` | With `multiple`, how many options can be selected. Once reached, the others are disabled. |
| `query` | `str` | The text of the input, which filters the list. Pass it with `on_query_change` to control it. |
| `default_query` | `str` | The text of the input at first, when it is not controlled. Defaults to the label of the selected option. |
| `open` | `bool` | Whether the list is open. Pass it with `on_open_change` to control it. |
| `default_open` | `bool` | Whether the list starts open. |
| `items` | `Sequence[Mapping[str, Any] \| str]` | The options as data: strings, or dicts of a `value`, a `label` and maybe `keywords` and `disabled`. UI SDK filters them without rendering each, and `rx.ui.combobox.list` renders them when it has no children. |
| `empty_items` | `Sequence[Mapping[str, Any] \| str]` | Options shown instead of `items` while the input is empty, such as recent choices. A group is a dict of a `type` of `"group"`, a `label` and its `items`. |
| `filter` | `"contains" \| False \| "startsWith"` | How typing narrows the list: `"contains"` (the default) or `"startsWith"`, or `False` to keep every option, for results the server filtered. |
| `auto_highlight` | `"always" \| "selected" \| bool` | Whether the first matching option is highlighted while typing, so Enter chooses it. `"always"` also highlights the selected option, or the first, when the list opens; `"selected"` only the selected one. |
| `keep_query` | `bool` | With `multiple`, whether the input keeps its text after an option is chosen. |
| `allow_custom_value` | `bool` | Whether text that matches no option becomes the value, when Enter is pressed with nothing highlighted, or, without `multiple`, when the list closes. |
| `status` | `"error" \| "idle" \| "loading"` | Whether results are `"loading"` or failed (`"error"`), for the status and empty parts. The list is busy to screen readers while loading. |
| `pending_announcement` | `str` | What screen readers hear once the create option's action has been pending for a second. |
| `loop` | `bool` | Whether the arrow keys wrap from the last option to the first. |
| `modal` | `"pointer" \| bool` | `False` (the default): the page stays usable while the list is open. `"pointer"`: a press outside only closes the list. `True`: also locks the scroll and makes the rest of the page inert. |
| `presentation` | `"auto" \| "popover" \| "sheet"` | How the list presents: `"popover"` (the default), `"sheet"`, which slides it up from the bottom of the screen, or `"auto"`, a sheet on small touch screens. |
| `dismissible` | `bool` | Whether Escape, a press outside or the focus leaving can close the list. The trigger always can. |
| `disabled` | `bool` | Whether the combobox is disabled: it cannot be focused or changed, and its value is not submitted. |
| `read_only` | `bool` | Whether the combobox keeps its value and stays focusable, but refuses changes. |
| `required` | `bool` | Whether a form cannot be submitted until a value is selected. |
| `name` | `str` | The name the value submits under in a form. Without it, the combobox submits nothing. |
| `form` | `str` | The id of the form the combobox belongs to, when it is not inside it. |
| `debug` | `bool` | Whether every change of the state is logged to the console, in development. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `Sequence[str] \| str`, `ChangeDetails` | Fired when the value changes: the new value (a string, a list with `multiple`, or `None`), then why, such as `"item-press"`, `"clear-press"` or `"remove-press"`. |
| `on_query_change` | `str`, `ChangeDetails` | Fired when the text of the input changes: the new text, then why, such as `"input-change"` or `"item-press"`. Bind it to a handler that loads results for a list of `filter=False`. |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the list opens or closes: whether it is open, then why, such as `"trigger-press"` or `"escape-key"`. |
| `on_open_change_complete` | `bool` | Fired once the list has finished opening or closing, after its animation: whether it is open. |
| `on_highlight` | `str`, `int` | Fired when the highlight moves: the value of the highlighted option, or `None`, then its row among the options that show. |
| `on_load_more` | nothing | Fired when the highlight or the scroll reaches the last option, so the next page can load. Not again for the same options. |
| `on_dismiss_attempt` | `str` | Fired when `dismissible=False` refused a dismissal made on purpose: why, such as `"escape-key"` or `"outside-press"`. |

### rx.ui.combobox.root

Search a list of options and choose one, or several with ``multiple``.

- Renders: UI SDK's `Combobox`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Combobox`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field and of its list: `"1"`, `"2"` (the default) or `"3"`. |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the field: `"surface"` (the default), `"classic"` or `"soft"`. |
| `color_scheme` | `AccentColor` | The accent color of the field and of the highlighted option. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the corners of the field. |
| `high_contrast` | `bool` | Whether the highlighted option is marked in the highest contrast. |
| `value` | `Sequence[str] \| str` | The selected value, or the list of values with `multiple`. Pass it with `on_value_change` to control the combobox; `None` selects nothing. |
| `default_value` | `Sequence[str] \| str` | The value selected at first, when the combobox is not controlled. A form reset returns to it. |
| `multiple` | `bool` | Whether several options can be selected. The value is then a list, the list stays open as options toggle, and the input empties after each choice. |
| `max_selected` | `int` | With `multiple`, how many options can be selected. Once reached, the others are disabled. |
| `query` | `str` | The text of the input, which filters the list. Pass it with `on_query_change` to control it. |
| `default_query` | `str` | The text of the input at first, when it is not controlled. Defaults to the label of the selected option. |
| `open` | `bool` | Whether the list is open. Pass it with `on_open_change` to control it. |
| `default_open` | `bool` | Whether the list starts open. |
| `items` | `Sequence[Mapping[str, Any] \| str]` | The options as data: strings, or dicts of a `value`, a `label` and maybe `keywords` and `disabled`. UI SDK filters them without rendering each, and `rx.ui.combobox.list` renders them when it has no children. |
| `empty_items` | `Sequence[Mapping[str, Any] \| str]` | Options shown instead of `items` while the input is empty, such as recent choices. A group is a dict of a `type` of `"group"`, a `label` and its `items`. |
| `filter` | `"contains" \| False \| "startsWith"` | How typing narrows the list: `"contains"` (the default) or `"startsWith"`, or `False` to keep every option, for results the server filtered. |
| `auto_highlight` | `"always" \| "selected" \| bool` | Whether the first matching option is highlighted while typing, so Enter chooses it. `"always"` also highlights the selected option, or the first, when the list opens; `"selected"` only the selected one. |
| `keep_query` | `bool` | With `multiple`, whether the input keeps its text after an option is chosen. |
| `allow_custom_value` | `bool` | Whether text that matches no option becomes the value, when Enter is pressed with nothing highlighted, or, without `multiple`, when the list closes. |
| `status` | `"error" \| "idle" \| "loading"` | Whether results are `"loading"` or failed (`"error"`), for the status and empty parts. The list is busy to screen readers while loading. |
| `pending_announcement` | `str` | What screen readers hear once the create option's action has been pending for a second. |
| `loop` | `bool` | Whether the arrow keys wrap from the last option to the first. |
| `modal` | `"pointer" \| bool` | `False` (the default): the page stays usable while the list is open. `"pointer"`: a press outside only closes the list. `True`: also locks the scroll and makes the rest of the page inert. |
| `presentation` | `"auto" \| "popover" \| "sheet"` | How the list presents: `"popover"` (the default), `"sheet"`, which slides it up from the bottom of the screen, or `"auto"`, a sheet on small touch screens. |
| `dismissible` | `bool` | Whether Escape, a press outside or the focus leaving can close the list. The trigger always can. |
| `disabled` | `bool` | Whether the combobox is disabled: it cannot be focused or changed, and its value is not submitted. |
| `read_only` | `bool` | Whether the combobox keeps its value and stays focusable, but refuses changes. |
| `required` | `bool` | Whether a form cannot be submitted until a value is selected. |
| `name` | `str` | The name the value submits under in a form. Without it, the combobox submits nothing. |
| `form` | `str` | The id of the form the combobox belongs to, when it is not inside it. |
| `debug` | `bool` | Whether every change of the state is logged to the console, in development. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `Sequence[str] \| str`, `ChangeDetails` | Fired when the value changes: the new value (a string, a list with `multiple`, or `None`), then why, such as `"item-press"`, `"clear-press"` or `"remove-press"`. |
| `on_query_change` | `str`, `ChangeDetails` | Fired when the text of the input changes: the new text, then why, such as `"input-change"` or `"item-press"`. Bind it to a handler that loads results for a list of `filter=False`. |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the list opens or closes: whether it is open, then why, such as `"trigger-press"` or `"escape-key"`. |
| `on_open_change_complete` | `bool` | Fired once the list has finished opening or closing, after its animation: whether it is open. |
| `on_highlight` | `str`, `int` | Fired when the highlight moves: the value of the highlighted option, or `None`, then its row among the options that show. |
| `on_load_more` | nothing | Fired when the highlight or the scroll reaches the last option, so the next page can load. Not again for the same options. |
| `on_dismiss_attempt` | `str` | Fired when `dismissible=False` refused a dismissal made on purpose: why, such as `"escape-key"` or `"outside-press"`. |

### rx.ui.combobox.label

The visible label of the combobox, which names its input.

- Renders: UI SDK's `ComboboxLabel` `[data-slot="combobox-label"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxLabel` `[data-slot="combobox-label"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the label's text. The root gives it its own. |

Styling hooks:

- Selector: `[data-slot="combobox-label"]`
- `data-disabled`: Present when the combobox is disabled, by its own prop, a field or a `<fieldset>`.
- `data-readonly`: Present when the combobox is read-only.
- `data-required`: Present when the combobox is required.
- rx.ui's own styles select it by `[data-disabled]`.

### rx.ui.combobox.control

The box of the field, around the input and its buttons, as a text field's.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field: `"1"`, `"2"` (the default) or `"3"`. The root gives it its own. |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the field: `"surface"` (the default), `"classic"` or `"soft"`. The root gives it its own. |
| `color_scheme` | `AccentColor` | The accent color of the field: its focus ring and, soft, its fill. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the corners of the field. |

Styling hooks:

- rx.ui's own styles select it by `[data-disabled]`, `:focus`, `:disabled`, `:read-only`, `[aria-invalid='true']`, `:autofill`.

### rx.ui.combobox.input

The text field that filters the list and shows the chosen option's label.

- Renders: UI SDK's `ComboboxInput` `[data-slot="combobox-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxInput` `[data-slot="combobox-input"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `placeholder` | `str` | What the input shows while it is empty. |
| `auto_focus` | `bool` | Whether the input takes the focus on load. |

Styling hooks:

- Selector: `[data-slot="combobox-input"]`
- `data-closed`: Present while the list is closed, including while it animates out.
- `data-open`: Present while the list is open.
- `data-disabled`: Present when the combobox is disabled, by its own prop, a field or a `<fieldset>`.
- `data-readonly`: Present when the combobox is read-only.
- `data-required`: Present when the combobox is required.
- rx.ui's own styles select it by `:disabled`, `:read-only`, `:placeholder-shown`.

### rx.ui.combobox.trigger

The button that opens and closes the list. Without children, a chevron.

- Renders: UI SDK's `ComboboxTrigger` `[data-slot="combobox-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxTrigger` `[data-slot="combobox-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="combobox-trigger"]`
- `data-closed`: Present while the list is closed, including while it animates out.
- `data-open`: Present while the list is open.
- `data-disabled`: Present when the combobox is disabled, by its own prop, a field or a `<fieldset>`.
- `data-readonly`: Present when the combobox is read-only.
- `data-required`: Present when the combobox is required.
- rx.ui's own styles select it by `:hover`, `:disabled`, `[data-open]`, `:focus-visible`.

### rx.ui.combobox.clear

The button that empties the input and selects nothing. Without children, a cross.

- Renders: UI SDK's `ComboboxClear` `[data-slot="combobox-clear"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxClear` `[data-slot="combobox-clear"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `keep_mounted` | `bool` | Whether the button stays in the page while there is nothing to clear. |

Styling hooks:

- Selector: `[data-slot="combobox-clear"]`
- `data-disabled`: Present when the combobox is disabled or read-only.
- rx.ui's own styles select it by `:hover`, `:disabled`, `[data-open]`, `:focus-visible`.

### rx.ui.combobox.chips

The field of a combobox of several values: its chips, then its input and buttons.

- Renders: UI SDK's `ComboboxChips` `[data-slot="combobox-chips"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxChips` `[data-slot="combobox-chips"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field. The root gives it its own. |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the field. The root gives it its own. |
| `color_scheme` | `AccentColor` | The accent color of the field and of its chips. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the corners of the field. |

Styling hooks:

- Selector: `[data-slot="combobox-chips"]`
- `data-disabled`: Present when the combobox is disabled, by its own prop, a field or a `<fieldset>`.
- `data-readonly`: Present when the combobox is read-only.
- `data-required`: Present when the combobox is required.
- rx.ui's own styles select it by `[data-disabled]`, `:focus`, `:disabled`, `:read-only`, `[aria-invalid='true']`, `:autofill`.

### rx.ui.combobox.value

The selected value, as a function of its state. It renders no element.

- Renders: UI SDK's `ComboboxValue`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxValue`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `max_labels` | `int` | With `multiple`, how many labels the `label` of its state shows before the rest are counted, as in "France, Chile and 2 more". |

### rx.ui.combobox.chip

One selected value, as a soft badge.

- Renders: UI SDK's `ComboboxChip` `[data-slot="combobox-chip"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxChip` `[data-slot="combobox-chip"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The selected value the chip shows. |

Styling hooks:

- Selector: `[data-slot="combobox-chip"]`
- `data-value` (`a`): The chip's value, as the string it submits as.
- `data-disabled`: Present when the combobox is disabled or read-only, so the chip can't be removed.
- rx.ui's own styles select it by `:focus-visible`.

### rx.ui.combobox.chip_remove

The button inside a chip that removes its value. Without children, a cross.

- Renders: UI SDK's `ComboboxChipRemove` `[data-slot="combobox-chip-remove"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxChipRemove` `[data-slot="combobox-chip-remove"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="combobox-chip-remove"]`
- `data-disabled`: Present when the combobox is disabled or read-only.
- rx.ui's own styles select it by `:hover`, `:disabled`, `:focus-visible`.

### rx.ui.combobox.chips_overflow

How many chips are hidden: rendering it inside the chips makes them collapse to one line.

- Renders: UI SDK's `ComboboxChipsOverflow`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxChipsOverflow`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.combobox.value_icon

The selected option's icon beside the input, copied from its item icon.

- Renders: UI SDK's `ComboboxValueIcon`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxValueIcon`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- rx.ui's own styles select it by `[data-highlighted]`, `[data-mirror]`.

### rx.ui.combobox.content

The popup that holds the list, placed against the field.

- Renders: UI SDK's `ComboboxContent` `[data-slot="combobox-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxContent` `[data-slot="combobox-content"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the list and its items. The root gives it its own. |
| `variant` | `"soft" \| "solid"` | How the highlighted item is marked: `"solid"` (the default) in the accent color, or `"soft"`. |
| `color_scheme` | `AccentColor` | The accent color of the highlighted item. |
| `high_contrast` | `bool` | Whether the highlighted item is marked in the highest contrast. |
| `side` | `"bottom" \| "left" \| "right" \| "top"` | Which side of the field the list opens on, flipped where there is no room. Defaults to `"bottom"`. |
| `align` | `"center" \| "end" \| "start"` | How the list lines up with the field along that side. Defaults to `"start"`. |
| `side_offset` | `int` | The gap between the field and the list, in pixels. Defaults to 4. |
| `align_offset` | `int` | The shift along the field, in pixels. |
| `collision_padding` | `int` | The room kept from the edges of the viewport, in pixels. Defaults to 10. |
| `arrow_padding` | `int` | The room kept between the arrow and the corners of the list, in pixels. |
| `anchor` | `str` | A CSS selector of the element the list is placed against instead of the field. |
| `keep_mounted` | `bool` | Whether the list stays in the page, hidden, while it is closed. |

Styling hooks:

- Selector: `[data-slot="combobox-content"]`
- `data-closed`: Present while the list is closed, including while it animates out.
- `data-presentation` (`popover`, `sheet`): How the list presents this time it's open.
- `data-open`: Present while the list is open.
- `data-starting-style`: Present for the first frame. Style the state you animate from.
- `data-ending-style`: Present while the list animates out. Style the state you animate to.
- `data-side` (`top`, `right`, `bottom`, `left`): Where the list ended up, after flipping away from edges.
- `data-align` (`start`, `center`, `end`): How the list lines up with the input.
- `data-modality` (`keyboard`, `pointer`): Whether the keyboard or a pointer moves the highlight. Style a focus ring for the keyboard only.
- `data-has-icons`: Present while any item inside holds an icon part, so items without one can line up.
- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`.

### rx.ui.combobox.arrow

An arrow on the edge of the popup that points at the field.

- Renders: UI SDK's `ComboboxArrow` `[data-slot="combobox-arrow"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxArrow` `[data-slot="combobox-arrow"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="combobox-arrow"]`
- `data-closed`: Present while the list is closed, including while it animates out.
- `data-open`: Present while the list is open.
- `data-side` (`top`, `right`, `bottom`, `left`): Where the list ended up, after flipping away from edges.
- `data-align` (`start`, `center`, `end`): How the list lines up with the input.
- `data-arrow-clamped`: Present on the arrow when it stops short of the middle of the input, held back by `arrowPadding`.
- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='right']`, `[data-side='left']`.

### rx.ui.combobox.status

A polite live region for loading, errors and the count of results.

- Renders: UI SDK's `ComboboxStatus` `[data-slot="combobox-status"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxStatus` `[data-slot="combobox-status"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="combobox-status"]`
- `data-loading`: Present while results load, with `status="loading"`.

### rx.ui.combobox.empty

Shown while no option matches, and announced when it appears.

- Renders: UI SDK's `ComboboxEmpty` `[data-slot="combobox-empty"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxEmpty` `[data-slot="combobox-empty"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="combobox-empty"]`
- `data-loading`: Present while results load, with `status="loading"`.
- `data-empty`: Present while no item matches.

### rx.ui.combobox.list

The listbox that holds the options.

- Renders: UI SDK's `ComboboxList`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxList`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.combobox.select_all

An option that selects every matching option with ``multiple``, or clears them.

- Renders: UI SDK's `ComboboxSelectAll` `[data-slot="combobox-select-all"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxSelectAll` `[data-slot="combobox-select-all"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="combobox-select-all"]`
- `data-disabled`: Present when nothing the select-all option covers can be chosen, or choosing them all would pass `maxSelected`.
- `data-unchecked`: Present on a select-all option while none of its items is selected.
- `data-highlighted`: Present on the highlighted item. Focus stays in the input.
- rx.ui's own styles select it by `[data-disabled]`, `[data-selected]`, `[data-highlighted]`.

### rx.ui.combobox.group

A group of options, named by its label, hidden while none of them shows.

- Renders: UI SDK's `ComboboxGroup`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxGroup`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.combobox.group_label

The heading of a group, which names it.

- Renders: UI SDK's `ComboboxGroupLabel`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxGroupLabel`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.combobox.item

An option. Pressing it selects it, or toggles it with ``multiple``.

- Renders: UI SDK's `ComboboxItem` `[data-slot="combobox-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxItem` `[data-slot="combobox-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value of the item, unique in the list. |
| `label` | `str` | The text of the item when its content is not plain text: what typing and the search match, and what a field shows once the item is chosen. |
| `disabled` | `bool` | Whether the item cannot be chosen: the keys and the pointer pass over it. |
| `index` | `int` | The place of the item among all those that show, for a long list that renders only some. |
| `keywords` | `Sequence[str]` | More words the search matches. |

Styling hooks:

- Selector: `[data-slot="combobox-item"]`
- `data-selected`: Present on selected items, and on the check inside them.
- `data-disabled`: Present when the item can't be chosen, or `maxSelected` is reached.
- `data-highlighted`: Present on the highlighted item. Focus stays in the input.
- `data-has-icon`: Present on an item while it holds an icon part.
- rx.ui's own styles select it by `[data-disabled]`, `[data-selected]`, `[data-highlighted]`.

### rx.ui.combobox.item_icon

An icon at the start of an option, which filtering skips.

- Renders: UI SDK's `ComboboxItemIcon` `[data-slot="combobox-item-icon"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxItemIcon` `[data-slot="combobox-item-icon"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `mirror` | `bool` | Whether the icon flips in right-to-left text, for an icon that points a way. |

Styling hooks:

- Selector: `[data-slot="combobox-item-icon"]`
- `data-mirror`: Present on an icon that flips in right-to-left text, with `mirror`.
- rx.ui's own styles select it by `[data-highlighted]`, `[data-mirror]`.

### rx.ui.combobox.item_text

The text of an option, with what the input matched marked.

- Renders: UI SDK's `ComboboxItemText` `[data-slot="combobox-item-text"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxItemText` `[data-slot="combobox-item-text"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="combobox-item-text"]`
- `data-matched`: Present on an item's text while the input's text matched part of it, which is marked.

### rx.ui.combobox.item_indicator

The check of a selected option. Without children, the check of Radix Themes.

- Renders: UI SDK's `ComboboxItemIndicator` `[data-slot="combobox-item-indicator"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxItemIndicator` `[data-slot="combobox-item-indicator"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `keep_mounted` | `bool` | Whether the check stays in the page while its item is not selected. |

Styling hooks:

- Selector: `[data-slot="combobox-item-indicator"]`
- `data-selected`: Present on selected items, and on the check inside them.
- rx.ui's own styles select it by `[aria-checked]`, `[aria-checked='true']`, `[aria-checked='mixed']`.

### rx.ui.combobox.separator

A line between options or groups.

- Renders: UI SDK's `ComboboxSeparator`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxSeparator`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.combobox.create_option

An option that creates an item from the text, shown while no option's label matches it.

- Renders: UI SDK's `ComboboxCreate` `[data-slot="combobox-create"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ComboboxCreate` `[data-slot="combobox-create"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `min_length` | `int` | How many characters the text needs before the option shows. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_create` | `str` | Fired with the text when the option is chosen. It does not change the value: add the new option to the list and select it. |

Styling hooks:

- Selector: `[data-slot="combobox-create"]`
- `data-highlighted`: Present while the create option is highlighted.
- `data-pending`: Present while the Promise `onCreate` returned is running.
- rx.ui's own styles select it by `[data-disabled]`, `[data-selected]`, `[data-highlighted]`.
