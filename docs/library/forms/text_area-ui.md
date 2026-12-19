---
components:
  - rx.ui.text_area
---
```python exec
import reflex as rx
```

# Text Area

`rx.ui.text_area` takes the props of `rx.text_area` and renders UI SDK's `Textarea`, a native `textarea` element, inside a box whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo exec
class UITextAreaState(rx.State):
    text: str = "Hello World!"

    @rx.event
    def set_text(self, value: str):
        self.text = value


def ui_text_area_example():
    return rx.ui.flex(
        rx.ui.heading(UITextAreaState.text, as_="h3", size="4"),
        rx.ui.text_area(value=UITextAreaState.text, on_change=UITextAreaState.set_text),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_text_area_updates_heading(demo):
    area = demo.get_by_role("textbox")
    heading = demo.get_by_role("heading", level=3)
    expect(area).to_have_value("Hello World!")
    expect(heading).to_have_text("Hello World!")
    area.fill("Hi there")
    expect(heading).to_have_text("Hi there")
    area.press_sequentially(", Reflex")
    expect(area).to_have_value("Hi there, Reflex")
    expect(heading).to_have_text("Hi there, Reflex")
```

## Variants and Sizes

```python demo
rx.ui.flex(
    rx.ui.text_area(placeholder="Surface", variant="surface"),
    rx.ui.text_area(placeholder="Classic", variant="classic"),
    rx.ui.text_area(placeholder="Soft", variant="soft", size="3"),
    direction="column",
    spacing="3",
)
```

```python test
def test_ui_text_area_variants_and_sizes(demo):
    areas = demo.get_by_role("textbox")
    expect(areas).to_have_count(3)
    for index, (placeholder, size) in enumerate([
        ("Surface", "14px"),
        ("Classic", "14px"),
        ("Soft", "16px"),
    ]):
        expect(areas.nth(index)).to_have_attribute("placeholder", placeholder)
        expect(areas.nth(index)).to_have_css("font-size", size)
```

## Auto Resize

With `auto_resize=True` the text area grows and shrinks with its text. Bound it
with `min_height` and `max_height`; past the maximum, it scrolls.

```python demo
rx.ui.text_area(
    placeholder="Grows as you type",
    auto_resize=True,
    min_height="64px",
    max_height="200px",
)
```

```python test
def test_ui_text_area_auto_resize_between_bounds(demo):
    area = demo.get_by_role("textbox", name="Grows as you type")
    box = area.locator("xpath=..")
    expect(box).to_have_css("height", "64px")
    area.fill("\n".join(f"line {n}" for n in range(4)))
    expect(box).to_have_css("height", "92px")
    area.fill("\n".join(f"line {n}" for n in range(30)))
    expect(box).to_have_css("height", "200px")
    expect(area).to_have_css("overflow-y", "auto")
    area.fill("")
    expect(box).to_have_css("height", "64px")
```

## Submit Shortcut

`submit_shortcut` says which keys submit: `"enter"`, with Shift+Enter for a new
line, or `"mod+enter"` (Cmd or Ctrl with Enter), with Enter for a new line.
`on_submit` gets the value; without it, the shortcut submits the form the text
area is in. Without `submit_shortcut`, Enter always starts a new line.

```python demo exec
class UIChatState(rx.State):
    messages: list[str] = []

    @rx.event
    def send(self, value: str):
        self.messages.append(value)


def ui_chat_example():
    return rx.ui.flex(
        rx.foreach(UIChatState.messages, lambda message: rx.ui.text(message)),
        rx.ui.text_area(
            placeholder="Press Enter to send, Shift+Enter for a new line",
            submit_shortcut="enter",
            on_submit=UIChatState.send,
            auto_resize=True,
        ),
        direction="column",
        spacing="2",
    )
```

```python test
def test_ui_text_area_submit_shortcut_sends(demo):
    area = demo.get_by_role(
        "textbox", name="Press Enter to send, Shift+Enter for a new line"
    )
    area.press_sequentially("Hello")
    area.press("Enter")
    expect(demo.get_by_role("paragraph")).to_have_text(["Hello"])
    area.fill("")
    area.press_sequentially("one")
    area.press("Shift+Enter")
    area.press_sequentially("two")
    expect(area).to_have_value("one\ntwo")
    area.press("Enter")
    expect(demo.get_by_role("paragraph")).to_have_text(["Hello", "one two"])
```

`on_value_change` gets the new value when the user changes it, by typing or
by a reset of its form. To bind `value` to state, pair it with `on_change`,
which keeps what is typed while the state catches up.

The textarea has a `data-slot` of `textarea`, with `data-filled`,
`data-disabled`, `data-readonly` and `data-required` for its states.

## Invalid

`aria_invalid=True` marks the text area invalid: its border is red, and so is
the ring while it has the focus. A disabled or read-only text area keeps its
own look.

```python demo
rx.ui.text_area(default_value="Too short", aria_invalid=True)
```

```python test
def test_ui_text_area_invalid(demo):
    area = demo.get_by_role("textbox")
    expect(area).to_have_value("Too short")
    expect(area).to_have_attribute("aria-invalid", "true")
```
