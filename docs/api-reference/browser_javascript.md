```python exec
import asyncio
from typing import Any
import reflex as rx
```

# Browser Javascript

Reflex compiles your frontend code, defined as python functions, into a Javascript web application
that runs in the user's browser. There are instances where you may need to supply custom javascript
code to interop with Web APIs, use certain third-party libraries, or wrap low-level functionality
that is not exposed via Reflex's Python API.

```md alert
# Avoid Custom Javascript

Custom Javascript code in your Reflex app presents a maintenance challenge, as it will be harder to debug and may be unstable across Reflex versions.

Prefer to use the Python API whenever possible and file an issue if you need additional functionality that is not currently provided.
```

## Executing Script

There are four ways to execute custom Javascript code into your Reflex app:

- `rx.script` - Injects the script via `next/script` for efficient loading of inline and external Javascript code. Described further in the [component library](/docs/library/other/script/).
  - These components can be directly included in the body of a page, or they may
    be passed to `rx.App(head_components=[rx.script(...)])` to be included in
    the `<Head>` tag of all pages.
- `rx.call_script` - An event handler that evaluates arbitrary Javascript code,
  and optionally returns the result to another event handler.

These previous two methods can work in tandem to load external scripts and then
call functions defined within them in response to user events.

The following two methods are geared towards wrapping components and are
described with examples in the [Wrapping React](/docs/wrapping-react/overview/)
section.

- `_get_hooks` and `_get_custom_code` in an `rx.Component` subclass
- `Var.create` with `_var_is_local=False`

## Inline Scripts

The `rx.script` component is the recommended way to load inline Javascript for greater control over
frontend behavior.

The functions and variables in the script can be accessed from backend event
handlers or frontend event triggers via the `rx.call_script` interface.

```python demo exec
class SoundEffectState(rx.State):
    @rx.event(background=True)
    async def delayed_play(self):
        await asyncio.sleep(1)
        return rx.call_script("playFromStart(button_sfx)")


def sound_effect_demo():
    return rx.hstack(
        rx.script(
            f'var button_sfx = new Audio("{rx.asset("vintage-button-sound-effect.mp3")}");'
            " function playFromStart(sfx) {sfx.load(); sfx.play()}"
        ),
        rx.button(
            "Play Immediately", on_click=rx.call_script("playFromStart(button_sfx)")
        ),
        rx.button("Play Later", on_click=SoundEffectState.delayed_play),
    )
```

```python test
def test_call_script_plays_sound(demo, page):
    # Swap the script's player for a counter, so no audio has to play.
    page.wait_for_function("typeof window.playFromStart === 'function'")
    page.evaluate(
        "() => { window.played = [];"
        " window.playFromStart = (sfx) => window.played.push(sfx.src); }"
    )
    demo.get_by_role("button", name="Play Immediately").click()
    page.wait_for_function("window.played.length === 1")
    demo.get_by_role("button", name="Play Later").click()
    page.wait_for_function("window.played.length === 2")
    played = page.evaluate("window.played")
    # The asset URL carries a cache-busting query.
    assert [src.rsplit("/", 1)[-1].split("?")[0] for src in played] == [
        "vintage-button-sound-effect.mp3",
        "vintage-button-sound-effect.mp3",
    ]
```

## External Scripts

External scripts can be loaded either from the `assets` directory, or from CDN URL, and then controlled
via `rx.call_script`.

```python demo
rx.vstack(
    rx.script(
        src="https://cdn.jsdelivr.net/gh/scottschiller/snowstorm@snowstorm_20131208/snowstorm-min.js",
    ),
    rx.script("""
        window.addEventListener('load', function() {
            if (typeof snowStorm !== 'undefined') {
                snowStorm.autoStart = false;
                snowStorm.snowColor = '#111';
            }
        });
    """),
    rx.button("Start Duststorm", on_click=rx.call_script("snowStorm.start()")),
    rx.button("Toggle Duststorm", on_click=rx.call_script("snowStorm.toggleSnow()")),
)
```

