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

## JavaScript Modules

Write JavaScript in a `.js`, `.ts`, `.jsx` or `.tsx` file in your app's package
and register it with `rx.js.module`. Calling one of its functions on the
handle `rx.js.module` returns gives an event: use it in an event trigger, or
return or yield it from an event handler.

```javascript
// my_app/scripts/party.js
import confetti from "canvas-confetti";
import { reflex } from "$/utils/reflex";

export function celebrate(count, elementId) {
  confetti({ particleCount: count });
  document.getElementById(elementId).scrollIntoView();
}

export function measure(id, handler) {
  const { width } = document.getElementById(id).getBoundingClientRect();
  reflex.addEvents([reflex.event(handler, { width })]);
}
```

```python
# my_app/my_app.py
import reflex as rx

party = rx.js.module("scripts/party.js")


class PartyState(rx.State):
    count: int = 200
    width: float = 0

    @rx.event
    def finish(self):
        return party.celebrate(self.count, "results")

    @rx.event
    def set_width(self, width: float):
        self.width = width


def index():
    return rx.vstack(
        rx.button("Celebrate", on_click=party.celebrate(PartyState.count, "results")),
        rx.button("Finish", on_click=PartyState.finish),
        rx.button("Measure", on_click=party.measure("results", PartyState.set_width)),
        rx.text(f"Width: {PartyState.width}", id="results"),
    )


app = rx.App()
app.add_page(index)
```

Nothing is evaluated: the module is bundled with the app, and calling one of its
functions sends only the module's name, the function's name and the arguments.
Apps whose Content Security Policy forbids `unsafe-eval` can use them.

### Rules

- Pass the file path relative to your app package, including its extension.
  Keep dots out of directory names and the file stem. Each script needs a unique
  name. For example, choose either `party.js` or `party.ts` for `party`.
- Register scripts at module level, before the app compiles. Registering a new
  script inside an event handler raises an error because the browser bundle
  already exists.
- Python imports still load Python modules. Use the handle to call JavaScript
  functions, as in `party.celebrate(200, "results")`.
- When the app compiles, Reflex reads the module with the bundler's parser, so
  any JavaScript, TypeScript or JSX the bundler accepts works, and checks that
  each name you use from Python is an exported function. An export that may
  hold a function counts, such as `export const run = makeRunner()` or a name
  re-exported from another file. Python cannot call a value: an exported
  class or enum, or a `const` set to a literal, an object, an array or a class
  expression. A default export and TypeScript types are left out.
- Looking up an attribute counts as using the export. Python does not read the JavaScript file, so `hasattr(party,
  "launch")` or `getattr(party, "launch", None)` always finds a function, and
  then the compile fails if the module exports no function named `launch`. Do
  not test for an export from Python; export every name you look up.
- A name used only inside an event handler is looked up when the handler runs,
  after the compile, so a wrong name there is reported in the browser.
- Arguments are sent as JSON. A var is sent as its value in the browser. An
  event handler arrives as its full name, which the function dispatches with
  `reflex.addEvents([reflex.event(name, payload)])`, as `measure` does above.
  An event handler called with its arguments, such as
  `PartyState.set_width(100)`, arrives as the event `{name, payload}`, which
  the function dispatches with `reflex.addEvents([event])`. Both arrive the
  same way inside a list or a dict, from an event trigger or an event handler.
- The function's return value is not sent back, and the events after the call
  do not wait for a promise it returns. To get a value back, pass an event
  handler and dispatch it with the value, as `measure` does.
- The npm packages the module imports, such as `canvas-confetti`, are installed
  with the app, and so are those its stylesheets `@import`, such as
  `normalize.css` when no such file is beside the stylesheet. Pin a version with `frontend_packages` in `rxconfig.py`. Path
  aliases (`@/...`), subpath imports (`#...`) and specifiers with a scheme
  (`virtual:...`, `https://...`) are left to the bundler and not installed.
- Local files the module imports with relative paths, such as `./helpers.js`,
  `./party.css` or `./logo.png`, are bundled with it, and so are the files they
  import, including a stylesheet's `@import` and `url(...)` references. The
  bundler reads them where they are, through `.web/utils/script_modules/my_app`,
  a link to your app's package directory, so they must be inside that
  directory, and the frontend must be built where the package is, as
  `reflex export` does. A symbolic link in the package is read where the
  import names it, so the files it imports are found from there.
- For an app that imports a module, the bundler reads every symbolic link in
  `.web` where it is, not at its target, so such an app cannot use bun's
  isolated linker (`linker = "isolated"` in `bunfig.toml`).

### Type Stubs

While you develop, Reflex writes a type stub next to each registered module.
To check calls against `party.pyi`, import the stub only during type checking
and use the handle at runtime. Give the script a different name from any
Python file in that directory.

