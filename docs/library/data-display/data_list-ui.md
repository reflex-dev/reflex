---
components:
  - rx.ui.data_list.root
  - rx.ui.data_list.item
  - rx.ui.data_list.label
  - rx.ui.data_list.value
---
```python exec
import reflex as rx
```

# Data List

`rx.ui.data_list` takes the props of `rx.data_list` and renders a description list of labels and values whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.data_list.root(
    rx.ui.data_list.item(
        rx.ui.data_list.label("Status"),
        rx.ui.data_list.value(
            rx.ui.badge("Authorized", variant="soft", color_scheme="jade")
        ),
        align="center",
    ),
    rx.ui.data_list.item(
        rx.ui.data_list.label("ID"),
        rx.ui.data_list.value(rx.ui.code("U-474747")),
    ),
    rx.ui.data_list.item(
        rx.ui.data_list.label("Name"),
        rx.ui.data_list.value("Vlad Moroz"),
        align="center",
    ),
)
```

```python test
def test_ui_data_list_labels_and_values(demo):
    expect(demo.locator("dt")).to_have_text(["Status", "ID", "Name"])
    expect(demo.locator("dd")).to_have_text(["Authorized", "U-474747", "Vlad Moroz"])
    expect(demo.locator("dd code")).to_have_text("U-474747")
```

## Orientation

```python demo
rx.ui.data_list.root(
    rx.ui.data_list.item(
        rx.ui.data_list.label("Name"),
        rx.ui.data_list.value("Vlad Moroz"),
    ),
    rx.ui.data_list.item(
        rx.ui.data_list.label("Email"),
        rx.ui.data_list.value("vlad@example.com"),
    ),
    orientation=rx.breakpoints(initial="vertical", sm="horizontal"),
)
```

```python test
def test_ui_data_list_orientation_per_breakpoint(demo, page):
    expect(demo.locator("dt")).to_have_text(["Name", "Email"])
    expect(demo.locator("dd")).to_have_text(["Vlad Moroz", "vlad@example.com"])
    label, value = demo.locator("dt").first, demo.locator("dd").first

    def placement():
        a, b = label.bounding_box(), value.bounding_box()
        return b["x"] > a["x"], b["y"] >= a["y"] + a["height"]

    # Horizontal from the sm breakpoint: the value beside its label.
    assert placement() == (True, False)
    page.set_viewport_size({"width": 400, "height": 800})
    # Vertical below it: the value under its label.
    assert placement() == (False, True)
```