```python test
def test_external_script_buttons(demo, page):
    # Exercise both call_script bindings without starting an animation from a CDN.
    page.evaluate("""() => {
        window.stormCalls = [];
        window.snowStorm = {
            start: () => window.stormCalls.push("start"),
            toggleSnow: () => window.stormCalls.push("toggle"),
        };
    }""")
    demo.get_by_role("button", name="Start Duststorm").click()
    demo.get_by_role("button", name="Toggle Duststorm").click()
    page.wait_for_function("window.stormCalls.length >= 2")
    assert page.evaluate("window.stormCalls") == ["start", "toggle"]
```

## Accessing Client Side Values

The `rx.call_script` function accepts a `callback` parameter that expects an
Event Handler with one argument which will receive the result of evaluating the
Javascript code. This can be used to access client-side values such as the
`window.location` or current scroll location, or any previously defined value.

```python demo exec
class WindowState(rx.State):
    location: dict[str, str] = {}
    scroll_position: dict[str, int] = {}

    def update_location(self, location):
        self.location = location

    def update_scroll_position(self, scroll_position):
        self.scroll_position = {
            "x": scroll_position[0],
            "y": scroll_position[1],
        }

    @rx.event
    def get_client_values(self):
        return [
            rx.call_script("window.location", callback=WindowState.update_location),
            rx.call_script(
                "[window.scrollX, window.scrollY]",
                callback=WindowState.update_scroll_position,
            ),
        ]


def window_state_demo():
    return rx.vstack(
        rx.button("Update Values", on_click=WindowState.get_client_values),
        rx.text(f"Scroll Position: {WindowState.scroll_position.to_string()}"),
        rx.text("window.location:"),
        rx.text_area(value=WindowState.location.to_string(), is_read_only=True),
        on_mount=WindowState.get_client_values,
    )
```

```python test
def test_call_script_callback_values(demo, page):
    import json

    location = demo.get_by_role("textbox")
    expect(location).not_to_have_value("{}")
    position = demo.get_by_text("Scroll Position:")
    on_mount = position.inner_text()
    # Scroll elsewhere, so the button's values differ from those of on_mount.
    page.evaluate("window.scrollBy(0, 40)")
    demo.get_by_role("button", name="Update Values").click()
    scroll_x, scroll_y = page.evaluate("[window.scrollX, window.scrollY]")
    expected = f'Scroll Position: {{"x":{scroll_x},"y":{scroll_y}}}'
    assert expected != on_mount
    expect(position).to_have_text(expected)
    value = json.loads(location.input_value())
    assert value["href"] == page.url
    assert value["pathname"] == "/docs/api-reference/browser-javascript/"
```

```md alert
# Allowed Callback Values

The `callback` parameter may be an `EventHandler` with one argument, or a lambda with one argument that returns an `EventHandler`.
If the callback is None, then no event is triggered.
```

## Reaching Reflex from JavaScript

