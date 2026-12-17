## v0.12.1a2 (2026-12-17)

### Bug Fixes

- Fixed premature timeouts in `reflex init --template` when a remote host takes more than five seconds to prepare an archive. ([#8314](https://github.com/reflex-dev/reflex/issues/8314))
- Redis authentication and authorization errors, such as a wrong password, are raised at once instead of being retried with the backoff that connection errors get. ([#8327](https://github.com/reflex-dev/reflex/issues/8327))
- The compile error for a state read in an app created with `rx.App(enable_state=False)` now says to remove `enable_state=False`, instead of asking for an `rx.State` subclass the app already defines. ([#8332](https://github.com/reflex-dev/reflex/issues/8332))
- `reflex run --env prod` exits with code 0 again, without logging `Unexpected exit from worker-1`, when it is stopped by a signal sent to its whole process group, such as a terminal Ctrl-C or systemd's `KillMode=control-group`. ([#8334](https://github.com/reflex-dev/reflex/issues/8334))
- Adding a dynamic route or calling `add_var` no longer raises `TypeError` when a state replaces `BaseState._init_var_dependency_dicts` with an argument-free hook, as reflex-enterprise's `HTTPCookie` does. This fixes the startup crash of apps using reflex-enterprise's `AuthPlugin` with a dynamic route on 0.12.1a1. ([#8336](https://github.com/reflex-dev/reflex/issues/8336))


## v0.12.1a1 (2026-12-16)

### Breaking Changes

- Removed `reflex.utils.path_ops.ln`. Use `Path.symlink_to()` to create symbolic links. ([#7704](https://github.com/reflex-dev/reflex/issues/7704))

### Features

- Background events can use `rx.get_token_manager().when_token_disconnects(client_token)` or `when_session_disconnects(sid)` to stop work when the client disconnects. ([#6126](https://github.com/reflex-dev/reflex/issues/6126))
- `rx.Config(frontend_css_minifier="esbuild")` minifies the production CSS with esbuild, which Reflex then installs, instead of Vite's default Lightning CSS. Lightning CSS rounds numbers to six significant digits, so Bootstrap's `8.33333333%` becomes `8.33333%` and a layout can shift by a fraction of a pixel; esbuild keeps numbers as written. ([#8015](https://github.com/reflex-dev/reflex/issues/8015))
- `rx.App(scroll_restoration=False)` leaves React Router's `ScrollRestoration` out of the document, for a site whose links all load a new document and whose scroll positions the browser restores itself. ([#8016](https://github.com/reflex-dev/reflex/issues/8016))
- `reflex.plugins` re-exports `PostCompileContext`, `PostBuildContext`, `PostFrontendCompileContext` and `PageDefinition`, the types of the `post_compile`, `post_build`, `post_frontend_compile` and compiler hooks, so a plugin no longer imports them from `reflex_base`. ([#8049](https://github.com/reflex-dev/reflex/issues/8049))
- Add `router.session.backend_url`, the backend root URL the browser connected to, such as `https://app.example.com/` for a frontend exported with the default `localhost` `api_url`. The browser reports it, so use it only to answer that client; it is empty when the frontend reported none or an invalid URL. ([#8187](https://github.com/reflex-dev/reflex/issues/8187))
- The document head renders the components of each plugin's `get_head_components` after the app's `head_components`. ([#8296](https://github.com/reflex-dev/reflex/issues/8296))

### Bug Fixes

- Compiling an app with `enable_state=False` now raises the "at least one subclass of `rx.State` must be defined" error for state reads that end up in memoized components, `rx.memo` functions, app wraps or the hydrate fallback, not just those left in the page. A registered `rx.memo` the app never renders, such as one from an imported library, does not count. ([#7630](https://github.com/reflex-dev/reflex/issues/7630))
- `AppHarness.stop()` can now be called more than once, a harness whose `start()` fails (for example, the frontend never comes up) stops the backend it already started instead of leaking it, and a restarted harness waits for its new frontend instead of reusing the previous URL. ([#7780](https://github.com/reflex-dev/reflex/issues/7780))
- Fail database metadata merging with a clear error when multiple model bases define the same table. ([#7874](https://github.com/reflex-dev/reflex/issues/7874))
- Reject app and plugin pages whose route matches the same URLs as an already registered route (letter case and dynamic segment names are ignored by the router), since one of the pages would be unreachable. ([#7882](https://github.com/reflex-dev/reflex/issues/7882))
- Log a warning with the traceback when an ASGI transformer raises before acknowledging lifespan startup, so you can diagnose skipped startup hooks while Reflex continues serving requests. ([#7886](https://github.com/reflex-dev/reflex/issues/7886))
- A failing hand-edited `alembic/env.py` is now reported with the "move it aside and run `reflex db init`" hint instead of a full traceback when `alembic.ini` sets a relative `script_location`. ([#7891](https://github.com/reflex-dev/reflex/issues/7891))
- `reflex run --env prod` with the granian backend (the default) now forces the exit on a repeated Ctrl-C (or SIGTERM) while a lifespan task's cleanup is stuck, as `reflex run` in dev already did: a repeat more than a second after the first stop kills the workers and prints "Forced exit: the cleanup did not finish." The gunicorn/uvicorn backend (`REFLEX_USE_GRANIAN=false`) is unchanged. ([#7906](https://github.com/reflex-dev/reflex/issues/7906))
- A frontend computed var that raises no longer breaks page loads for every page in the browser tab: hydration leaves that var out, reports the error once to the backend exception handler, and still runs the page's `on_load` handlers. An uncached var, or one that reads `is_hydrated`, still stops the page load when it raises. ([#8011](https://github.com/reflex-dev/reflex/issues/8011))
- Persist `StateManagerDisk` `.pkl` files atomically via a sibling temporary file and `os.replace()` so interrupted writes cannot corrupt or wipe committed state. ([#8085](https://github.com/reflex-dev/reflex/issues/8085))
- With oplocks enabled, Redis lock contention no longer waits the full oplock hold time when a state token ident contains `:`. ([#8105](https://github.com/reflex-dev/reflex/issues/8105))
- Reflex's redis clients now retry connection, timeout and `READONLY` errors for a few seconds with a backoff, so events outlast a Sentinel failover or a server restart that ends within that window; other redis errors are raised at once instead of being retried once. ([#8138](https://github.com/reflex-dev/reflex/issues/8138))
- A prerendered page requested without its trailing slash now redirects with a relative URL, so a reverse proxy that rewrites the `Host` header (such as GitHub Codespaces) no longer sends the browser to `localhost`. ([#8216](https://github.com/reflex-dev/reflex/issues/8216))
- `reflex run` now reports a `REFLEX_SECRET_KEY` entry shorter than 32 bytes as a one-line error with the command to generate a key, instead of a traceback. ([#8221](https://github.com/reflex-dev/reflex/issues/8221))
- Substates of a linked `rx.SharedState` now stay in sync: linking shows their shared values, and changing one updates every linked client. The update sent by an event that calls `_unlink()` carries the client's private values, and changes a handler made before a `yield` reach the other linked clients. ([#8224](https://github.com/reflex-dev/reflex/issues/8224))
- Clear stale `stateful_pages.json` marker files on backend-only startup when stateful pages are no longer present. ([#8237](https://github.com/reflex-dev/reflex/issues/8237))
- On Windows, `reflex run` now stops promptly when a frontend task fails (for example the Node.js version check) while the backend blocks the main thread, instead of waiting until the backend returns on its own. ([#8246](https://github.com/reflex-dev/reflex/issues/8246))
- `reflex db makemigrations` no longer fails with a bare `AttributeError` when an added column's default takes the INSERT's context, like `default=lambda context: context.get_current_parameters()["name"]`: a NOT NULL column is refused with a message naming it and suggesting `server_default=...`, and a nullable one is added without a server default. The fix is in `alembic/env.py`, which `reflex db init` writes once; to pick it up in an existing app, move that file aside, run `reflex db init` and copy back your own changes. ([#8268](https://github.com/reflex-dev/reflex/issues/8268))
- A computed var that reads a dynamic route arg through another state, such as a helper method on a state fetched with `get_state`, now always updates when the arg changes. Before, the link could be missed depending on the order states were visited, most often for the last route arg an app registered. ([#8269](https://github.com/reflex-dev/reflex/issues/8269))
- `repr()` of a state, as when a state is logged or an error reporter captures it, and a `dict()` of a state that raises no longer leave the coroutines of async computed vars to warn "coroutine ... was never awaited". ([#8276](https://github.com/reflex-dev/reflex/issues/8276))
- Indexing a plain Python mapping with a Var now raises a clearer error that explains the data must be attached to a State, wrapped with `rx.Var.create()`, or passed as an `rx.Var[...]` argument to an `@rx.memo` function. ([#8284](https://github.com/reflex-dev/reflex/issues/8284))
- The `clientStorage` entries compiled into `.web/utils/context.js` are now ordered by state name, so compiling the same app twice writes the same file. ([#8285](https://github.com/reflex-dev/reflex/issues/8285))
- The dynamic imports of client-only components in the app root (`.web/app/root.jsx`) are now emitted in sorted order, as they already were for pages and memos, so compiling the same app twice writes the same file. ([#8285](https://github.com/reflex-dev/reflex/issues/8285))
- `reflex run` no longer crashes with `FileNotFoundError: .web/package.json` when `reflex init` rebuilds `.web` while the app is running. ([#8307](https://github.com/reflex-dev/reflex/issues/8307))

### Performance

- An event that changes no var of a linked `rx.SharedState` no longer starts an update of the other linked clients. ([#8224](https://github.com/reflex-dev/reflex/issues/8224))
- Adding pages with dynamic route args, or adding vars to a state at runtime, no longer re-analyzes every computed var of the app each time, which cut seconds from the startup of apps with many states and routes. ([#8269](https://github.com/reflex-dev/reflex/issues/8269))
- `AppHarness` freezes the heap once the app has started, so a full garbage collection during an integration test no longer walks the whole compiled app and stalls the backend's event loop. It freezes only when nothing else is frozen (so never on Python 3.12, which starts with objects frozen), and `stop()` unfreezes only after a `start()` that froze; since `gc.unfreeze()` thaws every frozen object, that includes any freeze made while the harness was running. ([#8292](https://github.com/reflex-dev/reflex/issues/8292))

### Documentation

- The [self-hosting guide](https://reflex.dev/docs/hosting/self-hosting/) now covers the `Sec-WebSocket-Protocol` header a custom proxy must forward, and setting `api_url` when HTTPS is served on a port other than 443. ([#8220](https://github.com/reflex-dev/reflex/issues/8220))


## v0.12.0 (2026-12-10)

### Breaking Changes

- Background tasks now receive the state itself instead of a `StateProxy`. A state is writable while the running event holds its lock; outside of that, like in a background task, writes raise `ImmutableStateError` until the state is entered with `async with self`. `StateProxy`, `ReadOnlyStateProxy` and `ImmutableMutableProxy` are removed from `reflex.istate.proxy`, and `rx.get_state` returns the state, writable inside `async with` it. ([#7313](https://github.com/reflex-dev/reflex/issues/7313))
- Two state mixins that do not inherit from one another can no longer both declare a var of the same name: creating the state that combines them raises `MixinVarNameConflictError` instead of silently giving the two mixins one var. Declare the var on the state that combines them, which both mixins then use, rename it in one of the mixins, or declare it in a mixin both inherit from. A mixin may still declare without a default (`count: int`) a var that the parent state or another mixin declares, to type it for its own code. ([#7381](https://github.com/reflex-dev/reflex/issues/7381))
- Form `on_submit` now builds `form_data` only from each control's `name`, as deprecated in 0.10.1: a control's `id` no longer adds a field. Give every submitted control a `name`, e.g. `rx.input(id="email", name="email")`. `reflex` now requires `reflex-components-core` 0.12.0 or newer, which builds form data this way. ([#7540](https://github.com/reflex-dev/reflex/issues/7540))
- An event trigger made of one event handler now returns a result stream that settles when the handler finishes, instead of a promise that resolved once the event was sent. A component that awaits the value its callback returns now waits for the handler, and sees a rejection if the handler raises. Calls that `.throttle()`, `.debounce()` or `.temporal` drop or delay now return a stream too, where they returned `undefined`: a debounced call gets the stream of the dispatch its window ends with, a throttled-out call the stream of the last dispatch while it is open, and any other skipped call a stream that is already complete. ([#7761](https://github.com/reflex-dev/reflex/issues/7761))
- The compiled value of a computed var that reads another computed var declared with `initial_value`, shown until the page connects, is now derived from that initial value, so the reading getter must accept it. A getter that calls `self.name.upper()` on `@rx.var(initial_value=None) def name(self) -> str` now fails to compile: give the initial value the getter's type, such as `initial_value=""`, or handle `None` in the reading getter. See [Initial Values](https://reflex.dev/docs/vars/computed-vars/#initial-values). ([#7905](https://github.com/reflex-dev/reflex/issues/7905))
- Reflex now uses `httpx2` for HTTP requests and verifies HTTPS certificates against the operating system's certificate store. Applications that import `httpx` must declare it as their own dependency or migrate to `httpx2`; see [HTTP clients and certificates](https://reflex.dev/docs/advanced-onboarding/configuration/#http-clients-and-certificates). ([#7970](https://github.com/reflex-dev/reflex/issues/7970))
- The backend reads the client token only from the Socket.IO CONNECT auth payload, so it no longer appears in the socket URL, where proxies, access logs and security scanners picked it up. A custom Socket.IO client sends it as `auth={"token": client_token}`, together with its session cookie: one that sends the token only as `?token=` in the URL gets a new token and fresh state on every connect. See the [browser sessions guide](https://reflex.dev/docs/api-routes/sessions/). ([#8089](https://github.com/reflex-dev/reflex/issues/8089))
- `rx.SharedState` now stores linked states apart from client states, so `_link_to` never reaches a client's own state and a client can no longer open a shared state by connecting with its token. Link tokens may now contain underscores, and a token longer than 256 characters is stored under its first 256 characters and a hash. To change a shared state from server code, use `MySharedState.shared_state_token(token)` instead of `rx.BaseStateToken(ident=token, cls=MySharedState)`:

  ```python
  async with app.modify_state(
      MySharedState.shared_state_token(room), session_token=SessionToken.SYSTEM
  ) as root_state:
      ...
  ```

  Shared states saved by earlier versions are not carried over. ([#8180](https://github.com/reflex-dev/reflex/issues/8180))
- Remove internal backend endpoints that had no authentication: the private `rx.plugins._ScreenshotPlugin` (`/_active_connections`, `/_clone_state`) and the `/_all_routes` endpoint, along with `App.add_all_routes_endpoint()`. If your `rxconfig.py` lists `_ScreenshotPlugin`, remove it. ([#8182](https://github.com/reflex-dev/reflex/issues/8182))

### Deprecations

- `@rx.dynamic` is deprecated and will be removed in 1.0. ([#8079](https://github.com/reflex-dev/reflex/issues/8079))

### Features

- Add the `state_explicit_event_handlers` config option. When enabled, only methods decorated with `@rx.event` become event handlers; other public state methods stay plain Python methods. ([#7033](https://github.com/reflex-dev/reflex/issues/7033))
- `reflex run` reads the session signing keys from `REFLEX_SECRET_KEY`. Without it, `reflex run` generates a temporary key for that run. A configured key shorter than 32 bytes stops the run at startup. ([#7361](https://github.com/reflex-dev/reflex/issues/7361))
- Add browser sessions using HttpOnly cookies and a `POST /_reflex/session` endpoint that issues a client token bound to the requesting session. Sessions scope HTTP and custom WebSocket state access; authenticated sockets can renew their cookie credentials without losing client state. See the [browser sessions guide](https://reflex.dev/docs/api-routes/sessions/) for configuration and migration. ([#7362](https://github.com/reflex-dev/reflex/issues/7362))
- An event handler's non-event `yield` and `return` values now reach the frontend code that dispatched the event: `addEvents(...)` returns a result stream to iterate with `for await` or `await` for the last value, and it rejects when the handler raises. A trigger made of one event handler returns the stream too, so it can be passed to a React prop expecting an async callback (like `loadOptions`). Yielding a non-event value no longer raises `TypeError`; events are still chained rather than sent, and events mixed with other values or an unawaited coroutine still raise it. See [Yielding Values to the Frontend](https://reflex.dev/docs/events/yield-events/#yielding-values-to-the-frontend).

  ```python
  @rx.event
  def load_rows(self, page: int) -> list[dict]:
      return db.rows(page)
  ```

  ```javascript
  const rows = await addEvents([ReflexEvent("state.load_rows", { page })]);
  ```

  ([#7761](https://github.com/reflex-dev/reflex/issues/7761))
- A background event handler can now `await` `rx.call_script`, `rx.call_function` and `rx.run_script` outside `async with self` to get the script's result directly, instead of passing a `callback`:

  ```python
  @rx.event(background=True)
  async def measure(self):
      size = await rx.call_script("({w: window.innerWidth, h: window.innerHeight})")
      async with self:
          self.width = size["w"]
  ```

  A script error raises `BrowserScriptError`, a missing result `TimeoutError` (`browser_call_timeout` in `rxconfig.py`, or `timeout=` per call), and a tab that is closed, reloaded or away longer than `browser_call_grace_period` raises `BrowserDisconnectedError`. Awaiting inside `async with self` raises `EventHandlerTypeError`. See [Awaiting Results](https://reflex.dev/docs/api-reference/browser-javascript/#awaiting-results). ([#7955](https://github.com/reflex-dev/reflex/issues/7955))
- Add `rx.plugins.UploadPlugin`, which serves the upload endpoint, `/_upload`. Apps that configure neither `plugins` nor `disable_plugins` for it serve the endpoint when they use uploads, as before. An app that only sends `rx.upload_files` from a component of its own adds it to `plugins` to have the endpoint served. Add it to `disable_plugins` to never serve the endpoint, in which case `rx.upload` and `rx.get_upload_url` raise a `ConfigError`. See [UploadPlugin](https://reflex.dev/docs/api-reference/plugins/#uploadplugin). ([#8090](https://github.com/reflex-dev/reflex/issues/8090))

### Bug Fixes

- Events from a client linked to an `rx.SharedState` no longer re-send the unchanged router data with every state update. ([#6841](https://github.com/reflex-dev/reflex/issues/6841))
- Creating an `rx.App` no longer re-executes `rxconfig.py`, so classes defined there keep their State registration and Python class identity. It also no longer re-reads the environment, so a `REFLEX_*` variable that the app module sets (for example with `load_dotenv()`) no longer reaches the config under `reflex run`; load such files with `env_file` in `rxconfig.py` instead. ([#7144](https://github.com/reflex-dev/reflex/issues/7144))
- Remove deleted app assets from subsequent frontend builds and exports while preserving plugin-generated public files. ([#7233](https://github.com/reflex-dev/reflex/issues/7233))
- A state var declared with `dataclasses.field(...)` now raises a `StateValueError` when the class is defined, naming the var and pointing to `rx.field(...)`, instead of the app failing to compile with `TypeError: cannot pickle 'mappingproxy' object`. ([#7308](https://github.com/reflex-dev/reflex/issues/7308))
- AppHarness now points the development frontend at `localhost` for the backend API, so browser cookies remain same-site during tests. ([#7364](https://github.com/reflex-dev/reflex/issues/7364))
- A var that a state mixin declares without a default, like `count: int`, no longer replaces the var of that name declared by a parent state of the class the mixin is combined into. The mixin uses the parent's var, as re-annotating it on the substate does. Re-annotating such a var with another type, like `count: str`, now gives it that type's default instead of the original type's. ([#7381](https://github.com/reflex-dev/reflex/issues/7381))
- State vars changed with an in-place operator (`+=`, `*=`, `|=`, `&=`, `-=`, `^=`) now mark the field dirty, so the update reaches the frontend. This covers mutating a local alias of a state var, like `items = self.items; items += ["b"]`, which previously changed the backend value without sending it. The same operators on a state proxy outside a mutable async context now raise `ImmutableStateError` instead of silently mutating the state. ([#7713](https://github.com/reflex-dev/reflex/issues/7713))
- Custom frontend and backend exception handlers now resolve their annotations in the handler's own module, so annotating `exception` with an application-defined exception class no longer crashes app startup with `NameError`. Handlers wrapped with a `functools.wraps` decorator are now accepted too. ([#7714](https://github.com/reflex-dev/reflex/issues/7714))
- `reflex run` no longer fails to start when `REFLEX_HOT_RELOAD_EXCLUDE_PATHS` lists a path that does not exist. ([#7743](https://github.com/reflex-dev/reflex/issues/7743))
- Preserve state changes made by event handlers that raise or are cancelled when using the disk state manager (the default), matching the in-memory and Redis managers. ([#7769](https://github.com/reflex-dev/reflex/issues/7769))
- Fixed a hang with `rx.SharedState`: an event cancelled or failing while taking the locks of its linked states no longer leaves the locks it already took held. With the in-memory state manager this blocked every client linked to that token until restart; the disk and Redis managers freed the lock only later, through garbage collection or lock expiry. ([#7776](https://github.com/reflex-dev/reflex/issues/7776))
- `reflex run`, `reflex export` and `reflex compile` no longer skip the frontend compile, and serve or export the previous pages, after a dev run that was stopped before its backend worker loaded the app. ([#7829](https://github.com/reflex-dev/reflex/issues/7829))
- Backend-only starts without a frontend build now register the same bundled libraries a frontend compile would, including implicitly enabled Radix Themes, so reflex-enterprise apps no longer fail with `Library @radix-ui/themes is not bundled`. The derived libraries are saved to `.web/backend/bundled_libraries.json`, so later starts skip that work. ([#7849](https://github.com/reflex-dev/reflex/issues/7849))
- The deprecation warning for decorators placed above `@rx.event` now names every affected method of a state, instead of only the first one in each class. ([#7867](https://github.com/reflex-dev/reflex/issues/7867))
- `router.session.client_ip` now normalizes the `X-Forwarded-For` entry selected by `trusted_proxy_hops` to an IP address, dropping any port and IPv6 brackets and unmapping IPv4-mapped IPv6 addresses, and falls back to the connection's peer address when the entry is not a valid address. ([#7880](https://github.com/reflex-dev/reflex/issues/7880))
- The rejected event websocket origin warning now names the trusted `X-Forwarded-Proto` and, when only the scheme differs, says the page was loaded over http while the trusted proxy reports https instead of blaming Host forwarding. ([#7892](https://github.com/reflex-dev/reflex/issues/7892))
- Fix `reflex run` failing to start the frontend on Windows installs that have bun but no Node.js (`restartWithMergedOptions() was called, but the process has already been restarted`). ([#7895](https://github.com/reflex-dev/reflex/issues/7895))
- Lifecycle events and `add_hooks` of a component under `rx.cond`, `rx.match` or `rx.foreach` in an `@rx.memo` function now run with their branch and once per loop item, as on a page, instead of when the memo mounts. A component that spreads the memo's `rx.RestProp` or wraps its `children` keeps the old behavior. ([#7903](https://github.com/reflex-dev/reflex/issues/7903))
- A computed var, sync or async, that reads another computed var declared with `initial_value` now sees that initial value while the initial state is compiled, instead of running the other var's getter, so `reflex export` and `reflex run` no longer fail when that getter needs a database or a request. ([#7905](https://github.com/reflex-dev/reflex/issues/7905))
- `app.add_page(...)` now raises `BackendVarFormatError` when `on_load` is a backend var such as `State._handler`, instead of accepting it. ([#7908](https://github.com/reflex-dev/reflex/issues/7908))
- The compile progress bar no longer ends one step past its total, as in `16/15`. ([#7912](https://github.com/reflex-dev/reflex/issues/7912))
- Modifying a state with `app.modify_state` no longer logs an "Attempting to send delta to disconnected client" warning when no client is connected with the token, such as the shared token of a shared state. The clients linked to a shared state still get the update. ([#7921](https://github.com/reflex-dev/reflex/issues/7921))
- With redis, a state update sent from another app instance right after a client's first connection to an instance is no longer lost. ([#7938](https://github.com/reflex-dev/reflex/issues/7938))
- `reflex deploy` now shows its progress and success messages after the export step, not only warnings and errors. ([#7947](https://github.com/reflex-dev/reflex/issues/7947))
- `reflex db makemigrations` no longer crashes with a `CompileError` when an added column defaults to an Enum member or a JSON list or dict. An Enum default becomes the server default; existing rows get NULL in a nullable JSON column, with a warning, and a NOT NULL one is refused until it has a `server_default`. ([#7958](https://github.com/reflex-dev/reflex/issues/7958))
- An explicit `--loglevel info` is no longer ignored when INFO is already the current level. Like any other `--loglevel` value, it now reaches `REFLEX_LOGLEVEL` and overrides a `loglevel` set in `rxconfig.py`. ([#7960](https://github.com/reflex-dev/reflex/issues/7960))
- Shared assets (`rx.asset(..., shared=True)`) are now copied straight into the app's build when a symlink cannot be created, such as on Windows without Developer Mode, instead of stopping the app from starting. ([#7962](https://github.com/reflex-dev/reflex/issues/7962))
- A background event handler that overrides one from a mixin or a parent state can call it with `await super().handler()` again, instead of raising `ImmutableStateError`. ([#7964](https://github.com/reflex-dev/reflex/issues/7964))
- `reflex rename` now updates imports of the app module, such as `from myapp.myapp import app` and `from .myapp import State`, and a custom `app_module_import` in `rxconfig.py`. Before, the renamed app failed with `ModuleNotFoundError`. ([#7969](https://github.com/reflex-dev/reflex/issues/7969))
- A page added without `image=` no longer gets an `og:image` meta tag pointing at the relative `favicon.ico`, which link previews could not resolve. Pass an absolute URL as `image=` to set a page's preview image. ([#8006](https://github.com/reflex-dev/reflex/issues/8006))
- `reflex init` no longer deletes or replaces files already in the directory. A template's files are added only where nothing has their name, and init warns about each file it kept, such as a `pyproject.toml` or `README.md` from a remote template. When a file or folder named after the app already exists, init stops with an error before it writes anything. ([#8025](https://github.com/reflex-dev/reflex/issues/8025))
- `reflex run`, `export` and `compile` reinitialize an existing `.web` directory when the frontend template changed without a version bump, e.g. in an editable install, instead of building with stale or missing template files. ([#8028](https://github.com/reflex-dev/reflex/issues/8028))
- Raise the minimum `python-engineio` to 4.13.2 (CVE-2026-48802, CVE-2026-48809: denial of service) and `python-socketio` to 5.16.2 (CVE-2025-61765: pickle deserialization in some multi-server deployments; CVE-2026-48804: denial of service), so an install that resolves the lowest allowed versions no longer picks up a vulnerable release. ([#8038](https://github.com/reflex-dev/reflex/issues/8038))
- `reflex export --zip-dest-dir` no longer packs the zips it writes into `backend.zip` when the directory is inside the app. Exporting there a second time made `backend.zip` archive itself and grow until the disk was full. A destination directory that does not exist yet is now created instead of crashing the export, and `--exclude-from-backend` now also applies to files under `.web/backend`. ([#8042](https://github.com/reflex-dev/reflex/issues/8042))
- A stylesheet given to `rx.App(stylesheets=...)` as an `rx.asset` url is found again: the `?v=` version query `rx.asset` appends and a configured `frontend_path` prefix are not part of the file's path, and a shared asset that could not be symlinked is read from its source. ([#8048](https://github.com/reflex-dev/reflex/issues/8048))
- `rx.asset(shared=True)` now links an asset whose path has directories, such as `rx.asset("icons/logo.svg", shared=True)`, instead of failing because the directory below the external assets folder did not exist. ([#8048](https://github.com/reflex-dev/reflex/issues/8048))
- With `REFLEX_OPLOCK_ENABLED`, Redis state managers no longer keep a lock in memory for every token after its local state lease ends. ([#8054](https://github.com/reflex-dev/reflex/issues/8054))
- Reflex applies its own CORS middleware once per request, so a backend response no longer repeats `Origin` in `Vary` for each Reflex CORS layer. Reflex no longer adds CORS middleware to the Starlette or FastAPI app passed as `api_transformer`. CORS middleware that your own transformer adds still runs in addition to the Reflex layer. ([#8060](https://github.com/reflex-dev/reflex/issues/8060))
- An app that stops using uploads now stops serving `/_upload` after its next compile. If your app sends `rx.upload_files` from a component of its own, without `rx.upload`, add `rx.plugins.UploadPlugin()` to `plugins` to keep the endpoint. See [UploadPlugin](https://reflex.dev/docs/api-reference/plugins/#uploadplugin). ([#8090](https://github.com/reflex-dev/reflex/issues/8090))
- Browser sessions now work on a page served over plain HTTP, such as a LAN address, or `localhost` in Safari. The backend also sends such a page a session cookie without `Secure` (with `SameSite=Lax` and no `__Host-` prefix), and reads it only for a page served over plain HTTP whose `Secure` cookie is missing, so state survives a reload and uploads no longer return 403. Each worker logs a warning the first time a page on a host other than a loopback address uses it. See [Origins, cookies, and embedding](https://reflex.dev/docs/api-routes/sessions/#origins,-cookies,-and-embedding) for the limits. ([#8132](https://github.com/reflex-dev/reflex/issues/8132))
- `app.modify_state` and event enqueueing in code that the server runs outside any request or event, such as a plain thread, an executor, or a coroutine that one of them schedules onto the event loop, no longer run as `SessionToken.SYSTEM`. That code has no session, so under `enforce` it raises `SessionAuthorizationError` for a client token. Trusted code passes `session_token=SessionToken.SYSTEM`; lifespan tasks still run as `SYSTEM`. See [Server-side state access](https://reflex.dev/docs/api-routes/sessions/#server-side-state-access). ([#8141](https://github.com/reflex-dev/reflex/issues/8141))
- `app.modify_state` in a process that does not run the server, such as a worker script, no longer skips the session check. Under `enforce` it raises `SessionAuthorizationError` for a client token unless it is given the session that owns the token, or `session_token=SessionToken.SYSTEM` for trusted work. See [Server-side state access](https://reflex.dev/docs/api-routes/sessions/#server-side-state-access). ([#8156](https://github.com/reflex-dev/reflex/issues/8156))
- A single-port production app behind a TLS-terminating reverse proxy that keeps the `Host` header now gets its session cookie without setting `api_url` or `deploy_url`. The session endpoint no longer rejects the `https` page with 403 because the proxy forwards it over plain HTTP, so state survives a reload and uploads work. ([#8165](https://github.com/reflex-dev/reflex/issues/8165))
- A production app behind a reverse proxy that rewrites `Host` and sends the original host as `X-Forwarded-Host`, such as Azure Front Door or nginx with `proxy_set_header X-Forwarded-Host $host;`, now keeps its session when `trusted_proxy_hops` is set: the session endpoint no longer answers 403, so state survives a reload and uploads work. ([#8186](https://github.com/reflex-dev/reflex/issues/8186))
- A request that reaches the backend over HTTPS, directly or through a proxy trusted through `trusted_proxy_hops`, no longer gets or reads the plain-HTTP session cookie when its `Origin` header says `http://`. So a client that forges that header no longer uses up the once-per-worker plain-HTTP warning before a real plain-HTTP page can trigger it. ([#8197](https://github.com/reflex-dev/reflex/issues/8197))
- `rx.run_in_thread` runs the function in a copy of the caller's context again, so a helper it runs can write the state that the calling event holds the lock on, as in 0.11. A function started with `loop.run_in_executor`, a `ThreadPoolExecutor` or `threading.Thread` does not get that context and can only read the state; run it with `rx.run_in_thread` or `asyncio.to_thread` to write. ([#8209](https://github.com/reflex-dev/reflex/issues/8209))
- Each asynchronous Redis client now uses a blocking pool of 50 connections by default (`REFLEX_REDIS_MAX_CONNECTIONS`) with every redis-py version, so a burst of events waits briefly for a free connection. Before, redis-py 8's default pool raised `MaxConnectionsError: Too many connections` past 100 concurrent commands, failing events and shared-state updates. An app that holds a connection per client in its own code, such as a pub/sub listener or a blocking command on `get_redis()`, can lift the cap with a large `REFLEX_REDIS_MAX_CONNECTIONS`. Left unset, `REFLEX_REDIS_POOL_TIMEOUT` is at most half of `redis_lock_expiration`. A `REFLEX_REDIS_POOL_TIMEOUT` that is not shorter than `redis_lock_expiration` now fails at startup even when `REFLEX_REDIS_MAX_CONNECTIONS` is unset; before, it was ignored then. ([#8212](https://github.com/reflex-dev/reflex/issues/8212))
- In a background task, `await self.get_state(...)` of an `rx.SharedState` linked to a shared token, or of a substate of one, now raises `ImmutableStateError` outside of `async with self` with every state manager, instead of returning the client's private copy (memory and disk) or raising `ReflexRuntimeError` (Redis). Entering `async with self` no longer overwrites the private copy with the shared values, which left the state read-only after `_unlink()`. With Redis, an event's `get_state(...)` of a substate of a linked state now returns the linked substate, not the client's private copy. ([#8213](https://github.com/reflex-dev/reflex/issues/8213))
- In GitHub Codespaces, `reflex run` now defaults to `--env preview` for full-stack apps, serving the whole app on the frontend port so state survives page reloads. The `/auth-codespace` redirect page is removed. ([#8214](https://github.com/reflex-dev/reflex/issues/8214))

### Performance

- Reduce the per-var overhead of building the state updates sent to the client after each event. ([#6162](https://github.com/reflex-dev/reflex/issues/6162))
- Avoid rescanning unexpired disk state files on every idle write-queue tick. ([#7060](https://github.com/reflex-dev/reflex/issues/7060))
- Production backend workers now freeze the Python heap once the app is built, so full garbage collections skip the app's long-lived objects. This covers workers that build the app themselves (spawned granian workers, uvicorn and gunicorn), which previously walked the whole app on every full collection. ([#7945](https://github.com/reflex-dev/reflex/issues/7945))
- `rx.asset(shared=True)` finds its calling module without `inspect.stack()`, which read the source of every frame on the stack on each call. ([#8048](https://github.com/reflex-dev/reflex/issues/8048))
- Compiling no longer rescans the growing component trees in automatic full garbage collections, and `reflex compile` and `reflex export` no longer spend their exit collecting the compiled app: an export of a site with 129 pages went from 28 s to 19 s. ([#8030](https://github.com/reflex-dev/reflex/issues/8030))

### Documentation

- Add an [Upgrading to Reflex 0.11](https://reflex.dev/docs/changelog/upgrading/upgrading-to-0-11/) guide covering the changes most likely to break an existing app, with the fix for each. ([#7865](https://github.com/reflex-dev/reflex/issues/7865))
- The self-hosting docs, the browser sessions guide and the Docker examples' `Caddyfile`s now forward every path under `/_reflex/` to the backend, not only `/_reflex/session`. That also reaches the routes reflex-enterprise serves there, such as `/_reflex/cookies/sync`, `/_reflex/auth/token` and `/_reflex/mcp`, and a reverse proxy set up this way needs no change when later releases add backend routes under that prefix. ([#8168](https://github.com/reflex-dev/reflex/issues/8168))

### Miscellaneous

- `reflex.istate.proxy`, `reflex.istate.delta` and `reflex.istate.manager.token` now re-export their modules from `reflex_base.state`, where the core of `rx.State` lives. ([#7314](https://github.com/reflex-dev/reflex/issues/7314))
- Reflex applies its own npm overrides only when `overrides` in `package.json` is a JSON object; any other value is left in place with a warning for you to fix. ([#8086](https://github.com/reflex-dev/reflex/issues/8086))
- The backend logs, once per worker, when it refuses a browser session to a page whose origin it does not trust, naming the origin to add to `deploy_url` or `cors_allowed_origins`. ([#8166](https://github.com/reflex-dev/reflex/issues/8166))
- The backend warning for a refused browser session now says that the page loses its state on every reconnect as well as on every reload. ([#8211](https://github.com/reflex-dev/reflex/issues/8211))


## v0.11.0 (2026-11-11)

### Breaking Changes

- `@rx.event` now returns an `EventHandler` instead of the decorated function. A decorator stacked above `@rx.event` is deprecated: the method still runs and registers under its own name, with a deprecation warning, until 1.0; apply other decorators below `@rx.event`. `@rx.event` on a method of a class that is not a state keeps working when called through an instance, and on a `staticmethod` or `classmethod` leaves it unchanged; both warn and should be removed, and calling such a method through the class (`Helper.compute(obj, 3)`) is not supported. A module-level function decorated with `@rx.event` whose first parameter is not a state stays a plain function and warns; drop the decorator from plain helper functions. Stacking `@rx.event` twice applies both, with the outer decorator's options winning; applying it to a handler already bound to another state, such as `rx.event(OtherState.handler)`, raises `TypeError`, so decorate the function instead. See [Upgrading to Reflex 0.11](https://reflex.dev/docs/changelog/upgrading/upgrading-to-0-11/#decorators-on-event-handlers). ([#7673](https://github.com/reflex-dev/reflex/issues/7673), [#7810](https://github.com/reflex-dev/reflex/issues/7810))
- `deploy_url` now defaults to `None` instead of `http://localhost:3000`, and in prod mode, when it is unset, the backend no longer sends CORS headers, so browsers cannot read cross-origin responses, and Socket.IO accepts same-origin connections only. With `deploy_url` set, that origin is allowed in addition to the backend's own. A split frontend and backend, a CDN-served frontend or a proxy that rewrites `Host` needs `REFLEX_DEPLOY_URL` set to the frontend's URL on the backend, for example `REFLEX_DEPLOY_URL=https://app.example.com reflex run --env prod --backend-only`. Previously any origin was allowed. Set `cors_allowed_origins` explicitly for other setups (`["*"]` restores the old behavior). Behind proxies, `X-Forwarded-Host` and `X-Forwarded-Proto` count only when `trusted_proxy_hops` is set, and the first rejected origin in each worker logs a warning naming the setting to change. Code that reads `config.deploy_url` must handle `None`: use the new `config.frontend_url` for the frontend's origin (`deploy_url` when set, `http://localhost:<frontend_port>` otherwise), or `config.api_url` when the backend serves the frontend from its own origin (single-port `--env prod`). See [Upgrading to Reflex 0.11](https://reflex.dev/docs/changelog/upgrading/upgrading-to-0-11/#origin-checks-in-production). ([#7641](https://github.com/reflex-dev/reflex/issues/7641), [#7799](https://github.com/reflex-dev/reflex/issues/7799))
- A `set` or `frozenset` state var is now a `SetVar` rather than an `ArrayVar`, so it no longer type-checks as a sequence in frontend code: indexing, slicing, `map`, `filter`, `join`, `reverse`, `+`, `*`, the comparisons `<`, `<=`, `>` and `>=`, and `contains` with a `field` on it are deprecated. They still compile for now with a deprecation warning and will be removed in 1.0. Call `.to_array()` first: ([#7642](https://github.com/reflex-dev/reflex/issues/7642))

  ```python
  State.tags[0]  # deprecated
  State.tags.to_array()[0]
  ```
- Browser storage vars (`rx.Cookie`, `rx.LocalStorage`, `rx.SessionStorage`) must be declared with a storage value as the default or with a storage type annotation. A `default_factory` on a storage var, or one returning a storage value, now fails at compile time instead of being silently ignored or treated as an ordinary var. ([#7582](https://github.com/reflex-dev/reflex/issues/7582))
- Remove the built-in starlette-admin dashboard. `rx.AdminDash(...)` now raises an error linking to the [admin dashboard guide](https://reflex.dev/docs/database/admin-dashboard/), which shows how to mount starlette-admin yourself with `api_transformer`. ([#7739](https://github.com/reflex-dev/reflex/issues/7739))
- Calling an `rx.App` instance (`app()`) returns a plain ASGI callable instead of a `Starlette` app, so the result no longer has `add_middleware`, `routes` or `mount`. Add Starlette middleware and routes with [`api_transformer`](https://reflex.dev/docs/api-routes/overview/) instead. ([#7624](https://github.com/reflex-dev/reflex/issues/7624))
- `rx.ModelRegistry.register(Base)` is now optional: until a base is registered, `reflex db` and the `alembic` command line migrate the tables of every `DeclarativeBase` subclass defined at module level or in a class body of a module the app imports. A base meant for another database, or one defined by an installed library, then gets `create_table` in the `db_url` migrations; register the bases of `db_url` with `rx.ModelRegistry.register(Base)` to leave the others out. An autogenerated revision that drops tables now logs a warning naming them. See [Upgrading to Reflex 0.11](https://reflex.dev/docs/changelog/upgrading/upgrading-to-0-11/#model-bases-detected-automatically). ([#7797](https://github.com/reflex-dev/reflex/issues/7797))

### Deprecations

- `reflex.model.alembic_autogenerate`, `reflex.model.get_migration_history` and `reflex.model.format_revision`, and the `rx.Model.alembic_autogenerate` and `rx.Model.get_migration_history` class methods, are deprecated and will be removed in 1.0.0. `alembic_autogenerate` now runs through the generated `alembic/env.py` and ignores its `connection` argument. Use `alembic revision --autogenerate`, `alembic check` and `alembic history --indicate-current`, or the matching `reflex db` commands, instead. ([#7742](https://github.com/reflex-dev/reflex/issues/7742))

### Features

- Event handlers are awaitable: `await State.handler(args)` inside another event handler runs it right away on the same locked state and returns its result, so a handler may return a value to the backend code awaiting it (returned events still chain, a returned coroutine still raises, and return values are not sent to the frontend yet). An awaited handler passes through app middleware like a queued event; if a middleware blocks it, the await returns `None`. Awaiting a handler outside a client's event, such as in an API route outside `app.modify_state`, raises `EventHandlerTypeError`. A non-event value returned by a handler that an event trigger such as `on_click` ran is dropped, and in dev mode a warning names the handler once; returning an uncalled handler or event creator, such as `rx.redirect`, still raises `TypeError`. `self.handler()` keeps calling the plain method as before. ([#7673](https://github.com/reflex-dev/reflex/issues/7673), [#7782](https://github.com/reflex-dev/reflex/issues/7782), [#7821](https://github.com/reflex-dev/reflex/issues/7821))

  ```python
  @rx.event
  def add(self, amount: int) -> int:
      self.total += amount
      return self.total


  @rx.event
  async def add_twice(self, amount: int):
      await type(self).add(amount)
      total = await type(self).add(amount)
      yield rx.toast(f"total is now {total}")
  ```
- Add `rx.client_state` for client-only state. A named var (`rx.client_state("", name="query")`) is global: any component can read and write it, and the backend can `push` and `retrieve` it. An unnamed var is owned by the outermost page or `@rx.memo` that uses it, so each `@rx.memo` instance gets its own value and a page's values reset when it unmounts. Setting a var re-renders only the components that read it. `.set` takes a value, a `FunctionVar`, or a lambda (`count.set(lambda v: v + 1)`) and replaces `.set_value`, which is deprecated and will be removed in 1.0. A `name` must be an ASCII identifier without `$`, and declaring one name with two different defaults fails the compile, naming both declarations. `rx._x.client_state` remains available with a deprecation warning. ([#6936](https://github.com/reflex-dev/reflex/issues/6936), [#7804](https://github.com/reflex-dev/reflex/issues/7804))
- Add `rx.vars.SetVar` for `set[T]` and `frozenset[T]` state vars, computed vars and literals, with `contains`, `length`, `union`, `intersection`, `difference`, `symmetric_difference`, `issubset`, `issuperset`, `isdisjoint` and `to_array` operations. Elements compare by value, so sets of tuples work. `rx.foreach` accepts a set var directly. `frozenset` is now a serializable state var type, and an optional set var (`set[T] | None`) holding `None` acts as an empty set in every operation. ([#7642](https://github.com/reflex-dev/reflex/issues/7642))
- `reflex db init` now runs `alembic init` and installs an `alembic/env.py` that loads the app and reads `db_url` from rxconfig.py, and `reflex db migrate`, `makemigrations` and `status` are thin wrappers over `alembic upgrade head`, `alembic revision --autogenerate` and `alembic history --indicate-current`. The `alembic` command line works on the same environment, so `alembic downgrade -1` needs no extra setup, and `alembic revision --autogenerate` and `alembic check` evaluate the pages as `reflex db makemigrations` does, so a model that only a page imports is compared too. In apps initialized by an earlier release, the next `reflex db` command or `migrate()` call replaces the stock `env.py` with the current template, keeping the previous file as `env.old` and the existing revisions; `migrate()` logs a warning when it does so. An `env.py` edited by hand is kept, with a warning that it is not the Reflex template; if it fails, `reflex run` logs the error and the `reflex db` commands exit with it. To regenerate it, move it aside and run `reflex db init`. See [Upgrading to Reflex 0.11](https://reflex.dev/docs/changelog/upgrading/upgrading-to-0-11/#database-migrations). ([#7742](https://github.com/reflex-dev/reflex/issues/7742), [#7809](https://github.com/reflex-dev/reflex/issues/7809))
- In development, Reflex warns when an event handler or other task blocks the asyncio event loop for longer than `event_loop_blocking_threshold` seconds (default `0.2`, `REFLEX_EVENT_LOOP_BLOCKING_THRESHOLD`), naming the handler and the blocking line of your code. Set it to `0` to turn detection off. ([#7672](https://github.com/reflex-dev/reflex/issues/7672))
- React Compiler (the experimental `react_compiler` option) now also optimizes generated components that use `id` refs, generated UUIDs and memoized event handlers such as upload callbacks, installs the experimental `babel-plugin-react-compiler` release, and logs a warning that the option is experimental. Add the experimental `auto_memoize` option (`REFLEX_AUTO_MEMOIZE`): set `auto_memoize=False` together with `react_compiler=True` to let React Compiler memoize whole pages instead of Reflex's generated memo wrappers, which also shortens compilation; disabling both options logs a warning. Components with lifecycle events or hooks of their own keep a wrapper, so `on_mount` and `on_unmount` still follow their `rx.cond` branch. The `refs` object in `$/utils/state` is internal and not covered by compatibility guarantees; act on a component by `id` with event actions such as `rx.set_value`, `rx.set_focus` and `rx.scroll_to`. ([#7694](https://github.com/reflex-dev/reflex/issues/7694), [#7806](https://github.com/reflex-dev/reflex/issues/7806))
- The `db` extra now installs `aiosqlite`, the async SQLite driver, so `reflex[db]` works with SQLAlchemy's async engine and sessions on the default SQLite database without a separate install. ([#7679](https://github.com/reflex-dev/reflex/issues/7679))
- Allow redis-py 8. Reflex's own redis clients keep redis-py 7's behavior of no socket timeout. ([#7757](https://github.com/reflex-dev/reflex/issues/7757))
- `rx.foreach` now warns at compile time when an item with lifecycle events (`on_mount`, `on_unmount`) or hooks of its own is keyed by its index, which is the default. After an item is removed, its `on_unmount` runs for the item at the last position; set a unique, stable `key`, such as `key=item.id`, or `key=item` for a list of unique strings, on the component the render function returns. ([#7820](https://github.com/reflex-dev/reflex/issues/7820))

### Bug Fixes

- When a foreground event handler raises or is cancelled (for example by `supersedes`), the state changes it made are now kept with the Redis state manager, as with the other state managers, and the changes made after its last `yield` are sent to the frontend right away. ([#7412](https://github.com/reflex-dev/reflex/issues/7412), [#7696](https://github.com/reflex-dev/reflex/issues/7696))
- Fixed the redis state manager stalling a token's events until its lock expired after an event was cancelled (for example by `supersedes`) or failed, or after a lock release notification was lost. With `REFLEX_OPLOCK_ENABLED`, events queued on a lease no longer lose their updates when together they outlast the lock expiration, and events waiting on other instances are no longer passed over by the next lease. ([#7534](https://github.com/reflex-dev/reflex/issues/7534))
- A background task whose `async with` on a state reached through `get_state` was cancelled, or failed while loading that state, no longer leaves the client's state locked, which hung every later event for that client and the server's shutdown. ([#7738](https://github.com/reflex-dev/reflex/issues/7738))
- Apps passed to `api_transformer` now get ASGI lifespan events, so the `lifespan` (and `on_startup`/`on_shutdown` handlers) of a FastAPI or Starlette transformer run, and state the lifespan yields is available on `request.state`. Apps you mount on a transformer yourself still get none. If you worked around this by also registering the transformer's lifespan with `register_lifespan_task`, or by finding the transformer through the `starlette_app` lifespan task argument, remove the workaround: the first now runs the lifespan twice, and `starlette_app` is now the `Starlette` app serving Reflex's own routes. ([#7624](https://github.com/reflex-dev/reflex/issues/7624))
- Using a backend var such as `State._secret` where a frontend value is needed now raises `BackendVarFormatError`, with the same explanation as `f"{State._secret}"`, instead of a generic `TypeError` or `ValueError`, a later unrelated compile error, or the `Field` text in the page. This covers building a Var from it (`rx.Var.create([State._secret])`, `rx.toast(State._secret)`, component props such as `rx.image(src=State._secret)`), the `title`, `description` and `image` of `app.add_page(...)`, and converting it to text with `str()`, `%` or `!s`. In server code, `print()` or logging of a class-level backend var now raises too; use `repr(State._secret)` there instead. ([#7651](https://github.com/reflex-dev/reflex/issues/7651))
- Match page routes case-insensitively on the backend, as React Router does on the frontend, so `on_load` events and `router.page.path` resolve for a URL like `/About` instead of falling back to the 404 page. ([#7599](https://github.com/reflex-dev/reflex/issues/7599))
- Make production frontend builds reproducible: exporting the same app twice now gives identical files, so a deploy no longer renames scripts that did not change. ([#7564](https://github.com/reflex-dev/reflex/issues/7564))
- Backend workers now load `rxconfig.py` before they import the app, so `state_auto_setters=True` generates `set_<var>` setters in workers started with spawn (Windows, macOS, `REFLEX_STRICT_HOT_RELOAD`, `REFLEX_BACKEND_START_METHOD=spawn`). ([#7590](https://github.com/reflex-dev/reflex/issues/7590))
- Fix hooks of a component inside `rx.foreach`, such as `on_mount`, `on_unmount`, and hooks from `add_hooks`. A hook that used the loop variable crashed the page, and other hooks ran once for the whole list. Each item now runs its own hooks. A loop inside an `@rx.memo` function is not covered yet. ([#7793](https://github.com/reflex-dev/reflex/issues/7793))
- After a hot reload in dev mode, cached vars restored by the disk or Redis state manager are recomputed with the new code instead of showing values from before the reload. State fields keep their values. ([#7616](https://github.com/reflex-dev/reflex/issues/7616))
- An event larger than `REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE` sent over the polling transport no longer leaves the page unable to reconnect. ([#7621](https://github.com/reflex-dev/reflex/issues/7621))
- Synced `LocalStorage` vars that share one storage `name` now update in the tab that writes, not only in other tabs. ([#7637](https://github.com/reflex-dev/reflex/issues/7637))
- `reflex run` now stops the whole frontend process tree on SIGINT or SIGTERM, including a dev server left behind by `npm run`; a repeated signal no longer interrupts that cleanup, and a later Ctrl-C forces the exit when the cleanup is stuck. An exit the CLI asked for is no longer reported as a frontend failure. With `--json`, the app's process tree is killed if it has not exited 15 seconds after the first signal, and a consumer that reads slowly or stops reading can no longer hang shutdown or receive a cut JSON record. ([#7650](https://github.com/reflex-dev/reflex/issues/7650))
- `reflex run --frontend-only` and `reflex run --backend-only` no longer exit with "Cannot specify --backend-port/--frontend-port" when `rxconfig.py` sets `frontend_port` or `backend_port`. Only a port flag given on the command line for the side that does not run is an error. ([#7693](https://github.com/reflex-dev/reflex/issues/7693))
- `reflex db init`, `reflex db makemigrations`, and the schema check that runs after `reflex db migrate` and at app startup now evaluate every page before comparing the models, so a model that only a page imports is no longer missed from a generated revision or reported as a "Detected database schema changes" warning. ([#7742](https://github.com/reflex-dev/reflex/issues/7742))
- `reflex db migrate`, `reflex db makemigrations` and `reflex db status` now report that `db_url` is not configured in rxconfig.py instead of failing inside alembic, and exit with status 1 when there is no database to migrate or it is not initialized. ([#7742](https://github.com/reflex-dev/reflex/issues/7742))
- The Redis state manager no longer fails at backend shutdown with `RuntimeError: ... attached to a different loop`, or occasionally with `Redis error deleting token`, when the app is built on another event loop than the one serving it, as in `AppHarness` tests that use Playwright's sync API. ([#7751](https://github.com/reflex-dev/reflex/issues/7751))
- With `REFLEX_OPLOCK_ENABLED` and several production backend workers, an event waiting for a token's lock on one worker no longer stalls for about a tenth of the lock expiration behind another worker's lease. ([#7795](https://github.com/reflex-dev/reflex/issues/7795))
- In production, Granian now replaces a backend worker that dies (for example one killed by the OOM killer) instead of stopping the whole server; if a replaced worker dies again within a few seconds, the server still exits. Set `GRANIAN_RESPAWN_FAILED_WORKERS=false` to keep the old fail-fast behavior, for example when a process supervisor restarts the server. ([#7803](https://github.com/reflex-dev/reflex/issues/7803))
- The deprecated `rx._x.client_state` now requires a `name` that is an ASCII identifier without `$`, as `rx.client_state` does, and an app whose pages declare one client state name with two different defaults fails to compile with an error naming both declarations. ([#7804](https://github.com/reflex-dev/reflex/issues/7804))
- Write `.web/package.json`, and the copy kept in `reflex.lock/package.json`, in the layout bun uses, so the kept file no longer flips between formats and produces whitespace-only diffs. ([#7812](https://github.com/reflex-dev/reflex/issues/7812))
- `reflex db makemigrations` refuses to add a NOT NULL column whose only default is a dataclass `default_factory` (`mapped_column(default_factory=...)` on a `MappedAsDataclass` model) and names the column, instead of writing a revision that fails on a table with rows. Give the column a `server_default`, a literal `default=`, or make it nullable. ([#7815](https://github.com/reflex-dev/reflex/issues/7815))

### Performance

- Lazy bundled libraries now load only the modules required by each dynamic component instead of loading every registered optional library at once. ([#7276](https://github.com/reflex-dev/reflex/issues/7276))
- The backend no longer wraps the app in an extra `Starlette` application to run lifespan tasks, which removes a routing layer from every request. ([#7624](https://github.com/reflex-dev/reflex/issues/7624))


## v0.10.1 (2026-10-26)

### Breaking Changes

- `router.session.client_ip` now ignores untrusted `X-Forwarded-For` headers by default. Configure `trusted_proxy_hops` to use forwarded client addresses from a trusted proxy chain. ([#7614](https://github.com/reflex-dev/reflex/issues/7614))

### Features

- Add an experimental, default-off `react_compiler` configuration flag to enable React Compiler memoization for generated components in development and production. ([#7234](https://github.com/reflex-dev/reflex/issues/7234))
- Form `on_submit` handlers can annotate their form data as `rx.form.FormData` to receive every value of fields that share a name, in submission order; a `dict` annotation still keeps each name's last value. In a `TypedDict` annotation, a `list[str]` field collects every value of its name and a `bool` field is `False` when nothing was submitted, such as for an unchecked checkbox, or when the value is false-like, such as `"false"`, `"off"` or `"0"`; for `list[str] | None` and `bool | None` fields an unsubmitted value is `None`, and an unsubmitted `NotRequired` field is left out. In a `TypedDict`, a list field `range` also collects the `range[]` values a two-thumb `rx.slider(name="range")` submits. ([#7386](https://github.com/reflex-dev/reflex/issues/7386))

  ```python
  @rx.event
  def handle_submit(self, form_data: rx.form.FormData[str, str]):
      self.toppings = form_data.getlist("topping")
  ```
- A page's `on_load` accepts any sequence of events, e.g. a tuple, like a list of them. ([#7402](https://github.com/reflex-dev/reflex/issues/7402))
- Detect a frontend built for another version of the app when it connects to the backend. The compiled frontend now carries a hash of the state tree (state names, frontend vars and event handler names) and sends it on every socket connect. On a mismatch, a production page reloads once (sharing the `REFLEX_AUTO_RELOAD_COOLDOWN` with the reload on frontend errors) and otherwise shows a "new version available" banner with a reload button; in dev mode it only logs a console warning. Load balancers serving several backend versions still need sticky sessions. ([#7553](https://github.com/reflex-dev/reflex/issues/7553))
- Expose `rx.moment_provider` for sharing locale, timezone, formatting, and timer defaults across Moment components. ([#7591](https://github.com/reflex-dev/reflex/issues/7591))

### Bug Fixes

- Use atomic writes and OS locks to protect shared JSON metadata from concurrent Reflex processes. When locks are unavailable (for example, with a read-only `REFLEX_DIR`), writes remain atomic but concurrent updates may overwrite each other. ([#7052](https://github.com/reflex-dev/reflex/issues/7052))
- Load backend apps by their configured module name so state updates work even when the app package has no `__init__.py`. ([#7258](https://github.com/reflex-dev/reflex/issues/7258))
- A `stateful_pages.json` marker that is not valid UTF-8 is now treated as corrupt and rebuilt, instead of raising `UnicodeDecodeError` on every backend start. ([#7404](https://github.com/reflex-dev/reflex/issues/7404))
- Type checkers see the database helpers of `reflex.model` (`rx.session`, `rx.asession`, `rx.Model`, `ModelRegistry`, ...) as defined, rather than as unions with the stand-ins used when the db extra is missing. ([#7406](https://github.com/reflex-dev/reflex/issues/7406))
- Fix a global `rx._x.client_state` reader that mounts after the value was set, such as one behind an `rx.cond`, keeping the stale value when the value is later set back to its default. ([#7407](https://github.com/reflex-dev/reflex/issues/7407))
- Fix `TypeError: refs._client_state_set... is not a function` when the backend pushes a global `rx._x.client_state` value before any component using it has mounted, such as one behind an `rx.cond` or a page that waits for hydration. The value is now kept for the first component that mounts. ([#7407](https://github.com/reflex-dev/reflex/issues/7407))
- Fix unawaited coroutine warnings when a state delta filter withholds an async uncached computed variable. ([#7410](https://github.com/reflex-dev/reflex/issues/7410))
- Fix installing Reflex source distributions with uv by excluding references to workspace packages that are not included in the archive. ([#7411](https://github.com/reflex-dev/reflex/issues/7411))
- Cancel unfinished page-load event chains when the client disconnects, including hydration that has not yet started. Independent background events continue running. ([#7415](https://github.com/reflex-dev/reflex/issues/7415))
- The backend log for an unknown frontend substate now says the substate was skipped instead of reporting a failed state update. The frontend exception handler docs describe how to resolve the mismatch. ([#7435](https://github.com/reflex-dev/reflex/issues/7435))
- `reflex.model` (and `rx.ModelRegistry`, `rx.session`, `rx.Model`) can be imported without `greenlet`, which SQLAlchemy 2.1 only installs with its `asyncio` extra; only `rx.asession` and `get_async_engine` require it now. ([#7440](https://github.com/reflex-dev/reflex/issues/7440))
- Detect state reads from the new shared state store when checking that an app that reads state defines an `rx.State` subclass. ([#7441](https://github.com/reflex-dev/reflex/issues/7441))
- Raise an actionable error when a legacy string passed to `App.modify_state()` has a missing or unknown state path. Use `rx.BaseStateToken(ident=client_token, cls=StateClass)` to select the state explicitly. ([#7443](https://github.com/reflex-dev/reflex/issues/7443))
- Production exports, `reflex run --env prod`, and preview startup that share a `.web` directory now wait for one another instead of overwriting each other's compiled frontend and archives. ([#7453](https://github.com/reflex-dev/reflex/issues/7453))
- Mutating a nested value reached through `dict.values()` or `dict.items()` on a state var now marks the var dirty, so the UI and cached vars depending on it update. ([#7500](https://github.com/reflex-dev/reflex/issues/7500))
- `reflex run` no longer logs "Unexpected exit from worker-1" when the dev backend is stopped with SIGTERM or SIGINT. ([#7538](https://github.com/reflex-dev/reflex/issues/7538))
- Cap the automatically selected number of Redis-backed backend workers at eight. Set `GRANIAN_WORKERS` to override the default. ([#7542](https://github.com/reflex-dev/reflex/issues/7542))
- `reflex init` no longer refuses to reinitialize an existing app just because its project directory is named `reflex`; the check now applies to the `app_name` set in `rxconfig.py`. ([#7554](https://github.com/reflex-dev/reflex/issues/7554))
- Add development frontend packages with `-D`, so npm saves them under `devDependencies` and source-only hot reloads no longer reinstall frontend packages. ([#7566](https://github.com/reflex-dev/reflex/issues/7566))
- Cached computed vars that depend on client storage (`rx.LocalStorage`, `rx.SessionStorage`, `rx.Cookie`) are now evaluated once per page load instead of twice. ([#7568](https://github.com/reflex-dev/reflex/issues/7568))
- A background task that re-enters an expired session now rehydrates the loaded state tree, so the browser no longer shows stale values for those states. ([#7585](https://github.com/reflex-dev/reflex/issues/7585))
- Repeated request headers are no longer collapsed to their last value: repeated `cookie` fields are joined with `"; "` and any other repeated field with `", "`, so `router.headers.cookie` keeps every cookie. ([#7588](https://github.com/reflex-dev/reflex/issues/7588))
- Websocket connections now accept request header values containing bytes that are not valid UTF-8. ([#7602](https://github.com/reflex-dev/reflex/issues/7602))
- Avoid false type errors when hydrating or assigning strings to vars annotated with `Cookie`, `LocalStorage`, or `SessionStorage`. ([#7603](https://github.com/reflex-dev/reflex/issues/7603))
- Clarify the warning shown when Bun is below the minimum supported version. ([#7639](https://github.com/reflex-dev/reflex/issues/7639))

### Performance

- Production backend workers on Linux are now forked from a supervisor that has already imported the app, so they share its memory instead of each importing the app again, which cuts memory use and startup time. Set `REFLEX_BACKEND_START_METHOD=spawn` for apps that are not fork-safe. ([#7079](https://github.com/reflex-dev/reflex/issues/7079))
- The `reflex run` backend reload worker is now forked from the supervisor on Linux instead of started through a forkserver, so framework code is shared copy-on-write and the extra forkserver processes are gone. Set `REFLEX_BACKEND_START_METHOD=spawn` or `REFLEX_STRICT_HOT_RELOAD=1` for apps that are not fork-safe. ([#7113](https://github.com/reflex-dev/reflex/issues/7113))
- Speed up deployment archive creation by reducing filesystem checks for excluded files and avoiding recompression of precompressed frontend assets. ([#7450](https://github.com/reflex-dev/reflex/issues/7450))


## v0.10.0 (2026-10-08)

### Breaking Changes

#### Python and dependencies

- Drop support for Python 3.10, which reaches end of life in October 2026. Reflex now requires Python 3.11 or newer. ([#7449](https://github.com/reflex-dev/reflex/issues/7449))
- `reflex[db]` allows SQLModel 0.0.45 and later, which stores a plain `datetime` field as UTC: writes and filters need timezone-aware values and reads return aware ones. To keep naive datetimes, declare the field with `sa_type=DateTime(timezone=False)` or pin `sqlmodel<0.0.45`, as described in [Datetimes and SQLModel upgrades](https://reflex.dev/docs/database/tables/#datetimes-and-sqlmodel-upgrades). ([#7462](https://github.com/reflex-dev/reflex/issues/7462))

#### State

- Reading a backend var on a state class (`State._items`) now returns its `Field` descriptor instead of the var's default value. Passing it to a component, which used to bake the default into the frontend, now raises `ChildrenTypeError` as a child or `TypeError: Unsupported type <class 'reflex_base.vars.base.Field'> for LiteralVar.` as a prop. To keep baking in the default, pass `State._items.default_value()` instead; to make the value reactive, declare a frontend var or computed var and pass that. See [Upgrading to Reflex 0.10](https://reflex.dev/docs/changelog/upgrading/upgrading-to-0-10/#reading-a-backend-var-on-a-state-class). ([#7312](https://github.com/reflex-dev/reflex/issues/7312))
- Assigning a state var through its state class, such as `State.count = 10`, raises `TypeError` instead of replacing the var; so do pytest's `monkeypatch.setattr` and `unittest.mock.patch.object` on a var. Change a default with `State.__fields__["count"].set_default(10)`, patch the field in tests, and declare class-level configuration as `ClassVar`. See [Upgrading to Reflex 0.10](https://reflex.dev/docs/changelog/upgrading/upgrading-to-0-10/#assigning-a-state-var-through-its-class). ([#7516](https://github.com/reflex-dev/reflex/issues/7516))
- Mutable values provided as state var defaults are deep-copied when assigned at class creation time or passed to `set_default`, so later changes to the original object no longer reach new sessions. A module-level list filled in after the `class` statement, such as `options: list[str] = OPTIONS` followed by `OPTIONS.append(...)`, now starts every session empty: fill it before the class is defined, or declare `default_factory=lambda: list(OPTIONS)`. ([#7519](https://github.com/reflex-dev/reflex/issues/7519))
- In a background task, calling a state-modifying handler inherited from a parent state, or writing an inherited var, outside `async with self` now raises `ImmutableStateError` like any other state change. See [Upgrading to Reflex 0.10](https://reflex.dev/docs/changelog/upgrading/upgrading-to-0-10/#calling-inherited-handlers-from-background-tasks). ([#7312](https://github.com/reflex-dev/reflex/issues/7312))
- Assigning an undeclared state attribute still raises `SetUndefinedStateVarError` outside of prod mode, but no longer in prod. The internal class maps `backend_vars`, `inherited_vars` and `inherited_backend_vars`, `get_skip_vars()` and the instance `_backend_vars` are removed: use `get_fields()`, whose fields know the state they belong to. ([#7312](https://github.com/reflex-dev/reflex/issues/7312))
- Instances of Reflex 0.9 and 0.10 can no longer share a Redis or disk state store. A 0.10 instance loads state saved by 0.9, but a 0.9 instance discards state saved by 0.10, so a rolling deploy that runs both versions, or a rollback to 0.9 against the same store, resets the sessions that reach the older instance. Upgrade every instance of an app together, and clear the store (or start a fresh one) when rolling back. ([#7494](https://github.com/reflex-dev/reflex/issues/7494))

#### CLI

- Remove the `reflex component` CLI (`init`, `build`, `share`, `install`) and the `CustomComponents` constants; running `reflex component` now points to the replacements. Wrap React libraries directly in your app as described in the wrapping React docs, and start reusable component packages from the [component template](https://github.com/reflex-dev/component-template), which builds, tests, and publishes them with standard Python tooling. ([#6425](https://github.com/reflex-dev/reflex/issues/6425), [#7497](https://github.com/reflex-dev/reflex/issues/7497))

### Deprecations

- Deprecate `State.router.headers.cookie` and `State.router.headers["cookie"]` in components; both now render an empty string. Use `rx.Cookie` for cookies that need to be accessible to the frontend. ([#7360](https://github.com/reflex-dev/reflex/issues/7360))

### Features

- A substate may now declare a var or computed var with the same name as an inherited var: it gets an independent one of its own, instead of raising `BaseVarShadowsInheritedVarError` or `ComputedVarShadowsBaseVarsError`. A dynamic route arg only conflicts with a var of the state it is installed on. ([#7312](https://github.com/reflex-dev/reflex/issues/7312))
- The duration settings read by the app and the state managers take a unit suffix: `SQLALCHEMY_POOL_TIMEOUT`, `REFLEX_SOCKET_INTERVAL` and `REFLEX_SOCKET_TIMEOUT` accept values such as `2m`, and `REFLEX_AUTO_RELOAD_COOLDOWN`, `REFLEX_OPLOCK_HOLD_TIME` and `REFLEX_STATE_MANAGER_DISK_DEBOUNCE` replace the `_MS`/`_SECONDS` names, which still work with a deprecation warning until 1.0. A bare number is read as seconds. ([#7138](https://github.com/reflex-dev/reflex/issues/7138))
- Set `REFLEX_REDIS_MAX_CONNECTIONS` to cap each Redis client's connection pool (the state manager, the token manager and the health check each use their own client). Once a pool reaches the cap, requests wait up to `REFLEX_REDIS_POOL_TIMEOUT` (default 2s, which must be above 0 and below the configured state-lock lifetime) for a free connection instead of opening new ones. ([#7179](https://github.com/reflex-dev/reflex/issues/7179))

### Bug Fixes

#### State and events

- Stop sending request cookies, including HttpOnly cookies, and standard authorization, Cloudflare Access, OAuth2 Proxy, AWS ALB, and Google IAP credential headers to frontend router data. On-load events no longer copy request router metadata to the frontend; server-side access to request headers is unchanged. ([#7360](https://github.com/reflex-dev/reflex/issues/7360))
- Defaults are no longer part of the saved-state schema, so changing one keeps state saved by this release or later loadable. A browser storage var annotated with a storage type, such as `rx.Field[rx.LocalStorage]`, and declared with a `default_factory` compiles with the storage options the factory produces, and `reset()` restores the factory's value. ([#7461](https://github.com/reflex-dev/reflex/issues/7461))
- Assigning a double-underscore private attribute on a state (`self.__counter = 1`) from a mixin, a base, or a class whose name starts with an underscore no longer raises `SetUndefinedStateVarError` in dev mode. Private names not explicitly declared with `rx.field()` are plain Python attributes: vars do not update in response to them. ([#7465](https://github.com/reflex-dev/reflex/issues/7465))
- In a background task on a substate, in-place changes to a mutable var inherited from a parent state (like `self.items.append(...)`) are now sent to the client and persisted. ([#7312](https://github.com/reflex-dev/reflex/issues/7312))
- A page URL with a `self` query parameter (e.g. `/post?self=1`), or a request header named `self`, no longer crashes router data parsing and leaves the page unhydrated. ([#7324](https://github.com/reflex-dev/reflex/issues/7324))
- A state stored in Redis that can no longer be unpickled, for example because a deploy moved or deleted a class held in a state var, is now replaced with a fresh state like a schema mismatch, instead of failing every event from that tab until the Redis key expires. ([#7329](https://github.com/reflex-dev/reflex/issues/7329))
- The memory and disk state managers now free expired session states right away instead of waiting for a garbage collection pass, and the disk state manager no longer keeps a lock for every expired session. ([#7318](https://github.com/reflex-dev/reflex/issues/7318))
- Fix a race with `REFLEX_OPLOCK_ENABLED` where an instance could take an opportunistic lease before its Redis lock notifications were active, making other instances wait out the full hold time for the same token. ([#7372](https://github.com/reflex-dev/reflex/issues/7372))
- Fix `TypeError: refs._client_state_set... is not a function` when a component sets a global `rx._x.client_state` value before any component reading `.value` has mounted, such as when the reader sits behind an `rx.cond`. ([#7286](https://github.com/reflex-dev/reflex/issues/7286))
- Preserve ID-based form controls through automatic memoization while excluding IDs on non-controls from submissions. ([#7227](https://github.com/reflex-dev/reflex/issues/7227))

#### Database

- The `db` extra now installs `greenlet`, which SQLAlchemy 2.1 no longer pulls in on its own, so `rx.Model`, `rx.session()` and the `reflex db` commands work on a fresh `pip install reflex[db]` instead of failing with `ImportError: The SQLAlchemy asyncio module requires that the Python 'greenlet' library is installed`. ([#7466](https://github.com/reflex-dev/reflex/issues/7466))
- Fixed `reflex db makemigrations`/`migrate` crashing with `CompileError` when autogenerating a migration that adds a column with a callable default (e.g. `default_factory=datetime.now` or `default=uuid.uuid4`) to an existing table; callable defaults are now evaluated before being carried as a SQL `server_default`. ([#6706](https://github.com/reflex-dev/reflex/issues/6706))
- `reflex db` commands only require `sqlalchemy` and `alembic`, so apps that use plain SQLAlchemy models without `sqlmodel` can run migrations again. ([#7322](https://github.com/reflex-dev/reflex/issues/7322))
- `reflex db` commands run without the `db` extra installed now exit with the "pip install reflex[db]" message instead of a raw traceback. ([#7259](https://github.com/reflex-dev/reflex/issues/7259))

#### CLI, build and serving

- Serve valid dynamic-route URLs (e.g. `/articles/7`) with HTTP 200 instead of 404 when loaded directly in self-hosted prod static serving, reserving 404 for genuinely unknown paths. ([#6996](https://github.com/reflex-dev/reflex/issues/6996))
- `reflex run` now stops its frontend on SIGTERM and SIGINT without a TTY, while keeping frontend workers in the CLI process group so a hard kill also stops them. ([#7328](https://github.com/reflex-dev/reflex/issues/7328))
- `reflex run --json` now emits every output line as a JSON record: `print()` output from the app, subprocess output, and worker tracebacks (as one record with an `exception` field) no longer break the JSON-lines stream. ([#7350](https://github.com/reflex-dev/reflex/issues/7350))
- Fix stylesheet edits in `assets/` not applying in dev mode until a manual reload. ([#7317](https://github.com/reflex-dev/reflex/issues/7317))
- Avoid reinstalling frontend packages on every compile or hot reload when bun or npm only changes the formatting of `package.json`. ([#7236](https://github.com/reflex-dev/reflex/issues/7236))
- When a project keeps using npm because `reflex.lock/` only has `package-lock.json` (for example after a run with `REFLEX_USE_NPM=1`), Reflex now logs why and how to switch back to bun with `REFLEX_USE_NPM=0`. ([#7093](https://github.com/reflex-dev/reflex/issues/7093))
- Reflex now checks the Node.js version before running npm, so an unsupported Node.js no longer leaves npm lockfiles behind that switch later runs to npm. ([#7210](https://github.com/reflex-dev/reflex/issues/7210))
- An editable install (`uv sync`, `pip install -e .`) no longer overwrites `.pyi` stubs that the checkout already has. A checkout missing any of them still gets them generated. ([#7303](https://github.com/reflex-dev/reflex/issues/7303))
- On Windows, the development backend no longer closes its listening socket twice when it releases the port, which could close another socket that had reused the handle and make it fail with `OSError: [WinError 10038]`. ([#7348](https://github.com/reflex-dev/reflex/issues/7348))
- Stop logging `asyncio.CancelledError: lifespan_cleanup` as an error when a running coroutine lifespan task is cancelled at backend shutdown or hot reload. ([#7392](https://github.com/reflex-dev/reflex/issues/7392))

#### Testing

- `AppHarness` now forgets the states of every module of the app's package when it stops, not only those of the app module, so a state defined elsewhere in the app (for example one using `rx.dynamic`) no longer breaks the next app started in the same test process. ([#7359](https://github.com/reflex-dev/reflex/issues/7359))

### Performance

- Speed up first page loads by combining hydration with the websocket connect and sending only values that differ from compiled defaults. Reduce Redis state-tree read/write overhead and avoid repeated class metadata computation in apps with many states. ([#7064](https://github.com/reflex-dev/reflex/issues/7064))
- Reading a state var is about 4x faster, and setting one about 7x faster (15x in prod mode): vars, computed vars and event handlers are now descriptors on the state class that declares them, instead of every attribute access going through `BaseState.__getattribute__`. ([#7312](https://github.com/reflex-dev/reflex/issues/7312))
- Process events with less CPU on the backend: iterating, sorting and reading list and dataclass state values costs 25–75% less, and the redis state manager writes the changed states of a session in one round trip. ([#7370](https://github.com/reflex-dev/reflex/issues/7370))
- Apps that define an `rx.SharedState` no longer pay extra per-event work for events that change no shared state. ([#7237](https://github.com/reflex-dev/reflex/issues/7237))
- Compile memoized components faster by reusing unchanged memo bodies instead of rendering them again. ([#7123](https://github.com/reflex-dev/reflex/issues/7123))

### Documentation

- Add an [Upgrading to Reflex 0.10](https://reflex.dev/docs/changelog/upgrading/upgrading-to-0-10/) guide covering the changes most likely to break an existing app, with the fix for each. ([#7496](https://github.com/reflex-dev/reflex/issues/7496))
- Document the dict form for `rx.toast` `action` and `cancel` props instead of referencing the non-public `ToastAction` class. ([#7327](https://github.com/reflex-dev/reflex/issues/7327))

### Miscellaneous

- Allow wrapt 2.4 and 2.5. ([#7424](https://github.com/reflex-dev/reflex/issues/7424))


## v0.9.12 (2026-09-21)

### Breaking Changes

- The root state gained five base vars holding the router data: `rx_router_session`, `rx_router_headers`, `rx_router_page`, `rx_router_url` and `rx_router_route_id`. A substate that declares one of these names now raises `BaseVarShadowsInheritedVarError`, the same error any other shadowed inherited var raises, and must rename its field. `State.router` itself is unchanged. ([#7068](https://github.com/reflex-dev/reflex/issues/7068))
- Declaring a substate var that shadows a var inherited from a parent state now raises `BaseVarShadowsInheritedVarError` at class creation. Such a declaration was silently ignored — reads and writes resolved to the parent's var and class-level access returned the raw default instead of a reactive `Var`. Rename the substate var to fix the error. ([#7077](https://github.com/reflex-dev/reflex/issues/7077))
- State vars, event handlers, and dynamic route arguments now reject names reserved by framework methods and bookkeeping before registration. Rename conflicting members. ([#7136](https://github.com/reflex-dev/reflex/issues/7136))
- `state.dict()` and the state deltas no longer carry a single `router` entry: the root state now serializes `rx_router_session`, `rx_router_headers`, `rx_router_page`, `rx_router_url` and `rx_router_route_id` instead (each with the usual field-marker suffix). Code that read or rewrote the `router` entry of a state dict or delta — for example to redact request headers before returning state over an API — must read those five entries instead. `State.router` itself is unchanged for app code. ([#7215](https://github.com/reflex-dev/reflex/issues/7215))

### Deprecations

- Declaring a computed var dependency on the `router` var (`deps=["router"]`) is deprecated; depend on the router Var instead, e.g. `deps=[State.router.url]` for a single field or `deps=[State.router]` to keep tracking all of them. ([#7068](https://github.com/reflex-dev/reflex/issues/7068))

### Bug Fixes

- Fix stateful inputs under `rx.form.control(..., as_child=True)` so they receive the parent form's attributes and their values appear in submitted form data. ([#6850](https://github.com/reflex-dev/reflex/issues/6850))
- Allow State Vars for page titles and descriptions in `@rx.page` and compiled metadata. ([#6923](https://github.com/reflex-dev/reflex/issues/6923))
- Stopping `reflex run` with SIGTERM no longer reports "Starting frontend failed with exit code 143" and now exits cleanly. ([#6981](https://github.com/reflex-dev/reflex/issues/6981))
- Preserve relationship serialization and database usage accounting for apps that use SQLModel directly, without loading unused database integrations. ([#7049](https://github.com/reflex-dev/reflex/issues/7049))
- Preserve prerendered pages when asset directories collide with routes under `frontend_path`, and compress the final merged output. ([#7078](https://github.com/reflex-dev/reflex/issues/7078))
- Generated `.pyi` stubs now type a prop declared as a union — `content: Var[str] | Component`, say — as optional, matching the `None` default that `create()` gives every prop. Type checkers previously reported the generated signature itself as an error. ([#7080](https://github.com/reflex-dev/reflex/issues/7080))
- Subclassing `rx.Model` (e.g. `class Item(rx.Model, table=True)`) without the `db` extra installed now raises the guided "pip install reflex[db]" `ImportError` instead of a bare `TypeError` from `__init_subclass__`. ([#7083](https://github.com/reflex-dev/reflex/issues/7083))
- Backend-only development runs no longer leave a compile-skip marker that can cause the next full run to skip frontend compilation. ([#7089](https://github.com/reflex-dev/reflex/issues/7089))
- Persist bundled-library metadata for backend-only workers so state hydration can serialize values that reference libraries included in the frontend build. ([#7096](https://github.com/reflex-dev/reflex/issues/7096))
- Keep the development backend port open while hot reload restarts the worker, so requests made during a reload wait for the new worker instead of being refused. ([#7114](https://github.com/reflex-dev/reflex/issues/7114))
- Fixed local package specifiers such as `@masenf/hello-react@../hello-react` and `@masenf/hello-react@../hello-react.tgz` being truncated at the first slash (to `@masenf/hello-react@..`) before reaching the package manager, so wrapping a React package from a local directory or archive now installs correctly. ([#7117](https://github.com/reflex-dev/reflex/issues/7117))
- Switching between bun and npm (`REFLEX_USE_NPM`) no longer leaves `reflex.lock/` in a state that makes the next run fail with `bun install --frozen-lockfile: lockfile had changes`. Only the lockfile of the package manager that actually ran is kept. ([#7129](https://github.com/reflex-dev/reflex/issues/7129))
- Keep saving state to disk and Redis when a state defines a var named `_get_was_touched`. ([#7132](https://github.com/reflex-dev/reflex/issues/7132))
- Apps no longer crash at startup with `AttributeError: 'method' object attribute '__call__' is read-only` when ASGI instrumentation that wraps middleware is active, such as sentry-sdk's Starlette integration. ([#7139](https://github.com/reflex-dev/reflex/issues/7139))
- Fix backend startup crashes from concurrent or truncated stateful-page marker writes. Markers are replaced atomically, remain readable by separate backend users, and are rebuilt when missing or corrupt; dry-run compilation leaves them unchanged. ([#7142](https://github.com/reflex-dev/reflex/issues/7142))
- Match routes that start with the `frontend_path` text, such as `/apple` under `frontend_path="/app"`, instead of treating them as 404. ([#7153](https://github.com/reflex-dev/reflex/issues/7153))
- Flush OpenTelemetry compile spans before the isolated initial development compile worker exits. ([#7155](https://github.com/reflex-dev/reflex/issues/7155))
- Fixed `StateManagerDisk.set_state` to persist and cache state instances that were not obtained from `get_state`, and debounced writes now flush the latest supplied value instead of the first one queued. ([#7159](https://github.com/reflex-dev/reflex/issues/7159))
- Fix `@rx.memo` components dropping the app wraps their body requires. Providers
  requested by a nested child, or through var data as `rx.upload`'s
  `UploadFilesProvider` is, now reach the app root — so a provider-backed
  component behaves the same inside a memo as inlined into the page. ([#7176](https://github.com/reflex-dev/reflex/issues/7176))
- Reuse one long-lived Redis client for the `/_health` endpoint instead of opening and closing a new TCP connection on every probe. ([#7187](https://github.com/reflex-dev/reflex/issues/7187))
- Emit Granian lifecycle logs as JSON records when Reflex JSON logging is enabled, keeping `reflex run --json` stdout valid JSON lines. ([#7193](https://github.com/reflex-dev/reflex/issues/7193))
- Avoid crash when node is not installed (`error: restartWithMergedOptions() was called, but the process has already been restarted.`). ([#7202](https://github.com/reflex-dev/reflex/issues/7202))
- `type(rx.State)` is `reflex.vars.BaseStateMeta` again, so a state declared with its own metaclass derived from `BaseStateMeta` (`class MyState(rx.State, metaclass=MyMeta)`) no longer raises `TypeError: metaclass conflict`. The reserved-state-name validation is unchanged: it now runs from `BaseStateMeta` itself for every subclass of `rx.State`. ([#7215](https://github.com/reflex-dev/reflex/issues/7215))
- An `@rx.var(cache=False)` value that a downstream `get_delta` override keeps out of the delta is now delivered as soon as the override stops withholding it, instead of being deduplicated away until the value changes again. Uncached var values only count as sent to the client once the delta that carries them is actually delivered. ([#7216](https://github.com/reflex-dev/reflex/issues/7216))
- Release the development backend port again when no worker can serve it, so requests fail fast while the app module raises on import and after the server shuts down, instead of waiting in the accept backlog until the client times out. ([#7217](https://github.com/reflex-dev/reflex/issues/7217))
- Keep app wraps registered below the "Built with Reflex" badge in the rendered
  page. In production builds with the badge on, the badge swallowed every
  lower-priority app wrap, so `rx.data_editor`'s `<div id="portal" />` never
  reached the DOM and its overlay cell editors — including the new image preview —
  could not open. ([#7218](https://github.com/reflex-dev/reflex/issues/7218))
- Fix nested router mutations bypassing background-task locks and read-only state proxies. Writes through `self.router` now enforce the same mutation guards as direct state-field access. ([#7230](https://github.com/reflex-dev/reflex/issues/7230))

### Performance

- `@rx.var(cache=False)` vars now remember what they last sent to the frontend. They are still recomputed on every state update, but the value is only included in the delta when it actually changed, so an uncached var whose value stays the same no longer causes needless network traffic and re-renders. ([#6946](https://github.com/reflex-dev/reflex/issues/6946))
- Reduce development startup and reload time and memory by deferring unused database, admin, and compiler imports in the backend launcher and state mutation tracking, and by avoiding redundant app preloads in spawned Granian supervisors. ([#7049](https://github.com/reflex-dev/reflex/issues/7049))
- Store router data in separate base vars (session, headers, page, url, route_id) so a navigation delta only re-sends the fields that changed instead of the whole router, and gather the connection-scoped router data (headers, client IP, session id) once at connect time rather than on every event. `State.router` is unchanged for app code.

  The page URL is also persisted as the URL itself rather than as its parsed pieces: `ReflexURL` and `URLData` re-split on the way out of the state store instead of writing scheme, netloc, origin, path, query, query parameters and fragment alongside the href on every state write. ([#7068](https://github.com/reflex-dev/reflex/issues/7068))
- Preload the global stylesheet so browsers can discover render-blocking CSS alongside early resource hints. ([#7078](https://github.com/reflex-dev/reflex/issues/7078))
- Honor `frontend_lazy_bundled_libraries` when compiling the app root so optional dynamic-component namespaces are deferred until needed and do not force their full exports into every page's static import list. ([#7078](https://github.com/reflex-dev/reflex/issues/7078))
- Reduce `reflex run` and `reflex export` memory: the vite/react-router processes no longer keep their dependency pre-bundling arena resident (`MIMALLOC_ARENA_EAGER_COMMIT=0`, overridable from the environment), and error telemetry is sent through `urllib` so backend workers never import `httpx`. ([#7112](https://github.com/reflex-dev/reflex/issues/7112))
- Speed up compilation by reading only the props a component sets, caching literal Var dispatch by value type, and trimming render and app-wrap bookkeeping. ([#7121](https://github.com/reflex-dev/reflex/issues/7121))
- Share one event chain per handler and trigger across call sites, and reuse memoized event wrappers by chain identity during compilation. ([#7122](https://github.com/reflex-dev/reflex/issues/7122))

### Documentation

- Refresh the `docker-example` deployments for current Reflex and consolidate them into `production`, `production-compose`, and `app-platform-backend`, with smaller images, clean SIGTERM shutdown, and no build tooling at runtime. The two-port example is gone since prod mode now serves the frontend and backend on one port; the self-hosting docs are updated to match. ([#7140](https://github.com/reflex-dev/reflex/issues/7140))


## v0.9.11 (2026-09-11)

### Breaking Changes

- State deltas may emit state entries and variable keys in a different order. Values are unchanged, but downstream snapshots or tests comparing serialized deltas as text may need updating; compare parsed JSON objects or normalize key order instead. ([#7087](https://github.com/reflex-dev/reflex/issues/7087))

### Features

- Propagate a frontend `traceparent` into event spans, count websocket connections and message sizes, and wrap the ASGI app when the `reflex-otel` instrumentor is active. ([#6227](https://github.com/reflex-dev/reflex/issues/6227))

### Bug Fixes

- A backend var whose name is annotated on a state now takes the default declared by a `field()` on a base class instead of silently becoming `None`, and an error raised by that field's `default_factory` surfaces instead of being swallowed. ([#6812](https://github.com/reflex-dev/reflex/issues/6812))
- State classes no longer resolve descriptors while being constructed, so a hybrid property's frontend var is no longer built against a half-built class. ([#6812](https://github.com/reflex-dev/reflex/issues/6812))
- Assigning to a state attribute backed by a property (including a `hybrid_property`) now runs its setter instead of raising `SetUndefinedStateVarError`. ([#6812](https://github.com/reflex-dev/reflex/issues/6812))
- Telemetry events are now collected under the submitting thread's registration context, so the background worker reuses the config the app already loaded instead of re-importing `rxconfig.py` (and mutating `sys.path`) off-thread. ([#6960](https://github.com/reflex-dev/reflex/issues/6960))
- Make `reflex.testing` importable without test-only dependencies and provide a `testing` extra for `AppHarness`. ([#6974](https://github.com/reflex-dev/reflex/issues/6974))
- Mutable proxies over dataclass state values now carry the wrapped type's `__dataclass_params__` and `__match_args__` on their class alongside `__dataclass_fields__`, so code that inspects a dataclass through the class — reading the `frozen`/`eq` flags or the positional field names after `dataclasses.is_dataclass` — no longer raises `AttributeError` on a proxied value. ([#7014](https://github.com/reflex-dev/reflex/issues/7014))
- `AdminDash` now works with starlette-admin 1.0, which renamed the SQLAlchemy `Admin(engine=...)` argument to `session_provider`. Both starlette-admin 0.x and 1.x are supported. ([#7019](https://github.com/reflex-dev/reflex/issues/7019))
- Compiling an app from several processes against one working directory — pytest-xdist workers, parallel builds, or containers sharing a bind mount — no longer aborts with `FileNotFoundError` or `FileExistsError` while linking a `rx.asset(shared=True)` file into `assets/external/`. A shared asset whose link already points at a different file is repointed at the asset rather than left alone. ([#7039](https://github.com/reflex-dev/reflex/issues/7039))
- `reflex run --env prod` and `reflex export` no longer fail with `FileNotFoundError` when `frontend_path` is set and route prerendering is disabled (`REFLEX_SSR=false`), and no longer fail on Windows with `cannot instantiate 'PosixPath'` whenever `frontend_path` is set. ([#7044](https://github.com/reflex-dev/reflex/issues/7044))
- Generate the frontend context module as `utils/context.jsx` so `reflex run` hot updates keep the state providers mounted; a stale `utils/context.js` is removed on the next compile. ([#7071](https://github.com/reflex-dev/reflex/issues/7071))
- Fix `rx.AdminDash` pages failing with `NoMatchFound` by preserving named route lookup through the application's context middleware. ([#7107](https://github.com/reflex-dev/reflex/issues/7107))
- Give forked backend workers distinct socket-owner identities so Redis can deliver backend-initiated state updates to clients connected to another worker. ([#7108](https://github.com/reflex-dev/reflex/issues/7108))
- Preserve explicit `bundle_library()` registrations through frontend compilation and automatically bundle imports used by initial-state components. Explicitly registered component subpaths can first appear after an event, and initial components such as Lucide icons no longer need a separate registration. ([#7109](https://github.com/reflex-dev/reflex/issues/7109))

### Performance

- Clear auto-memoization naming caches after compiling app. ([#6947](https://github.com/reflex-dev/reflex/issues/6947))
- New opt-in dev-server knobs: `REFLEX_DEV_PROD_REACT=1` serves React's production build under the Vite dev server (navigation CPU on a large app 54 → 36 ms, prod build 24 ms; edits become a full reload since Fast Refresh needs dev React), and `REFLEX_VITE_WARMUP_ROUTES=1` pre-transforms route modules at startup so the first visit to a page no longer waits on Vite (105–131 → 43–69 ms, or 20–32 ms with both). ([#7021](https://github.com/reflex-dev/reflex/issues/7021))
- Trimmed the framework overhead around every event handler: the state fast-paths its own bookkeeping attributes, foreground handler tasks start eagerly on Python 3.12+, the computed-var expiry check only looks at interval vars, route matching is memoized per path, and socket.io handlers run inline. About 28% less CPU per trivial event and 20% more events per second per worker under concurrent load. ([#7025](https://github.com/reflex-dev/reflex/issues/7025))
- Reduce CLI startup time by loading component and cloud command implementations only when invoked, and avoid frontend package reinstalls after backend-only config changes. ([#7050](https://github.com/reflex-dev/reflex/issues/7050))
- Avoid repeated PyPI requests by caching successful latest-version checks for 24 hours and throttling failed checks for one hour. ([#7050](https://github.com/reflex-dev/reflex/issues/7050))

### Miscellaneous

- Allow `wrapt` 2.2 and 2.3. ([#7019](https://github.com/reflex-dev/reflex/issues/7019))


## v0.9.10 (2026-09-01)

### Bug Fixes

- Shared state updates now reach linked clients connected to other backend instances — the fan-out previously skipped any client whose websocket was not connected to the instance processing the event, so with redis and multiple workers only same-instance clients received live updates. ([#6934](https://github.com/reflex-dev/reflex/issues/6934))
- Allow static IDs on document-root head components without generating React hooks. ([#7005](https://github.com/reflex-dev/reflex/issues/7005))


## v0.9.9 (2026-08-28)

### Breaking Changes

- `pip install reflex` no longer installs `pydantic`; pydantic model support activates when it is installed. Use the new `reflex[pydantic]` extra (or `reflex[db]`) to keep it. ([#6786](https://github.com/reflex-dev/reflex/issues/6786))
- The compiled frontend now targets React Router 8.3.0 (from 7.18.2), and Reflex requires Node 22.22.0 or newer as a result. Apps on the default generated setup need no `rxconfig.py` or app code changes. One change is required if you wrote a custom component against `react-router-dom`: that package no longer exists upstream and is no longer installed, so `library = "react-router-dom"` must become `react-router` (or `react-router/dom` for `RouterProvider`/`HydratedRouter`). ([#6854](https://github.com/reflex-dev/reflex/issues/6854))
- A `RegistrationContext` can only be associated with a single `App` instance, so creating a second bare `rx.App()` in one process now raises `ReflexRuntimeError` (0.9.8 allowed it); use a fresh `RegistrationContext` (e.g. `RegistrationContext.fork()`) to create multiple apps. ([#6382](https://github.com/reflex-dev/reflex/issues/6382))

### Deprecations

- `reflex.components.dynamic.bundled_libraries` and `DEFAULT_BUNDLED_LIBRARIES` are deprecated (removal in 1.0) but keep working, resolving against the active `RegistrationContext`. Use `RegistrationContext.ensure_context().bundled_libraries` to read the list, or `bundle_library()` / `reset_bundled_libraries()` to modify it. ([#6967](https://github.com/reflex-dev/reflex/issues/6967))
- `reflex.page.DECORATED_PAGES` is deprecated (removal in 1.0) but keeps working, resolving to a mapping of the app name to the active `RegistrationContext`'s page registrations. Use `RegistrationContext.ensure_context().decorated_pages` instead. ([#6985](https://github.com/reflex-dev/reflex/issues/6985))

### Features

- The current `App`, the loaded `Config`, `@rx.page` registrations, and the bundled-library registry are now scoped to the active `RegistrationContext` instead of module-level globals, so multiple apps (and test harnesses) can coexist in one process without leaking registrations into each other. ([#6382](https://github.com/reflex-dev/reflex/issues/6382))
- Report state deltas the frontend cannot process back to the backend via a new `client_error` socket event, logging an actionable error in the terminal instead of failing silently. A frontend/backend state mismatch is fatal for the session: further events stop until the page is reloaded after the frontend is rebuilt or `api_url` is corrected. ([#6827](https://github.com/reflex-dev/reflex/issues/6827))
- Framework logging now flows through standard python `logging` with per-module loggers (`reflex_base.utils.log`, re-exported as `reflex.utils.log`), bootstrapped on `import reflex`. Rich colored output is preserved, and `REFLEX_LOG_JSON` emits machine-readable JSON-lines records. `--loglevel critical` no longer prints the system-info banner. ([#6863](https://github.com/reflex-dev/reflex/issues/6863))
- The reflex CLI accepts `--json` (equivalent to `REFLEX_LOG_JSON`) to emit machine-readable JSON-lines logs. ([#6865](https://github.com/reflex-dev/reflex/issues/6865))
- `reflex deploy` accepts `--min-instances` and `--max-instances` to set the autoscaling bounds of an app deployed to Google Cloud. Omitted bounds are left unchanged. ([#6884](https://github.com/reflex-dev/reflex/issues/6884))
- `reflex deploy` gains `--gcp-connection`, to pick which of your organization's connected GCP accounts an app deploys through; `--full-deploy`, to serve the frontend from the provider's own container instead of Reflex's CDN; and `--strategy`, which was previously only settable in the config file. ([#6908](https://github.com/reflex-dev/reflex/issues/6908))
- Compiled components are now named for React DevTools: memoized components take a `displayName` from the Python class or `@rx.memo` function they came from instead of showing as `Anonymous`, generated contexts are named (`StateContext(reflex___state____state.my_state).Provider` rather than an unlabelled `Context.Provider`), pages are labelled with their route (`Component(blog/[slug])`), and client-only (`NoSSRComponent`) wrappers render as `ClientSide(<Tag>)`. ([#6945](https://github.com/reflex-dev/reflex/issues/6945))

### Bug Fixes

- Stale `on_load` work no longer blocks or outlives a page navigation: a newer navigation for the same client now cancels the previous page's unfinished `on_load` event chain, including `on_load` handlers that are background tasks (`@rx.event(background=True)`), which 0.9.8 let run to completion. Background tasks started from other events are unaffected. ([#6593](https://github.com/reflex-dev/reflex/issues/6593))
- A `[[...splat]]` catchall route no longer matches paths that merely share its prefix — `posts/[[...splat]]` matched `/postsomething` as well as `/posts` and its descendants, so the wrong page's `on_load` events could fire. ([#6790](https://github.com/reflex-dev/reflex/issues/6790))
- Ensure state manager instances use isolated internal locks instead of sharing one lock across instances. ([#6830](https://github.com/reflex-dev/reflex/issues/6830))
- Qualify `dict` annotations on `BaseState` that were shadowed by `BaseState.dict`, so type checkers resolve them to the builtin. ([#6846](https://github.com/reflex-dev/reflex/issues/6846))
- `reflex run` now pre-enables the `development` export condition for the dev server via `NODE_OPTIONS`/`BUN_OPTIONS`, fixing the dev server exiting with `restartWithMergedOptions() was called, but the process has already been restarted` on installs without node, where react-router 8's CLI re-executes itself to set the condition. ([#6857](https://github.com/reflex-dev/reflex/issues/6857))
- An `AppHarnessProd` no longer leaks `REFLEX_ENV_MODE=prod` to dev `AppHarness` instances created later in the same process, which made them compile with route prerendering enabled and drop events dispatched during hydration recovery. ([#6857](https://github.com/reflex-dev/reflex/issues/6857))
- Cache event handler annotations before runtime state-class patches can shadow builtin names on Python 3.14. ([#6890](https://github.com/reflex-dev/reflex/issues/6890))
- `rx.script` head updates now flush synchronously instead of via react-helmet's requestAnimationFrame batching, fixing intermittently missing script tags after hydration (flaky "scripts not loaded" failures). ([#6905](https://github.com/reflex-dev/reflex/issues/6905))
- Fixed a race where a finishing background task could silently discard state updates made by a concurrently running event handler before they reached the frontend, leaving the UI stale until the next write. Background handlers that never enter `async with self` still emit their delta, now computed under the state lock. ([#6920](https://github.com/reflex-dev/reflex/issues/6920))
- `AppHarness` starts the frontend dev server with the `development` export condition enabled, fixing "Frontend did not start" on node-less (bun-only) installs where react-router's dev CLI restart guard trips. ([#6931](https://github.com/reflex-dev/reflex/issues/6931))
- Adding a page no longer raises a spurious `RouteValueError` when a static segment lines up with another route's dynamic segment (e.g. `/posts/all/[x]` alongside `/posts/[id]`). React Router resolves such siblings in favor of the static one, so only two differently named dynamic segments at the same position conflict. The check was also order-dependent: it only tripped when the bracket-carrying route was added second. ([#6953](https://github.com/reflex-dev/reflex/issues/6953))
- Reduce published wheel and sdist size by removing misplaced generated artifacts. ([#6966](https://github.com/reflex-dev/reflex/issues/6966))
- A `client_error` socket emit with no payload no longer raises an unhandled `TypeError` inside python-socketio's dispatch, which let any connected socket — even one without a valid token — spam asyncio tracebacks into the backend logs past the handler's rate limits. ([#6984](https://github.com/reflex-dev/reflex/issues/6984))
- Console warnings and errors no longer print literal backslash-escaped brackets (e.g. `dict\[str, str]`). The rich-markup escapes were left over from the legacy console helpers, but the logging pipeline renders messages with markup disabled, so bracketed type names now print verbatim. `VarAttributeError` messages drop the same escapes. ([#6989](https://github.com/reflex-dev/reflex/issues/6989))
- `reflex run` no longer hangs forever when a fatal error (e.g. the node minimum-version check on the npm path) exits the frontend worker thread while the backend blocks the main thread; the failure now interrupts the main thread and the CLI exits promptly with the original error. ([#6990](https://github.com/reflex-dev/reflex/issues/6990), [#6994](https://github.com/reflex-dev/reflex/issues/6994))

### Performance

- Remove the per-update `asyncio.create_task` wrapper in `EventNamespace.emit_update`, cutting scheduling overhead roughly in half for every outgoing state update. ([#6734](https://github.com/reflex-dev/reflex/issues/6734))
- Dev mode no longer pays for React's per-element owner-stack capture: navigation clicks in a large app dropped from ~350ms to ~83ms of main-thread CPU (5.6x prod down to ~1.3x). In exchange `React.captureOwnerStack()` returns no owner frames in dev, which affects React DevTools' owner-stack view and custom error overlays built on that API; set `REFLEX_REACT_OWNER_STACKS=1` to restore them. ([#6905](https://github.com/reflex-dev/reflex/issues/6905))
- `@rx.memo` components with props bound to state are now auto-memoized at the call site: the state hooks those props need compile into a generated wrapper component instead of the page module. A state change re-renders that wrapper rather than the whole page, and React's `memo` stops there unless one of the prop values actually changed. ([#6949](https://github.com/reflex-dev/reflex/issues/6949))
- The generated `vite.config.js` now declares a hook filter on the plugin that redirects `react-dom/server` to `react-dom/server.node`, so the bundler no longer calls into it for every import in the module graph — on the Reflex docs site that was ~15,800 calls per build to rewrite a single specifier. ([#6959](https://github.com/reflex-dev/reflex/issues/6959))

### Documentation

- Documented the `provider`, `gcp_connection` and `full_deploy` cloud config settings, including which settings a Google Cloud target ignores and why `full_deploy` is left unset rather than false by default. ([#6908](https://github.com/reflex-dev/reflex/issues/6908))

### Miscellaneous

- The generated `package.json` no longer carries a framework-owned `postcss` override; the pinned `postcss` dev dependency already forces a single resolved copy for every transitive requirer. Projects that already installed 0.9.8 keep an inert `"postcss": "8.5.23"` override in `reflex.lock/package.json`; it matches the dev-dependency pin, so it changes nothing today and can be deleted by hand. ([#6854](https://github.com/reflex-dev/reflex/issues/6854))
- Upgrade the locked dev tooling: `ruff` 0.15.12 -> 0.16.2, `pyright` 1.1.408 -> 1.1.411, `typer` 0.25.1 -> 0.27.1. ([#6893](https://github.com/reflex-dev/reflex/issues/6893))
- The `reflex deploy` command implementation moved out of the `reflex` package into `reflex-hosting-cli`, so cloud code is no longer shipped inside the framework. Flags and behavior are unchanged, and `reflex-hosting-cli` remains a dependency of `reflex`, so `reflex deploy` and `reflex cloud` stay available out of the box. If the package is not installed, these commands now report which package to install instead of failing with a missing-command error. ([#6924](https://github.com/reflex-dev/reflex/issues/6924))


## v0.9.8.post1 (2026-08-18)

### Features

- `reflex deploy` accepts `--min-instances` and `--max-instances` to set the autoscaling bounds of an app deployed to Google Cloud. Omitted bounds are left unchanged. ([#6884](https://github.com/reflex-dev/reflex/issues/6884))
- `reflex deploy` gains `--gcp-connection`, to pick which of your organization's connected GCP accounts an app deploys through; `--full-deploy`, to serve the frontend from the provider's own container instead of Reflex's CDN; and `--strategy`, which was previously only settable in the config file. ([#6908](https://github.com/reflex-dev/reflex/issues/6908))

### Documentation

- Documented the `provider`, `gcp_connection` and `full_deploy` cloud config settings, including which settings a Google Cloud target ignores and why `full_deploy` is left unset rather than false by default. ([#6908](https://github.com/reflex-dev/reflex/issues/6908))


## v0.9.8 (2026-08-04)

### Features

- Added content-hash cache busting to `rx.asset` URLs. ([#6550](https://github.com/reflex-dev/reflex/issues/6550))
- Add a `preview` run mode (`reflex run --env preview`) that hot reloads like `dev` but serves a freshly built, un-minified frontend bundle mounted into the backend instead of running the Vite dev server. Minification, CSS minification, autoprefixer, and sourcemaps are disabled by default for faster rebuilds and readable output (each overridable via `VITE_MINIFY`, `REFLEX_NO_AUTOPREFIXER`, and `VITE_SOURCEMAP`). ([#6663](https://github.com/reflex-dev/reflex/issues/6663))
- Support using mutable state proxies as async context managers. ([#6689](https://github.com/reflex-dev/reflex/issues/6689))
- Run plugins' staged `register_route` hooks once per app before page evaluation so plugins can contribute pages atomically, and invalidate the cached route resolver when a page is added after it was first built. ([#6728](https://github.com/reflex-dev/reflex/issues/6728))
- `reflex deploy` now accepts `--provider` (deploy to Reflex Cloud or a GCP account connected to your organization) and `--description` (record an optional changelog note on the deployment, shown in `reflex cloud apps history`).

### Bug Fixes

- Fix `reflex component build` crashing with `AttributeError` on Python 3.10 and 3.11 by delegating recursive stub generation to the Python 3.10-compatible `PyiGenerator` scanner. ([#6760](https://github.com/reflex-dev/reflex/issues/6760))
- Fixed `reflex rename` corrupting or failing on source files on non-UTF-8 platform locales while preserving declared Python source encodings and line endings. ([#6761](https://github.com/reflex-dev/reflex/issues/6761))
- Fixed nested/subfolder stylesheets failing to load on Windows because the generated CSS `@import` used backslash path separators (which CSS treats as escape sequences); the import URL is now always POSIX-normalized. ([#6762](https://github.com/reflex-dev/reflex/issues/6762))
- Process persisted package.json files before mirroring them into the web directory. ([#6765](https://github.com/reflex-dev/reflex/issues/6765))
- Fix production frontend hydration on Windows when the system MIME registry maps JavaScript files to `text/plain`. ([#6831](https://github.com/reflex-dev/reflex/issues/6831))
- Fixed `reflex run` failing with `error: lockfile had changes, but lockfile is frozen` after upgrading to a Reflex version that adds a `package.json` override. Overrides are now applied after the lockfile saved in `reflex.lock/` has been installed, so it is no longer treated as out of date. ([#6844](https://github.com/reflex-dev/reflex/issues/6844))

### Miscellaneous

- Update dev pin Pillow==12.3.0 to avoid various CVE reports ([#6836](https://github.com/reflex-dev/reflex/issues/6836))
- Update locked `aiohttp==3.14.3` and `cryptography==50.0.0`, clearing CVE-2026-59881, CVE-2026-69243, CVE-2026-69244 and CVE-2026-69247. Both are transitive development dependencies of the docs app and are not installed with Reflex. ([#6837](https://github.com/reflex-dev/reflex/issues/6837))


## v0.9.7 (2026-07-15)

### Features

- Added `default_color_mode` to `rx.Config` (`"system"`, `"light"`, or `"dark"`, also settable via `REFLEX_DEFAULT_COLOR_MODE`), so apps can set the initial color mode — and use the built-in color mode switcher and `rx.color_mode_cond` — without pulling in the large Radix themes CSS. The value drives both the compiled `ThemeProvider` default and the pre-hydration preload script, so there is no flash of the wrong theme on first paint. An explicit `rx.theme(appearance=...)` still takes precedence. ([#6716](https://github.com/reflex-dev/reflex/issues/6716))
- `@rx.memo` components now compile with a configurable JS wrapper: React's `memo` remains the default, `wrapper=` swaps in a custom function `Var` whose imports ride along into the generated module, and `wrapper=None` emits the bare function component. ([#6730](https://github.com/reflex-dev/reflex/issues/6730))
- The new `frozen_lockfile` config option is now honored during frontend package installation: when enabled (the default), bun's initial install runs with `--frozen-lockfile` so a lockfile out of sync with `package.json` fails fast. Set `frozen_lockfile=False` to let the lockfile update in place instead. npm has no equivalent install flag today, so the option is a no-op there. ([#6763](https://github.com/reflex-dev/reflex/issues/6763))

### Bug Fixes

- Fix stateful pages being evaluated twice in one process (forked prod workers and same-process export+serve), which created duplicate `ComponentState` classes and broke frontend hydration (`TypeError: d is not a function`). ([#6710](https://github.com/reflex-dev/reflex/issues/6710))
- Reset the disk state manager write queue task after close. ([#6715](https://github.com/reflex-dev/reflex/issues/6715))
- Close the `RedisTokenManager` redis client and cancel its pub/sub background tasks on app shutdown, fixing leaked redis connections (`ResourceWarning: unclosed Connection`) when the server stops. ([#6724](https://github.com/reflex-dev/reflex/issues/6724))
- Event handlers and computed vars inherited from a state mixin now preserve the source function's custom attributes and keyword-only defaults. ([#6725](https://github.com/reflex-dev/reflex/issues/6725))

### Performance

- Run anonymous telemetry collection and delivery on a dedicated single-worker background thread instead of inline on the asyncio event loop. The blocking syscalls, subprocess calls and synchronous HTTP request used to gather and post an event no longer stall the event loop — notably when reporting backend errors at a high rate. Delivery is best-effort and any failure is suppressed, so telemetry can never affect the running app. ([#6626](https://github.com/reflex-dev/reflex/issues/6626))
- Event chaining (`yield OtherState.handler(rows)`) no longer deep-copies payload values that are not attached to any state: only state-bound `MutableProxy` subtrees are copied, making proxy-free payloads ~5x faster to chain. ([#6739](https://github.com/reflex-dev/reflex/issues/6739))
- `Var.to()` and `Var.guess_type()` resolve their target Var subclass through cached registry lookups instead of scanning the full registry with `safe_issubclass` on every call. ([#6742](https://github.com/reflex-dev/reflex/issues/6742))


## v0.9.6 (2026-06-25)

### Features

- Auto-memoized (`rx.memo`) components now compile to `.web/app_components/` output paths that mirror their defining Python source module (using the real package name, including framework packages) instead of being bundled into a single shared `components.jsx`. The compiler's auto-memo registry is scoped per source module, so identical-rendering subtrees in different modules each emit their own output instead of one silently overwriting another, hot-reloads of a module refresh the correct output, and stale memo files are cleaned up when their source changes. Memos whose module can't be mirrored (`__main__`, unsafe names) fall back to one file per memo at `.web/utils/components/<name>.jsx`. Each mirrored memo's generated export name also carries a stable per-module suffix, so two memos that share a name in different modules compile to distinct symbols and can be used together on one page without colliding. ([#6457](https://github.com/reflex-dev/reflex/issues/6457))
- `rx._x.hybrid_property` now works on dataclasses, pydantic models and SQLAlchemy models, not just `State` classes. Accessing the property through an object var on the frontend (e.g. `State.info.a_b`) renders it as a var, using the same code you already use on the backend. ([#6617](https://github.com/reflex-dev/reflex/issues/6617))
- `reflex init` now writes a Reflex-managed section into `AGENTS.md` (fetched from the canonical source and delimited by markers that preserve surrounding user content), and bridges it for Claude Code by creating a `CLAUDE.md` importing `@AGENTS.md` — or, if a `CLAUDE.md` exists without the import, managing the section there directly. ([#6620](https://github.com/reflex-dev/reflex/issues/6620))
- `rx._x.hybrid_property` now raises a clear error when its frontend logic reads a backend (underscore-prefixed) state var, instead of silently baking the var's server-side default into the frontend. Reference a regular var, or provide a separate frontend implementation with `@<name>.var`. ([#6621](https://github.com/reflex-dev/reflex/issues/6621))

### Bug Fixes

- Sync `reflex.lock/package.json` to `.web/package.json` before installing packages to ensure lock file and package.json are aligned. ([#6658](https://github.com/reflex-dev/reflex/issues/6658))
- Avoid re-entering config loading when a `State` subclass is defined in `rxconfig.py`. ([#6662](https://github.com/reflex-dev/reflex/issues/6662))
- Raise minimum dependency versions to pull in security fixes: `starlette>=1.3.1` (Host-header path poisoning, `request.form()` DoS, and UNC-path SSRF), `python-multipart>=0.0.32` (quadratic-time querystring DoS, unbounded header field size, and negative `Content-Length` buffering in `parse_form`), and `granian>=2.7.4` (WSGI and WebSocket header-panic DoS). ([#6665](https://github.com/reflex-dev/reflex/issues/6665))
- Fixed `modify_state` to rebind `EventContext.token` to the token being modified, so delta resolution and computed vars inside shared-state fan-out tasks observe the correct client token rather than the triggering event's inherited context. ([#6673](https://github.com/reflex-dev/reflex/issues/6673))


## v0.9.5.post2 (2026-06-10)

### Bug Fixes

- Allow access to State from `app_wrap` components ([#6651](https://github.com/reflex-dev/reflex/issues/6651))

## v0.9.5.post1 (2026-06-10)

### Bug Fixes

- Bumped minimum `reflex-components-core` dependency to 0.9.5 for compatibility.

## v0.9.5 (2026-06-10)

### Features

- `rx.form` `on_submit` handlers can now annotate their form-data parameter with a `TypedDict` (including `typing_extensions.NotRequired` fields). The submitted mapping is accepted by the event-argument type checker, and at component build time the form statically validates that its controls supply every required `TypedDict` field, raising `EventHandlerValueError` — with the missing and present field names — when a required field has no control with a matching static `name`/`id`. Validation is skipped when the form sets an `id` (controls may be associated externally via the HTML `form` attribute) or when any control identifier is a dynamic `Var`. ([#6301](https://github.com/reflex-dev/reflex/issues/6301))
- Event handlers attached to JSX literals built outside a component's render scope — such as an `ErrorBoundary`'s `onError` — can now dispatch events. `addEvents` is reached through a module-level import that `EventLoopProvider` populates on each render, so dispatch no longer depends on a `useContext` hook being hoisted into the calling scope. The state and event-loop providers, previously hard-coded in the layout template, are now injected around the app root by the compiler from the `app_wraps` declared on the `Var`s that use them. ([#6447](https://github.com/reflex-dev/reflex/issues/6447))
- Added `App.hydrate_fallback`, a component rendered during the page's hydration window (React Router's `HydrateFallback`) instead of a blank white page. It can also be configured without code through the `hydrate_fallback` config — a dotted import path to a no-arg callable returning a component, settable via the `REFLEX_HYDRATE_FALLBACK` environment variable — with the `App` argument taking precedence. Note that the fallback only covers the hydration window after the JS bundle has loaded, not the initial bundle download. ([#6630](https://github.com/reflex-dev/reflex/issues/6630))
- Added the `REFLEX_HOT_RELOAD_OVERRIDE_PATHS` environment variable, a colon-separated list of paths that, when set, fully replaces the paths watched for hot reload in dev mode — taking precedence over the config-derived defaults as well as `REFLEX_HOT_RELOAD_INCLUDE_PATHS` and `REFLEX_HOT_RELOAD_EXCLUDE_PATHS`. ([#6639](https://github.com/reflex-dev/reflex/issues/6639))

### Bug Fixes

- Anonymous telemetry now reports the installation and project identifiers as UUID strings rather than 128-bit integers. PostHog coerced the large integers to floats, discarding all but ~16 significant digits and risking distinct installs or apps being correlated as one. Each identifier is re-encoded to the same value (a UUID carries the same 128 bits), and a one-time PostHog `$create_alias` links an installation's pre-existing history to its new identifier so continuity is preserved. ([#6611](https://github.com/reflex-dev/reflex/issues/6611))
- `scripts/make_pyi.py` is now a proper CLI for maintaining `pyi_hashes.json`: `--force` regenerates every default target (ignoring the incremental markers), explicit targets are merged into the registry instead of pruning it, and an unreachable last-run commit (after a branch switch or rebase) triggers a full regeneration. A new `--check` mode, wired into the pre-commit CI job, fails when a `pyi_hashes.json` entry no longer has a matching `.py` source. ([#6614](https://github.com/reflex-dev/reflex/issues/6614))
- `State.get_var_value()` no longer silently returns a wrong value when passed a Var operation — an arithmetic/concatenation expression such as `State.a + State.b`, or an indexed/item access such as `State.items[0]`. Previously it resolved the state and field of the operation's *first* operand and returned that field's value instead of the operation's result. It now raises `UnretrievableVarValueError`, consistent with how it already handled vars not associated with any state. Plain field and computed-var references continue to resolve as before. ([#6633](https://github.com/reflex-dev/reflex/issues/6633))

### Performance

- Speed up reading mutable state vars (lists, dicts, dataclasses) through `MutableProxy`. The per-element check that detects `dataclasses.asdict`/`astuple` recursion now reads `frame.f_code.co_filename` directly instead of calling `inspect.getfile()`, cutting proxy read overhead by roughly 3-4x on large containers without changing behavior. ([#6600](https://github.com/reflex-dev/reflex/issues/6600))

### Miscellaneous

- Report the versions of the first-party Reflex subpackages shipped with Reflex (`reflex-base`, the `reflex-components-*` family and `reflex-hosting-cli`) in anonymous telemetry via a new `reflex_package_version` field. The set is derived from Reflex's own declared dependencies, so unrelated third-party `reflex-*` packages are never reported. Now that Reflex is split across many independently-versioned packages, the single `reflex_version` field no longer reflects the full install. ([#6610](https://github.com/reflex-dev/reflex/issues/6610))


## v0.9.4 (2026-06-03)

### Deprecations

- `rx._x.memo` is deprecated in favor of `rx.memo`. The old name remains a working alias for now; update imports to use `rx.memo` directly. ([#6517](https://github.com/reflex-dev/reflex/issues/6517))
- `@rx.memo` now expects each parameter to be annotated as `rx.Var[...]` (or `rx.RestProp`/`rx.EventHandler`) and the function to declare an `rx.Component` or `rx.Var[...]` return type. Memos that still use bare Python types (e.g. `name: str`) or omit the return annotation keep working — the values are coerced to `rx.Var[...]`/`rx.Component` and a deprecation warning points at the parameters and return type that need explicit annotations — but this fallback will be removed in 1.0. ([#6598](https://github.com/reflex-dev/reflex/issues/6598))

### Features

- Added `rx._x.hybrid_property`, a property decorator usable on State classes that works like a normal Python property for backend access while also rendering on the frontend at class level. Use the same method for both, or register a separate frontend implementation with `@<name>.var`. ([#3806](https://github.com/reflex-dev/reflex/issues/3806))
- Promoted the component memo system to a first-class `rx.memo` API. Memo-decorated components now accept `rx.EventHandler` parameters and carry annotated return types so they type-check correctly at call sites. ([#6517](https://github.com/reflex-dev/reflex/issues/6517))
- Added `rx.EMPTY_VAR_COMPONENT`, an empty-component `rx.Var[rx.Component]` sentinel for use as a default on `@rx.memo` `children` slots (and any `rx.Var[rx.Component]` prop) — the component counterpart to `rx.EMPTY_VAR_STR` and `rx.EMPTY_VAR_INT`. ([#6598](https://github.com/reflex-dev/reflex/issues/6598))
- `@rx.memo` now evaluates the decorated function body lazily — on first use (component instantiation) or at compile time — instead of at import time. This speeds up startup and lets a memo reference modules that aren't fully imported yet, sidestepping circular-import errors during decoration. Body-dependent errors (e.g. a var-returning memo that uses hooks or non-bundled imports) now surface when the memo is first used or compiled rather than at import. ([#6598](https://github.com/reflex-dev/reflex/issues/6598))

### Miscellaneous

- Introduced towncrier-based changelog management. Each PR that changes package source now adds a fragment under the affected package's `news/` directory; fragments are assembled into `CHANGELOG.md` at release time. See CONTRIBUTING.md for the full workflow. ([#6350](https://github.com/reflex-dev/reflex/issues/6350))
- Removed the "choose templates" option from `reflex init`. The interactive prompt now offers only a blank app or the AI builder, and no longer opens the open-source templates page. ([#6592](https://github.com/reflex-dev/reflex/issues/6592))
