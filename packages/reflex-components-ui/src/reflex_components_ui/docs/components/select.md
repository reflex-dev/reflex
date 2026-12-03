# rx.ui.select

Displays a list of options for the user to pick from, triggered by a button.

Human docs, with live demos: https://reflex.dev/docs/library/forms/select/ui/

## Example

```python
class UISelectState(rx.State):
    value: str = "apple"

    @rx.event
    def set_value(self, value: str):
        self.value = value


def ui_select_example():
    return rx.ui.flex(
        rx.ui.select(
            ["apple", "grape", "pear"],
            value=UISelectState.value,
            on_change=UISelectState.set_value,
        ),
        rx.ui.badge(UISelectState.value),
        spacing="3",
        align="center",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.select` | UI SDK's `SelectTrigger` `[data-slot="select-trigger"]` |   |
| `rx.ui.select.root` | no element: UI SDK's `Select` holds the state of its parts |   |
| `rx.ui.select.trigger` | UI SDK's `SelectTrigger` `[data-slot="select-trigger"]` | `rx.ui.select.root` |
| `rx.ui.select.content` | UI SDK's `SelectContent` `[data-slot="select-content"]` |   |
| `rx.ui.select.group` | UI SDK's `SelectGroup` | `rx.ui.select.content` |
| `rx.ui.select.item` | UI SDK's `SelectItem` `[data-slot="select-item"]` | `rx.ui.select.group`, `rx.ui.select.content` |
| `rx.ui.select.separator` | UI SDK's `SelectSeparator` |   |
| `rx.ui.select.label` | UI SDK's `SelectGroupLabel` | `rx.ui.select.group` |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_change` | `rx.ui.select`, `rx.ui.select.root` | `str`, `ChangeDetails` | Fires when the user selects a different option from the dropdown. The handler receives the new value as a string. Use this with `value` to create a fully reactive select bound to state. The event also fires when the value is updated programmatically via state, so it's a reliable signal for any value change, not just user clicks. |
| `on_open_change` | `rx.ui.select`, `rx.ui.select.root` | `bool`, `ChangeDetails` | Fires when the dropdown menu opens or closes. The handler receives a boolean, `True` when opening, `False` when closing. Useful for triggering analytics events, prefetching data for the dropdown options when the menu opens, or animating related UI elements (like a sidebar or tooltip) when the menu appears. |
| `on_close_auto_focus` | `rx.ui.select.content` | nothing | Fired when the select content is closed. |
| `on_escape_key_down` | `rx.ui.select.content` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | `rx.ui.select.content` | nothing | Fired when a pointer down event happens outside the select content. |

## API Reference

### rx.ui.select

High level wrapper for the Select component.