JavaScript that Reflex runs or bundles for you reaches Reflex through `reflex`,
an object whose members stay the same across Reflex versions. It is in scope for
the code and callbacks of `rx.call_script`, `rx.run_script` and
`rx.call_function`, and a JavaScript module bundled with the app imports it, as
[From a JavaScript Module](#from-a-javascript-module) shows. A `<script>` tag,
such as one `rx.script` adds, and the browser's console do not see it. To let
one call Reflex, hand it a function from a script that does, for example with
`on_mount=rx.call_script("window.sendToReflex = (value) => reflex.addEvents([...])")`.

| Member | What it does |
| --- | --- |
| `reflex.ref(id)` | The ref of the component with that `id`. `undefined` until a component with that `id` renders, and always for a component whose `id` is a var, which registers no ref; its `current` is `null` until React attaches the element, then the element. |
| `reflex.addEvents(events)` | Dispatch a list of events, as an event trigger does: pass an array, even for one event. Returns a stream of the values the handlers yield or return, as [Getting Values from Event Handlers](#getting-values-from-event-handlers) describes. |
| `reflex.event(name, payload)` | Build an event for `reflex.addEvents`: `name` is the event handler's full name, `payload` its arguments by name. |

An event handler's full name encodes the module and class of its state, and its
format may change between Reflex versions, so never write one out by hand.
Build it in Python, as `f"{State.get_full_name()}.handler_name"`, and pass it
into the JavaScript.

Prefer `reflex` over the other names a script can see, such as `refs`,
`ReflexEvent` or `addEvents`: those are internals of the frontend and may change
between Reflex versions.

In a script, `reflex` and `env` (the app's config, which `rx.get_upload_url`
reads) name these values, so a global of the same name on your page is
reachable only as `window.reflex` or `window.env`.

### From a Script

Code run by `rx.call_script` sees `reflex`:

```python demo exec
class ReflexApiState(rx.State):
    result: str = ""

    @rx.event
    def set_result(self, result: str):
        self.result = result


def reflex_api_demo():
    return rx.vstack(
        rx.input(id="reflex_api_search", placeholder="Type something"),
        rx.hstack(
            rx.button(
                "Read",
                on_click=rx.call_script(
                    "reflex.ref('reflex_api_search').current.value",
                    callback=ReflexApiState.set_result,
                ),
            ),
            rx.button(
                "Send",
                on_click=rx.call_script(
                    "reflex.addEvents([reflex.event("
                    f"'{ReflexApiState.get_full_name()}.set_result', "
                    "{result: reflex.ref('reflex_api_search').current.value})])"
                ),
            ),
        ),
        rx.text(f"Result: {ReflexApiState.result}"),
    )
```

```python test
def test_reflex_api_reads_and_sends(demo):
    search = demo.get_by_placeholder("Type something")
    result = demo.get_by_text("Result:")
    search.fill("read me")
    demo.get_by_role("button", name="Read").click()
    expect(result).to_have_text("Result: read me")
    search.fill("send me")
    demo.get_by_role("button", name="Send").click()
    expect(result).to_have_text("Result: send me")
```

To focus, blur, set or scroll to a component, use the events that already do
it: `rx.set_focus(id)`, `rx.event.blur_focus(id)`, `rx.set_value(id, value)` and
`rx.scroll_to(id)`.

### From a JavaScript Module

A JavaScript module, such as a [local component](/docs/wrapping-react/local-packages/),
imports `reflex` from `$/utils/reflex`. This one sends the value of the input
with `id="search"` to the event handler named by its `handlerName` prop:

```javascript
// search_saver.jsx
import { reflex } from "$/utils/reflex";

export function SearchSaver({ handlerName }) {
  const save = () => {
    const value = reflex.ref("search").current.value;
    reflex.addEvents([reflex.event(handlerName, { value })]);
  };
  return <button onClick={save}>Save</button>;
}
```

The Python side passes the handler's full name as that prop:

```python
search_saver_path = rx.asset("./search_saver.jsx", shared=True)


class SearchSaver(rx.Component):
    library = search_saver_path.importable_path
    tag = "SearchSaver"

    # The full name of the event handler to send the value to.
    handler_name: rx.Var[str]


class SavedState(rx.State):
    saved: str = ""

    @rx.event
    def save(self, value: str):
        self.saved = value


def saved_search():
    return rx.vstack(
        rx.input(id="search"),
        SearchSaver.create(handler_name=f"{SavedState.get_full_name()}.save"),
        rx.text(SavedState.saved),
    )
```

### From Python

`rx.js.ref(id)` builds `reflex.ref(id)` from Python. It returns a var, which
`rx.run_script` runs whether an event trigger uses it or an event handler
returns it:

```md alert warning
# Use `rx.run_script`, not `rx.call_script`

`rx.call_script` takes a var as the code to run, not as a value. So
`rx.call_script(rx.js.ref("search").current.value)` runs the text in the input
as JavaScript.
```

```python
class SearchState(rx.State):
    query: str = ""

    @rx.event
    def set_query(self, query: str):
        self.query = query

    @rx.event
    def read_search(self):
        # Read the input's current value from the browser.
        return rx.run_script(
            rx.js.ref("search").current.value, callback=SearchState.set_query
        )


def search():
    return rx.vstack(
        rx.input(id="search"),
        rx.button("Read", on_click=SearchState.read_search),
        rx.text(SearchState.query),
    )
```

Python has no `reflex.addEvents`: dispatch events from Python as usual, with an
event trigger or by returning them from an event handler. `reflex.addEvents` is
for JavaScript that sends a value it computed back to Python.

## Getting Values from Event Handlers

The other direction works too: Javascript can dispatch an event to the backend
and receive the values its handler yields or returns. `reflex.addEvents` returns a
result stream: `await` it for the handler's last value, or iterate it with
`for await` for each value as it arrives. It rejects if the handler raises.
Events the handler yields or returns are chained as usual rather than sent to
the stream, and the stream does not wait for them.

Event names include the state's module, so build the Javascript from Python:
`rx.Var.create(TableState.load_rows(2))` renders the `ReflexEvent(...)` to pass.

```python
rx.button(
    "Load rows",
    on_click=rx.call_script(
        f"reflex.addEvents([{rx.Var.create(TableState.load_rows(2))}])"
        ".then((rows) => console.log(rows))"
    ),
)
```

Inside a component's hooks, render an event trigger with `rx.Var.create` to get
a function that dispatches it and returns the same stream. See
[Yielding Values to the Frontend](/docs/events/yield-events/#yielding-values-to-the-frontend).

## Awaiting Results

A [background event handler](/docs/events/background-events/) can `await` `rx.call_script`, `rx.call_function`, or
`rx.run_script` to get the script's result directly, instead of passing a callback. If the script returns a promise, the
handler gets the value the promise resolves to.

```python demo exec
class ViewportState(rx.State):
    viewport: str = ""

    @rx.event(background=True)
    async def measure(self):
        size = await rx.call_script("({w: window.innerWidth, h: window.innerHeight})")
        async with self:
            self.viewport = f"{size['w']} x {size['h']}"


def viewport_demo():
    return rx.hstack(
        rx.button("Measure Viewport", on_click=ViewportState.measure),
        rx.text(ViewportState.viewport),
    )
```

```python test
def test_measure_viewport(demo, page):
    width, height = page.evaluate("() => [window.innerWidth, window.innerHeight]")
    demo.get_by_role("button", name="Measure Viewport").click()
    expect(demo.get_by_text(f"{width} x {height}", exact=True)).to_be_visible()
```

The rules:

- Await the call in a background handler, outside `async with self`. While a handler holds the state lock, the tab's
  other events would wait for the browser's answer, so a regular handler cannot await a script either.
- Pass either `callback=` or `await` the result, not both.
- The result travels as JSON: objects become `dict`, arrays become `list`, and `undefined` becomes `None`. Return the
  data you need from a DOM element, not the element itself.
- A call waits `browser_call_timeout` seconds for its result (30 by default, set in `rxconfig.py`). Pass `timeout=` to
  one call to change it, or `timeout=None` to wait without a limit:

  ```python
  answer = await rx.call_script("askTheUser()", timeout=None)
  ```

  Like `browser_call_timeout`, `timeout=` must be a positive, finite number of seconds or `None`; any other value
  raises `EventHandlerValueError` when the event is built: ``timeout is 0, but awaited browser calls need a positive,
  finite number of seconds to wait for a result. Set timeout to a number of seconds such as 30, or to None to wait
  without a limit.``

- The script keeps running while the tab's socket reconnects. A tab that reconnects to the same backend worker within
  `browser_call_grace_period` seconds (5 by default) still delivers its result. A tab that is closed, reloaded or
  navigated away stops the script, and the call fails.

The exceptions are imported from `reflex.utils.exceptions`:

```python
from reflex.utils.exceptions import (
    BrowserDisconnectedError,
    BrowserResultSerializationError,
    BrowserScriptError,
    EventHandlerTypeError,
)
```

Each error below gives its exact message, with the values of an example call, and its fix.

- `BrowserScriptError`: the script throws, or the promise it returns is rejected. It carries the Javascript error's
  `name`, `message` and `stack`, and reads like the browser console: ``ReferenceError: missing_function is not
  defined``. Fix the script, or catch the error.
- `BrowserResultSerializationError`, a subclass of `BrowserScriptError`: the result cannot reach the backend as JSON.
  - ``TypeError: The script returned a DOM node or window, which JSON cannot carry; return the data you need from it
    instead.``
  - ``TypeError: The script returned a function, which JSON cannot carry; return plain data (objects, arrays, strings,
    numbers, booleans or null) instead.`` (also for a symbol)
  - ``RangeError: The script returned 1200000 bytes of JSON, more than the 1000000 a message to the backend can carry;
    return less data, or raise REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE on the backend.`` (with the `polling` transport, a
    message carries about three quarters of the limit, as base64)
  - ``The script returned a value nested too deeply for Python's JSON parser. Return a value with fewer levels of
    nested objects and arrays.``
  - ``The browser sent a result the backend cannot read (...). The page runs a frontend built for another version of
    Reflex: rebuild the frontend (restart `reflex run`, or export the app again) and reload the page.``
- `TimeoutError`: ``The browser did not return a result for `_call_script` within 30.0 s. If the script needs longer,
  pass a longer `timeout=` to the call (or `timeout=None` to wait without a limit) or raise `browser_call_timeout` in
  rxconfig.py; if it returns a promise, make sure the promise settles.``
- `BrowserDisconnectedError`, a `ConnectionError`: the tab cannot return the result.
  - When the call is made: `` `_call_script` cannot run in the browser tab: the tab is not connected to this backend
    worker, because it was closed, is reconnecting, or reconnected to another worker. Catch BrowserDisconnectedError
    where the tab may be gone; with several backend workers, route each tab to one worker (sticky sessions). ``
  - When the page runs a frontend built before awaited calls existed: `` `_call_script` cannot run in the browser tab:
    the page runs a frontend built by an older version of Reflex, which cannot return a result. Rebuild the frontend
    (restart `reflex run`, or export the app again) and reload the page. ``
  - After the grace period: ``The browser tab did not reconnect to this backend worker within
    browser_call_grace_period (5.0 s), so the script's result is lost: the tab was closed, lost its connection for
    longer, or reconnected to another backend worker, which cannot pass the result on. Catch BrowserDisconnectedError
    where the user may close the tab, raise `browser_call_grace_period` in rxconfig.py if connections drop for longer,
    and with several backend workers route each tab to one worker (sticky sessions).``
  - When a reloaded page connects, if the backend already saw the old page's connection close: ``The browser tab
    reloaded or left the page before the script returned a result, so the script stopped. Catch
    BrowserDisconnectedError where the user may reload or leave the page while the script runs.`` If the old connection
    still looks open, for example because the network dropped it without closing it, the backend cannot tell the
    reloaded page from a duplicated tab: the call raises `TimeoutError` when its timeout ends, unless the timeout outlasts
    the old connection timing out (`REFLEX_SOCKET_INTERVAL` plus `REFLEX_SOCKET_TIMEOUT`, 145 seconds by default) plus
    the grace period; then it raises the grace period message.
  - Without a frontend, for example in a test: `` `_call_script` cannot run in a browser: the app is running without a
    frontend connection (for example in a test, or a process that runs only the backend), so no tab can return a
    result. Await browser scripts in handlers triggered from a page of the running app, and catch
    BrowserDisconnectedError where no page may be connected. ``
- `EventHandlerTypeError`:
  - `` `_call_script` cannot be awaited while the state lock is held, as every other event of this tab would wait for
    the browser's answer; await it in a background event handler, outside `async with self`. ``
  - `` `_call_script` was given a callback and awaited; pass either callback= or await its result, not both. ``

```md alert info
# Awaiting results with multiple backend workers

The browser sends the result to the backend worker its tab is connected to. With several workers sharing state through
Redis, a background task awaits results only from tabs connected to its own worker. Calls to other tabs raise
`BrowserDisconnectedError`. A tab that reconnects, or reloads, onto another worker while a call waits fails the call
when the grace period ends, and its result is lost. A tab that reconnects to the same worker before the backend saw
its old connection close is given a new client token: the call still returns the result, but the handler's later
`async with self` changes go to the state of the old token and never reach the page.
```

## Using React Hooks

To use React Hooks directly in a Reflex app, you must subclass `rx.Component`,
typically `rx.Fragment` is used when the hook functionality has no visual
element. The hook code is returned by the `add_hooks` method, which is expected
to return a `list[str]` containing Javascript code which will be inserted into the
page component (i.e the render function itself).

For supporting code that must be defined outside of the component render
function, use `_get_custom_code`.

The following example uses `useEffect` to register global hotkeys on the
`document` object, and then triggers an event when a specific key is pressed.

```python demo exec
import dataclasses

from reflex.utils import imports


@dataclasses.dataclass
class KeyEvent:
    """Interface of Javascript KeyboardEvent"""

    key: str = ""


def key_event_spec(ev: rx.Var[KeyEvent]) -> tuple[rx.Var[str]]:
    # Takes the event object and returns the key pressed to send to the state
    return (ev.key,)


class GlobalHotkeyState(rx.State):
    key: str = ""

    @rx.event
    def update_key(self, key):
        self.key = key


class GlobalHotkeyWatcher(rx.Fragment):
    """A component that listens for key events globally."""

    # The event handler that will be called
    on_key_down: rx.EventHandler[key_event_spec]

    def add_imports(self) -> imports.ImportDict:
        """Add the imports for the component."""
        return {
            "react": [imports.ImportVar(tag="useEffect")],
        }

    def add_hooks(self) -> list[str | rx.Var]:
        """Add the hooks for the component."""
        return [
            """
            useEffect(() => {
                const handle_key = %s;
                document.addEventListener("keydown", handle_key, false);
                return () => {
                    document.removeEventListener("keydown", handle_key, false);
                }
            })
            """
            % str(rx.Var.create(self.event_triggers["on_key_down"]))
        ]


def global_key_demo():
    return rx.vstack(
        GlobalHotkeyWatcher.create(
            keys=["a", "s", "d", "w"],
            on_key_down=lambda key: rx.cond(
                rx.Var.create(["a", "s", "d", "w"]).contains(key),
                GlobalHotkeyState.update_key(key),
                rx.console_log(key),
            ),
        ),
        rx.text("Press a, s, d or w to trigger an event"),
        rx.heading(f"Last watched key pressed: {GlobalHotkeyState.key}", as_="h2"),
    )
```

```python test
def test_global_hotkey_watcher(demo, page):
    heading = demo.get_by_role("heading")
    expect(heading).to_have_text("Last watched key pressed: ")
    page.keyboard.press("s")
    expect(heading).to_have_text("Last watched key pressed: s")
    with page.expect_console_message(lambda m: m.text == "x"):
        page.keyboard.press("x")
    expect(heading).to_have_text("Last watched key pressed: s")
    page.keyboard.press("w")
    expect(heading).to_have_text("Last watched key pressed: w")
```

This snippet can also be imported through pip: [reflex-global-hotkey](https://pypi.org/project/reflex-global-hotkey/).