```python
from typing import TYPE_CHECKING

import reflex as rx

if TYPE_CHECKING:
    from my_app.scripts import party
else:
    party = rx.js.module("scripts/party.js")
```

Argument types come from TypeScript annotations or JSDoc in a `.js` file.

```javascript
// my_app/scripts/party.js
/**
 * @param {number} count
 * @param {string} elementId
 * @param {"left" | "right"} [side]
 */
export function celebrate(count, elementId, side) { /* ... */ }
```

gives this stub, shown without its imports and with each private alias, such
as `_float`, as the name it stands for:

```python
# my_app/scripts/party.pyi
class __celebrate(EventHandler):
    def __call__(
        self,
        count: float | Var[float],
        elementId: str | Var[str] | EventCallback[*tuple[Any, ...]],
        side: Literal["left", "right"] | Var[Literal["left", "right"]] = ...,
        /,
    ) -> EventSpec: ...


celebrate: __celebrate
```

so `celebrate("lots", "results")` is a type error. Each function is an event
handler, as it is at runtime, so it also has the event actions:
`celebrate.debounce(300)` is the same handler, and its call is still checked.
Arguments are positional, as JavaScript passes them, and each also takes a var,
as does each item of a list and each value of a mapping. A function reads its
arguments as JSON, so each type becomes the type of the JSON value Python
sends:

| TypeScript or JSDoc | Python |
| --- | --- |
| `string` | `str`, or an event handler, sent as its name |
| `number` | `float` |
| `boolean` | `bool` |
| `null`, `undefined`, `void` | `None` |
| `"a" \| "b"`, `1 \| 2`, `true` | `Literal["a", "b"]`, `Literal[1, 2]`, `Literal[True]` |
| an enum | `Literal` of its values |
| `T[]`, `[T, U]` | `Sequence[T]`, `Sequence[T \| U]` |
| `Record<string, T>`, `{ [key: string]: T }` | `Mapping[str, T]` |
| an object type or interface of your own | `Mapping[str, Any]`, or an event handler called with its arguments, sent as `{name, payload}`; the same for a `Record` of `any` |
| `A \| B` | the union of their types, `Any` if either is `Any` |
| no type, `any`, `unknown`, `object`, `bigint`, `A & B`, a type parameter | `Any` |
| a function, a class, `Date`, `Map`, `Set`, `Promise`, `HTMLElement` and other types of the browser or an npm package | `Any` |
| `x?: T`, or a default value | `x: T = ...`, when no required parameter follows |
| `...rest: T[]` | `*rest: T` |

Two cases a type checker cannot catch, or catches more strictly than you may
expect:

- A var passed for a literal type must hold that literal type. With
  `side: str` in your state, `celebrate(1, "results", State.side)` is a type
  error. Annotate the field as `side: Literal["left", "right"]` instead.
- In Python a string is a sequence of strings, so a `string[]` parameter also
  accepts a single string, such as `"abc"`. The function then gets a string
  where it expects an array.

The stub declares the functions the compile finds the module exports, as the
rules above count them; the names an `export * from "./more"` adds are not
among them, so re-export those by name (`export { go } from "./more"`) to
import them in a type-checked file. An overloaded function gets one
`@overload` per signature. A function TypeScript has no signature for, such as
`export const run = makeRunner()` when `makeRunner` has no types, is a plain
event handler, whose call takes any arguments: `run: EventHandler`.

- Commit the stubs, so your editor and type checks in CI see them without
  running the app. A stub only changes when its text does: Reflex reads the
  types again when the module, a file it imports or reads types from (a `.d.ts`
  file, `import type`, a JSDoc `import("./types")`) or an npm package it reads
  types from changes, when the stub itself changed, as when you restore an
  older one from git, or when you upgrade Reflex, and rewrites the stub only if
  it comes out different. What each stub was made from is kept in
  `.web/script_stubs.json`, so a fresh clone reads the types once and leaves
  the committed stubs as they are. Writing a stub does not reload the backend.
  A stub is generated, so deleting one is always safe: the next compile writes
  it again. If you would rather not commit them, ignore them by path, such as
  `my_app/scripts/*.pyi` in `.gitignore`; type checkers then see them only
  where the app has been compiled.
- A file the types name that does not exist yet, such as `./shapes` in a JSDoc
  `import("./shapes")` before you create `shapes.d.ts`, is not watched: after
  you add it, delete the stub so the next compile reads the types again.
- Stubs are written only in development. `reflex export` and `reflex run --env
  prod` leave your source tree alone.
- Reflex only rewrites or removes a stub whose first line is its own header,
  such as `# Generated by Reflex from party.js; do not edit.` A `.pyi` file
  without that line, such as one you write by hand, is yours: Reflex never
  changes or removes it. The lines after the header (`# fmt: off`,
  `# isort: skip_file` and `# ruff: noqa`) turn off formatters and linters for
  the stub, so formatting your repository does not change it.
