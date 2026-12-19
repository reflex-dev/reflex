# rx.ui.autocomplete

Suggest text while someone types, without limiting what they can enter.

Human docs, with live demos: https://reflex.dev/docs/library/forms/autocomplete/ui/

## Example

```python
class UIAutocompleteState(rx.State):
    text: str = ""
    searched: str = ""

    @rx.event
    def set_text(self, value: str):
        self.text = value

    @rx.event
    def search(self, value: str):
        self.searched = value


def ui_autocomplete_example():
    return rx.ui.flex(
        rx.ui.autocomplete(
            ["Apple", "Apricot", "Avocado", "Banana", "Blueberry", "Cherry"],
            label="Favorite fruit",
            placeholder="e.g. Mango",
            clearable=True,
            value=UIAutocompleteState.text,
            on_value_change=UIAutocompleteState.set_text,
            on_submit=UIAutocompleteState.search,
        ),
        rx.ui.text("Searched: ", UIAutocompleteState.searched),
        direction="column",
        spacing="3",
        max_width="300px",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.autocomplete` | UI SDK's `Autocomplete` |   |
| `rx.ui.autocomplete.root` | UI SDK's `Autocomplete` |   |
| `rx.ui.autocomplete.label` | UI SDK's `AutocompleteLabel` `[data-slot="autocomplete-label"]` |   |
| `rx.ui.autocomplete.control` | `<div>` |   |
| `rx.ui.autocomplete.input` | UI SDK's `AutocompleteInput` `[data-slot="autocomplete-input"]` |   |
| `rx.ui.autocomplete.trigger` | UI SDK's `AutocompleteTrigger` `[data-slot="autocomplete-trigger"]` |   |
| `rx.ui.autocomplete.clear` | UI SDK's `AutocompleteClear` `[data-slot="autocomplete-clear"]` |   |
| `rx.ui.autocomplete.content` | UI SDK's `AutocompleteContent` `[data-slot="autocomplete-content"]` |   |
| `rx.ui.autocomplete.arrow` | UI SDK's `AutocompleteArrow` `[data-slot="autocomplete-arrow"]` |   |
| `rx.ui.autocomplete.status` | UI SDK's `AutocompleteStatus` `[data-slot="autocomplete-status"]` |   |
| `rx.ui.autocomplete.empty` | UI SDK's `AutocompleteEmpty` `[data-slot="autocomplete-empty"]` |   |
| `rx.ui.autocomplete.list` | UI SDK's `AutocompleteList` |   |
| `rx.ui.autocomplete.group` | UI SDK's `AutocompleteGroup` |   |
| `rx.ui.autocomplete.group_label` | UI SDK's `AutocompleteGroupLabel` |   |
| `rx.ui.autocomplete.item` | UI SDK's `AutocompleteItem` `[data-slot="autocomplete-item"]` |   |
| `rx.ui.autocomplete.item_icon` | UI SDK's `AutocompleteItemIcon` `[data-slot="autocomplete-item-icon"]` |   |
| `rx.ui.autocomplete.item_text` | UI SDK's `AutocompleteItemText` `[data-slot="autocomplete-item-text"]` |   |
| `rx.ui.autocomplete.separator` | UI SDK's `AutocompleteSeparator` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.autocomplete`, `rx.ui.autocomplete.root` | `str`, `ChangeDetails` | Fired when the text changes: the new text, then why, such as `"input-change"`, `"item-press"` or `"clear-press"`. |
| `on_open_change` | `rx.ui.autocomplete`, `rx.ui.autocomplete.root` | `bool`, `ChangeDetails` | Fired when the suggestions open or close: whether they are open, then why. |
| `on_open_change_complete` | `rx.ui.autocomplete`, `rx.ui.autocomplete.root` | `bool` | Fired once the suggestions have finished opening or closing, after their animation. |
| `on_submit` | `rx.ui.autocomplete`, `rx.ui.autocomplete.root` | `str` | Fired with the text when Enter is pressed with no suggestion highlighted, or after choosing one with `submit_on_select`. |
| `on_highlight` | `rx.ui.autocomplete`, `rx.ui.autocomplete.root` | `str`, `int` | Fired when the highlight moves: the highlighted suggestion, or `None`, then its row. |
| `on_load_more` | `rx.ui.autocomplete`, `rx.ui.autocomplete.root` | nothing | Fired when the highlight or the scroll reaches the last suggestion, so the next page can load. |
| `on_dismiss_attempt` | `rx.ui.autocomplete`, `rx.ui.autocomplete.root` | `str` | Fired when `dismissible=False` refused a dismissal made on purpose: why. |

