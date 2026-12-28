```python exec
import reflex as rx
```

# Background Tasks

A background task is a special type of `EventHandler` that may run
concurrently with other `EventHandler` functions. This enables long-running
tasks to execute without blocking UI interactivity.

A background task is defined by decorating an async `State` method with
`@rx.event(background=True)`.

```md alert warning
# `@rx.event(background=True)` used to be called `@rx.background`.

In Reflex version 0.6.5 and later, the `@rx.background` decorator has been renamed to `@rx.event(background=True)`.
```

Whenever a background task needs to interact with the state, **it must enter an
`async with self` context block** which refreshes the state and takes an
exclusive lock to prevent other tasks or event handlers from modifying it
concurrently. Because other `EventHandler` functions may modify state while the
task is running, **outside of the context block, Vars accessed by the background
task may be _stale_**. Attempting to modify the state from a background task
outside of the context block will raise an `ImmutableStateError` exception.

This also applies to mutable values nested inside `self.router`, including legacy
`self.router.page.params`. A reference obtained inside the context block cannot
be mutated after leaving it.

The same holds for any state kept past the event that loaded it, like one
captured by a callback, or one returned by `get_state` in a background task
outside of the block: it can be read, but it is read-only until entered with
`async with`, which reloads it and holds the lock for the event it belongs to.
Entering `self` also makes the states the task got from `self.get_state` before
the block writable, with their current values.

In the following example, the `my_task` event handler is decorated with
`@rx.event(background=True)` and increments the `counter` variable every half second, as
long as certain conditions are met. While it is running, the UI remains
interactive and continues to process events normally.

```md alert info
# Background events run in the application backend; they are not a durable job queue. Use a separate worker and persistent job records when work needs restart recovery or guaranteed retries. See [performance and execution](/docs/advanced-onboarding/performance-and-execution/) for execution tradeoffs.
```

```python demo exec id=background_demo
import asyncio
import reflex as rx


class MyTaskState(rx.State):
    counter: int = 0
    max_counter: int = 10
    running: bool = False
    _n_tasks: int = 0

    @rx.event
    def set_max_counter(self, value: str):
        self.max_counter = int(value)

    @rx.event(background=True)
    async def my_task(self):
        async with self:
            # The latest state values are always available inside the context
            if self._n_tasks > 0:
                # only allow 1 concurrent task
                return

            # State mutation is only allowed inside context block
            self._n_tasks += 1

        while True:
            async with self:
                # Check for stopping conditions inside context
                if self.counter >= self.max_counter:
                    self.running = False
                if not self.running:
                    self._n_tasks -= 1
                    return

                self.counter += 1

            # Await long operations outside the context to avoid blocking UI
            await asyncio.sleep(0.5)

    @rx.event
    def toggle_running(self):
        self.running = not self.running
        if self.running:
            return MyTaskState.my_task

    @rx.event
    def clear_counter(self):
        self.counter = 0


def background_task_example():
    return rx.hstack(
        rx.heading(MyTaskState.counter, " /", as_="h2"),
        rx.input(
            value=MyTaskState.max_counter,
            on_change=MyTaskState.set_max_counter,
            width="8em",
        ),
        rx.button(
            rx.cond(~MyTaskState.running, "Start", "Stop"),
            on_click=MyTaskState.toggle_running,
        ),
        rx.button(
            "Reset",
            on_click=MyTaskState.clear_counter,
        ),
    )
```

```python test
def test_background_task_counts_to_max(demo):
    count = demo.get_by_role("heading")
    expect(count).to_have_text("0 /")
    demo.get_by_role("textbox").fill("3")
    demo.get_by_role("button", name="Start").click()
    expect(demo.get_by_role("button", name="Stop")).to_be_visible()
    expect(count).to_have_text("3 /")
    expect(demo.get_by_role("button", name="Start")).to_be_visible()
    demo.get_by_role("button", name="Reset").click()
    expect(count).to_have_text("0 /")
```

## Passing Mutable Values to Helpers

A helper that only receives a mutable state value can enter that value as an
async context manager. This refreshes the value from its owning state and holds
the same exclusive state lock as `async with self`.

```python
import asyncio

import reflex as rx


async def advance_job(job):
    async with job:
        job["progress"] += 1


class JobState(rx.State):
    jobs: dict[str, dict[str, int]] = {"build": {"progress": 0}}

    @rx.event(background=True)
    async def run_job(self):
        job = self.jobs["build"]
        await asyncio.sleep(1)
        await advance_job(job)
```

