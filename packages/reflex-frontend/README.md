# reflex-frontend

The javascript a Reflex app runs on: state sync over the websocket, the event
loop, client state, the python-semantics helpers compiled code calls, and the
Vite plugins of the build.

Compiled code imports the runtime from `utils/state.js`, which re-exports two
modules. `utils/runtime.js` holds what every app needs: the helpers, events,
and the events the browser applies itself. `utils/transport.js` holds the
connection to the backend (the socket, hydration, deltas, synced browser
storage, uploads, cookies). Only an app with state calls into the transport:
the context module of an app compiled with `rx.App(enable_state=False)` runs
the local event loop of `utils/local_event_loop.js` instead, so its build leaves
the transport and socket.io out. `utils/state.js` does not re-export that
module, so the build of an app with state leaves the local event loop out.

## How it reaches an app

This package is not published to npm. When the `reflex-base` wheel is built, its
build hook (`packages/reflex-base/hatch_build.py`) embeds `src/` as
`reflex_base/.templates/web`. `reflex init` copies that into the project's `.web`
directory, where Vite bundles it with the compiled pages.
Compiled code imports it through the `$/` alias, which names `.web`:
`$/utils/state` is `src/utils/state.js`.

In a checkout of the repository there is no embedded copy: reflex-base reads
`src/` in place, so the next `reflex init` copies an edit without a rebuild.

Everything in `src/` ships to every app, including the build tooling an app
runs (`compress-static.js`, the PostCSS config, the Vite plugins). Tests,
fixtures and this package's own lint and type-check setup stay outside it.

A change under `src/` is a change to reflex-base: its news fragment goes in
`packages/reflex-base/news/`.

## Working on it

```
npm ci            # install
npm run check     # lint, type-check and test: what CI runs
npm run lint      # biome, configured in lint.biome.jsonc
npm run typecheck # tsc over the JSDoc, nothing emitted
npm test          # vitest + jsdom
npm run build     # pack the tarball a release would publish
```

`$/env.json` is compiled per app, so tests read `tests/fixtures/env.json` in its
place.

The source is javascript with JSDoc types. `tsc` checks it in place (`checkJs`),
so there is still no compile step between this directory and an app.

## State that is not in the function signatures

Several of the bugs found in this code came from state a function reads or writes
without it appearing in its arguments. What there is, and where it is pinned:

- **Module-level state in `utils/transport.js`**: the event queue, the session
  token, the id of the page load (sent on every connect, so the backend tells
  a reconnect from a reload), the socket warmed up before React mounts, the
  record of sent localStorage values, and the flag that limits the dev warning
  about a cross-site session cookie to one per page load. Every mounted event
  loop and every drain shares them. `utils/web_storage.js` keeps the in-memory
  stand-ins used when the browser denies the page localStorage or
  sessionStorage, for both modules.
  A test that needs a clean copy reloads the module (`vi.resetModules()`, as
  `tests/state_connection.test.js` does). Code that awaits must not assume the
  queue or the socket is as it left them.
- **Work done on import**: `utils/runtime.js` publishes the client state store
  on `refs`, when there is a `document`. `utils/transport.js` does nothing on
  import: the vite config tells the build so, which is what lets an app without
  state drop it although `utils/state.js` re-exports it. The context module of
  an app with state starts the socket transport (`warmUpTransport`), when
  there is a `window`. A production build evaluates every module in node to
  prerender pages, so anything added here has to load without either.
  `tests/public_api.test.js` imports each module in node to keep it that way.
- **Script scope**: event code sent by the backend (`rx.call_script`, event
  callbacks) runs through `runScript` in `utils/transport.js`, which compiles
  it with the Function constructor and passes in every export of
  `utils/state.js`, the late-bound `addEvents`, the `socket`, `navigate` and
  `params` of the event being applied, and the session `token`. A direct
  `eval` would see every module local, but it stops the minifier from mangling
  the chunk that holds it. So a script sees those names and the globals, and
  nothing else. Renaming an export changes what compiled callbacks can call.
  In an app without state, `runLocalScript` in `utils/local_event_loop.js`
  passes the exports of `utils/runtime.js` instead, with `addEvents`,
  `navigate` and `params`: the exports of `utils/state.js` would keep the
  transport in the bundle.
- **Globals the runtime reads**: hooks other code installs on `window`
  (`__reflex_otel`, `__reflex`, `__reflex_load`) and the per-app `$/env.json`.
  Each is declared in `types/globals.d.ts`; reading one that is not fails the
  type check.
- **Globals the runtime publishes**: `utils/runtime.js` sets `globalThis.refs`
  on import, so code written against 0.10 that reads `refs[...]` without
  importing it keeps working. TypeScript takes that assignment as declaring a
  global, so the type check accepts a bare `refs` in any module here. The
  linter is what rejects one that was not imported (`noUndeclaredVariables`).
- **Component refs**: `useRegisteredRef` creates a ref per instance.
  `getRegisteredRef` caches a read-only handle per id for the life of the module.
  Its `current` getter reads the existing registry each time.
- **Exported names**: compiled pages and separately published component
  packages import them by name. `tests/public_api.test.js` lists them, so a
  rename or removal is a visible edit.
- **Timers keyed by name**: `debounce` and `throttle` keep one timer per event
  name and delay, shared by every component that fires that event.

## Dependencies

`dependencies` pins what the modules under `src/utils` and `src/app` import, at
the versions Reflex installs into an app (`PackageJson.DEPENDENCIES` in
`reflex_base/constants/installer.py`). A python unit test fails when the two
drift, so bump them together.

A few modules import packages that are not declared here yet.
`utils/helpers/dataeditor.js` (`@glideapps/glide-data-grid`) and
`vite-plugin-react-compiler.js` (babel) belong to an optional component or
plugin, which installs the package. `app/routes.js` imports `@react-router/dev`
and `@react-router/fs-routes`, which every app installs as dev dependencies.

## Before this can be published

- A name. `reflex-frontend` is a placeholder and the package is `private`.
- Imports of `$/...` and of the per-app `$/env.json` only resolve inside an app's
  `.web`; a published package needs relative imports and the app's settings
  passed in.
- npm leaves `src/.gitignore` out of the tarball, and `.web` needs it.
