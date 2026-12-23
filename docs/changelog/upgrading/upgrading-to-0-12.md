---
title: "Upgrading to Reflex 0.12"
meta_description: "Changes to review when upgrading an app from Reflex 0.11 to 0.12, with the fix for each: browser sessions, state locks in background tasks, sanitized HTML in rx.html and rx.markdown, shared states, HTTPX2, form data by name, mixin vars, computed var initial values, event results, Plotly.js 4, reflex-enterprise 0.9.15 and xy 0.0.10."
---

# Upgrading to Reflex 0.12

This page covers the 0.12 changes most likely to break an existing app, or to be missed in the [changelog](/docs/changelog/), with the fix for each. Three of them need attention before the first deploy rather than after: the settings and code changes under [Browser sessions](#browser-sessions), [environment variables set by the app module](#environment-variables-set-by-the-app-module), and the removed state proxies under [State locks in background tasks](#state-locks-in-background-tasks).

## Browser sessions

Every tab now has a signed, HttpOnly session cookie, and the backend lets a client read or change a tab's state only through the session that owns its client token ([#7361](https://github.com/reflex-dev/reflex/pull/7361), [#7362](https://github.com/reflex-dev/reflex/pull/7362), [#7363](https://github.com/reflex-dev/reflex/pull/7363), [#7364](https://github.com/reflex-dev/reflex/pull/7364)). On 0.11 anyone who knew a client token could do both. A tab that presents a client token its session does not own gets a new client token and fresh state, and an upload for such a client token returns HTTP 403.

Before you deploy:

- Set `REFLEX_SECRET_KEY` on every backend worker and replica, to a random value of at least 32 bytes. Without it, each `reflex run` signs cookies with a temporary key, so every restart resets the state of all tabs, and replicas reject each other's sessions. Generate one with `python -c "import secrets; print(secrets.token_hex(32))"`. A key shorter than 32 bytes fails at startup.
- Route every path under `/_reflex/` (under `backend_path`, if you set one) to the backend in your reverse proxy, as you route `/_event` and `/_upload`. The session exchange is a JSON `POST` to `/_reflex/session`, so a proxy that only forwards `GET` there returns 405. Without it, the browser never stores the cookie, and the tab starts with fresh state on every reload and every reconnect, such as after a short network drop or a proxy reload, without a notice. The prefix also covers the routes reflex-enterprise serves there, such as `/_reflex/cookies/sync` and `/_reflex/mcp`, and the backend routes that later releases add under it.
- Serve a production app over HTTPS. Over plain HTTP on a host other than `localhost`, such as an intranet tool on a LAN address, a docker-compose stack or a test VM, or on `localhost` in Safari, the browser drops the `Secure` session cookie. The backend then falls back to a second cookie without `Secure` or the `__Host-` prefix, with `SameSite=Lax`, which anyone on the network can read and replay ([#8132](https://github.com/reflex-dev/reflex/pull/8132)). Each backend worker logs a warning the first time a page on a host other than a loopback address uses it. See [Origins, cookies, and embedding](/docs/api-routes/sessions/#origins,-cookies,-and-embedding).
- Use HTTPS for an app that other sites embed in an iframe. Browsers do not send the fallback cookie to a cross-site iframe, so over plain HTTP the embedded app starts with fresh state on every reload, and its uploads return 403.
- Redirect `http://` to `https://` when `api_url` is an `https://` URL. A page loaded over `http://` calls that backend cross-origin, and its session exchange fails in the CORS preflight without a backend log, so it loses its state on every reload and reconnect. The exception is an `http://` origin that `cors_allowed_origins` lists, or that `deploy_url` names while `cors_allowed_origins` is left unset.
- List every page origin that embeds the app with `EmbedPlugin` in `cors_allowed_origins`. The backend gives a session cookie only to an origin it trusts, and `cors_allowed_origins=["*"]`, a valid setting on 0.11, does not count, so the embedded app starts with fresh state on every reload of the host page, and its uploads return 403.
- Upgrade the frontend and every backend together. A 0.12 page sends its client token in the Socket.IO connection's auth payload ([#8089](https://github.com/reflex-dev/reflex/pull/8089)), which a 0.11 backend does not read, so a 0.12 page whose socket reaches a 0.11 backend shows its initial values and ignores every click, without an error. Do not serve the 0.12 frontend while 0.11 backends take traffic. To roll back to 0.11, clear the state store, or point the app at a fresh one, and ask users to reload open tabs: otherwise, upgrading again brings back the state those tabs had before the rollback.
- In development behind a forwarder that serves each port on its own hostname, such as Gitpod, VS Code dev tunnels, Coder, or one ngrok tunnel per port, set `REFLEX_DEPLOY_URL` to the frontend's forwarded URL, the one in the browser's address bar. The development backend trusts a page on any port of its own host, but not on another hostname, so without it the session exchange and uploads return 403 and the tab loses its state on every reload and reconnect. The backend log and the browser console both name the setting.
- Serve each copy of an app on its own hostname. The session cookie is named after `app_name`, and cookies ignore ports, so two copies of one app on one host, such as staging and production, or two development checkouts, share a session cookie and reset each other's state on every reload. Give each copy a hostname of its own, such as `staging.example.com`, or `localhost` and `127.0.0.1` in development. Two different apps are not affected.
- Raise `session_token_max_age` in `rx.Config` for tabs that stay open for more than a week, such as kiosks and wall dashboards. A session ends at that age, seven days after it was first issued by default, however often the tab renews its cookie, and the open tab then loses its state without a notice.

Change your code:

- Server code that changes the state of another client, such as a broadcast or a webhook that calls `app.modify_state`, or that enqueues an event for it, raises `SessionAuthorizationError`. So does such code outside any request or event, such as in a plain thread, an executor, or a worker script that does not run the server ([#8141](https://github.com/reflex-dev/reflex/pull/8141), [#8156](https://github.com/reflex-dev/reflex/pull/8156)); `asyncio.create_task` and `asyncio.to_thread` keep the session of the code that starts them. In an API route, a `SessionAuthorizationError` returns HTTP 403 with `{"detail": "The session does not authorize this client token."}`, and nothing is logged. Pass `session_token=SessionToken.SYSTEM` from code you trust, as in the example below, and never for a client token a request supplies. Lifespan tasks, and the tasks they start with `asyncio.create_task` or `asyncio.to_thread`, already run with `SessionToken.SYSTEM`, so they need no change. See [Server-side state access](/docs/api-routes/sessions/#server-side-state-access).
- A client that is not a browser creates a session with a JSON `POST` to `/_reflex/session` and sends the cookie it receives on later requests. A custom Socket.IO client connects with `socketio_path="/_event"` and `namespaces=["/_event"]`, and sends the client token as `auth={"token": client_token}` together with that cookie ([#8089](https://github.com/reflex-dev/reflex/pull/8089)); without the namespace it connects but receives no events. See [Clients that are not browsers](/docs/api-routes/sessions/#clients-that-are-not-browsers) for a Python sample. The backend no longer reads `?token=` from the socket URL, where proxies and access logs recorded it: a client that only sends it there gets a new client token and fresh state on every connect.
- The browser keeps the client token in `sessionStorage` under `reflex:<websocket URL>:token`, such as `reflex:ws://localhost:8000/_event:token`, instead of `token`. A tab opened after the upgrade has no `sessionStorage.token`, and a tab that was open during it keeps the old key with a stale value. Code that runs inside the app, such as an `rx.call_script` script or a custom component, calls `getToken()` from `utils/state.js`, which reads the new key and falls back to the old one. An end-to-end test cannot reach that module, so it reads the new key: `sessionStorage.getItem(Object.keys(sessionStorage).find((key) => key.endsWith(":token")))`.

```python
import reflex as rx
from reflex_base.session import SessionToken

async with app.modify_state(
    rx.BaseStateToken(ident=client_token, cls=MyState),
    session_token=SessionToken.SYSTEM,
) as root_state:
    state = await root_state.get_state(MyState)
    state.message = "Server maintenance starts soon"
```

After you deploy:

- Tabs that were open during the upgrade get a new client token and lose their state. Reload them: until then they have no session cookie, and anything done in them is lost at the next reload.

Keep the default, `enforce`: test the upgrade under it and fix your code before you deploy. `REFLEX_SESSION_TOKEN_MODE=warn` is an escape hatch for a deployment that breaks on code you cannot fix at once. It logs each call site that needs a fix, but it turns the protection off, so remove it as soon as that code is fixed; 1.0 removes the mode. The [browser sessions guide](/docs/api-routes/sessions/) covers key rotation, session lifetimes and troubleshooting.

## Environment variables set by the app module

Creating an `rx.App` no longer reloads `rxconfig.py` or re-reads the environment ([#7144](https://github.com/reflex-dev/reflex/pull/7144)). A `REFLEX_*` variable that the app module sets, for example by calling `load_dotenv()`, reaches `os.environ` but no longer reaches the config under `reflex run`, and nothing warns. With `REFLEX_DB_URL` set that way, `rx.session()` raises `ValueError: No database url configured`. With `REFLEX_REDIS_URL`, the app keeps its state on disk instead of in Redis, so the workers and replicas of a deployment stop sharing state.

Load the file from `rxconfig.py` instead, with `python-dotenv` installed, and remove the `load_dotenv()` call from the app module:

```python
import reflex as rx

config = rx.Config(
    app_name="my_app",
    env_file=".env",
)
```

Values from the file override variables already set in the environment, which `load_dotenv()` did not do by default, so keep a development `.env` out of a production image. See [Loading a .env File](/docs/advanced-onboarding/configuration/#loading-a-.env-file).

## State locks in background tasks

A background task now receives the state itself, and a state is writable only while the running event holds its lock ([#7313](https://github.com/reflex-dev/reflex/pull/7313)). On 0.11 the task received a `StateProxy`. Assigning a var outside `async with self` raises `ImmutableStateError` as it did then; what breaks is code that relied on the proxy, and in-place changes the proxy let through:

- `StateProxy`, `ReadOnlyStateProxy` and `ImmutableMutableProxy` are removed from `reflex.istate.proxy`; its other names still import. Importing one raises `ImportError`: remove the import, and with it any `isinstance(self, StateProxy)` check used to tell a background task from a handler, which nothing replaces.
- Changing a var in place outside `async with self` raises `ImmutableStateError` and leaves the var unchanged ([#7713](https://github.com/reflex-dev/reflex/pull/7713)). On 0.11, `items = self.items` followed by `items += ["b"]` changed the backend value silently without sending it, and `self.items += ["b"]` raised only after changing it:

```python
class State(rx.State):
    items: list[str] = []

    @rx.event(background=True)
    async def broken(self):
        items = self.items
        items += ["b"]  # 0.11: changes the value silently. 0.12: raises.

    @rx.event(background=True)
    async def fixed(self):
        async with self:
            self.items += ["b"]
```

- `rx.get_state` returns the state, read-only until it is entered with `async with`.
- A background handler that overrides one from a mixin or a parent state can call it with `await super().handler()` again, where 0.11 raised `ImmutableStateError`.

An `ImmutableStateError` raised outside the lock names the state class, here `MyState`, and reads:

```text
MyState is read-only outside of the event that holds its lock. Use `async with self` to modify state.
```

See [Background Events](/docs/events/background-events/).

## HTML from state is sanitized

`rx.html` and `rx.markdown` now sanitize HTML that depends on state, since state may hold user input ([#8185](https://github.com/reflex-dev/reflex/pull/8185)). That covers a state var, an f-string or `rx.cond` that uses one, and an `rx.foreach` item. HTML and markdown written as a literal string in the app are trusted and render as before.

- `rx.html` passes the HTML through [DOMPurify](https://github.com/cure53/DOMPurify) in the browser, which removes scripts, event handler attributes such as `onclick`, iframes, `<style>` elements, `style` attributes and the `target` of links. In a production build, the prerendered page has an empty element in its place until the page loads, so a crawler that does not run JavaScript no longer sees HTML that a state default holds.
- `rx.markdown` sanitizes the raw HTML in the markdown with `rehype-sanitize` and GitHub's schema. It removes scripts and event handler attributes, replaces elements outside the schema, such as `<iframe>`, `<video>` and `<u>`, with their content, drops `style` attributes and most `class` attributes, and prefixes every element `id` with `user-content-`, so a link to `#intro` no longer reaches `<h2 id="intro">`. Markdown syntax, code blocks and math render as before.

Pass `sanitize=False` for HTML that you trust, such as HTML your own code builds without user input, to render it as 0.11 did. Keep sanitizing HTML that holds user input, and style it with classes from your stylesheet in `rx.html`, or with `component_map` in `rx.markdown`, instead of `style` attributes. `sanitize=True` sanitizes literal HTML too.

```python
rx.html(State.comment)  # Sanitized.
rx.html(State.report_html, sanitize=False)  # Rendered as is.
rx.markdown(State.chat_message)  # Raw HTML sanitized.
```

Two situations need an explicit `sanitize`:

- **Pass `sanitize=True` when the backend builds an `rx.html` component from user-supplied values.** Inside an event handler or a computed var, a state var is a plain Python string, which `rx.html` treats as a trusted literal:

  ```python
  class CommentState(rx.State):
      comment: str = ""  # Set from user input.

      @rx.var
      def preview(self) -> rx.Component:
          # self.comment is a plain str here, so sanitize it explicitly.
          return rx.html(self.comment, sanitize=True)
  ```

- **Pass `sanitize=False` when rendering HTML from a library that needs its embedded styles or frames.** Sanitizing removes them without an error, so a Matplotlib SVG or a pandas `Styler.to_html()` table loses its styling, and a Folium map or video embed (an iframe) disappears. `<script>` elements are kept too, but as in 0.11 the browser does not run scripts inserted this way, so script-drawn output belongs in an iframe, or in `rx.plotly` for Plotly figures. Do this only when no user-supplied text reaches that output unescaped.

See [Sanitizing HTML](/docs/library/other/html-embed/#sanitizing-html) and [Sanitizing Raw HTML](/docs/library/typography/markdown/#sanitizing-raw-html).

## Shared states

`rx.SharedState` stores the state of each link token apart from the states of clients, so a link token never names a client's own state ([#8180](https://github.com/reflex-dev/reflex/pull/8180)):

- Shared states saved before the upgrade are not carried over. Each link token starts from the state's defaults the first time a client links to it, like the states of tabs that were open during the upgrade.
- Server code that changes a shared state, such as an API route or a webhook, gets its token from `shared_state_token` and passes `SessionToken.SYSTEM`, since a shared state belongs to no browser session; without it, `app.modify_state` raises `SessionAuthorizationError`. The token 0.11 used, `rx.BaseStateToken(ident=room, cls=MySharedState)`, now names a state that no linked tab reads, so the code runs without an error and the linked tabs never update. See the example below.
- `_link_to` with a client token, which on 0.11 linked to that client's own state, now links to a shared state stored under that token, like any other link token.
- Link tokens may contain underscores, so the `.replace("_", "-")` that the 0.11 docs applied to tokens from user input is no longer needed.

```python
from reflex_base.session import SessionToken

async with app.modify_state(
    MySharedState.shared_state_token(room),
    session_token=SessionToken.SYSTEM,
) as root_state:
    shared = await root_state.get_state(MySharedState)
    shared.count += 1
```

See [Modifying Shared State from the Server](/docs/state-structure/shared-state/#modifying-shared-state-from-the-server).

## HTTPX2 replaces httpx

Reflex makes its own HTTP requests with [HTTPX2](https://pydantic.dev/docs/httpx2/) and verifies HTTPS certificates against the operating system's certificate store ([#7970](https://github.com/reflex-dev/reflex/pull/7970)). It no longer depends on the original `httpx` package, so an app that imports `httpx` without declaring it fails with `ModuleNotFoundError` after a fresh install.

A fresh install also lacks `certifi` and `httpcore`, which came with `httpx`: an app that imports `certifi`, for example for `ssl.create_default_context(cafile=certifi.where())`, fails the same way unless it declares `certifi`.

Either declare `httpx` yourself (`uv add httpx`), or migrate to HTTPX2: declare it (`uv add "httpx2>=2.15.1,<3.0"`) and change the imports:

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

Compiling a form whose handler takes the form data still logs a warning for each value-bearing control that has a static `id` but no `name`, naming the control. A checkbox or switch that 0.11 submitted by its `id` as `True` or `False` submits `"on"` or nothing once it has a `name`, so a checked submission makes `form_data["agree"] is True` false, and an unchecked one omits the key. Annotate the handler with a `TypedDict` that declares the field as `bool` to get a `bool`.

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

Give the initial value the getter's type, such as `initial_value=""` or `initial_value="Loading..."`, or handle `None` in the reading getter. The reading getter must also work on that value: with `initial_value=[]`, a getter that returns `self.posts[0]` fails the compile with `IndexError`. This holds for async computed vars too. See [Initial Values](/docs/vars/computed-vars/#initial-values).

## Backend vars in the UI

A backend var, such as `State._secret`, has no value in the browser, and every use of one in a page now raises `BackendVarFormatError` when the page is built ([#7908](https://github.com/reflex-dev/reflex/pull/7908)). That includes comparing it with a value, which on 0.11 gave a plain `False`, and a Python truth test such as `x if State._secret else y`, which on 0.11 was always true, so the page always showed the same branch:

```python
# 0.11: always "No match". 0.12: raises BackendVarFormatError.
rx.cond(State._secret == "x", rx.text("Match"), rx.text("No match"))
```

A backend var used as a component child, a typed prop such as `rx.link(href=State._secret)`, an event handler argument, or the `on_load` of `app.add_page` raises the same error. The error names the var and the fix: a regular state var for a value the page shows and updates, `State._secret.default_value()` for its default value, or `ClassVar[...]` for a constant that every session shares. A var read from a mixin state instead of a state that includes the mixin raises it too, with an error that says to read it through that state.

## Var operations follow Python

Several var operations now give in the browser what the same Python expression gives, which can change what a page shows:

- `%` takes the sign of the divisor: `-7 % 3` is `2`, where it was `-1` ([#7638](https://github.com/reflex-dev/reflex/pull/7638)).
- `<`, `<=`, `>` and `>=` on list vars compare item by item, where they compared comma-joined strings: `[1, 10, 0] >= [1, 9, 0]` is now true ([#7656](https://github.com/reflex-dev/reflex/pull/7656)).
- `title()` starts a word after any character without case, such as a hyphen or an apostrophe, so `"jean-luc"` renders as `Jean-Luc` ([#8041](https://github.com/reflex-dev/reflex/pull/8041)), and `capitalize()` follows `str.capitalize()` ([#8071](https://github.com/reflex-dev/reflex/pull/8071)). `title()` still upper-cases a letter whose title case differs from its upper case, such as `ǆ` or `ß`, so `"ǆemal"` renders as `Ǆemal`, where Python gives `ǅemal`.
- String methods such as `lower`, `strip`, `split` and `contains` on an optional string var that holds `None` act on `""`, where they crashed the page ([#7902](https://github.com/reflex-dev/reflex/pull/7902)). `+` and f-strings still render `None` as `null`.
- `data-*` and `aria-*` attributes keep an underscore in their name: `custom_attrs={"data-url_code": "en"}` renders `data-url_code`, where it rendered `data-urlcode`. Update CSS selectors and scripts that use the old name ([#8056](https://github.com/reflex-dev/reflex/pull/8056)).

## Event results in the browser

An event handler's non-event `yield` and `return` values now reach the frontend code that dispatched the event ([#7761](https://github.com/reflex-dev/reflex/pull/7761)). `addEvents(...)` returns a result stream, to iterate with `for await` or `await` for the last value, and a trigger made of a single handler returns that stream too. Python code is unaffected, with one exception: yielding a value that is not an event no longer raises `TypeError`, so a handler that relied on that error to catch a mistake does not get it.

JavaScript that awaited a trigger's callback is affected: on 0.11 the promise resolved when the event was sent, on 0.12 the stream settles when the handler finishes, and rejects if the handler raises. A component that awaits its callback, such as a `loadOptions` prop, now waits for the handler, which is usually what it wanted. Calls that `.throttle()`, `.debounce()` or `.temporal` drop or delay return a stream as well, where they returned `undefined`. See [Yielding Values to the Frontend](/docs/events/yield-events/#yielding-values-to-the-frontend).

## Plotly.js 4

`rx.plotly` renders with Plotly.js 4.3 ([#7408](https://github.com/reflex-dev/reflex/pull/7408)). MathJax 2, the Chart Studio options and the source-reference attributes are removed. `rx.plotly.mapbox` and Mapbox figures are deprecated in favor of `rx.plotly.map` with MapLibre traces and `layout.map`: existing Mapbox figures keep rendering until 1.0 through a rename of their trace types and layout keys, with a browser warning, but Mapbox paths in buttons, sliders and templates no longer act, JavaScript that reads `plotly_relayout` events gets `map.*` keys, and `mapbox://` styles no longer load. See [Migrating Mapbox figures](/docs/library/graphing/other-charts/plotly/#migrating-mapbox-figures) and [Plotly.js 4 compatibility](/docs/library/graphing/other-charts/plotly/#plotly.js-4-compatibility).

## Upgrading reflex-enterprise

Upgrade reflex-enterprise to 0.9.15 together with Reflex 0.12. Its requirement on `reflex` does not move it forward on its own, so name both:

```bash
pip install -U "reflex==0.12.0" "reflex-enterprise==0.9.15"
```

Since 0.9.14, reflex-enterprise keeps the [Event Handler API](/docs/enterprise/event-handler-api/) and MCP, including MCP OAuth, working under enforced browser sessions: each API token and MCP grant is bound to a signed Reflex session, so every backend needs the same `REFLEX_SECRET_KEY`, and API tokens and grants issued before the upgrade stop working once. Clients request a new API token or re-run the authorization flow. The [Signing key](/docs/enterprise/mcp/deployment/#signing-key) section covers an unset key, key rotation, and the Redis keys to delete before rolling back to an earlier enterprise release.

0.9.15 also fixes three things that broke on 0.12: AG Grid `ModelWrapper`, `ModelWrapperSSRM` and other grids that load rows from a datasource stayed empty when the backend is on another origin than the page, as under `reflex run` in development; the `ModelWrapper` add dialog left out a ticked boolean column; and `queue_event` on an MCP upload handler failed because the state was read-only.

## Upgrading xy

Apps that chart with xy's Reflex integration need xy 0.0.10 or later with Reflex 0.12 ([xy#560](https://github.com/reflex-dev/xy/pull/560)). Earlier releases cannot build a chart token from the new session-bound client tokens, so a state with an `@rxy.data` or `@rxy.figure` var raises `ValueError` (`cannot build a valid xyd1 token`, or `xyv1` for a figure), and the page never hydrates:

```bash
pip install -U "xy[reflex]>=0.0.10"
```

xy 0.0.10 also gives `line_chart` and `area_chart` a shared-x tooltip by default; pass `xy.tooltip(mode="nearest")` to keep the previous one.

## Deprecations

- `@rx.dynamic` is deprecated and logs a warning at the decorated definition ([#8079](https://github.com/reflex-dev/reflex/pull/8079)). It has no replacement, and it keeps working until its removal in 1.0.
- State access without an authorized session, which `REFLEX_SESSION_TOKEN_MODE=warn` allows, is deprecated and logs a deprecation warning at each call site. In 1.0, every mode rejects it. See [Browser sessions](#browser-sessions).
- `rx.plotly.mapbox` and Mapbox traces are deprecated. See [Plotly.js 4](#plotly.js-4).
- `BaseVarShadowsInheritedVarError` is deprecated. See [Mixin vars](#mixin-vars).

## Other changes

- The upload endpoint, `/_upload`, is served by `rx.plugins.UploadPlugin` ([#8090](https://github.com/reflex-dev/reflex/pull/8090)). An app that uses `rx.upload`, `rx.get_upload_dir` or `rx.get_upload_url`, in a page or an app wrap, serves it as before: a frontend compile records the use, and a backend-only start goes by that record. Once an app stops using all three, the next frontend compile stops serving `/_upload`, which 0.11 kept serving, so an upload sent there gets 404. An app that only sends `rx.upload_files` from a component of its own adds the plugin to `plugins`; one that adds it to `disable_plugins` never serves the endpoint, and `rx.upload` and `rx.get_upload_url` raise `ConfigError`.
- Reflex no longer serves `/_all_routes`, which listed every page without authentication, and removes the `REFLEX_ADD_ALL_ROUTES_ENDPOINT` variable that turned it on, `App.add_all_routes_endpoint()` and `constants.Endpoint.ALL_ROUTES` ([#8182](https://github.com/reflex-dev/reflex/pull/8182)). An app that needs a list of its pages serves one from an [API route](/docs/api-routes/overview/) of its own. The private `rx.plugins._ScreenshotPlugin`, which served `/_active_connections` and `/_clone_state`, is removed too: an `rxconfig.py` that lists it fails at startup with `AttributeError` until you take it out of `plugins`.
- `rx.redirect` refuses `javascript:`, `vbscript:` and `data:` URLs, and `rx.download` refuses `javascript:` and `vbscript:` URLs; each logs an error in the browser console instead ([#8183](https://github.com/reflex-dev/reflex/pull/8183)). Run script with `rx.call_script`. `rx.download` also no longer evaluates its URL as JavaScript, so an upload URL that a backend event handler returns downloads only when it is `rx.get_upload_url(...)`, or that joined with other strings by `+` or an f-string. One built with another operation, such as `rx.get_upload_url(name).to(str).lower()`, is refused: apply the operation to the file name in Python, as in `rx.download(url=rx.get_upload_url(name.lower()))`.
- In GitHub Codespaces, `reflex run` without `--env` runs a full-stack app in preview mode, serving the whole app on the frontend port, so state survives a reload ([#8214](https://github.com/reflex-dev/reflex/pull/8214)). Preview mode builds the frontend instead of running the Vite dev server: a code change rebuilds it, and a browser refresh shows it. Reflex no longer rewrites `api_url` in a Codespace, so `reflex run --env dev` there connects only with `REFLEX_API_URL` set to the backend port's forwarded URL, such as `https://$CODESPACE_NAME-8000.$GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN`, and the page loses its state on every reload.
- A callable passed to an event trigger gets the trigger's arguments only through its positional parameters ([#7961](https://github.com/reflex-dev/reflex/pull/7961)). `lambda *args: ...` gets all of them, `lambda key, **kwargs: ...` no longer raises `TypeError`, and a keyword-only parameter without a default fails when the page is built, with an error that says how to fix it.
- An event handler argument annotated `set[...]`, `frozenset[...]` or `tuple[...]` arrives as that type instead of a `list` ([#7890](https://github.com/reflex-dev/reflex/pull/7890)), and `rx.match` compares set cases by their elements.
- Scripts passed to `rx.call_script` and `rx.call_function`, and their callbacks, see every export of `utils/state.js`, such as `ReflexEvent`, `refs`, `queueEvents` and `getBackendURL`, plus `addEvents`, `socket`, `navigate`, `params`, `token` and the globals ([#7870](https://github.com/reflex-dev/reflex/pull/7870)). On 0.11 they also saw the module's imports and internal names, which now throw `ReferenceError`: among them `env` (as in `getBackendURL(env.EVENT)`), `Cookies`, `io`, `uploadFiles`, `eventLoop`, `event_queue` and React hooks such as `useEffect`. `event` now names the browser's `window.event`, the DOM event being dispatched, such as the click that ran the script or the socket message that delivered it, instead of the Reflex event being applied, so a script can no longer read the Reflex event through it. Read such values from `window`, or pass them into the script from Python.
- Reflex applies its CORS middleware once, as an outer layer over the whole app, instead of also adding it to the Starlette or FastAPI app passed as `api_transformer` ([#8060](https://github.com/reflex-dev/reflex/pull/8060)). Routes the transformer adds are still covered, and a response no longer repeats `Origin` in `Vary`. CORS middleware the transformer adds itself keeps running in addition.
- `rx.data_table` takes its colors from the app's theme, so it turns dark with `appearance="dark"` ([#8098](https://github.com/reflex-dev/reflex/pull/8098)). `style`, a string `class_name` and sizing props such as `height` now apply to a div around the table, and a stylesheet rule for a Grid.js class such as `td.gridjs-td` needs one more class to override the theme. See [Styling](/docs/library/tables-and-data-grids/data-table/#styling).
- `reflex db makemigrations` no longer fails with a `CompileError` when an added column defaults to an Enum member or a JSON value ([#7958](https://github.com/reflex-dev/reflex/pull/7958)). The fix is in `alembic/env.py`, which `reflex db init` writes once, so an app initialized before 0.12 keeps its old copy and still fails. Move `alembic/env.py` aside and run `reflex db init`, which writes the current template and keeps existing revisions, then copy back any changes you made to the old file.
- With the default disk state manager, state changes made by an event handler that raises or is cancelled are kept, as the in-memory and Redis managers already kept them. On 0.11 the disk manager dropped them.
- Lifecycle events and `add_hooks` of a component under `rx.cond`, `rx.match` or `rx.foreach` in an `@rx.memo` function run with their branch and once per loop item, as on a page, instead of once when the memo mounts. An `on_mount` inside a memo's `rx.foreach` now runs for each item. A component that spreads the memo's `rx.RestProp` or wraps its `children` keeps the old behavior.
- `rx.foreach` names its render function's index parameter by position only, so a keyword-only parameter or `**kwargs` no longer receives the index.
- A var that a state mixin declares without a default, like `count: int`, uses the var of that name from the parent state instead of replacing it. Re-annotating an inherited var with another type, like `count: str`, gives it that type's default instead of the original type's.
- `reflex init` no longer deletes or replaces files already in the directory, apart from the `reflex.lock` directory, which a template brings with it, and, for a new app, stops with an error before writing anything when a file or folder named after the app exists ([#8025](https://github.com/reflex-dev/reflex/pull/8025)).
- reflex-otel requires `opentelemetry-api` and `opentelemetry-sdk` 1.37 or later ([#8115](https://github.com/reflex-dev/reflex/pull/8115)).
- Type checkers see a call that gives an event handler all of its arguments, such as `State.increment(1)`, as `EventSpec`, the type it has at runtime, instead of `EventCallback[()]` ([#7992](https://github.com/reflex-dev/reflex/pull/7992)). Annotate such calls as `EventSpec`.
- A page added without `image=` no longer gets an `og:image` meta tag pointing at the relative `favicon.ico` ([#8006](https://github.com/reflex-dev/reflex/pull/8006)). Pass an absolute URL as `image=` to set a page's preview image. `constants.DefaultPage.IMAGE` is now empty, and `constants.Page404.IMAGE` is removed.