- Renders: UI SDK's `SelectTrigger` `[data-slot="select-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `SelectTrigger` `[data-slot="select-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the select trigger. Defaults to `"2"` (medium). Use `"1"` for compact UIs like data tables, toolbars, or dense forms with many fields. Use `"3"` for prominent calls-to-action or main page elements where the dropdown is the primary focus. |
| `default_value` | `str` | The value that's selected when the dropdown first renders. Use this when you want the select to start with a specific option but don't need to track the user's choice in app state. The value must match one of the options in the list. If both `value` and `default_value` are provided, `value` takes precedence. |
| `value` | `str` | The currently selected value of the dropdown. When set, the component reflects this value and you must update it via an `on_change` event handler. Use this when you need the selected value to drive other parts of your app, like filtering a table, updating a chart, or saving to a database. For a simpler pattern where you only need to set the initial value, use `default_value` instead. |
| `default_open` | `bool` | Whether the dropdown menu is open when the component first renders. Defaults to `False`. Useful for guided onboarding flows, tutorial overlays, or when you want the menu visible immediately on page load to draw user attention. |
| `open` | `bool` | Controls whether the dropdown menu is currently open. When set, you must update this prop via an `on_open_change` event handler. Use this to programmatically open or close the dropdown. For example, opening it automatically when a user clicks a related button elsewhere on the page, or closing it after a successful selection in a multi-step form. |
| `name` | `str` | The name attribute used when the select is submitted as part of an HTML form. This becomes the key in the submitted form data. If omitted, the select's value won't be included in form submissions. See [Forms](https://reflex.dev/docs/library/forms/form/ui/) for more on integrating selects with form validation and submission. |
| `disabled` | `bool` | When `True`, the user cannot interact with the select. The trigger appears in a muted style and clicking has no effect. Defaults to `False`. Useful for forms where a field shouldn't be editable based on other state, like a confirmation step, a permission-restricted view, or a field that's locked while data is loading. To disable individual options instead of the entire select, use the parts of `rx.ui.select` and set `disabled` on specific `rx.ui.select.item` components. |
| `required` | `bool` | When `True` and the select is inside an `rx.ui.form`, the form cannot be submitted until the user selects a value. Defaults to `False`. Pairs with `name` to enforce required form fields. Note: this does not affect the select's visual appearance. For visual indication that a field is required, add a label with an asterisk yourself. |
| `items` | `Sequence[str]` | The items of the select. |
| `placeholder` | `str` | The text shown in the trigger button when no option has been selected. Defaults to an empty string. The placeholder is automatically hidden once `value` or `default_value` is set, so it only appears in the initial empty state. Use placeholders to guide the user toward the right choice (e.g., "Choose a country…" or "Pick a category"). |
| `label` | `str` | The label of the select. |
| `color_scheme` | `AccentColor` | Overrides the theme's accent color for this specific select. Accepts any Reflex color token (`"blue"`, `"green"`, `"red"`, `"purple"`, `"crimson"`, `"orange"`, etc.). Useful for status-specific dropdowns. For example, a destructive action select in `"red"`, or a success-state filter in `"green"`. Affects the focus ring, active item highlight, and the dropdown arrow icon. |
| `high_contrast` | `bool` | When `True`, increases the contrast between the select's text and background for better readability. Defaults to `False`. Useful for accessibility compliance (WCAG AA/AAA) or for selects placed on busy or colored backgrounds where the default contrast may be insufficient. |
| `variant` | `"classic" \| "ghost" \| "soft" \| "surface"` | The visual style of the trigger button. Defaults to `"surface"`. Options: `"classic"` for a bordered button with a subtle background, `"surface"` for a filled background with a thin border, `"soft"` for a tinted background with no border, `"ghost"` for minimal chrome that only appears on hover. Match the variant to the visual weight you want the select to have in the surrounding UI. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The border radius of the trigger button. Inherits from the theme by default. Use `"none"` for sharp corners, `"full"` for a pill-shaped trigger, or pick a specific value to match your app's design system. Doesn't affect the dropdown menu radius, only the trigger button. |
| `width` | `str` | The width of the select. |
| `position` | `"item-aligned" \| "popper"` | Controls how the dropdown menu positions itself relative to the trigger. Defaults to `"item-aligned"`, which aligns the currently selected option with the trigger button. Use `"popper"` when placing the select inside a [Drawer](https://reflex.dev/docs/library/overlay/drawer), [Dialog](https://reflex.dev/docs/library/overlay/dialog), [Popover](https://reflex.dev/docs/library/overlay/popover), or any portal-based container. This prevents the menu from being clipped or misaligned by the overlay. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `str`, `ChangeDetails` | Fires when the user selects a different option from the dropdown. The handler receives the new value as a string. Use this with `value` to create a fully reactive select bound to state. The event also fires when the value is updated programmatically via state, so it's a reliable signal for any value change, not just user clicks. |
| `on_open_change` | `bool`, `ChangeDetails` | Fires when the dropdown menu opens or closes. The handler receives a boolean, `True` when opening, `False` when closing. Useful for triggering analytics events, prefetching data for the dropdown options when the menu opens, or animating related UI elements (like a sidebar or tooltip) when the menu appears. |

### rx.ui.select.root

Displays a list of options for the user to pick from, triggered by a button.

- Renders: no element: UI SDK's `Select` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the select trigger. Defaults to `"2"` (medium). Use `"1"` for compact UIs like data tables, toolbars, or dense forms with many fields. Use `"3"` for prominent calls-to-action or main page elements where the dropdown is the primary focus. |
| `default_value` | `str` | The value that's selected when the dropdown first renders. Use this when you want the select to start with a specific option but don't need to track the user's choice in app state. The value must match one of the options in the list. If both `value` and `default_value` are provided, `value` takes precedence. |
| `value` | `str` | The currently selected value of the dropdown. When set, the component reflects this value and you must update it via an `on_change` event handler. Use this when you need the selected value to drive other parts of your app, like filtering a table, updating a chart, or saving to a database. For a simpler pattern where you only need to set the initial value, use `default_value` instead. |
| `default_open` | `bool` | Whether the dropdown menu is open when the component first renders. Defaults to `False`. Useful for guided onboarding flows, tutorial overlays, or when you want the menu visible immediately on page load to draw user attention. |
| `open` | `bool` | Controls whether the dropdown menu is currently open. When set, you must update this prop via an `on_open_change` event handler. Use this to programmatically open or close the dropdown. For example, opening it automatically when a user clicks a related button elsewhere on the page, or closing it after a successful selection in a multi-step form. |
| `name` | `str` | The name attribute used when the select is submitted as part of an HTML form. This becomes the key in the submitted form data. If omitted, the select's value won't be included in form submissions. See [Forms](https://reflex.dev/docs/library/forms/form/ui/) for more on integrating selects with form validation and submission. |
| `disabled` | `bool` | When `True`, the user cannot interact with the select. The trigger appears in a muted style and clicking has no effect. Defaults to `False`. Useful for forms where a field shouldn't be editable based on other state, like a confirmation step, a permission-restricted view, or a field that's locked while data is loading. To disable individual options instead of the entire select, use the parts of `rx.ui.select` and set `disabled` on specific `rx.ui.select.item` components. |
| `required` | `bool` | When `True` and the select is inside an `rx.ui.form`, the form cannot be submitted until the user selects a value. Defaults to `False`. Pairs with `name` to enforce required form fields. Note: this does not affect the select's visual appearance. For visual indication that a field is required, add a label with an asterisk yourself. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `str`, `ChangeDetails` | Fires when the user selects a different option from the dropdown. The handler receives the new value as a string. Use this with `value` to create a fully reactive select bound to state. The event also fires when the value is updated programmatically via state, so it's a reliable signal for any value change, not just user clicks. |
| `on_open_change` | `bool`, `ChangeDetails` | Fires when the dropdown menu opens or closes. The handler receives a boolean, `True` when opening, `False` when closing. Useful for triggering analytics events, prefetching data for the dropdown options when the menu opens, or animating related UI elements (like a sidebar or tooltip) when the menu appears. |

### rx.ui.select.trigger

The button that toggles the select.

- Renders: UI SDK's `SelectTrigger` `[data-slot="select-trigger"]`.
- Goes inside: `rx.ui.select.root`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `SelectTrigger` `[data-slot="select-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `variant` | `"classic" \| "ghost" \| "soft" \| "surface"` | The visual style of the trigger. Same options and behavior as the `variant` prop on `rx.ui.select.root`. Setting it here allows different visual styles between the trigger and content when composing custom selects. |
| `color_scheme` | `AccentColor` | The text color of the trigger label. Accepts any Reflex color token. Use to make the trigger text stand out. For example, a red trigger color for an error state, or muted gray for a placeholder-like appearance. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The border radius of the trigger. Same behavior as the `radius` prop on `rx.ui.select.root`, but scoped to just the trigger button when composing the parts. |
| `placeholder` | `str` | The text displayed in the trigger button when no option is selected. Same behavior as the `placeholder` prop on `rx.ui.select.root`, but set on the trigger directly when composing the parts. Hidden automatically once a value is selected. |

Styling hooks:

- Selector: `[data-slot="select-trigger"]`
- `data-closed`: Present while the list is closed, including while it animates out.
- `data-disabled`: Present when the select or the trigger is disabled.
- `data-open`: Present while the list is open.
- `data-placeholder`: Present while nothing is selected, so the placeholder shows.
- `data-readonly`: Present when the select is read-only.
- `data-required`: Present when the select is required.
- rx.ui's own styles select it by `:disabled`, `:focus-visible`, `[aria-invalid='true']`, `[data-placeholder]`, `:hover`, `[data-state='open']`, `[data-open]`.

### rx.ui.select.content

The component that pops out when the select is open.

- Renders: UI SDK's `SelectContent` `[data-slot="select-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `SelectContent` `[data-slot="select-content"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `variant` | `"soft" \| "solid"` | The visual style of the dropdown menu surface. Defaults to `"solid"`. Use `"soft"` for a more subtle, translucent menu background. Particularly effective on colored or image backgrounds. |
| `color_scheme` | `AccentColor` | Overrides the theme's accent color for the dropdown menu specifically. Affects the highlight color when hovering or arrow-key-navigating through items. Can differ from the trigger's `color_scheme` for stylistic effect. |
| `high_contrast` | `bool` | When `True`, increases the contrast inside the dropdown menu. Particularly useful when the menu opens over a busy background. Defaults to `False`. |
| `position` | `"item-aligned" \| "popper"` | Controls how the dropdown menu positions itself relative to the trigger. Same behavior as `position` on `rx.ui.select.root`. Defaults to `"item-aligned"`. Set to `"popper"` when placing the select inside a Drawer, Dialog, or Popover. |
| `side` | `"bottom" \| "left" \| "right" \| "top"` | Which side of the trigger the dropdown should appear on when using `position="popper"`. Defaults to `"bottom"`. Useful when the trigger is near the bottom of the viewport and the default placement would cause the menu to be clipped. |
| `side_offset` | `int` | The distance in pixels between the trigger and the dropdown menu when `position="popper"`. Defaults to `0`. Increase for visual separation between the trigger and menu. |
| `align` | `"center" \| "end" \| "start"` | Horizontal alignment of the dropdown menu relative to the trigger when `position="popper"`. Defaults to `"start"`. Use `"end"` for right-aligned dropdowns in RTL layouts or when the trigger is on the right side of a container. |
| `align_offset` | `int` | Pixel offset for the alignment when `position="popper"`. Defaults to `0`. Use to fine-tune the dropdown's horizontal position. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_close_auto_focus` | nothing | Fired when the select content is closed. |
| `on_escape_key_down` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | nothing | Fired when a pointer down event happens outside the select content. |

Styling hooks:

- Selector: `[data-slot="select-content"]`
- `data-closed`: Present while the list is closed, including while it animates out.
- `data-presentation` (`popover`, `sheet`): How the list presents this time it's open.
- `data-open`: Present while the list is open.
- `data-starting-style`: Present for the first frame. Style the state you animate from.
- `data-ending-style`: Present while the list animates out. Style the state you animate to.
- `data-side` (`top`, `right`, `bottom`, `left`): Where the list ended up, after flipping away from edges.
- `data-align` (`start`, `center`, `end`): How the list lines up with the trigger.
- `data-modality` (`keyboard`, `pointer`): Whether the keyboard or a pointer is in use, for focus styles.
- `data-has-icons`: Present while any item inside holds an icon part, so items without one can line up.
- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`.

### rx.ui.select.group

Used to group multiple items.

- Renders: UI SDK's `SelectGroup`.
- Goes inside: `rx.ui.select.content`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `SelectGroup`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.select.item

The component that contains the select items.

- Renders: UI SDK's `SelectItem` `[data-slot="select-item"]`.
- Goes inside: `rx.ui.select.group`, `rx.ui.select.content`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `SelectItem` `[data-slot="select-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value associated with this option. Required. When this item is selected, the select's `on_change` handler receives this value. The display label is set via the item's children. Separating value from label is the main reason to compose the parts of a select instead of calling `rx.ui.select`. |
| `disabled` | `bool` | When `True`, this specific item cannot be selected. It appears muted and clicking does nothing. Defaults to `False`. Useful for showing options that exist conceptually but aren't currently available (e.g., out-of-stock products, locked features behind a paywall, or options requiring elevated permissions). |

Styling hooks:

- Selector: `[data-slot="select-item"]`
- `data-selected`: Present on selected items, and on the check inside them.
- `data-disabled`: Present when the item can't be chosen.
- `data-highlighted`: Present on the item with keyboard focus or under the pointer, or highlighted while focus stays in the search field.
- `data-has-icon`: Present on an item while it holds an icon part.
- rx.ui's own styles select it by `[aria-disabled='true']`, `[data-highlighted]`, `[aria-selected='true']`.

### rx.ui.select.separator

Used to visually separate items in the Select.

- Renders: UI SDK's `SelectSeparator`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `SelectSeparator`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.select.label

Used to render the label of a group, it isn't focusable using arrow keys.

- Renders: UI SDK's `SelectGroupLabel`.
- Goes inside: `rx.ui.select.group`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `SelectGroupLabel`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
