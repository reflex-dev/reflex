```python exec
import reflex as rx
```

# Events Overview

Events are composed of two parts: Event Triggers and Event Handlers.

- **Events Handlers** are how the State of a Reflex application is updated. They are triggered by user interactions with the UI, such as clicking a button or hovering over an element. Events can also be triggered by the page loading or by other events.

- **Event triggers** are component props that create an event to be sent to an event handler.
  Each component supports a set of events triggers. They are described in each [component's documentation](/docs/library/) in the event trigger section.

## Example

Let's take a look at an example below. Try mousing over the heading to change the word.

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

```python test
def test_mouse_over_cycles_words(demo):
    word = demo.get_by_role("heading")
    expect(word).to_have_text("Welcome")
    word.hover()
    expect(word).to_have_text("to")
```

In this example, the heading component has the **event trigger**, `on_mouse_over`.
Whenever the user hovers over the heading, the `next_word` **event handler** will be called to cycle the word. Once the handler returns, the UI will be updated to reflect the new state.

Adding the `@rx.event` decorator above the event handler is strongly recommended. This decorator enables proper static type checking, which ensures event handlers receive the correct number and types of arguments.

## Synchronous handlers

Synchronous handlers run in a worker thread, allowing the event loop to serve
other clients during blocking work. A handler still holds its state lock until
it finishes. Cancellation waits for a running worker to return before releasing
that lock.

Use an `async def` handler when code must run on the event loop. To use a pool
managed by your application, pass a `concurrent.futures.ThreadPoolExecutor` to
`@rx.event(executor=pool)`; your application is responsible for shutting it down.
The executor option has no effect on async handlers.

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

In the event section of the documentation, you will explore the different types of events supported by Reflex, along with the different ways to call them.
