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

```python test
def test_ui_checkbox_sets_state(demo):
    checkbox = demo.get_by_role("checkbox", name="Agree to terms")
    badge = demo.locator("span")
    expect(checkbox).not_to_be_checked()
    expect(badge).to_have_text("Unchecked")
    checkbox.click()
    expect(checkbox).to_be_checked()
    expect(badge).to_have_text("Checked")
    # A press on the label checks it too.
    demo.get_by_text("Agree to terms", exact=True).click()
    expect(checkbox).not_to_be_checked()
    expect(badge).to_have_text("Unchecked")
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

```python test
def test_ui_checkbox_sizes_and_variants(demo):
    checkboxes = demo.get_by_role("checkbox")
    expect(demo.locator("label")).to_have_text([
        "Size 1",
        "Size 2",
        "Size 3",
        "Soft",
        "Surface",
        "Disabled",
    ])
    for name in ["Size 1", "Size 2", "Size 3", "Soft", "Surface"]:
        expect(demo.get_by_role("checkbox", name=name)).to_be_checked()
    disabled = demo.get_by_role("checkbox", name="Disabled")
    expect(disabled).to_be_disabled()
    expect(disabled).not_to_be_checked()
    demo.get_by_role("checkbox", name="Soft").click()
    expect(demo.get_by_role("checkbox", name="Soft")).not_to_be_checked()
    expect(checkboxes).to_have_count(6)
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

```python test
def test_ui_checkbox_group_sets_state(demo, page):
    group = demo.get_by_role("group", name="Languages")
    selected = demo.locator("p")
    expect(group.get_by_role("checkbox")).to_have_count(3)
    expect(group.get_by_role("checkbox", name="Python")).to_be_checked()
    expect(selected).to_have_text("Selected: python")
    group.get_by_role("checkbox", name="Rust").click()
    expect(selected).to_have_text("Selected: python, rust")
    expect(group.get_by_role("checkbox", name="Rust")).to_be_checked()
    group.get_by_role("checkbox", name="Python").click()
    expect(selected).to_have_text("Selected: rust")
    expect(group.get_by_role("checkbox", name="Python")).not_to_be_checked()
    # Each checkbox is a stop of the Tab key.
    group.get_by_role("checkbox", name="Python").focus()
    page.keyboard.press("Tab")
    expect(group.get_by_role("checkbox", name="TypeScript")).to_be_focused()
    page.keyboard.press("Space")
    # The value keeps the order of the items.
    expect(selected).to_have_text("Selected: typescript, rust")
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

```python test
def test_ui_checkbox_cards_toggle(demo):
    cards = demo.get_by_role("checkbox")
    expect(cards).to_have_count(3)
    expect(demo.get_by_role("checkbox", name="8-core CPU")).to_be_checked()
    expect(demo.get_by_role("checkbox", name="32 GB RAM")).not_to_be_checked()
    expect(demo.get_by_role("checkbox", name="1 TB SSD")).not_to_be_checked()
    demo.locator("label", has_text="1 TB SSD").click()
    expect(demo.get_by_role("checkbox", name="1 TB SSD")).to_be_checked()
    demo.locator("label", has_text="8-core CPU").click()
    expect(demo.get_by_role("checkbox", name="8-core CPU")).not_to_be_checked()
```
