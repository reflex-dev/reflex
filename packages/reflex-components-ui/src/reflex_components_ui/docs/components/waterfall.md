# rx.ui.waterfall

The spans of a trace as a treegrid of rows, with one tab stop.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/waterfall/ui/

## Example

```python
rx.ui.waterfall(
    [
        {
            "value": "checkout",
            "label": "POST /checkout",
            "start": 0,
            "duration": 920,
            "children": [
                {"value": "auth", "label": "auth.verify", "start": 12, "duration": 64},
                {"value": "cart", "label": "cart.load", "start": 80, "duration": 310},
                {
                    "value": "payment",
                    "label": "payments.charge",
                    "start": 400,
                    "duration": 470,
                },
            ],
        },
        {"value": "email", "label": "email.enqueue", "start": 880, "duration": 30},
    ],
    default_expanded=["checkout"],
    aria_label="Checkout trace",
    variant="surface",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.waterfall.root` | UI SDK's `Waterfall` |   |
| `rx.ui.waterfall.header_row` | UI SDK's `WaterfallHeaderRow` |   |
| `rx.ui.waterfall.column_header` | UI SDK's `WaterfallColumnHeader` |   |
| `rx.ui.waterfall.axis` | UI SDK's `WaterfallAxis` |   |
| `rx.ui.waterfall.tick` | UI SDK's `WaterfallTick` |   |
| `rx.ui.waterfall.mark` | UI SDK's `WaterfallMark` `[data-slot="waterfall-mark"]` |   |
| `rx.ui.waterfall.row` | UI SDK's `WaterfallRow` `[data-slot="waterfall-row"]` |   |
| `rx.ui.waterfall.row_header` | UI SDK's `WaterfallRowHeader` `[data-slot="waterfall-row-header"]` |   |
| `rx.ui.waterfall.indicator` | UI SDK's `WaterfallIndicator` `[data-slot="waterfall-indicator"]` |   |
| `rx.ui.waterfall.cell` | UI SDK's `WaterfallCell` `[data-slot="waterfall-cell"]` |   |
| `rx.ui.waterfall.bar` | UI SDK's `WaterfallBar` `[data-slot="waterfall-bar"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.waterfall.root` | `str`, `ChangeDetails` | Fired when a row is selected by a click, Enter or Space, with its span's value. |
| `on_expanded_change` | `rx.ui.waterfall.root` | `list[str]`, `ChangeDetails` | Fired when spans expand or collapse, with the values of the expanded spans. |
| `on_highlight` | `rx.ui.waterfall.root` | `str`, `int` | Fired when the keyboard moves to a row, with its span's value and its index among the rows that show. |

## API Reference

### rx.ui.waterfall.root

The spans of a trace as a treegrid of rows, with one tab stop.

- Renders: UI SDK's `Waterfall`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Waterfall`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `items` | `Sequence[Mapping[str, Any]]` | The spans, each a dict of value, label, start and duration in milliseconds, and the spans it started as children. |
| `range` | `Sequence[float]` | The stretch of time the axis shows, as [start, end] in milliseconds: bars outside it shrink to its edges. Change it to zoom or pan. |
| `value` | `str` | The selected span's value, with on_value_change. None selects nothing. |
| `default_value` | `str` | The span selected at first, when uncontrolled. |
| `expanded` | `Sequence[str]` | The values of the spans that show their children, with on_expanded_change. |
| `default_expanded` | `Sequence[str]` | The spans expanded at first, when uncontrolled. |
| `format` | `Mapping[str, Any]` | How times read on the axis and to screen readers: Intl.NumberFormat options for a number of milliseconds, such as {"style": "unit", "unit": "millisecond", "unitDisplay": "narrow"}. |
| `locale` | `str` | The locale times are formatted in. Defaults to the page's lang. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the rows and their text: "1" - "3". |
| `variant` | `"ghost" \| "surface"` | The look: "ghost" (rows alone) or "surface" (a bordered panel). |
| `color_scheme` | `AccentColor` | The color of the bars and of the selected row. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Fired when a row is selected by a click, Enter or Space, with its span's value. |
| `on_expanded_change` | `list[str]`, `ChangeDetails` | Fired when spans expand or collapse, with the values of the expanded spans. |
| `on_highlight` | `str`, `int` | Fired when the keyboard moves to a row, with its span's value and its index among the rows that show. |

### rx.ui.waterfall.header_row

The row of column headers, above the rows.

- Renders: UI SDK's `WaterfallHeaderRow`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `WaterfallHeaderRow`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.waterfall.column_header

