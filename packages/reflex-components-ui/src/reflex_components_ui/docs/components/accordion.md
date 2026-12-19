# rx.ui.accordion

An accordion component.

Human docs, with live demos: https://reflex.dev/docs/library/disclosure/accordion/ui/

## Example

```python
rx.ui.accordion.root(
    rx.ui.accordion.item(
        header="First Item",
        content="The first accordion item's content",
        value="item_1",
    ),
    rx.ui.accordion.item(
        header="Second Item",
        content="The second accordion item's content",
        value="item_2",
    ),
    rx.ui.accordion.item(
        header="Third Item",
        content="The third accordion item's content",
        value="item_3",
    ),
    collapsible=True,
    style={"width": "300px"},
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.accordion.root` | UI SDK's `Accordion` `[data-slot="accordion"]` |   |
| `rx.ui.accordion.content` | UI SDK's `AccordionPanel` `[data-slot="accordion-panel"]` |   |
| `rx.ui.accordion.header` | UI SDK's `AccordionHeader` `[data-slot="accordion-header"]` |   |
| `rx.ui.accordion.item` | UI SDK's `AccordionItem` `[data-slot="accordion-item"]` | `rx.ui.accordion.root` |
| `rx.ui.accordion.icon` | `LucideChevronDown` |   |
| `rx.ui.accordion.trigger` | UI SDK's `AccordionTrigger` `[data-slot="accordion-trigger"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.accordion.root` | `list[str] \| str`, `ChangeDetails` | Fired when the opened the accordions changes. |

## API Reference

### rx.ui.accordion.root

An accordion component.

- Renders: UI SDK's `Accordion` `[data-slot="accordion"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Accordion` `[data-slot="accordion"]`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `color_scheme` | `AccentColor` | The color scheme of the component. |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "surface"` | The variant of the component. |
| `type` | `"multiple" \| "single"` | The type of accordion (single or multiple). |
| `value` | `Sequence[str] \| str` | The value of the item to expand. |
| `default_value` | `Sequence[str] \| str` | The default value of the item to expand. |
| `collapsible` | `bool` | Whether or not the accordion is collapsible. |
| `disabled` | `bool` | Whether or not the accordion is disabled. |
| `orientation` | `"horizontal" \| "vertical"` | The orientation of the accordion. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the accordion corners. |
| `duration` | `int` | The time in milliseconds to animate open and close |
| `easing` | `str` | The easing function to use for the animation. |
| `show_dividers` | `bool` | Whether to show divider lines between items. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `list[str] \| str`, `ChangeDetails` | Fired when the opened the accordions changes. |

Styling hooks:

- Selector: `[data-slot="accordion"]`
- `data-disabled`: Present when the whole accordion is disabled.

### rx.ui.accordion.content

An accordion component.

- Renders: UI SDK's `AccordionPanel` `[data-slot="accordion-panel"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AccordionPanel` `[data-slot="accordion-panel"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `color_scheme` | `AccentColor` | The color scheme of the component. |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "surface"` | The variant of the component. |

Styling hooks:

- Selector: `[data-slot="accordion-panel"]`
- `data-open`: Present while the item is open.
- `data-closed`: Present while the item is closed, including while its panel animates out.
- `data-disabled`: Present when the item can't open or close.
- `data-starting-style`: Present for a panel's first frame. Style the state you animate from.
- `data-ending-style`: Present while a panel animates closed. Style the state you animate to.
- rx.ui's own styles select it by `[data-starting-style]`, `[data-ending-style]`.

### rx.ui.accordion.header

An accordion component.

- Renders: UI SDK's `AccordionHeader` `[data-slot="accordion-header"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AccordionHeader` `[data-slot="accordion-header"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `color_scheme` | `AccentColor` | The color scheme of the component. |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "surface"` | The variant of the component. |

Styling hooks:

- Selector: `[data-slot="accordion-header"]`
- `data-open`: Present while the item is open.
- `data-closed`: Present while the item is closed, including while its panel animates out.
- `data-disabled`: Present when the item can't open or close.

### rx.ui.accordion.item

An accordion component.

- Renders: UI SDK's `AccordionItem` `[data-slot="accordion-item"]`.
- Goes inside: `rx.ui.accordion.root`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AccordionItem` `[data-slot="accordion-item"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `color_scheme` | `AccentColor` | The color scheme of the component. |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "surface"` | The variant of the component. |
| `value` | `str` | A unique identifier for the item. |
| `disabled` | `bool` | When true, prevents the user from interacting with the item. |
| `header` | `Component \| str` | The header of the accordion item. |
| `content` | `Component \| str` | The content of the accordion item. |

Styling hooks:

- Selector: `[data-slot="accordion-item"]`
- `data-open`: Present while the item is open.
- `data-closed`: Present while the item is closed, including while its panel animates out.
- `data-disabled`: Present when the item can't open or close.
- rx.ui's own styles select it by `:focus-within`, `[data-open]`.

### rx.ui.accordion.icon

An accordion icon component.

- Renders: `LucideChevronDown`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `LucideChevronDown`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `int` | The size of the icon in pixels. |

### rx.ui.accordion.trigger

An accordion component.

- Renders: UI SDK's `AccordionTrigger` `[data-slot="accordion-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AccordionTrigger` `[data-slot="accordion-trigger"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `color_scheme` | `AccentColor` | The color scheme of the component. |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "surface"` | The variant of the component. |

Styling hooks:

- Selector: `[data-slot="accordion-trigger"]`
- `data-open`: Present while the item is open.
- `data-closed`: Present while the item is closed, including while its panel animates out.
- `data-disabled`: Present when the item can't open or close.
- rx.ui's own styles select it by `:hover`.
