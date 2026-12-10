# Review of the 0.12 upgrade guide (PR #8125 @ 045a5d74f) against 0.12.0a1

Every claim below was checked against the published 0.12.0a1 packages, and against 0.11.0 where the guide contrasts the two.
Probes, apps and rerun commands are in [`guide/NOTES.md`](guide/NOTES.md). Items marked *pending* wait on the
pre-release test clusters still running. Their results will be folded in here.

## Needs a fix (inaccurate)

1. **Script scope is not limited to `frontend_lazy_bundled_libraries`** ("Other changes", #7870). The guide says that
   *with `frontend_lazy_bundled_libraries` on*, scripts see only the `utils/state.js` exports plus
   `addEvents`/`socket`/`navigate`/`params`/`token`. In 0.12.0a1 `runScript` always compiles scripts with
   `new Function(...)`. On 0.11.0 they always ran through a direct `eval`. So every app's `rx.call_script` /
   `rx.call_function` code and every callback loses the module's non-exported names, whatever the flag. The changelog line
   has the same misleading qualifier ("Shrink the shared JavaScript chunk … when `frontend_lazy_bundled_libraries` is
   on"). Suggested wording: "Scripts passed to `rx.call_script` and `rx.call_function`, and event callbacks, see …
   Names the module does not export, such as its own imports, are no longer in scope." Keep the flag only for the
   chunk-size note. The streams cluster measured what this costs (`streams/results/t4_scope_diff.txt`). 76 names that
   0.11.0 scripts could reach now throw `ReferenceError`, including `env` (so `getBackendURL(env.EVENT)`), `Cookies`,
   `io`, `uploadFiles`, `eventLoop`, `event_queue` and the React hooks (`useEffect` …). `event` now resolves to
   `window.event` instead of the dispatching event, so `event.name` is `undefined` with no error. Listing the common
   ones, with "use `window.…` or pass values in" as the fix, would save users a debugging session.
2. **Broken link**: `#plotly-js-4-compatibility` does not resolve. The docs slugger keeps punctuation (lower-case, spaces
   to `-`), so the heading "Plotly.js 4 compatibility" is `#plotly.js-4-compatibility`.
3. **`uv add httpx sniffio`**: `sniffio` is unneeded. httpx 0.29.0 works without it, and neither the 0.11.0 nor the
   0.12.0a1 install has it. What 0.11.0 did bring in through `httpx`, and 0.12.0a1 no longer installs, is **`certifi`**
   and **`httpcore`**. An app that imports `certifi` (common for `ssl.create_default_context(cafile=certifi.where())`
   with aiohttp/websockets) fails the same way. Suggest `uv add httpx` and a sentence on `certifi`/`httpcore`.
4. **`BaseVarShadowsInheritedVarError` version**: the guide (and the reflex-base changelog) say it is deprecated in 0.12.
   The runtime warning says "has been deprecated in version 0.11.0" (`reflex_base/utils/exceptions.py:390`, added after
   0.11.0 by #7381; #8108 renamed the 0.12-cycle versions but missed this one). This is a code fix, not a guide fix.

5. **"Tabs that were open during the upgrade … lose their state once"** (Sessions, line 21). Such a tab loses it twice.
   Its old JavaScript stores the new token under the old key and never makes the cookie exchange, so whatever the user
   does in it after the upgrade is lost again at the next reload (sessions and upgrade clusters, both with Redis and
   disk state). Suggested wording: "Tabs that were open during the upgrade get a new client token and lose their state.
   Reload them: until then they have no session cookie, and anything done in them is lost at the next reload."
6. **"a webhook that calls `app.modify_state` … raises `SessionAuthorizationError`"** (Sessions, line 22) is not true
   for every webhook. The sessions verifier found that `app.modify_state` called from a plain `threading.Thread`,
   `loop.run_in_executor`, or `loop.call_soon_threadsafe` from another thread runs as `SessionToken.SYSTEM` without a
   word, because code with no request or event context falls back to the processor's root context, which is SYSTEM
   (`reflex/app.py:1218-1242`, `event_processor.py:365`). `asyncio.create_task`, `asyncio.to_thread` and a
   `copy_context()` thread keep the request's session and do raise. 0.11.0 had no enforcement, so this is not a safety
   regression, but the guide's sentence is wrong for thread hops. **Maintainer decision first:** either document that
   code outside any request or event (lifespan tasks, plain threads, executors) runs as SYSTEM, or give such code an
   anonymous session and keep SYSTEM for lifespan tasks only. The guide wording follows from that choice.

## Missing (should be added)

Ordered by how likely each is to break a real deployment.

1. **HTTPS is now required for state to survive a reload in production.** Verified: `reflex run --env prod` reached at
   `http://<non-loopback IP>:<port>` gets a `200` from `/_reflex/session`, but the browser drops the `Secure` cookie.
   A counter at 3 is **0 after reload**, and **every `rx.upload` returns 403** (only a console line
   `Upload error: HTTP error! status: 403`). On 0.11.0 the same setup keeps the counter at 3 and the upload succeeds.
   The sessions guide mentions it under "Origins, cookies, and embedding". The upgrade guide's "Before you deploy" list
   should too, because intranet tools, docker-compose on a LAN and VM test boxes commonly run plain HTTP. Nothing at
   startup or in the browser says the cookie was refused. That gap is a campaign finding of its own. A startup warning
   keyed on `api_url` would not work: most deployments leave `api_url` at `http://localhost:…` and the frontend rewrites
   the host. The fix needs to be a per-request decision in the server (see FINDINGS).
2. **Apps on one host need distinct `app_name`s.** Cookies ignore ports, so two copies of one app (staging and prod, or
   two dev checkouts) on one host share a cookie, and the sessions cluster saw them **reset each other's state on every
   reload** (0.11.0: both keep their state). Two different apps are fine. The same cookie mechanics mean a **dev** app
   opened from another machine by LAN IP with the default `api_url` silently loses state on every reload, because
   Chromium rejects the `__Host-` cookie. Setting `api_url` to the LAN address fixes it. The sessions guide says both;
   the upgrade guide says neither.
3. **Sessions end after `session_token_max_age` (7 days), even when renewed.** The cookie is renewed every
   `session_token_refresh_interval` (half the TTL by default), but `refresh()` caps `expires_at` at
   `created_at + max_age` (`reflex_base/session.py:428`). With the defaults, an open tab's session ends 7 days after
   it was first issued, and its state resets in place with no notice (sessions cluster, `max_age=60`). Kiosks and wall
   dashboards should raise `session_token_max_age`; one sentence in the guide covers it.
4. **`REFLEX_*` set by the app module no longer reach the config** (#7144). Verified in dev and prod: an app whose module
   calls `load_dotenv()` to set `REFLEX_DB_URL` and `REFLEX_REDIS_URL` has both in `os.environ` (CLI process and backend
   worker), but `get_config()` returns `None` for both. `rx.session()` then raises `ValueError: No database url
   configured`, and state silently falls back to the disk manager instead of Redis, which in a multi-worker or
   multi-replica deployment means workers stop sharing state. Nothing warns. On 0.11.0 the same app gets both values,
   uses the `.env` database and runs on Redis. The fix the changelog names works on 0.12.0a1: `env_file=".env"` in
   `rx.Config` (with `python-dotenv` installed) restores both values. This is silent, so it belongs in the guide's
   "Before you deploy" list rather than only the changelog. Rerun: `guide/NOTES.md`, row "`load_dotenv()` in the app module".
5. **Backend vars in comparisons and truth tests now raise `BackendVarFormatError`** (#7908): `rx.cond(State._secret == "x", …)`
   used to compile to a constant branch and now raises, as does a backend var used as a child, a typed prop or a handler
   argument. The guide lists only the `on_load` case. Masen confirmed the change is intentional and belongs in the guide.
6. **In-place operators outside the lock now raise** (#7713): `self.items += [...]` in a background task outside
   `async with self` used to mutate silently and now raises `ImmutableStateError`. It fits the background-task section.
7. **Frontend Var semantics now follow Python**, which can change what a page shows: `%` takes the divisor's sign
   (#7638), list ordering compares item by item (#7656), `title()`/`capitalize()` (#8041, #8071), string methods on a
   `None` optional string act on `""` (#7902), and `data-*`/`aria-*` names keep underscores instead of camel-casing
   (#8056, which affects CSS selectors written against `data-urlCode`).
8. **`rx.data_table` follows the theme** (gridjs #8098): `style`, `class_name` and sizing now land on a wrapper div,
   and CSS overriding `td.gridjs-td` needs a more specific selector.
9. **Typing**: a fully applied handler call is now `EventSpec`, not `EventCallback[()]` (#7992). Code annotated the old
    way fails type-checking. One line is enough.
10. **`@rx.dynamic` replacement**: the warning names none and neither does the guide. If there is a recommended pattern,
    say it. If not, say "no replacement; the decorator still works until 1.0".
11. Minor: `constants.Page404.IMAGE` was removed and `DefaultPage.IMAGE` is now empty (#8006). The `SessionToken.SYSTEM`
    sample needs `import reflex as rx`. The sessions guide says lifespan tasks already run as `SYSTEM`; saying so here
    saves readers from patching code that does not need it. In the `initial_value` section, a second example helps:
    a getter that indexes another var declared `initial_value=[]` (`self.posts[0]`) now fails the compile with
    `IndexError`, although `[]` has the right type (upgrade cluster).
12. **The client token moved in sessionStorage**: it is now under `reflex:<websocket URL>:token`, not `token`. Custom
    JavaScript and end-to-end tests that read `sessionStorage.token` get `null` with no error (upgrade cluster; the
    reflex-base changelog mentions the per-backend keys, the guide does not).
13. **Apps initialized before 0.12 keep their old `alembic/env.py`**, so the #7958 `makemigrations` fix does not reach
    them: an Enum default still fails with `CompileError: No literal value renderer is available for literal value
    "<Status.B: 'b'>" with datatype NULL`, and `reflex db init` refuses to regenerate the file ("Database is already
    initialized"). Copying the 0.12 template over `alembic/env.py` fixes it. The guide should say so, unless the stock
    0.11 `env.py` is meant to be replaced automatically; then it is a code bug (upgrade cluster,
    `upgrade/evidence/mig_prev_then_new.txt`).
14. **UploadPlugin details** (forms_upload cluster): once an app no longer uses `rx.upload`, the next compile stops
    serving `/_upload` (404, and the browser shows `Upload failed. The server rejected the upload (404)`). 0.11.0 kept
    serving it. An `rx.upload` that appears only in `extra_app_wraps` is not detected by a backend-only start from a fresh
    copy (same on 0.11.0); such an app adds `rx.plugins.UploadPlugin()` to `plugins`.

## Verified accurate

- `app.modify_state` from an `api_transformer` route, and a broadcast from another tab's handler, both raise
  `SessionAuthorizationError: The session does not authorize this client token.`; with `SessionToken.SYSTEM` both work.
  `from reflex_base.session import SessionToken` and `rx.BaseStateToken` are correct.
- Every tab gets an HttpOnly signed cookie (`__Host-reflex_session_<hash>`, `SameSite=None; Secure; Partitioned` on
  localhost/HTTPS). A key shorter than 32 bytes stops `reflex run` (with a traceback rather than a formatted error, a
  minor finding). `REFLEX_SESSION_TOKEN_MODE=warn` logs once per call site.
- `ImmutableStateError` outside the lock names the class and reads exactly as quoted. The removed proxies fail to import.
  `MutableProxy`, `Delta` and `BaseStateToken` still import from the old paths. `rx.get_state` exists.
- The mixin sample raises `MixinVarNameConflictError` with a message that names both mixins and the three fixes. A mixin
  re-declaring the var without a default keeps the other's default.
- The computed-var sample fails exactly as described on 0.12.0a1 (`'NoneType' object has no attribute 'upper'`), failed on
  the getter's own error on 0.11.0, and compiles with `initial_value=""`.
- `@rx.dynamic` warns at the decorated definition. `import httpx2 as httpx` covers the common API, and `SSL_CERT_FILE` is
  honored. `rx.plugins.UploadPlugin` and `rx.form.FormData` exist.
- Every other doc link resolves.
- Result streams (streams cluster): the "Event results in the browser" section holds. A raising `on_click` / `on_change`
  / `on_submit` shows the same toast and console as 0.11.0 with no unhandled rejection, `loadOptions` (react-select
  `AsyncSelect`) now receives the handler's result where 0.11.0 got nothing, and throttle/debounce/temporal return
  streams that settle. Python code is unaffected apart from non-event yields; mixed events and values and unawaited
  coroutines still raise `TypeError`.
- Sessions (sessions cluster): a tab open during the server swap gets a new token with no error loop (but see "Needs a
  fix" 5 on losing state twice). A custom Socket.IO client that sends only `?token=` (or the token without the cookie) gets a new token
  and fresh state. `warn` logs per call site and `off` issues no cookie. With several prod workers and no key, the
  generated key is shared by all workers, as the guide implies.

- Forms (forms_upload cluster, dev and prod, against 0.11.0): a named switch or checkbox submits `"on"` on both
  versions, and an id-only one submitted `true` on 0.11.0 and nothing on 0.12.0a1. A two-thumb slider's `range[]`
  reaches a dict or unannotated handler as `["20", "80"]` (0.11.0: `"80"`), and `FormData.getlist` is unchanged. The
  compile warning names the same 34 controls 0.11.0 warned about, with the text the guide implies.
- UploadPlugin (forms_upload cluster): `/_upload` is served in every deployment shape tried: `reflex export
  --frontend-only` served statically plus `--backend-only` on a fresh copy, backend-only in the export directory, dev
  hot reload removing and re-adding the upload, explicit plugin, and prod with Redis and 3 workers. Disabling it gives
  the documented `ConfigError` from `rx.upload` and `rx.get_upload_url`.

## Not verified in this pass

- Enterprise: "tokens and grants issued before the upgrade stop working once". The enterprise cluster drove the REST
  Event Handler API on 0.12.0a1 but did not issue a token on 0.11.0 and carry it across the upgrade, and did not drive
  MCP.
