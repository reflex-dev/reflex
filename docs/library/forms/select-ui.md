---
components:
  - rx.ui.select
  - rx.ui.select.root
  - rx.ui.select.trigger
  - rx.ui.select.content
  - rx.ui.select.group
  - rx.ui.select.item
  - rx.ui.select.label
  - rx.ui.select.separator
---
```python exec
import reflex as rx
```

# Select

`rx.ui.select` takes the props of `rx.select` and renders the parts of a UI SDK select, a button and a list of options, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo exec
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

```python test
def test_ui_select_sets_badge(demo, page):
    trigger = demo.get_by_role("combobox")
    badge = trigger.locator("xpath=following-sibling::span")
    expect(trigger).to_have_text("apple")
    expect(badge).to_have_text("apple")
    trigger.click()
    listbox = page.get_by_role("listbox")
    expect(listbox.get_by_role("option")).to_have_text(["apple", "grape", "pear"])
    expect(listbox.get_by_role("option", name="apple")).to_have_attribute(
        "aria-selected", "true"
    )
    listbox.get_by_role("option", name="pear").click()
    expect(page.get_by_role("listbox")).to_have_count(0)
    expect(trigger).to_have_text("pear")
    expect(badge).to_have_text("pear")
```

## Composing the Parts

```python demo
rx.ui.select.root(
    rx.ui.select.trigger(placeholder="Pick a food"),
    rx.ui.select.content(
        rx.ui.select.group(
            rx.ui.select.label("Fruits"),
            rx.ui.select.item("Orange", value="orange"),
            rx.ui.select.item("Apple", value="apple"),
            rx.ui.select.item("Grape", value="grape", disabled=True),
        ),
        rx.ui.select.separator(),
        rx.ui.select.group(
            rx.ui.select.label("Vegetables"),
            rx.ui.select.item("Carrot", value="carrot"),
            rx.ui.select.item("Potato", value="potato"),
        ),
    ),
    default_value="apple",
)
```

```python test
def test_ui_select_groups_labels_and_disabled_item(demo, page):
    trigger = demo.get_by_role("combobox")
    expect(trigger).to_have_text("Apple")
    trigger.click()
    listbox = page.get_by_role("listbox")
    expect(listbox.get_by_role("group")).to_have_count(2)
    expect(
        listbox.get_by_role("group", name="Fruits").get_by_role("option")
    ).to_have_text([
        "Orange",
        "Apple",
        "Grape",
    ])
    expect(
        listbox.get_by_role("group", name="Vegetables").get_by_role("option")
    ).to_have_text(["Carrot", "Potato"])
    expect(listbox.get_by_role("option", name="Grape")).to_be_disabled()
    expect(listbox.locator('[data-slot="select-separator"]')).to_have_count(1)
    listbox.get_by_role("option", name="Carrot").click()
    expect(page.get_by_role("listbox")).to_have_count(0)
    expect(trigger).to_have_text("Carrot")
    trigger.click()
    expect(page.get_by_role("option", name="Carrot")).to_have_attribute(
        "aria-selected", "true"
    )
    page.keyboard.press("Escape")
    expect(page.get_by_role("listbox")).to_have_count(0)
    expect(trigger).to_have_text("Carrot")
```

The page behind an open list stays interactive, a long list scrolls, and
the trigger shows the chosen option's text. `position="item-aligned"` puts
the chosen option over the trigger.

A `value` of `""` chooses nothing, so the trigger shows its placeholder, as
with `rx.select`. The trigger has the `combobox` role, not `button`, so a test
that finds it by role looks for a combobox.

## Invalid

`aria_invalid=True` on the trigger marks the select invalid: its border is
red, and so is the ring while it has the focus. A disabled trigger keeps its
own look.

```python demo
rx.ui.select.root(
    rx.ui.select.trigger(placeholder="Plan", aria_invalid=True),
    rx.ui.select.content(
        rx.ui.select.item("Free", value="free"),
        rx.ui.select.item("Pro", value="pro"),
    ),
)
```

```python test
def test_ui_select_invalid_shows_placeholder(demo, page):
    trigger = demo.get_by_role("combobox")
    expect(trigger).to_have_attribute("aria-invalid", "true")
    expect(trigger).to_have_attribute("data-placeholder", "")
    expect(trigger).to_have_text("Plan")
    trigger.click()
    expect(page.get_by_role("option")).to_have_text(["Free", "Pro"])
    page.get_by_role("option", name="Pro").click()
    expect(trigger).to_have_text("Pro")
    expect(trigger).not_to_have_attribute("data-placeholder", "")
```
