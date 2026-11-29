---
components:
  - rx.ui.table.root
  - rx.ui.table.header
  - rx.ui.table.row
  - rx.ui.table.column_header_cell
  - rx.ui.table.body
  - rx.ui.table.cell
  - rx.ui.table.row_header_cell

TableRoot: |
  lambda **props: rx.ui.table.root(
      rx.ui.table.header(
          rx.ui.table.row(
              rx.ui.table.column_header_cell("Full Name"),
              rx.ui.table.column_header_cell("Email"),
          ),
      ),
      rx.ui.table.body(
          rx.ui.table.row(
              rx.ui.table.row_header_cell("Danilo Rosa"),
              rx.ui.table.cell("danilo@example.com"),
          ),
      ),
      **props,
  )

TableRow: |
  lambda **props: rx.ui.table.root(
      rx.ui.table.body(
          rx.ui.table.row(
              rx.ui.table.row_header_cell("Danilo Rosa"),
              rx.ui.table.cell("danilo@example.com"),
              **props,
          ),
      ),
  )

TableColumnHeaderCell: |
  lambda **props: rx.ui.table.root(
      rx.ui.table.header(
          rx.ui.table.row(
              rx.ui.table.column_header_cell("Full Name", **props),
              rx.ui.table.column_header_cell("Email", **props),
          ),
      ),
  )

TableCell: |
  lambda **props: rx.ui.table.root(
      rx.ui.table.body(
          rx.ui.table.row(
              rx.ui.table.cell("danilo@example.com", **props),
              rx.ui.table.cell("Developer", **props),
          ),
      ),
  )

TableRowHeaderCell: |
  lambda **props: rx.ui.table.root(
      rx.ui.table.body(
          rx.ui.table.row(
              rx.ui.table.row_header_cell("Danilo Rosa", **props),
              rx.ui.table.cell("danilo@example.com"),
          ),
      ),
  )
---
```python exec
import reflex as rx
```

# Table

`rx.ui.table` takes the props of `rx.table` and renders a `table` element and its parts whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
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

## From State

```python demo exec
class UITableState(rx.State):
    people: list[dict[str, str]] = [
        {"name": "Danilo Rosa", "email": "danilo@example.com"},
        {"name": "Zahra Ambessa", "email": "zahra@example.com"},
        {"name": "Jasper Eriksson", "email": "jasper@example.com"},
    ]


def ui_table_from_state():
    return rx.ui.table.root(
        rx.ui.table.header(
            rx.ui.table.row(
                rx.ui.table.column_header_cell("Name"),
                rx.ui.table.column_header_cell("Email"),
            ),
        ),
        rx.ui.table.body(
            rx.foreach(
                UITableState.people,
                lambda person: rx.ui.table.row(
                    rx.ui.table.row_header_cell(person["name"]),
                    rx.ui.table.cell(person["email"]),
                ),
            ),
        ),
        size="1",
    )
```

The cells of `rx.ui.table` declare the spacing props of Radix Themes (`p`,
`px`, `pt`, ...), so they take them as `rx.table` cells do.