Root mutable state fields and nested values reached through stable dictionary
keys or object attributes can be refreshed this way. Values taken from list
indexes, list slices, iteration, or a missing `dict.get()` default cannot be
safely identified after concurrent state changes, so using those values as
async context managers raises `RuntimeError`. Enter `async with self` and
retrieve the current list item again while holding the state lock instead.

## Stopping background tasks on disconnect

A background task can outlive the WebSocket that started it. To stop it when
its client goes away, pass `cancel_on_disconnect=True`:

```python
import asyncio
import reflex as rx


class StatusState(rx.State):
    status: str = ""

    @rx.event(background=True, cancel_on_disconnect=True)
    async def poll_status(self):
        while True:
            status = await fetch_status()
            async with self:
                self.status = status
            await asyncio.sleep(2)
```

The task is cancelled as soon as the tab's current connection to the backend
closes, together with the events it chained that are still unfinished. If the
tab has already reconnected when its old connection's disconnect arrives, the
task keeps running. An invocation that is about to start while its tab is not
connected is cancelled instead of started. Cancellation raises `asyncio.CancelledError` at the task's next
`await`: use `try`/`finally` to release resources, and do not suppress the
error. A task that never awaits is not interrupted.

A tab that reloads or loses its connection for a moment reconnects with the
same client token, but a cancelled task does not start again by itself. Start
it again from the page, for example in an `on_load` handler, if it is still
needed.

```md alert info
# A backend instance only sees the connections of its own clients.
With several backend instances sharing Redis, a task is cancelled when its tab's connection to the instance that runs it closes, and an invocation enqueued on an instance its tab is not connected to never starts.
```

To run cleanup after the client is gone, or to decide yourself when to stop,
use `rx.get_token_manager().when_token_disconnects(client_token)`. To watch a
single socket instead, use `when_session_disconnects(sid)`. Both methods return
an `asyncio.Event` that is already set if the client is offline.

A temporary network loss can disconnect the socket and stop the task.
Reconnecting with the same token does not reset an existing event. In this
example, click the button again to start a new task after reconnecting.

```python
import asyncio
import reflex as rx


class State(rx.State):
    @rx.event(background=True)
    async def loop_function(self):
        disconnected = rx.get_token_manager().when_token_disconnects(
            self.router.session.client_token
        )
        while not disconnected.is_set():
            print("Running background task...")
            try:
                await asyncio.wait_for(disconnected.wait(), timeout=2)
            except TimeoutError:
                continue


@rx.page()
def index():
    return rx.button("Start background task", on_click=State.loop_function)
```

If your task only needs to release a resource, wait on the event directly.

```python
class SetupState(rx.State):
    @rx.event(background=True)
    async def expensive_setup(self):
        resource = await open_expensive_resource()
        disconnected = rx.get_token_manager().when_token_disconnects(
            self.router.session.client_token
        )
        await disconnected.wait()
        await resource.close()
```

```md alert info
# These methods report the connections of the backend instance that runs the task.
With several backend instances sharing Redis, a client that reconnects to another instance reads as disconnected here.
```

## Task Lifecycle

When a background task is triggered, it starts immediately, saving a reference to
the task in `app.background_tasks`. When the task completes, it is removed from
the set.

Multiple instances of the same background task may run concurrently, and the
framework makes no attempt to avoid duplicate tasks from starting.

It is up to the developer to ensure that duplicate tasks are not created under
the circumstances that are undesirable. In the example above, the `_n_tasks`
backend var is used to control whether `my_task` will enter the increment loop,
or exit early.

## Background Task Limitations

Background tasks mostly work like normal `EventHandler` methods, with certain exceptions:

- Background tasks must be `async` functions.
- Background tasks cannot modify the state outside of an `async with self` context block.
- Background tasks may read the state outside of an `async with self` context block, but the value may be stale.
- An `rx.SharedState` linked to a shared token, and every substate of it, is the exception: `await self.get_state(...)` raises `ImmutableStateError` for it outside of `async with self`, so get it inside the block.
- Calling another event handler as a method of `self`, including one inherited from a parent state, runs it on the same state, so do it inside `async with self` when it modifies the state.
- Awaiting an event handler through its state class, like `await State.increment()`, works in a background task. Outside `async with self` the event is queued and awaited, so it takes the lock on its own. Inside `async with self` a regular handler runs right away on the locked state, but a background handler raises `EventHandlerTypeError`; `yield` it instead. See [Awaiting Event Handlers](/docs/events/chaining-events/#awaiting-event-handlers).
- Background tasks may not be directly called from other event handlers or background tasks. Instead use `yield` or `return` to trigger the background task.
