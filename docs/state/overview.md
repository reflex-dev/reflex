```python exec
import reflex as rx


def definition(title, *children):
    return rx.vstack(
        rx.heading(
            title,
            as_="h2",
            font_size="1em",
            font_weight="bold",
            color=rx.color("mauve", 12),
        ),
        *children,
        color=rx.color("mauve", 10),
        padding="1em",
        border=f"1px solid {rx.color('mauve', 4)}",
        background_color=rx.color("mauve", 2),
        border_radius="8px",
        _hover={
            "border": f"1px solid {rx.color('mauve', 5)}",
            "background_color": rx.color("mauve", 3),
        },
        align_items="start",
    )
```

# State

Use state to keep track of values that change as someone uses your app. In the example below, clicking a heading runs a Python handler that changes its color. Reflex sends the update to the browser.

```md video https://youtube.com/embed/ITOZkzjtjUA?start=1206&end=1869
# Video: State Overview
```

## State Basics

You can define state by creating a class that inherits from `rx.State`:

```python
import reflex as rx


class State(rx.State):
    """Define your app state here."""
```

A state class is made up of two parts: vars and event handlers.

**Vars** are variables in your app that can change over time.

**Event handlers** are functions that modify these vars in response to events.

State declarations cannot reuse framework method or bookkeeping names, such as
`get_state`, `get_delta`, or `dirty_vars`. Reflex checks these names when
creating a state class and when adding vars, event handlers, or route arguments
dynamically. Rename a conflicting declaration and update its references. Ordinary
backend names such as `_count` remain supported.

These are the main concepts to understand how state works in Reflex:

```python eval
rx.grid(
    definition(
        "Base Var",
        rx.list.unordered(
            rx.list.item("Any variable in your app that can change over time."),
            rx.list.item("Defined as a field in a ", rx.code("State"), " class"),
            rx.list.item("Can only be modified by event handlers."),
        ),
    ),
    definition(
        "Computed Var",
        rx.list.unordered(
            rx.list.item("Vars that change automatically based on other vars."),
            rx.list.item(
                "Defined as functions using the ",
                rx.code("@rx.var"),
                " decorator.",
            ),
            rx.list.item("Recomputed when their dependencies change."),
        ),
    ),
    definition(
        "Event Trigger",
        rx.list.unordered(
            rx.list.item(
                "A user interaction that triggers an event, such as a button click."
            ),
            rx.list.item(
                "Defined as special component props, such as ",
                rx.code("on_click"),
                ".",
            ),
            rx.list.item("Can be used to trigger event handlers."),
        ),
    ),
    definition(
        "Event Handlers",
        rx.list.unordered(
            rx.list.item("Functions that update the state in response to events."),
            rx.list.item("Defined as methods in the ", rx.code("State"), " class."),
            rx.list.item(
                "Can be called by event triggers, or by other event handlers."
            ),
        ),
    ),
    margin_bottom="1em",
    spacing="2",
    columns="2",
)
```

## Example

Here is an example of how to use state within a Reflex app.
Click the text to change its color.

```python demo exec
class ExampleState(rx.State):
    # A base var for the list of colors to cycle through.
    colors: list[str] = ["var(--gray-12)", "red", "green", "blue", "purple"]

    # A base var for the index of the current color.
    index: int = 0

    @rx.event
    def next_color(self):
        """An event handler to go to the next color."""
        # Event handlers can modify the base vars.
        # Here we reference the base vars `colors` and `index`.
        self.index = (self.index + 1) % len(self.colors)

    @rx.var
    def color(self) -> str:
        """A computed var that returns the current color."""
        # Computed vars update automatically when the state changes.
        return self.colors[self.index]


def index():
    return rx.heading(
        "Welcome to Reflex!",
        as_="h2",
        # Event handlers can be bound to event triggers.
        on_click=ExampleState.next_color,
        # State vars can be bound to component props.
        color=ExampleState.color,
        _hover={"cursor": "pointer"},
    )
```

Follow one click through the app.

1. The heading’s `on_click` trigger sends an event to the Python backend.
2. `next_color` increments `self.index` and wraps back to zero after the last color.
3. The computed var `color` reads the new index. Reflex updates the heading in the browser.

````md guide-callout tip
### Inspect the current value

In the UI, `ExampleState.index` represents a value that will be available at runtime. To see the actual number, add `print(self.index)` inside `next_color` and check the backend terminal after each click.
````

## Client States

Reflex creates and manages a separate state instance on the server for each browser tab by default. Define the class and let Reflex create the instances. The browser sends events and receives state updates over a WebSocket.

````md guide-callout success
### Check that tabs are independent

Open this page in two tabs. Click the example heading in one tab. The heading in the other tab should keep its original color.
````

## Helper Methods

Prefix an undecorated method with an underscore, such as `_calculate_total`, to keep it out of the public event handlers. Adding `@rx.event` registers it as an event handler even with the underscore. Other Python methods can call it through `self`. Check permissions in the handler before performing a restricted action.

## Choose where state lives

````md guide-cards blocks messages-square
[Component state](/docs/state-structure/component-state/)

Give each counter on a page its own value.

[Shared state](/docs/state-structure/shared-state/)

Keep a collaborative view in sync across tabs or users.
````
