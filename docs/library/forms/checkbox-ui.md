---
components:
  - rx.ui.checkbox
  - rx.ui.checkbox_group.root
  - rx.ui.checkbox_group.item
  - rx.ui.checkbox_cards.root
  - rx.ui.checkbox_cards.item
---
```python exec
import reflex as rx
```

# Checkbox

`rx.ui.checkbox` takes the props of `rx.checkbox` and renders a native checkbox `input` with its label whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package. The page also documents `rx.ui.checkbox_group` and `rx.ui.checkbox_cards`, which take the props of `rx.checkbox_group` and `rx.checkbox_cards`.

## Basic Example

A native checkbox is checked by a click on it or on its label, with or without
JavaScript.

```python demo exec
class UICheckboxState(rx.State):
    checked: bool = False

    @rx.event
    def set_checked(self, value: bool):
        self.checked = value


def ui_checkbox_example():
    return rx.ui.flex(
        rx.ui.checkbox(
            "Agree to terms",
            checked=UICheckboxState.checked,
            on_change=UICheckboxState.set_checked,
        ),
        rx.ui.badge(rx.cond(UICheckboxState.checked, "Checked", "Unchecked")),
        spacing="3",
        align="center",
    )
```

## Sizes and Variants

```python demo
rx.ui.flex(
    rx.ui.checkbox("Size 1", size="1", default_checked=True),
    rx.ui.checkbox("Size 2", size="2", default_checked=True),
    rx.ui.checkbox("Size 3", size="3", default_checked=True),
    rx.ui.checkbox("Soft", variant="soft", default_checked=True),
    rx.ui.checkbox("Surface", variant="surface", default_checked=True),
    rx.ui.checkbox("Disabled", disabled=True),
    direction="column",
    spacing="2",
)
```

## Checkbox Group

```python demo exec
class UICheckboxGroupState(rx.State):
    selected: list[str] = ["python"]

    @rx.event
    def set_selected(self, value: list[str]):
        self.selected = value


def ui_checkbox_group_example():
    return rx.ui.flex(
        rx.ui.checkbox_group.root(
            rx.ui.checkbox_group.item("Python", value="python"),
            rx.ui.checkbox_group.item("TypeScript", value="typescript"),
            rx.ui.checkbox_group.item("Rust", value="rust"),
            value=UICheckboxGroupState.selected,
            on_value_change=UICheckboxGroupState.set_selected,
            aria_label="Languages",
        ),
        rx.ui.text("Selected: ", UICheckboxGroupState.selected.join(", ")),
        direction="column",
        spacing="3",
    )
```

Every checkbox of a group is a stop of the Tab key, as native checkboxes are;
the arrow keys do not move between them. `aria_label`, or `aria_labelledby`
with the id of a visible heading, names the group for assistive technology;
so it does the checkbox cards.

## Checkbox Cards

```python demo
rx.ui.checkbox_cards.root(
    rx.ui.checkbox_cards.item(rx.ui.text("8-core CPU", weight="bold"), value="cpu"),
    rx.ui.checkbox_cards.item(rx.ui.text("32 GB RAM", weight="bold"), value="ram"),
    rx.ui.checkbox_cards.item(rx.ui.text("1 TB SSD", weight="bold"), value="ssd"),
    default_value=["cpu"],
    columns=rx.breakpoints(initial="1", sm="3"),
)
```
