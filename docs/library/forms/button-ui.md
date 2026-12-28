---
components:
  - rx.ui.button
  - rx.ui.icon_button
---

```python exec
import reflex as rx
```

# Button

`rx.ui.button` and `rx.ui.icon_button` take the props of `rx.button` and
`rx.icon_button` and render UI SDK's `Button`, a native `button` element whose
styles are compiled at build time. See [rx.ui](/rx-ui/overview/) for how to
install the package and opt in.

The button has a `data-slot` of `button`, and `data-disabled` while it is
disabled, for styles of your own.

## Basic Example

```python demo exec
class UICountState(rx.State):
    count: int = 0

    @rx.event
    def increment(self):
        self.count += 1

    @rx.event
    def decrement(self):
        self.count -= 1


def ui_counter():
    return rx.ui.flex(
        rx.ui.button("Decrement", color_scheme="red", on_click=UICountState.decrement),
        rx.ui.heading(UICountState.count, as_="h2"),
        rx.ui.button(
            "Increment", color_scheme="grass", on_click=UICountState.increment
        ),
        spacing="3",
    )
```

```python test
def test_ui_button_counter(demo):
    count = demo.get_by_role("heading", level=2)
    expect(count).to_have_text("0")
    demo.get_by_role("button", name="Increment").click()
    expect(count).to_have_text("1")
    demo.get_by_role("button", name="Increment").click()
    expect(count).to_have_text("2")
    demo.get_by_role("button", name="Decrement").click()
    expect(count).to_have_text("1")
```

## Variants and Sizes

```python demo
rx.ui.flex(
    rx.ui.button("Classic", variant="classic"),
    rx.ui.button("Solid", variant="solid"),
    rx.ui.button("Soft", variant="soft"),
    rx.ui.button("Surface", variant="surface"),
    rx.ui.button("Outline", variant="outline"),
    rx.ui.button("Ghost", variant="ghost"),
    spacing="3",
    align="center",
    wrap="wrap",
)
```

```python test
def test_ui_button_variants(demo):
    expect(demo.get_by_role("button")).to_have_text([
        "Classic",
        "Solid",
        "Soft",
        "Surface",
        "Outline",
        "Ghost",
    ])
    for button in demo.get_by_role("button").all():
        expect(button).to_have_attribute("data-slot", "button")
        expect(button).to_be_enabled()
```

```python demo
rx.ui.flex(
    rx.ui.button("Size 1", size="1"),
    rx.ui.button("Size 2", size="2"),
    rx.ui.button("Size 3", size="3"),
    rx.ui.button("Size 4", size="4"),
    spacing="3",
    align="center",
)
```

```python test
def test_ui_button_sizes_grow(demo):
    buttons = demo.get_by_role("button")
    expect(buttons).to_have_text(["Size 1", "Size 2", "Size 3", "Size 4"])
    heights = [button.bounding_box()["height"] for button in buttons.all()]
    assert heights == sorted(set(heights)), heights
```

## Loading and Disabled

`loading=True` shows a spinner over the children and disables the button, so
it cannot be pressed twice. `disabled=True` disables it without a spinner.

```python demo
rx.ui.flex(
    rx.ui.button("Regular"),
    rx.ui.button("Loading", loading=True),
    rx.ui.button("Disabled", disabled=True),
    spacing="2",
)
```

```python test
def test_ui_button_loading_and_disabled(demo):
    expect(demo.get_by_role("button", name="Regular")).to_be_enabled()
    loading = demo.get_by_role("button", name="Loading")
    expect(loading).to_be_disabled()
    expect(loading).to_have_attribute("data-disabled", "")
    # The label stays for screen readers while the spinner covers it.
    expect(loading.locator("span[aria-hidden=true]")).to_have_text("Loading")
    expect(demo.get_by_role("button", name="Disabled")).to_be_disabled()
```

## Icon Button

`rx.ui.icon_button` is a square button for one icon. Give it an `aria_label`:
the icon has no text a screen reader can announce.

```python demo
rx.ui.flex(
    rx.ui.icon_button(rx.icon("plus"), aria_label="Add", variant="solid"),
    rx.ui.icon_button(rx.icon("pencil"), aria_label="Edit", variant="soft"),
    rx.ui.icon_button(
        rx.icon("trash-2"), aria_label="Delete", color_scheme="red", variant="outline"
    ),
    spacing="3",
)
```

