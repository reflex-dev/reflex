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

## Pending

`pending_announcement` is what screen readers hear once a press has been
running for a second, while a Promise the click handler returned is still
pending ("Loading" by default). A Reflex event handler returns no Promise: use
`loading`, bound to state, to show that a handler is running.