A column's header, like "Name", or the one that holds the axis.

- Renders: UI SDK's `WaterfallColumnHeader`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `WaterfallColumnHeader`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- rx.ui's own styles select it by `:focus-visible`.

### rx.ui.waterfall.axis

The ruler of round times above the bars, hidden from screen readers.

- Renders: UI SDK's `WaterfallAxis`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `WaterfallAxis`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `max_ticks` | `int` | The most ticks the axis shows. Ticks fall on round times, so it may show fewer. |

### rx.ui.waterfall.tick

One time on the axis, placed by ``--waterfall-tick``. Without children it shows the time.

- Renders: UI SDK's `WaterfallTick`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `WaterfallTick`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `time` | `float` | The moment it marks, in milliseconds. |

Styling hooks:

- rx.ui's own styles select it by `[data-outside]`.

### rx.ui.waterfall.mark

A moment across every row, like DOMContentLoaded, placed by ``--waterfall-mark``.

- Renders: UI SDK's `WaterfallMark` `[data-slot="waterfall-mark"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `WaterfallMark` `[data-slot="waterfall-mark"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `time` | `float` | The moment it marks, in milliseconds. |

Styling hooks:

- Selector: `[data-slot="waterfall-mark"]`
- `data-outside`: Present while the mark's time is outside the range, so it doesn't show on the axis.
- rx.ui's own styles select it by `[data-outside]`.

### rx.ui.waterfall.row

One span's row, which places its bar.

- Renders: UI SDK's `WaterfallRow` `[data-slot="waterfall-row"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `WaterfallRow` `[data-slot="waterfall-row"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value of the span the row shows. |

Styling hooks:

- Selector: `[data-slot="waterfall-row"]`
- `data-level` (`1`, `2`): The span's depth, from 1 at the top level. Also in the `--waterfall-level` variable.
- `data-branch`: Present on a span with children.
- `data-expanded`: Present while a span with children is expanded.
- `data-selected`: Present on the selected span's row and its parts.
- rx.ui's own styles select it by `:hover`, `[data-selected]`, `:focus-visible`.

### rx.ui.waterfall.row_header

The cell that names the span, indented by its depth.

- Renders: UI SDK's `WaterfallRowHeader` `[data-slot="waterfall-row-header"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `WaterfallRowHeader` `[data-slot="waterfall-row-header"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="waterfall-row-header"]`
- `data-level` (`1`, `2`): The span's depth, from 1 at the top level. Also in the `--waterfall-level` variable.
- `data-branch`: Present on a span with children.
- `data-expanded`: Present while a span with children is expanded.
- `data-selected`: Present on the selected span's row and its parts.
- rx.ui's own styles select it by `:focus-visible`, `[data-selected]`.

### rx.ui.waterfall.indicator

What expands and collapses a span with children: a chevron that turns.

- Renders: UI SDK's `WaterfallIndicator` `[data-slot="waterfall-indicator"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `WaterfallIndicator` `[data-slot="waterfall-indicator"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="waterfall-indicator"]`
- `data-level` (`1`): The span's depth, from 1 at the top level. Also in the `--waterfall-level` variable.
- `data-branch`: Present on a span with children.
- `data-expanded`: Present while a span with children is expanded.
- rx.ui's own styles select it by `[data-branch]`, `:hover`, `[data-expanded]`.

### rx.ui.waterfall.cell

Any other column of a row, like a status or a size.

- Renders: UI SDK's `WaterfallCell` `[data-slot="waterfall-cell"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `WaterfallCell` `[data-slot="waterfall-cell"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="waterfall-cell"]`
- `data-level` (`1`, `2`): The span's depth, from 1 at the top level. Also in the `--waterfall-level` variable.
- `data-branch`: Present on a span with children.
- `data-expanded`: Present while a span with children is expanded.
- `data-selected`: Present on the selected span's row and its parts.
- rx.ui's own styles select it by `:focus-visible`.

### rx.ui.waterfall.bar

The cell on the time axis, which draws the span's bar.

- Renders: UI SDK's `WaterfallBar` `[data-slot="waterfall-bar"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `WaterfallBar` `[data-slot="waterfall-bar"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="waterfall-bar"]`
- `data-level` (`1`, `2`): The span's depth, from 1 at the top level. Also in the `--waterfall-level` variable.
- `data-branch`: Present on a span with children.
- `data-expanded`: Present while a span with children is expanded.
- `data-selected`: Present on the selected span's row and its parts.
- rx.ui's own styles select it by `:focus-visible`, `[data-selected]`.