## API Reference

### rx.ui.autocomplete

An autocomplete of a list of suggestions, in one call.

- Renders: UI SDK's `Autocomplete`.
- Attributes: `aria_label`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Autocomplete`. `id` → `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field and of its suggestions: `"1"`, `"2"` (the default) or `"3"`. |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the field: `"surface"` (the default), `"classic"` or `"soft"`. |
| `color_scheme` | `AccentColor` | The accent color of the field and of the highlighted suggestion. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the corners of the field. |
| `high_contrast` | `bool` | Whether the highlighted suggestion is marked in the highest contrast. |
| `value` | `str` | The text. Pass it with `on_value_change` to control the autocomplete. |
| `default_value` | `str` | The text at first, when it is not controlled. A form reset returns to it. |
| `open` | `bool` | Whether the suggestions are open. Pass it with `on_open_change` to control them. |
| `default_open` | `bool` | Whether the suggestions start open. |
| `items` | `Sequence[Mapping[str, Any] \| str]` | The suggestions as data: strings, or dicts of a `value`, a `label` and maybe `keywords` and `disabled`. UI SDK filters them without rendering each, and `rx.ui.autocomplete.list` renders them when it has no children. |
| `empty_items` | `Sequence[Mapping[str, Any] \| str]` | Suggestions shown instead of `items` while the field is empty, such as recent searches, with `open_on_focus`. |
| `filter` | `"contains" \| False \| "fuzzy" \| "startsWith"` | How typing narrows the suggestions: `"contains"` (the default), `"startsWith"` or `"fuzzy"`, or `False` to keep every one, for results the server filtered. |
| `inline_complete` | `bool` | Whether typing completes the text with the first suggestion that starts with it, the rest selected after the caret: ArrowRight or End accepts it, Backspace and Escape take it back. |
| `auto_highlight` | `bool` | Whether the first suggestion is highlighted while typing, so Enter chooses it. |
| `open_on_focus` | `bool` | Whether the suggestions open when the field takes the focus, before anything is typed. |
| `submit_on_select` | `bool` | Whether choosing a suggestion submits, like a search box: `on_submit` fires, then the form submits. |
| `status` | `"error" \| "idle" \| "loading"` | Whether results are `"loading"` or failed (`"error"`), for the status and empty parts. |
| `loop` | `bool` | Whether the arrow keys wrap from the last suggestion to the first. |
| `modal` | `"pointer" \| bool` | `False` (the default): the page stays usable while the suggestions are open. `"pointer"`: a press outside only closes them. `True`: also locks the scroll and makes the rest of the page inert. |
| `presentation` | `"auto" \| "popover" \| "sheet"` | How the suggestions present: `"popover"` (the default), `"sheet"` or `"auto"`, a sheet on small touch screens. |
| `dismissible` | `bool` | Whether Escape, a press outside or the focus leaving can close the suggestions. |
| `disabled` | `bool` | Whether the field is disabled: it cannot be focused or changed, and its text is not submitted. |
| `read_only` | `bool` | Whether the field keeps its text and stays focusable, but refuses changes. |
| `required` | `bool` | Whether a form cannot be submitted while the field is empty. |
| `name` | `str` | The name the text submits under in a form. |
| `form` | `str` | The id of the form the field belongs to, when it is not inside it. |
| `debug` | `bool` | Whether every change of the state is logged to the console, in development. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Fired when the text changes: the new text, then why, such as `"input-change"`, `"item-press"` or `"clear-press"`. |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the suggestions open or close: whether they are open, then why. |
| `on_open_change_complete` | `bool` | Fired once the suggestions have finished opening or closing, after their animation. |
| `on_submit` | `str` | Fired with the text when Enter is pressed with no suggestion highlighted, or after choosing one with `submit_on_select`. |
| `on_highlight` | `str`, `int` | Fired when the highlight moves: the highlighted suggestion, or `None`, then its row. |
| `on_load_more` | nothing | Fired when the highlight or the scroll reaches the last suggestion, so the next page can load. |
| `on_dismiss_attempt` | `str` | Fired when `dismissible=False` refused a dismissal made on purpose: why. |

