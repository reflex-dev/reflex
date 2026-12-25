```python exec
import reflex as rx
```

# Yielding Updates

A regular event handler will send a `StateUpdate` when it has finished running. This works fine for basic event, but sometimes we need more complex logic. To update the UI multiple times in an event handler, we can `yield` when we want to send an update.

To do so, we can use the Python keyword `yield`. For every yield inside the function, a `StateUpdate` will be sent to the frontend with the changes up to this point in the execution of the event handler.

A foreground event handler that raises an exception or is cancelled keeps the state changes it made, as long as it still holds the state lock. This includes updates already yielded to the frontend before another invocation of an `@rx.event(supersedes=True)` handler cancels it. Changes made after the handler's last `yield` are sent to the frontend when the handler raises or is cancelled.

This example below shows how to yield 100 updates to the UI.

```python demo exec
class MultiUpdateState(rx.State):
    count: int = 0

    @rx.event
    def timed_update(self):
        for i in range(100):
            self.count += 1
            yield


def multi_update():
    return rx.vstack(
        rx.text(MultiUpdateState.count),
        rx.button("Start", on_click=MultiUpdateState.timed_update),
    )
```

```python test
def test_yield_counts_to_100(demo):
    count = demo.get_by_text(re.compile(r"^\d+$"))
    expect(count).to_have_text("0")
    demo.get_by_role("button", name="Start").click()
    expect(count).to_have_text("100")
```

Here is another example of yielding multiple updates with a loading icon.

```python demo exec
import asyncio


class ProgressExampleState(rx.State):
    count: int = 0
    show_progress: bool = False

    @rx.event
    async def increment(self):
        self.show_progress = True
        yield
        # Think really hard.
        await asyncio.sleep(0.5)
        self.count += 1
        self.show_progress = False


def progress_example():
    return rx.button(
        ProgressExampleState.count,
        on_click=ProgressExampleState.increment,
        loading=ProgressExampleState.show_progress,
    )
```

```python test
def test_button_shows_loading_while_incrementing(demo):
    button = demo.get_by_role("button")
    expect(button).to_have_text("0")
    # The loading state lasts half a second, which polling can miss on a slow
    # runner, so record it from inside the page.
    demo.evaluate(
        """el => {
            el.sawLoading = false;
            new MutationObserver(() => {
                el.sawLoading ||= el.querySelector("button").disabled;
            }).observe(el, {attributes: true, childList: true, subtree: true});
        }"""
    )
    button.click()
    expect(button).to_have_text("1")
    expect(button).to_be_enabled()
    assert demo.evaluate("el => el.sawLoading") is True
```

```md video https://youtube.com/embed/ITOZkzjtjUA?start=6463&end=6835
# Video: Asyncio with Yield
```

## Yielding Other Events

Events can also yield other events. This is useful when you want to chain events together. To do this, you can yield the event handler function itself.

```md alert
# Reference other Event Handler via class

When chaining another event handler with `yield`, access it via the state class, not `self`.
```

```python demo exec
import asyncio


class YieldEventsState(rx.State):
    count: int = 0
    show_progress: bool = False

    @rx.event
    async def add_five(self):
        self.show_progress = True
        yield
        # Think really hard.
        await asyncio.sleep(1)
        self.count += 5
        self.show_progress = False

    @rx.event
    async def increment(self):
        yield YieldEventsState.add_five
        yield YieldEventsState.add_five
        yield YieldEventsState.add_five


def multiple_yield_example():
    return rx.button(
        YieldEventsState.count,
        on_click=YieldEventsState.increment,
        loading=YieldEventsState.show_progress,
    )
```

```python test
def test_yielded_events_add_fifteen(demo):
    button = demo.get_by_role("button")
    expect(button).to_have_text("0")
    button.click()
    expect(button).to_be_disabled()
    expect(button).to_have_text("15", timeout=10000)
```

## Yielding Values to the Frontend

A handler can also `yield` or `return` a value that is not an event: a string,
a number, a list, a dict, a dataclass, or anything else Reflex can serialize
for a state var. Each such value is sent to the frontend code that dispatched
the event, after the state changes made before it.

```python
class SearchState(rx.State):
    searching: bool = False

    @rx.event
    async def search(self, query: str):
        self.searching = True
        yield
        async for hit in search_service.stream(query):
            yield hit
        self.searching = False

    @rx.event
    def load_rows(self, page: int) -> list[dict]:
        return db.rows(page)
```

In the browser, dispatching an event returns a result stream. Iterate it with
`for await` to receive each value as it arrives, or `await` it to get the last
value. It rejects if the handler raises.

```javascript
for await (const hit of addEvents([searchEvent])) {
  render(hit);
}
const rows = await addEvents([loadRowsEvent]);
```

Here `searchEvent` and `loadRowsEvent` stand for the rendered events, such as
`rx.Var.create(SearchState.load_rows(2))`, which renders the
`ReflexEvent(...)` for that call.

An event trigger made of a single event handler returns this stream too, so it
can be passed to a React prop that expects an async callback. See
[Async Callback Props](/docs/wrapping-react/props/#async-callback-props).

```md alert info
# Rules for values sent to the frontend

- Events are still events, not values: a backend event, event handler, or a list of them is queued, and a frontend-only event like `rx.redirect` is sent to the browser to run. A list that mixes events with other values raises a `TypeError`, and so does a coroutine the handler did not await.
- An empty list is a value, not an empty list of events.
- An `async` generator cannot `return` a value; `yield` the last one instead.
- A value of a type Reflex has no serializer for arrives as `null`. Convert it to a supported type, or register a serializer with `rx.serializer`.
- The stream ends when the handler finishes. It does not include values from the events the handler chains, and does not wait for them.
- The stream resolves together with the handler's last state changes, before the backend saves the state. If the save then fails, for example because a Redis lock expired, the backend reports the error but the stream has already resolved.
- A handler run with `await` from another handler gives its value to that handler, not to the frontend.
- When the handler is cancelled, the stream ends normally with the values sent so far. When the connection drops before the handler finishes, the stream rejects.
- In production, a rejected stream says only "Contact the website administrator."; the details are in the backend logs.
```

## Independent event chains

Use `@rx.event(detached=True)` when a child event should keep running after its parent is cancelled or superseded. Detached work also survives a client disconnect, so give long-running jobs a stopping condition.

Yield or return the detached handler to start a separate event chain. A background handler can also await it outside `async with self`. Cancelling the caller stops the wait and leaves the detached handler running. Awaiting it while holding the state lock raises `EventHandlerTypeError` because the separate chain needs that lock.
