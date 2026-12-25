```python exec
import reflex as rx
```

# Chaining events

## Calling Event Handlers From Event Handlers

You can call other event handlers from event handlers to keep your code modular. Just use the `self.call_handler` syntax to run another event handler. As always, you can yield within your function to send incremental updates to the frontend.

```python demo exec id=call-handler
import asyncio


class CallHandlerState(rx.State):
    count: int = 0
    progress: int = 0

    @rx.event
    def set_progress(self, value: int):
        self.progress = value

    @rx.event
    async def run(self):
        # Reset the count.
        self.set_progress(0)
        yield

        # Count to 10 while showing progress.
        for i in range(10):
            # Wait and increment.
            await asyncio.sleep(0.5)
            self.count += 1

            # Update the progress.
            self.set_progress(i + 1)

            # Yield to send the update.
            yield


def call_handler_example():
    return rx.vstack(
        rx.badge(CallHandlerState.count, font_size="1.5em", color_scheme="green"),
        rx.progress(
            value=CallHandlerState.progress,
            max=10,
            width="100%",
            aria_label="Handler progress",
        ),
        rx.button("Run", on_click=CallHandlerState.run),
    )
```

```python test
def test_run_yields_progress_updates(demo):
    count = demo.get_by_text(re.compile(r"^\d+$"))
    expect(count).to_have_text("0")
    demo.get_by_role("button", name="Run").click()
    expect(count).to_have_text("1")
    expect(count).to_have_text("10", timeout=10000)
```

## Awaiting Event Handlers

An event handler accessed through its state class is awaitable. `await` runs it
right away, inside the current event, and gives back its return value. The
awaited handler runs on the same locked state as the caller, its `yield`s send
updates to the frontend as usual, and any backend events it yields or returns
are queued after the current event, as if the caller had yielded them;
frontend-only events are sent to the frontend immediately.

```python demo exec id=await-handler
class AwaitHandlerState(rx.State):
    total: int = 0
    last_added: int = 0

    @rx.event
    def add(self, amount: int) -> int:
        """Add to the total and return the new total."""
        self.total += amount
        self.last_added = amount
        return self.total

    @rx.event
    async def add_twice(self, amount: int):
        first = await type(self).add(amount)
        second = await type(self).add(amount)
        yield rx.toast(f"{first} then {second}")


def await_handler_example():
    return rx.vstack(
        rx.text(f"Total: {AwaitHandlerState.total}"),
        rx.button("Add 5 twice", on_click=AwaitHandlerState.add_twice(5)),
    )
```

```python test
def test_add_twice_awaits_handler_results(demo, page):
    demo.get_by_role("button", name="Add 5 twice").click()
    expect(demo.get_by_text("Total: 10")).to_be_visible()
    expect(page.get_by_text("5 then 10", exact=True)).to_be_visible()
```

Compared to calling the handler as a method of `self`, awaiting it converts
the arguments like an event from the frontend, sends an update when it yields,
and works for a handler of any state in the app, not only the caller's own
state.

```md alert info
# Rules for awaiting event handlers

- Only inside an event handler (or `app.modify_state`); awaiting a handler anywhere else, such as in an API route outside `app.modify_state`, raises an error.
- Calling the handler, like `State.add(5)`, only binds its arguments. Nothing runs until it is awaited, so it can still be returned or yielded as before. Each `await` runs it again.
- A background task awaiting a handler outside `async with self` queues the event and waits for it to finish; inside `async with self` the handler runs right away on the locked state.
- A background handler cannot be awaited while the state lock is held, as it would wait for that lock. `yield` it instead.
- Frontend-only events like `rx.redirect` cannot be awaited. `yield` or return them.
- An awaiting handler receives the awaited handler's non-event return value. When the handler runs from an event trigger, such as `on_click`, the value goes to the frontend code that dispatched it instead (see [Yielding Values to the Frontend](/docs/events/yield-events/#yielding-values-to-the-frontend)); returned events are still chained.
- An awaited handler passes through the app's middleware like any other event. If a middleware blocks it, the handler does not run and the `await` returns `None`.
- Awaiting several handlers at once with `asyncio.gather` works, but they run concurrently on the same state and interleave at every `await` inside them. Await them one at a time when order matters.
- A task started from a handler, like `asyncio.ensure_future(State.add(1))`, keeps the state lock held until it finishes when it starts before the handler returns. If the handler returns first, the task's handler is queued like a yielded event and runs under its own lock.
- A task started from a regular handler can enter `async with self`: it shares the handler's lock, and the event, with the client's next event, waits until the task leaves the block. A task that enters `async with self` again right after leaving it, with nothing awaited in between, keeps the event open for its whole loop, and Reflex logs a warning after ten such blocks. Wait between the blocks, for example with `await asyncio.sleep(0.01)` (a single `await asyncio.sleep(0)` is not enough), or run long-running work in a [background event](/docs/events/background-events/).
```

## Returning Events From Event Handlers

So far, we have only seen events that are triggered by components. However, an event handler can also return events.

In Reflex, event handlers run synchronously, so only one event handler can run at a time, and the events in the queue will be blocked until the current event handler finishes. The difference between returning an event and calling an event handler is that a returned event is queued and runs after the current handler finishes.

```md alert info
# Be sure to use the class name `State` (or any substate) rather than `self` when returning events.

Returning `self.handler` instead of `type(self).handler`, or an event like `rx.redirect` without calling it, raises an error naming your handler.
```

Try entering an integer in the input below then clicking out.

```python demo exec id=collatz
class CollatzState(rx.State):
    count: int = 1

    @rx.event
    def start_collatz(self, count: str):
        """Run the collatz conjecture on the given number."""
        self.count = abs(int(count if count else 1))
        return CollatzState.run_step

    @rx.event
    async def run_step(self):
        """Run a single step of the collatz conjecture."""

        while self.count > 1:
            await asyncio.sleep(0.5)

            if self.count % 2 == 0:
                # If the number is even, divide by 2.
                self.count //= 2
            else:
                # If the number is odd, multiply by 3 and add 1.
                self.count = self.count * 3 + 1
            yield


def collatz_example():
    return rx.vstack(
        rx.badge(CollatzState.count, font_size="1.5em", color_scheme="green"),
        rx.input(on_blur=CollatzState.start_collatz, aria_label="Starting number"),
    )
```

```python test
def test_collatz_steps_down_to_one(demo, page):
    count = demo.get_by_text(re.compile(r"^\d+$"))
    expect(count).to_have_text("1")
    # Each step shows for half a second, so record them instead of polling.
    count.evaluate("""node => {
        window.steps = [node.textContent];
        new MutationObserver(() => window.steps.push(node.textContent)).observe(
            node, { characterData: true, childList: true, subtree: true }
        );
    }""")
    demo.get_by_role("textbox").fill("8")
    demo.get_by_role("textbox").blur()
    page.wait_for_function(
        "() => window.steps.length > 1 && window.steps.at(-1) === '1'"
    )
    assert page.evaluate("window.steps") == ["1", "8", "4", "2", "1"]
```

In this example, we run the [Collatz Conjecture](https://en.wikipedia.org/wiki/Collatz_conjecture) on a number entered by the user.

When the `on_blur` event is triggered, the event handler `start_collatz` is called. It sets the initial count, then calls `run_step` which runs until the count reaches `1`.