### rx.ui.autocomplete.root

Suggest text while someone types, without limiting what they can enter.

- Renders: UI SDK's `Autocomplete`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Autocomplete`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field and of its suggestions: `"1"`, `"2"` (the default) or `"3"`. |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the field: `"surface"` (the default), `"classic"` or `"soft"`. |
| `color_scheme` | `AccentColor` | The accent color of the field and of the highlighted suggestion. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the corners of the field. |
| `high_contrast` | `bool` | Whether the highlighted suggestion is marked in the highest contrast. |
| `value` | `str` | The text. Pass it with `on_value_change` to control the autocomplete. |
| `default_value` | `str` | The text at first, when it is not controlled. A form reset returns to it. |
| `open` | `bool` | Whether the suggestions are open. Pass it with `on_open_change` to control them. |
| `default_open` | `bool` | Whether the suggestions start open. |
| `items` | `Sequence[Mapping[str, Any] \| str]` | The suggestions as data: strings, or dicts of a `value`, a `label` and maybe `keywords` and `disabled`. UI SDK filters them without rendering each, and `rx.ui.autocomplete.list` renders them when it has no children. |
| `empty_items` | `Sequence[Mapping[str, Any] \| str]` | Suggestions shown instead of `items` while the field is empty, such as recent searches, with `open_on_focus`. |
| `filter` | `"contains" \| False \| "fuzzy" \| "startsWith"` | How typing narrows the suggestions: `"contains"` (the default), `"startsWith"` or `"fuzzy"`, or `False` to keep every one, for results the server filtered. |
| `inline_complete` | `bool` | Whether typing completes the text with the first suggestion that starts with it, the rest selected after the caret: ArrowRight or End accepts it, Backspace and Escape take it back. |
| `auto_highlight` | `bool` | Whether the first suggestion is highlighted while typing, so Enter chooses it. |
| `open_on_focus` | `bool` | Whether the suggestions open when the field takes the focus, before anything is typed. |
| `submit_on_select` | `bool` | Whether choosing a suggestion submits, like a search box: `on_submit` fires, then the form submits. |
| `status` | `"error" \| "idle" \| "loading"` | Whether results are `"loading"` or failed (`"error"`), for the status and empty parts. |
| `loop` | `bool` | Whether the arrow keys wrap from the last suggestion to the first. |
| `modal` | `"pointer" \| bool` | `False` (the default): the page stays usable while the suggestions are open. `"pointer"`: a press outside only closes them. `True`: also locks the scroll and makes the rest of the page inert. |
| `presentation` | `"auto" \| "popover" \| "sheet"` | How the suggestions present: `"popover"` (the default), `"sheet"` or `"auto"`, a sheet on small touch screens. |
| `dismissible` | `bool` | Whether Escape, a press outside or the focus leaving can close the suggestions. |
| `disabled` | `bool` | Whether the field is disabled: it cannot be focused or changed, and its text is not submitted. |
| `read_only` | `bool` | Whether the field keeps its text and stays focusable, but refuses changes. |
| `required` | `bool` | Whether a form cannot be submitted while the field is empty. |
| `name` | `str` | The name the text submits under in a form. |
| `form` | `str` | The id of the form the field belongs to, when it is not inside it. |
| `debug` | `bool` | Whether every change of the state is logged to the console, in development. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Fired when the text changes: the new text, then why, such as `"input-change"`, `"item-press"` or `"clear-press"`. |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the suggestions open or close: whether they are open, then why. |
| `on_open_change_complete` | `bool` | Fired once the suggestions have finished opening or closing, after their animation. |
| `on_submit` | `str` | Fired with the text when Enter is pressed with no suggestion highlighted, or after choosing one with `submit_on_select`. |
| `on_highlight` | `str`, `int` | Fired when the highlight moves: the highlighted suggestion, or `None`, then its row. |
| `on_load_more` | nothing | Fired when the highlight or the scroll reaches the last suggestion, so the next page can load. |
| `on_dismiss_attempt` | `str` | Fired when `dismissible=False` refused a dismissal made on purpose: why. |