- When the app stops importing a module, as when you delete or rename it, the
  next compile removes the stub Reflex wrote for it, so a type checker does not
  keep accepting an import that would fail. Reflex knows which modules it wrote
  stubs for from `.web/script_stubs.json`. Without that record, as after you
  delete `.web`, it still removes a stub whose module is gone from a directory
  that holds a module the app imports; any other stub of a module the app no
  longer imports stays until you delete it.
- Reflex reads the types with TypeScript, which it installs with the app's
  frontend packages in every mode, so `reflex.lock` is the same in development
  and production. The browser bundle never includes it.
- Pyright reports a stub that has no Python module beside it as
  `reportMissingModuleSource`. Turn that rule off:

  ```toml
  # pyproject.toml
  [tool.pyright]
  reportMissingModuleSource = "none"
  ```

When the types cannot be read, the app still runs and Reflex warns
`Reflex could not read the argument types of the JavaScript modules
.../party.js; the app still runs.` A stub already there is left as it is, so a
failure that passes, such as a timeout on a busy machine, neither changes your
committed stubs nor loses their checks; a module without a stub gets one that
takes any arguments. Reflex tries again on every compile. The warning ends with
one of these reasons:

- `script-signatures.js failed. If this repeats, delete .../.web/node_modules
  so that the next run reinstalls typescript, or report the error at
  https://github.com/reflex-dev/reflex/issues:` and TypeScript's error.
- `.../.web/script-signatures.js printed output that this version of Reflex
  does not read, so it is likely left over from another version.` Delete the
  `.web` directory, and the next run writes it again.
- `script-signatures.js found no such files.` The module was deleted or
  renamed while the app compiled; the next compile reads the module as it is.

A parameter whose type TypeScript cannot describe takes any value; the rest of
the module is typed as usual.

When a stub cannot be written, as in a read-only directory, the app still runs
and Reflex warns `Reflex could not write the type stub .../party.pyi:
Permission denied.` Make the directory writable, and the next compile writes
it. When it cannot remove the stub of a module the app no longer imports, it
warns `Reflex could not remove the type stub .../party.pyi, which it wrote for
a JavaScript module the app no longer imports`; delete the file yourself. When
it cannot read a stub, it warns `Reflex could not read the type stub
.../party.pyi: Permission denied.` and leaves the file alone, as it does one
you write by hand; make the file readable, or delete it so that the next
compile writes it.

### Errors

The compile stops with these errors:

- `` `nope` is used from my_app.scripts.party, but my_app/scripts/party.js
  exports no function named nope (its functions: celebrate, measure).`` Export
  the function from the file, as in `export function nope() { ... }`, or
  correct the name in Python.
- `` `limit` is used from my_app.scripts.party as a function, but
  my_app/scripts/party.js exports limit as a value, and Python can only call
  functions.`` Export a function that uses the value instead.
- `Syntax error at .../party.js:3:7: Unexpected token.` Fix the code at that
  line and column, in the module or in a file it imports.
- `The file .../party.js imports './helpers.js', which names no file relative
  to .../scripts, so the bundler cannot build it.` Create the file, or correct
  the path in the import. A stylesheet's relative `@import` is checked the same
  way.
- `The JavaScript module my_app.scripts.party imports .../shared.js, which is
  outside .../my_app, the directory of the app's package, and only that
  directory is linked into the compiled app.` Move the file into your app's
  package, or publish it as an npm package and import it by name.
- `The JavaScript file .../party.js imports .../loop/party.js through
  .../loop, a link back to a directory its imports were already in, so the
  bundler would import the same files again one link deeper, without end.` A
  link to a directory that holds it, such as `loop` pointing to `.`, lets an
  import reach the same file again at a longer path, and the bundler, which
  reads each file where its import names it, treats each path as a module of
  its own. Import the file by a path that does not go through the link, or
  replace the link with a real directory.
- `The JavaScript file .../party.js imports 'fs', a Node.js built-in module,
  which does not exist in the browser.` Remove the import, and do the work that
  needs it in a backend event handler instead.
- `.../.web/script-modules.js printed output that this version of Reflex does
  not read, so it is likely left over from another version.` Delete the `.web`
  directory, and the next run writes it again.

In the browser, a call fails with these errors:

- `Cannot call my_app.scripts.party.nope: the JavaScript module
  my_app.scripts.party exports no function named nope. Export a function named
  nope from it, or correct the name in Python.` A name used only in an event
  handler is checked when it is called, not when the app compiles.
- `Cannot call my_app.scripts.lazy.go: the frontend does not include the
  JavaScript module my_app.scripts.lazy, as when Python first imports it inside
  an event handler, after the app compiled. Import it at the top of a Python
  module that the app imports when it loads.`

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
