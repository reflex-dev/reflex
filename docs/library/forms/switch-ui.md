---
components:
  - rx.ui.switch
---
```python exec
import reflex as rx
```

# Switch

`rx.ui.switch` takes the props of `rx.switch` and renders a native checkbox `input` with the switch role whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo exec
class UISwitchState(rx.State):
    on: bool = True

    @rx.event
    def set_on(self, value: bool):
        self.on = value


def ui_switch_example():
    return rx.ui.flex(
        rx.ui.switch(checked=UISwitchState.on, on_change=UISwitchState.set_on),
        rx.ui.badge(rx.cond(UISwitchState.on, "On", "Off")),
        spacing="3",
        align="center",
    )
```

```python test
def test_ui_switch_toggles_badge(demo):
    switch = demo.get_by_role("switch")
    badge = switch.locator("xpath=following-sibling::span")
    expect(switch).to_be_checked()
    expect(badge).to_have_text("On")
    switch.click()
    expect(switch).not_to_be_checked()
    expect(badge).to_have_text("Off")
    switch.press("Space")
    expect(switch).to_be_checked()
    expect(badge).to_have_text("On")
```

## Sizes and Variants

```python demo
rx.ui.flex(
    rx.ui.switch(size="1", default_checked=True),
    rx.ui.switch(size="2", default_checked=True),
    rx.ui.switch(size="3", default_checked=True),
    rx.ui.switch(variant="soft", default_checked=True),
    rx.ui.switch(variant="surface", default_checked=True),
    rx.ui.switch(disabled=True),
    spacing="3",
    align="center",
)
```

```python test
def test_ui_switch_sizes_variants_and_disabled(demo):
    switches = demo.get_by_role("switch")
    expect(switches).to_have_count(6)
    for index in range(5):
        expect(switches.nth(index)).to_be_checked()
        expect(switches.nth(index)).to_be_enabled()
    expect(switches.last).not_to_be_checked()
    expect(switches.last).to_be_disabled()
    for index, (width, height) in enumerate([
        ("28px", "16px"),
        ("35px", "20px"),
        ("42px", "24px"),
    ]):
        expect(switches.nth(index)).to_have_css("width", width)
        expect(switches.nth(index)).to_have_css("height", height)
    switches.nth(3).click()
    expect(switches.nth(3)).not_to_be_checked()
```