### rx.ui.autocomplete.label

The visible label of the field, tied to its input.

- Renders: UI SDK's `AutocompleteLabel` `[data-slot="autocomplete-label"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteLabel` `[data-slot="autocomplete-label"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the label's text. The root gives it its own. |

Styling hooks:

- Selector: `[data-slot="autocomplete-label"]`
- `data-disabled`: Present when the field is disabled, by its own prop, a field or a `<fieldset>`.
- `data-readonly`: Present when the field is read-only.
- `data-required`: Present when the field is required.
- rx.ui's own styles select it by `[data-disabled]`.

### rx.ui.autocomplete.control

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

### rx.ui.autocomplete.input

The text field, which has the combobox role.

- Renders: UI SDK's `AutocompleteInput` `[data-slot="autocomplete-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteInput` `[data-slot="autocomplete-input"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `placeholder` | `str` | What the input shows while it is empty. |
| `auto_focus` | `bool` | Whether the input takes the focus on load. |

Styling hooks:

- Selector: `[data-slot="autocomplete-input"]`
- `data-closed`: Present while the suggestions are closed, including while they animate out.
- `data-open`: Present while the suggestions are open.
- `data-disabled`: Present when the field is disabled, by its own prop, a field or a `<fieldset>`.
- `data-readonly`: Present when the field is read-only.
- `data-required`: Present when the field is required.
- rx.ui's own styles select it by `:disabled`, `:read-only`, `:placeholder-shown`.

### rx.ui.autocomplete.trigger

An optional button that opens and closes the suggestions. Without children, a chevron.

- Renders: UI SDK's `AutocompleteTrigger` `[data-slot="autocomplete-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteTrigger` `[data-slot="autocomplete-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="autocomplete-trigger"]`
- `data-closed`: Present while the suggestions are closed, including while they animate out.
- `data-open`: Present while the suggestions are open.
- `data-disabled`: Present when the field is disabled, by its own prop, a field or a `<fieldset>`.
- `data-readonly`: Present when the field is read-only.
- `data-required`: Present when the field is required.
- rx.ui's own styles select it by `:hover`, `:disabled`, `[data-open]`, `:focus-visible`.

### rx.ui.autocomplete.clear

The button that empties the field. Without children, a cross.

- Renders: UI SDK's `AutocompleteClear` `[data-slot="autocomplete-clear"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteClear` `[data-slot="autocomplete-clear"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `keep_mounted` | `bool` | Whether the button stays in the page while there is nothing to clear. |

Styling hooks:

- Selector: `[data-slot="autocomplete-clear"]`
- `data-disabled`: Present when the field is disabled or read-only.
- rx.ui's own styles select it by `:hover`, `:disabled`, `[data-open]`, `:focus-visible`.

### rx.ui.autocomplete.content

The popup that holds the suggestions, placed against the field.

- Renders: UI SDK's `AutocompleteContent` `[data-slot="autocomplete-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteContent` `[data-slot="autocomplete-content"]`.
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

