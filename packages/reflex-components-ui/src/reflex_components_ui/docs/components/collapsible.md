# rx.ui.collapsible

Shows and hides one panel, keeping what it holds.

Human docs, with live demos: https://reflex.dev/docs/library/disclosure/collapsible/ui/

## Example

```python
rx.ui.collapsible.root(
    rx.ui.collapsible.trigger("Order #4189"),
    rx.ui.collapsible.panel(
        rx.ui.text("2 × Linen shirt"),
        rx.ui.text("1 × Canvas tote"),
    ),
    style={"width": "300px"},
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.collapsible` | UI SDK's `Collapsible` `[data-slot="collapsible"]` |   |
| `rx.ui.collapsible.root` | UI SDK's `Collapsible` `[data-slot="collapsible"]` |   |
| `rx.ui.collapsible.trigger` | UI SDK's `CollapsibleTrigger` `[data-slot="collapsible-trigger"]` |   |
| `rx.ui.collapsible.panel` | UI SDK's `CollapsiblePanel` `[data-slot="collapsible-panel"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_open_change` | `rx.ui.collapsible`, `rx.ui.collapsible.root` | `bool`, `ChangeDetails` | Fired when the panel opens or closes, with whether it is open. |
| `on_open_change_complete` | `rx.ui.collapsible`, `rx.ui.collapsible.root` | `bool` | Fired once the panel has finished opening or closing, after its animation. |

## API Reference

### rx.ui.collapsible

Shows and hides one panel, keeping what it holds.

- Renders: UI SDK's `Collapsible` `[data-slot="collapsible"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Collapsible` `[data-slot="collapsible"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `open` | `bool` | Whether the panel is open. Pass it with on_open_change to control the collapsible. |
| `default_open` | `bool` | Whether the panel is open at first, when uncontrolled. |
| `disabled` | `bool` | Stops the trigger from opening or closing the panel. The trigger stays focusable. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the trigger and the panel: "1" - "3". |
| `variant` | `"ghost" \| "soft" \| "surface"` | The look: "ghost" (no surface), "surface" (a bordered card) or "soft" (a tinted card). |
| `color_scheme` | `AccentColor` | The accent color of the soft variant. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the panel opens or closes, with whether it is open. |
| `on_open_change_complete` | `bool` | Fired once the panel has finished opening or closing, after its animation. |

Styling hooks:

- Selector: `[data-slot="collapsible"]`
- `data-open`: Present while the panel is open.
- `data-closed`: Present while the panel is closed, including while it animates out.
- `data-disabled`: Present when the collapsible can't open or close.

### rx.ui.collapsible.root

Shows and hides one panel, keeping what it holds.

- Renders: UI SDK's `Collapsible` `[data-slot="collapsible"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Collapsible` `[data-slot="collapsible"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `open` | `bool` | Whether the panel is open. Pass it with on_open_change to control the collapsible. |
| `default_open` | `bool` | Whether the panel is open at first, when uncontrolled. |
| `disabled` | `bool` | Stops the trigger from opening or closing the panel. The trigger stays focusable. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the trigger and the panel: "1" - "3". |
| `variant` | `"ghost" \| "soft" \| "surface"` | The look: "ghost" (no surface), "surface" (a bordered card) or "soft" (a tinted card). |
| `color_scheme` | `AccentColor` | The accent color of the soft variant. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the panel opens or closes, with whether it is open. |
| `on_open_change_complete` | `bool` | Fired once the panel has finished opening or closing, after its animation. |

Styling hooks:

- Selector: `[data-slot="collapsible"]`
- `data-open`: Present while the panel is open.
- `data-closed`: Present while the panel is closed, including while it animates out.
- `data-disabled`: Present when the collapsible can't open or close.

### rx.ui.collapsible.trigger

The button that opens and closes the panel, with a chevron after its text.

- Renders: UI SDK's `CollapsibleTrigger` `[data-slot="collapsible-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CollapsibleTrigger` `[data-slot="collapsible-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="collapsible-trigger"]`
- `data-open`: Present while the panel is open.
- `data-closed`: Present while the panel is closed, including while it animates out.
- `data-disabled`: Present when the collapsible can't open or close.
- rx.ui's own styles select it by `:hover`, `[data-disabled]`, `:focus-visible`, `[data-open]`.

### rx.ui.collapsible.panel

The panel the trigger shows and hides.

- Renders: UI SDK's `CollapsiblePanel` `[data-slot="collapsible-panel"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CollapsiblePanel` `[data-slot="collapsible-panel"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `keep_mounted` | `bool` | Whether the panel stays in the page, hidden, while closed: a field in it keeps what was typed. |
| `hidden_until_found` | `bool` | Keep the closed panel in the page as hidden="until-found", so the browser's find in page can match its text and open it. |

Styling hooks:

- Selector: `[data-slot="collapsible-panel"]`
- `data-open`: Present while the panel is open.
- `data-closed`: Present while the panel is closed, including while it animates out.
- `data-disabled`: Present when the collapsible can't open or close.
- `data-starting-style`: Present for the panel's first frame. Style the state you animate from.
- `data-ending-style`: Present while the panel animates closed. Style the state you animate to.
- rx.ui's own styles select it by `[data-starting-style]`, `[data-ending-style]`.
