# rx.ui.table

A semantic table for presenting tabular data.

Human docs, with live demos: https://reflex.dev/docs/library/tables-and-data-grids/table/ui/

## Example

```python
rx.ui.table.root(
    rx.ui.table.header(
        rx.ui.table.row(
            rx.ui.table.column_header_cell("Full Name"),
            rx.ui.table.column_header_cell("Email"),
            rx.ui.table.column_header_cell("Group"),
        ),
    ),
    rx.ui.table.body(
        rx.ui.table.row(
            rx.ui.table.row_header_cell("Danilo Rosa"),
            rx.ui.table.cell("danilo@example.com"),
            rx.ui.table.cell("Developer"),
        ),
        rx.ui.table.row(
            rx.ui.table.row_header_cell("Zahra Ambessa"),
            rx.ui.table.cell("zahra@example.com"),
            rx.ui.table.cell("Admin"),
        ),
    ),
    variant="surface",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.table.root` | `<div>` |   |
| `rx.ui.table.header` | `<thead>` | `TableRootTable` |
| `rx.ui.table.body` | `<tbody>` | `TableRootTable` |
| `rx.ui.table.row` | `<tr>` |   |
| `rx.ui.table.cell` | `<td>` |   |
| `rx.ui.table.column_header_cell` | `<th>` |   |
| `rx.ui.table.row_header_cell` | `<th>` |   |

## API Reference

### rx.ui.table.root

A semantic table for presenting tabular data.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `align` | `"center" \| "left" \| "right"` | Alignment of the table |
| `summary` | `str` | Provides a summary of the table's purpose and structure |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the table: "1" \| "2" \| "3" |
| `variant` | `"ghost" \| "surface"` | The variant of the table |

Styling hooks:

- rx.ui's own styles select it by `:focus-visible`.

### rx.ui.table.header

The header of the table defines column names and other non-data elements.

- Renders: `<thead>`.
- Goes inside: `TableRootTable`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<thead>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.table.body

The body of the table contains the data rows.

- Renders: `<tbody>`.
- Goes inside: `TableRootTable`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<tbody>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.table.row

A row containing table cells.

- Renders: `<tr>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<tr>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `align` | `"baseline" \| "center" \| "end" \| "start"` | The alignment of the row |

### rx.ui.table.cell

A cell containing data.

- Renders: `<td>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<td>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `align` | `"center" \| "char" \| "justify" \| "left" \| "right"` | Alignment of the content within the table cell |
| `col_span` | `int` | Number of columns a cell should span |
| `headers` | `str` | IDs of the headers associated with this cell |
| `row_span` | `int` | Number of rows a cell should span |
| `p` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding: "0" - "9" # noqa: ERA001 |
| `px` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding horizontal: "0" - "9" |
| `py` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding vertical: "0" - "9" |
| `pt` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding top: "0" - "9" |
| `pr` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding right: "0" - "9" |
| `pb` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding bottom: "0" - "9" |
| `pl` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding left: "0" - "9" |
| `justify` | `"center" \| "end" \| "start"` | The justification of the column |
| `min_width` | `Responsive[str]` | The minimum width of the cell |
| `max_width` | `Responsive[str]` | The maximum width of the cell |

### rx.ui.table.column_header_cell

A table cell that is semantically treated as a column header.

- Renders: `<th>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<th>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `align` | `"center" \| "char" \| "justify" \| "left" \| "right"` | Alignment of the content within the table header cell |
| `col_span` | `int` | Number of columns a header cell should span |
| `headers` | `str` | IDs of the headers associated with this header cell |
| `row_span` | `int` | Number of rows a header cell should span |
| `scope` | `str` | Scope of the header cell (row, col, rowgroup, colgroup) |
| `justify` | `"center" \| "end" \| "start"` | The justification of the column |
| `min_width` | `Responsive[str]` | The minimum width of the cell |
| `max_width` | `Responsive[str]` | The maximum width of the cell |

### rx.ui.table.row_header_cell

A table cell that is semantically treated as a row header.

- Renders: `<th>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<th>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `align` | `"center" \| "char" \| "justify" \| "left" \| "right"` | Alignment of the content within the table header cell |
| `col_span` | `int` | Number of columns a header cell should span |
| `headers` | `str` | IDs of the headers associated with this header cell |
| `row_span` | `int` | Number of rows a header cell should span |
| `scope` | `str` | Scope of the header cell (row, col, rowgroup, colgroup) |
| `p` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding: "0" - "9" # noqa: ERA001 |
| `px` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding horizontal: "0" - "9" |
| `py` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding vertical: "0" - "9" |
| `pt` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding top: "0" - "9" |
| `pr` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding right: "0" - "9" |
| `pb` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding bottom: "0" - "9" |
| `pl` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Padding left: "0" - "9" |
| `justify` | `"center" \| "end" \| "start"` | The justification of the column |
| `min_width` | `Responsive[str]` | The minimum width of the cell |
| `max_width` | `Responsive[str]` | The maximum width of the cell |
