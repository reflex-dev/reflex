---
components:
  - rx.button

Button: |
  lambda **props: rx.button("Basic Button", **props)
---

```python exec
import reflex as rx
```

# Button

Buttons are essential elements in your application's user interface that users can click to trigger events.

## Basic Example

The `on_click` trigger is called when the button is clicked.

```python demo exec
class CountState(rx.State):
    count: int = 0

    @rx.event
    def increment(self):
        self.count += 1

    @rx.event
    def decrement(self):
        self.count -= 1


def counter():
    return rx.flex(
        rx.button(
            "Decrement",
            variant="outline",
            size="3",
            on_click=CountState.decrement,
        ),
        rx.heading(CountState.count, as_="h2", size="8", weight="regular"),
        rx.button(
            "Increment",
            size="3",
            on_click=CountState.increment,
        ),
        spacing="5",
        align="center",
    )
```

```python test
def test_button_counter(demo):
    count = demo.get_by_role("heading")
    expect(count).to_have_text("0")
    demo.get_by_role("button", name="Increment").click()
    demo.get_by_role("button", name="Increment").click()
    expect(count).to_have_text("2")
    demo.get_by_role("button", name="Decrement").click()
    expect(count).to_have_text("1")
```

## Loading and Disabled

Set `loading` to `True` while the button's action is in progress. The button shows a spinner and ignores further clicks. `disabled` also prevents clicks, but doesn't show a spinner.

```python demo
rx.flex(
    rx.button("Regular", size="3"),
    rx.button("Loading", loading=True, size="3"),
    rx.button("Disabled", disabled=True, size="3"),
    spacing="3",
    wrap="wrap",
    justify="center",
)
```

```python test
def test_button_loading_and_disabled(demo):
    expect(demo.get_by_role("button")).to_have_count(3)
    expect(demo.get_by_role("button", name="Regular")).to_be_enabled()
    loading = demo.get_by_role("button", name="Loading")
    disabled = demo.get_by_role("button", name="Disabled")
    expect(loading).to_be_disabled()
    expect(loading.locator(".rt-Spinner")).to_be_visible()
    expect(disabled).to_be_disabled()
    expect(disabled.locator(".rt-Spinner")).to_have_count(0)
```