```python test
def test_ui_icon_buttons_are_named(demo):
    expect(demo.get_by_role("button")).to_have_count(3)
    for name in ["Add", "Edit", "Delete"]:
        button = demo.get_by_role("button", name=name, exact=True)
        expect(button).to_have_attribute("aria-label", name)
        expect(button.locator("svg")).to_have_count(1)
        expect(button).to_have_text("")
```

## Forms

A button in a form submits it, as a native `button` does, unless it is given a
`type`: `type="button"` for a button that only runs its `on_click`, or
`type="reset"` to restore the form's default values. A button a trigger renders,
such as the child of `rx.ui.dialog.trigger` or `rx.popover.trigger`, submits
nothing, through `rx.cond` or `rx.foreach` too. Outside a form, a button is a
plain button, unless `form` names the `id` of the form it submits.

A button inside an `rx.memo` component is compiled once for every place the
component is used, in a form or not, so it does not know it is in one: give
it `type="submit"` when it submits its form.

```python demo
rx.ui.form(
    rx.ui.flex(
        rx.ui.input(name="email", default_value="ada@example.com"),
        rx.ui.button("Subscribe"),
        rx.ui.button("Reset", type="reset", variant="soft"),
        spacing="2",
    ),
    reset_on_submit=False,
)
```

```python test
def test_ui_button_submits_and_resets_form(demo, page):
    field = demo.get_by_role("textbox")
    navigations = []
    page.on(
        "framenavigated",
        lambda frame: frame == page.main_frame and navigations.append(frame.url),
    )
    expect(demo.get_by_role("button", name="Subscribe")).to_have_attribute(
        "type", "submit"
    )
    expect(demo.get_by_role("button", name="Reset")).to_have_attribute("type", "reset")
    field.fill("grace@example.com")
    demo.get_by_role("button", name="Subscribe").click()
    demo.get_by_role("button", name="Reset").click()
    expect(field).to_have_value("ada@example.com")
    # The form handles the submit in the page, without navigating.
    assert navigations == []
```

## Focusable When Disabled

`disabled=True` takes a button out of the tab order. With
`focusable_when_disabled=True` it stays there, marked with `aria-disabled`, so it
keeps the focus while it turns disabled and can say why it is unavailable,
through `aria_describedby`. Presses still do nothing.

```python demo
rx.ui.flex(
    rx.ui.button(
        "Publish",
        disabled=True,
        focusable_when_disabled=True,
        aria_describedby="publish-hint",
    ),
    rx.ui.text("Add a title to publish.", id="publish-hint", size="2"),
    spacing="3",
    align="center",
)
```

```python test
def test_ui_button_focusable_when_disabled(demo):
    button = demo.get_by_role("button", name="Publish")
    expect(button).to_have_attribute("aria-disabled", "true")
    expect(button).to_have_accessible_description("Add a title to publish.")
    button.focus()
    expect(button).to_be_focused()
    expect(button).to_be_disabled()
```

## Links

With `as_child=True` the button renders its only child, such as a link, with
the look of a button. A link stays a link: it keeps its `href` and opens in a
new tab as a link does. A disabled one cannot navigate and leaves the tab
order.

```python demo
rx.ui.flex(
    rx.ui.button(rx.el.a("Get started", href="#links"), as_child=True),
    rx.ui.button(rx.el.a("Changelog", href="#links"), as_child=True, disabled=True),
    spacing="3",
)
```

```python test
def test_ui_button_links(demo, page):
    url = page.url
    navigations = []
    page.on(
        "framenavigated",
        lambda frame: frame == page.main_frame and navigations.append(frame.url),
    )
    disabled = demo.get_by_role("link", name="Changelog")
    expect(disabled).to_have_attribute("aria-disabled", "true")
    expect(disabled).to_have_attribute("tabindex", "-1")
    disabled.dispatch_event("click")
    link = demo.get_by_role("link", name="Get started")
    expect(link).to_have_attribute("href", "/docs/library/forms/button/ui/#links")
    link.click()
    expect(page).to_have_url(url + "#links")
    # Only the enabled link navigated.
    assert navigations == [url + "#links"]
```

## Pending

`pending_announcement` is what screen readers hear once a press has been
running for a second, while a Promise the click handler returned is still
pending ("Loading" by default). A Reflex event handler returns no Promise: use
`loading`, bound to state, to show that a handler is running.
