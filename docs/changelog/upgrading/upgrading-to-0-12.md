---
title: "Upgrading to Reflex 0.12"
meta_description: "Changes to review when upgrading an app from Reflex 0.11 to 0.12, with the fix for each: browser sessions, state locks in background tasks, HTTPX2, form data by name, mixin vars, computed var initial values, event results, Plotly.js 4 and reflex-enterprise 0.9.14."
---

# Upgrading to Reflex 0.12

This page covers the 0.12 changes most likely to break an existing app, or to be missed in the [changelog](/docs/changelog/), with the fix for each. Two of them need attention before the first deploy rather than after: the session settings under [Browser sessions](#browser-sessions), and the `async with self` blocks under [State locks in background tasks](#state-locks-in-background-tasks).

## Browser sessions

Every tab now has a signed, HttpOnly session cookie, and the backend lets a client read or change a tab's state only through the session that owns its client token ([#7361](https://github.com/reflex-dev/reflex/pull/7361), [#7362](https://github.com/reflex-dev/reflex/pull/7362), [#7363](https://github.com/reflex-dev/reflex/pull/7363), [#7364](https://github.com/reflex-dev/reflex/pull/7364)). On 0.11 anyone who knew a client token could do both. A tab that presents a token its session does not own gets a new token and fresh state, and an upload for such a token returns HTTP 403.

Before you deploy:

- Set `REFLEX_SECRET_KEY` on every backend worker and replica, to a random value of at least 32 bytes. Without it, each `reflex run` signs cookies with a temporary key, so every restart resets the state of all tabs, and replicas reject each other's sessions. Generate one with `python -c "import secrets; print(secrets.token_hex(32))"`. A key shorter than 32 bytes fails at startup.
- Route `/_reflex/session` to the backend in your reverse proxy, as you route `/_event` and `/_upload`. Without it, the browser never stores the cookie, and each reload starts with fresh state.

After you deploy:

- Tabs that were open during the upgrade get a new client token and lose their state once.
- Server code that changes the state of another client, such as a broadcast or a webhook that calls `app.modify_state`, or that enqueues an event for it, raises `SessionAuthorizationError`. Pass `session_token=SessionToken.SYSTEM` from code you trust; never for a token a request supplies:

```python
from reflex_base.session import SessionToken

async with app.modify_state(
    rx.BaseStateToken(ident=client_token, cls=MyState),
    session_token=SessionToken.SYSTEM,
) as root_state:
    state = await root_state.get_state(MyState)
    state.message = "Server maintenance starts soon"
```

- A client that is not a browser creates a session with a JSON `POST` to `/_reflex/session` and sends the cookie it receives on later requests. A custom Socket.IO client sends the client token as `auth={"token": client_token}` together with that cookie ([#8089](https://github.com/reflex-dev/reflex/pull/8089)). The backend no longer reads `?token=` from the socket URL, where proxies and access logs recorded it: a client that only sends it there gets a new token and fresh state on every connect.

`REFLEX_SESSION_TOKEN_MODE=warn` keeps a deployment running while you fix the code that fails under `enforce`, and logs each call site; `off` disables the checks. Both turn the protection off, so return to the default `enforce` as soon as you can. The [browser sessions guide](/docs/api-routes/sessions/) covers key rotation, session lifetimes and troubleshooting.

## State locks in background tasks

A background task now receives the state itself, and a state is writable only while the running event holds its lock ([#7313](https://github.com/reflex-dev/reflex/pull/7313)). On 0.11 the task received a `StateProxy`, which raised `ImmutableStateError` on a write outside `async with self`. The error is the same, and the fix is the same: enter the state before writing to it. What changed is where the check lives, so code that relied on the proxy itself breaks:

- `StateProxy`, `ReadOnlyStateProxy` and `ImmutableMutableProxy` are removed from `reflex.istate.proxy`. Code that imported them, or that checked `isinstance(self, StateProxy)` to tell a background task from a handler, fails to import or is always false.
- `rx.get_state` returns the state, read-only until it is entered with `async with`.
- Reading `self.other_var` outside `async with self` still works, as it did on the proxy.
- A background handler that overrides one from a mixin or a parent state can call it with `await super().handler()` again, where 0.11 raised `ImmutableStateError`.

An `ImmutableStateError` raised outside the lock names the state class and reads:

```text
State is read-only outside of the event that holds its lock. Use `async with self` to modify state.
```

```python
class State(rx.State):
    progress: int = 0

    @rx.event(background=True)
    async def work(self):
        for step in range(10):
            await asyncio.sleep(1)
            self.progress = step  # Raises ImmutableStateError, on 0.11 too.
```

```python
class State(rx.State):
    progress: int = 0

    @rx.event(background=True)
    async def work(self):
        for step in range(10):
            await asyncio.sleep(1)
            async with self:
                self.progress = step
```

`reflex.istate.proxy`, `reflex.istate.delta` and `reflex.istate.manager.token` now re-export `reflex_base.state`, where the core of `rx.State` lives; the old import paths still work for everything but the removed proxies. See [Background Events](/docs/events/background-events/).

## HTTPX2 replaces httpx

Reflex makes its own HTTP requests with [HTTPX2](https://pydantic.dev/docs/httpx2/) and verifies HTTPS certificates against the operating system's certificate store ([#7970](https://github.com/reflex-dev/reflex/pull/7970)). It no longer depends on the original `httpx` package, so an app that imports `httpx` without declaring it fails with `ModuleNotFoundError` after a fresh install.

Either declare `httpx` yourself (`uv add httpx sniffio`), or migrate to HTTPX2 and change the imports:

```python
import httpx2 as httpx
```

The two packages coexist, but their request, response and exception classes are distinct: pass an SDK the client it expects, and catch exceptions from the matching package. A custom CA bundle goes in `SSL_CERT_FILE` or `SSL_CERT_DIR`. See [HTTP clients and certificates](/docs/advanced-onboarding/configuration/#http-clients-and-certificates).

## Form data by name only

`rx.form`'s `on_submit` builds `form_data` from each control's `name` only ([#7540](https://github.com/reflex-dev/reflex/pull/7540)). The `id` fallback deprecated in 0.10.1 is gone: a control with an `id` and no `name` no longer adds a field, and no longer replaces the value submitted under a `name` equal to its `id`. Give every submitted control a `name`:

```python
rx.input(id="email")  # 0.11: form_data["email"], with a deprecation warning.
rx.input(id="email", name="email")  # 0.12.
```

Compiling a form whose handler takes the form data still logs a warning for each value-bearing control that has a static `id` but no `name`, naming the control. A checkbox or switch submits `"on"` or nothing under its `name`, rather than `True` or `False`.

A handler annotated `dict`, or not annotated, now receives a field whose name ends in `[]`, such as the `range[]` a two-thumb `rx.slider(name="range")` submits, as the list of its values (`["20", "80"]`) instead of its last value. Read `form_data["range[]"][-1]` for the last value, or annotate the handler with `rx.form.FormData`, where indexing gives the last value and `getlist("range[]")` every value. See [Form](/docs/library/forms/form/).

## Mixin vars

Two state mixins that do not inherit from one another can no longer declare a var of the same name ([#7381](https://github.com/reflex-dev/reflex/pull/7381)). Creating the state that combines them raises `MixinVarNameConflictError`, where 0.11 silently gave both mixins one var:

```python
class Pageable(rx.State, mixin=True):
    page: int = 0


class Searchable(rx.State, mixin=True):
    page: int = 1  # Conflicts with Pageable.page.


class TableState(Pageable, Searchable, rx.State):  # Raises MixinVarNameConflictError.
    ...
```

Declare the var on the state that combines them, rename it in one of the mixins, or move it to a mixin both inherit from. A mixin may still declare a var without a default (`page: int`) that the parent state or another mixin defines with a default, to type it for its own code.

`BaseVarShadowsInheritedVarError` is deprecated and importing it warns: nothing raises it, since a substate may redeclare an inherited var. It will be removed in 1.0.

## Computed vars with an initial value

The value a page shows until it connects is compiled by running every computed var's getter. A computed var that reads another one declared with `initial_value` is now compiled from that initial value instead of running the other getter ([#7905](https://github.com/reflex-dev/reflex/pull/7905)), so `reflex export` and `reflex run` no longer fail when that getter needs a database or a request. The reading getter must accept the initial value:

```python
class ProfileState(rx.State):
    @rx.var(initial_value=None)
    def display_name(self) -> str:
        return load_user_from_db().name

    @rx.var
    def greeting(self) -> str:
        return self.display_name.upper()  # Fails to compile: None has no upper().
```

Give the initial value the getter's type, such as `initial_value=""` or `initial_value="Loading..."`, or handle `None` in the reading getter. This holds for async computed vars too. See [Initial Values](/docs/vars/computed-vars/#initial-values).

## Event results in the browser

An event handler's non-event `yield` and `return` values now reach the frontend code that dispatched the event ([#7761](https://github.com/reflex-dev/reflex/pull/7761)). `addEvents(...)` returns a result stream, to iterate with `for await` or `await` for the last value, and a trigger made of a single handler returns that stream too. Python code is unaffected, with one exception: yielding a value that is not an event no longer raises `TypeError`, so a handler that relied on that error to catch a mistake does not get it.

JavaScript that awaited a trigger's callback is affected: on 0.11 the promise resolved when the event was sent, on 0.12 the stream settles when the handler finishes, and rejects if the handler raises. A component that awaits its callback, such as a `loadOptions` prop, now waits for the handler, which is usually what it wanted. Calls that `.throttle()`, `.debounce()` or `.temporal` drop or delay return a stream as well, where they returned `undefined`. See [Yielding Values to the Frontend](/docs/events/yield-events/#yielding-values-to-the-frontend).

## Plotly.js 4

`rx.plotly` renders with Plotly.js 4.3 ([#7408](https://github.com/reflex-dev/reflex/pull/7408)). MathJax 2, the Chart Studio options and the source-reference attributes are removed. `rx.plotly.mapbox` and Mapbox figures are deprecated in favor of `rx.plotly.map` with MapLibre traces and `layout.map`: existing Mapbox figures keep rendering until 1.0 through a rename of their trace types and layout keys, with a browser warning, but Mapbox paths in buttons, sliders and templates no longer act, `on_relayout` data uses `map.*` keys, and `mapbox://` styles no longer load. See [Migrating Mapbox figures](/docs/library/graphing/other-charts/plotly/#migrating-mapbox-figures) and [Plotly.js 4 compatibility](/docs/library/graphing/other-charts/plotly/#plotly-js-4-compatibility).

## Upgrading reflex-enterprise

Upgrade reflex-enterprise to 0.9.14 together with Reflex 0.12. Its requirement on `reflex` does not move it forward on its own, so name both:

```bash
pip install -U "reflex==0.12.0" "reflex-enterprise==0.9.14"
```

0.9.14 keeps the REST event-handler API and MCP, including MCP OAuth, working under enforced browser sessions: each app-issued bearer token is bound to its own signed Reflex session, and the stored tokens and MCP grants are signed with `REFLEX_SECRET_KEY`. Set the same key on every server process, or each restart invalidates every API token and MCP grant and separately started processes reject each other's tokens. Tokens minted by an earlier release no longer verify, so API clients request a new token and MCP clients re-run the authorization flow. Before rolling back to an earlier enterprise release on Redis, delete the `rxe:mcpauth:at:*`, `rxe:mcpauth:rt:*`, `rxe:mcpauth:upl:*` and `rxe:mcpauth:grant:*` keys, which that release cannot read. 0.9.14 also follows Reflex to `httpx2` for its OIDC HTTP client, and with the Redis state manager delivers values guarded by `auth=True` that a background event sets to the signed-in user.

## Deprecations

- `@rx.dynamic` is deprecated and logs a warning at the decorated definition ([#8079](https://github.com/reflex-dev/reflex/pull/8079)). It will be removed in 1.0.

## Other changes

- The upload endpoint, `/_upload`, is served by `rx.plugins.UploadPlugin` ([#8090](https://github.com/reflex-dev/reflex/pull/8090)). An app that uses `rx.upload` serves it as before. An app that only sends `rx.upload_files` from a component of its own adds the plugin to `plugins`; one that adds it to `disable_plugins` never serves the endpoint, and `rx.upload` and `rx.get_upload_url` raise `ConfigError`.
- A callable passed to an event trigger gets the trigger's arguments only through its positional parameters ([#7961](https://github.com/reflex-dev/reflex/pull/7961)). `lambda *args: ...` gets all of them, `lambda key, **kwargs: ...` no longer raises `TypeError`, and a keyword-only parameter without a default fails when the page is built, with an error that says how to fix it.
- An event handler argument annotated `set[...]`, `frozenset[...]` or `tuple[...]` arrives as that type instead of a `list` ([#7890](https://github.com/reflex-dev/reflex/pull/7890)), and `rx.match` compares set cases by their elements.
- With `frontend_lazy_bundled_libraries` on, scripts passed to `rx.call_script` and `rx.call_function` see every export of `utils/state.js`, such as `ReflexEvent`, `refs` and `queueEvents`, plus `addEvents`, `socket`, `navigate`, `params`, `token` and the globals ([#7870](https://github.com/reflex-dev/reflex/pull/7870)). Names the module does not export, such as its own imports, are no longer in scope.
- Reflex applies its CORS middleware once, as an outer layer over the whole app, instead of also adding it to the Starlette or FastAPI app passed as `api_transformer` ([#8060](https://github.com/reflex-dev/reflex/pull/8060)). Routes the transformer adds are still covered, and a response no longer repeats `Origin` in `Vary`. CORS middleware the transformer adds itself keeps running in addition.
- A page added without `image=` no longer gets an `og:image` meta tag pointing at the relative `favicon.ico`. Pass an absolute URL as `image=` to set a page's preview image.
- `app.add_page(...)` raises `BackendVarFormatError` when `on_load` is a backend var such as `State._handler`.
