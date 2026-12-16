```python exec
import reflex as rx
```

# Events Overview

Connect an interaction in the browser to a Python function with two pieces.

- A **trigger** is a component prop such as `on_click`. Each [component](/docs/library/) lists the triggers it supports.
- A **handler** is a function that runs in response. It can update state, which tells Reflex what to change on the page.

## Example

Move the pointer over the heading, move it away, then return. Each time the pointer enters, the heading advances to the next word.

```python demo exec
class WordCycleState(rx.State):
    # The words to cycle through.
    text: list[str] = ["Welcome", "to", "Reflex", "!"]

    # The index of the current word.
    index: int = 0

    @rx.event
    def next_word(self):
        self.index = (self.index + 1) % len(self.text)

    @rx.var
    def get_text(self) -> str:
        return self.text[self.index]


def event_triggers_example():
    return rx.heading(
        WordCycleState.get_text,
        as_="h2",
        on_mouse_over=WordCycleState.next_word,
        color="green",
    )
```

In this example, the heading component has the **event trigger**, `on_mouse_over`.
Whenever the user hovers over the heading, the `next_word` **event handler** will be called to cycle the word. Once the handler returns, the UI will be updated to reflect the new state.

Adding the `@rx.event` decorator above the event handler is strongly recommended. This decorator enables proper static type checking, which ensures event handlers receive the correct number and types of arguments.

## Explicit Event Handlers

By default, every public method of a state (one whose name does not start with `_`) is treated as an event handler, whether or not it is decorated. To make `@rx.event` mandatory and keep undecorated public methods as plain Python helpers, enable `state_explicit_event_handlers` in `rxconfig.py`:

```python
config = rx.Config(
    app_name="my_app",
    state_explicit_event_handlers=True,
)
```

This also applies to states from third-party packages, so they must decorate their event handlers for the option to be usable in your app.

The option is applied when a state class is created. `reflex run` loads `rxconfig.py` before it imports your app. Other entry points that import your state modules first, such as a test suite or an ASGI server pointed at the app module, must set the `REFLEX_STATE_EXPLICIT_EVENT_HANDLERS` environment variable instead.

A call such as `State.delete(item.id)` in page code also needs the decorator. Without it, `State.delete` is a plain function, so Python calls it while the page compiles.

## What's in this section?

````md guide-cards mouse-pointer-click zap
[Event arguments](/docs/events/event-arguments/)

Pass the value from a slider or form to a handler.

[Chaining events](/docs/events/chaining-events/)

Run a second handler after the first one finishes.
````
