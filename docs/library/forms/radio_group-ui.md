---
components:
  - rx.ui.radio_group
  - rx.ui.radio_group.root
  - rx.ui.radio_group.item
  - rx.ui.radio_cards.root
  - rx.ui.radio_cards.item
---
```python exec
import reflex as rx
```

# Radio Group

`rx.ui.radio_group` takes the props of `rx.radio_group` and renders native radio `input`s whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package. `rx.ui.radio` is the same component. The page also documents `rx.ui.radio_cards`.

## Basic Example

```python demo exec
class UIRadioState(rx.State):
    choice: str = "1"

    @rx.event
    def set_choice(self, value: str):
        self.choice = value


def ui_radio_example():
    return rx.ui.flex(
        rx.ui.radio_group(
            ["1", "2", "3"],
            value=UIRadioState.choice,
            on_change=UIRadioState.set_choice,
            direction="row",
        ),
        rx.ui.badge(UIRadioState.choice),
        spacing="3",
        align="center",
    )
```

```python test
def test_ui_radio_group_sets_badge(demo):
    group = demo.get_by_role("radiogroup")
    badge = group.locator("xpath=following-sibling::span")
    expect(group.get_by_role("radio")).to_have_count(3)
    expect(group.get_by_role("radio", name="1")).to_be_checked()
    expect(badge).to_have_text("1")
    group.get_by_role("radio", name="3").click()
    expect(group.get_by_role("radio", name="3")).to_be_checked()
    expect(group.get_by_role("radio", name="1")).not_to_be_checked()
    expect(badge).to_have_text("3")
    group.get_by_text("2", exact=True).click()
    expect(group.get_by_role("radio", name="2")).to_be_checked()
    expect(badge).to_have_text("2")
```

## Composing the Parts

An item given children is a label around its radio button and its text: a
press on the text checks it. The root lays its items out by `direction`,
`"column"` by default, and `spacing`, `"1"` by default, and is named for
assistive technology by `aria_label`, or by `aria_labelledby` with the id of
a visible heading.

```python demo
rx.ui.radio_group.root(
    rx.ui.radio_group.item("Default", value="default"),
    rx.ui.radio_group.item("Comfortable", value="comfortable"),
    rx.ui.radio_group.item("Compact", value="compact"),
    default_value="comfortable",
    direction="column",
    spacing="2",
    aria_label="Density",
)
```

```python test
def test_ui_radio_group_items_are_labels(demo):
    group = demo.get_by_role("radiogroup", name="Density")
    expect(group.get_by_role("radio")).to_have_count(3)
    expect(group.get_by_role("radio", name="Comfortable")).to_be_checked()
    group.get_by_text("Compact", exact=True).click()
    expect(group.get_by_role("radio", name="Compact")).to_be_checked()
    expect(group.get_by_role("radio", name="Comfortable")).not_to_be_checked()
    group.get_by_role("radio", name="Compact").press("ArrowUp")
    expect(group.get_by_role("radio", name="Comfortable")).to_be_checked()
```

## Radio Cards

```python demo
rx.ui.radio_cards.root(
    rx.ui.radio_cards.item(rx.ui.text("8-core CPU", weight="bold"), value="1"),
    rx.ui.radio_cards.item(rx.ui.text("6-core CPU", weight="bold"), value="2"),
    rx.ui.radio_cards.item(rx.ui.text("4-core CPU", weight="bold"), value="3"),
    default_value="1",
    columns=rx.breakpoints(initial="1", sm="3"),
    aria_label="Processor",
)
```

```python test
def test_ui_radio_cards_check_on_press(demo):
    group = demo.get_by_role("radiogroup", name="Processor")
    expect(group.get_by_role("radio")).to_have_count(3)
    expect(group.get_by_role("radio", name="8-core CPU")).to_be_checked()
    group.locator("label").filter(has_text="4-core CPU").click()
    expect(group.get_by_role("radio", name="4-core CPU")).to_be_checked()
    expect(group.get_by_role("radio", name="8-core CPU")).not_to_be_checked()
```

`aria_label` and `aria_labelledby` name the cards for assistive technology,
as they name a radio group.