- Selector: `[data-slot="autocomplete-content"]`
- `data-closed`: Present while the suggestions are closed, including while they animate out.
- `data-presentation` (`popover`, `sheet`): How the suggestions present this time they're open.
- `data-open`: Present while the suggestions are open.
- `data-starting-style`: Present for the first frame. Style the state you animate from.
- `data-ending-style`: Present while the list animates out. Style the state you animate to.
- `data-side` (`top`, `right`, `bottom`, `left`): Where the suggestions ended up, after flipping away from edges.
- `data-align` (`start`, `center`, `end`): How the suggestions line up with the field.
- `data-modality` (`keyboard`, `pointer`): Whether the keyboard or a pointer moves the highlight. Style a focus ring for the keyboard only.
- `data-has-icons`: Present while any suggestion inside holds an icon part, so items without one can line up.
- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`.

### rx.ui.autocomplete.arrow

An arrow on the edge of the popup that points at the field.

- Renders: UI SDK's `AutocompleteArrow` `[data-slot="autocomplete-arrow"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteArrow` `[data-slot="autocomplete-arrow"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="autocomplete-arrow"]`
- `data-closed`: Present while the suggestions are closed, including while they animate out.
- `data-open`: Present while the suggestions are open.
- `data-side` (`top`, `right`, `bottom`, `left`): Where the suggestions ended up, after flipping away from edges.
- `data-align` (`start`, `center`, `end`): How the suggestions line up with the field.
- `data-arrow-clamped`: Present on the arrow when it stops short of the middle of the field, held back by `arrowPadding`.
- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='right']`, `[data-side='left']`.

### rx.ui.autocomplete.status

A polite live region for loading and the count of results.

- Renders: UI SDK's `AutocompleteStatus` `[data-slot="autocomplete-status"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteStatus` `[data-slot="autocomplete-status"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="autocomplete-status"]`
- `data-loading`: Present while results load, with `status="loading"`.

### rx.ui.autocomplete.empty

Shown while no suggestion matches.

- Renders: UI SDK's `AutocompleteEmpty` `[data-slot="autocomplete-empty"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteEmpty` `[data-slot="autocomplete-empty"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="autocomplete-empty"]`
- `data-loading`: Present while results load, with `status="loading"`.
- `data-empty`: Present while no suggestion matches.

### rx.ui.autocomplete.list

The listbox that holds the suggestions.

- Renders: UI SDK's `AutocompleteList`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteList`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.autocomplete.group

A group of related suggestions.

- Renders: UI SDK's `AutocompleteGroup`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteGroup`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.autocomplete.group_label

The heading of a group, which names it.

- Renders: UI SDK's `AutocompleteGroupLabel`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteGroupLabel`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.autocomplete.item

A suggestion. Choosing it fills the field with its label, or its value.

- Renders: UI SDK's `AutocompleteItem` `[data-slot="autocomplete-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteItem` `[data-slot="autocomplete-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value of the item, unique in the list. |
| `label` | `str` | The text of the item when its content is not plain text: what typing and the search match, and what a field shows once the item is chosen. |
| `disabled` | `bool` | Whether the item cannot be chosen: the keys and the pointer pass over it. |
| `index` | `int` | The place of the item among all those that show, for a long list that renders only some. |
| `keywords` | `Sequence[str]` | More words the search matches. |

Styling hooks:

- Selector: `[data-slot="autocomplete-item"]`
- `data-disabled`: Present when the suggestion can't be chosen. Arrow keys skip it.
- `data-highlighted`: Present on the highlighted suggestion, which Enter fills in. Focus stays in the field.
- `data-has-icon`: Present on a suggestion while it holds an icon part.
- rx.ui's own styles select it by `[data-disabled]`, `[data-selected]`, `[data-highlighted]`.

### rx.ui.autocomplete.item_icon

An icon at the start of a suggestion, which filtering skips.

- Renders: UI SDK's `AutocompleteItemIcon` `[data-slot="autocomplete-item-icon"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteItemIcon` `[data-slot="autocomplete-item-icon"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `mirror` | `bool` | Whether the icon flips in right-to-left text, for an icon that points a way. |

Styling hooks:

- Selector: `[data-slot="autocomplete-item-icon"]`
- `data-mirror`: Present on an icon that flips in right-to-left text, with `mirror`.
- rx.ui's own styles select it by `[data-highlighted]`, `[data-mirror]`.

### rx.ui.autocomplete.item_text

The text of a suggestion, with what the field matched marked.

- Renders: UI SDK's `AutocompleteItemText` `[data-slot="autocomplete-item-text"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteItemText` `[data-slot="autocomplete-item-text"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="autocomplete-item-text"]`
- `data-matched`: Present on a suggestion's text while the field's text matched part of it, which is marked.

### rx.ui.autocomplete.separator

A line between suggestions or groups.

- Renders: UI SDK's `AutocompleteSeparator`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AutocompleteSeparator`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
