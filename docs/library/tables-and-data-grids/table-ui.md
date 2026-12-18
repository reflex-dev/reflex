---
components:
  - rx.ui.table.root
  - rx.ui.table.header
  - rx.ui.table.row
  - rx.ui.table.column_header_cell
  - rx.ui.table.body
  - rx.ui.table.cell
  - rx.ui.table.row_header_cell
---
```python exec
import reflex as rx
```

# Table

`rx.ui.table` takes the props of `rx.table` and renders a `table` element and its parts whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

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

```python test
def test_ui_table_cells(demo):
    table = demo.get_by_role("table")
    expect(table.get_by_role("columnheader")).to_have_text([
        "Full Name",
        "Email",
        "Group",
    ])
    expect(table.get_by_role("rowheader")).to_have_text([
        "Danilo Rosa",
        "Zahra Ambessa",
    ])
    expect(table.get_by_role("cell")).to_have_text([
        "danilo@example.com",
        "Developer",
        "zahra@example.com",
        "Admin",
    ])
    expect(table.get_by_role("row")).to_have_count(3)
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

```python test
def test_ui_table_rows_from_state(demo):
    table = demo.get_by_role("table")
    expect(table.get_by_role("columnheader")).to_have_text(["Name", "Email"])
    expect(table.get_by_role("rowheader")).to_have_text([
        "Danilo Rosa",
        "Zahra Ambessa",
        "Jasper Eriksson",
    ])
    expect(table.get_by_role("cell")).to_have_text([
        "danilo@example.com",
        "zahra@example.com",
        "jasper@example.com",
    ])
```

The cells of `rx.ui.table` declare the spacing props of Radix Themes (`p`,
`px`, `pt`, ...), so they take them as `rx.table` cells do.
