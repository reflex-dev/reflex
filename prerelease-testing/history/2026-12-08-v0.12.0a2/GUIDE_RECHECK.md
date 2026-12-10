# Upgrade guide (#8125 @ 51c853c14) re-checked against 0.12.0a2

The a1 review is `../2026-12-04-v0.12.0a1/GUIDE_REVIEW.md`; its fixes are on the PR branch. This file lists only
what 0.12.0a2 and its downstream releases (rxe 0.9.15, xy 0.0.10) make stale or missing. Line numbers refer to
`docs/changelog/upgrading/upgrading-to-0-12.md` at 51c853c14.

| # | guide text | a2 behavior | evidence | suggested change |
|---|---|---|---|---|
| G-1 | L18 "Serve a production app over HTTPS. Its session cookie is marked `Secure`, so a production app reached over plain HTTP on another host ... starts with fresh state on every reload, and every `rx.upload` returns 403. Neither the server log nor the browser console says that the cookie was refused. In development, `reflex run` sends a plain `SameSite=Lax` cookie when `api_url` is an HTTP address of another host ..." | #8132/#8147: every page served over plain HTTP also gets a plain `reflex_session_<hash>` cookie (`SameSite=Lax`, no `Secure`, no `__Host-`), in dev and prod, with or without `api_url`. The backend reads it only when the `Secure` cookie is missing and the request's `Origin` is `http://`. Each worker logs one warning the first time a non-loopback page uses it. | `git show v0.12.0a2:reflex/session_middleware.py` L140-235; `docs/api-routes/sessions.md` "Origins, cookies, and embedding"; FINDING-002 re-verification in `sessions_a2/` | Replace the bullet: "Serve a production app over HTTPS. Over plain HTTP on a host other than `localhost`, such as an intranet tool or a docker-compose stack on a LAN, the browser drops the `Secure` session cookie, and the backend falls back to a plain `SameSite=Lax` cookie that anyone on the network can read and replay. Each backend worker logs a warning the first time that happens." Drop the `api_url` sentence: the LAN case no longer needs it. |
| G-2 | L191-197 and `meta_description`: reflex-enterprise 0.9.14, `pip install -U "reflex==0.12.0" "reflex-enterprise==0.9.14"` | rxe 0.9.15 is the release that works with 0.12: it fixes the AG Grid ModelWrapper/SSRM 403 in dev (FINDING-001), bool columns in the Add dialog (FINDING-003), and MCP upload tools on a bearer session (rxe #320). | `downstream_a2/` re-verification | Say 0.9.15 (or "0.9.15 or later") in all three places. |
| G-3 | L24 "Lifespan tasks already run with `SessionToken.SYSTEM`, so they need no change." | #8141/#8156: code outside any request or event has no session: a plain `threading.Thread`, `loop.run_in_executor`, a coroutine such a thread schedules with `run_coroutine_threadsafe`/`call_soon_threadsafe`, and a process that does not run the server (worker script, cron job) raise `SessionAuthorizationError` for a client token. On a1 these silently ran as `SYSTEM` (FINDING-008). | `sessions_a2/` FINDING-008 re-verification; sessions.md "Server-side state access" | Add after the lifespan sentence: "So do the tasks a lifespan task starts with `asyncio.create_task` or `asyncio.to_thread`. Code in a plain thread, an executor or a worker script that does not run the server has no session, and passes `session_token` itself." |
| G-4 | (not in guide) | rxe #320: a bare `app.state_manager.modify_state(...)` after an event is read-only on the memory and disk state managers (not Redis). | a1 rxe MCP finding; pending Masen decision from 2026-12-07 | Masen to decide whether this goes in the guide. |
| G-5 | (not in guide) | `@rxy.data` / `@rxy.figure` vars need xy >= 0.0.10 under enforced sessions: older xy rejects session-bound client tokens and every hydrate raises "cannot build a valid xyd1 token". | `ci-main` note; xy#560 | Masen to decide (pending from 2026-12-07). One line under Browser sessions or Other changes. |

Items checked and still accurate on a2: secret key length and generation, `/_reflex/session` routing, one hostname per copy (FINDING-005, see `sessions_a2/`), `session_token_max_age`, `warn` mode, non-browser clients, `sessionStorage` key, #7144 env section, background tasks, HTTPX2, form data, mixins, computed vars, backend vars, var operations, event results, Plotly, deprecations, other changes.

## Added from the Safari run (`webkit/SAFARI_RESULTS.md`)

| # | guide text | a2 behavior | evidence | suggested change |
|---|---|---|---|---|
| G-6 | (not in guide) | An app embedded in a cross-site iframe and served over plain HTTP gets a fresh session on every iframe reload and every upload returns 403 (Safari; the a2 docs say no browser sends the plain cookie to a cross-site iframe). 0.11.0 kept state there. Over HTTPS, browsers with partitioned cookies keep the session. | Safari 26.6.2 run; `docs/api-routes/sessions.md` "Origins, cookies, and embedding"; Chromium shape in `deploy_gaps_a2/` | Add to "Before you deploy": "Serve an app that other sites embed in an iframe over HTTPS. Over plain HTTP the embedded app starts with fresh state on every reload, and its uploads return 403." |

## Added from `guide_claims_a2` (every claim run in Chromium on 0.12.0a2 and 0.11.0, dev and prod; verifier confirmed)

Every behavior the guide describes holds, including each quoted error text. These are wording fixes.

| # | guide line | what the run showed | suggested change |
|---|---|---|---|
| G-7 | L160 "comparing it with a value or truth-testing it, which on 0.11 gave a plain `False` or `True`, so `rx.cond` always took the same branch" | On 0.11.0, `rx.cond(State._secret, ...)` already raised the same `BackendVarFormatError` (0.11 changelog #7651). Only the comparison (always `False`) and a Python truth test (`x if State._secret else y`, always true) built on 0.11. | "That includes comparing it with a value, which on 0.11 gave a plain `False`, and a Python truth test such as `x if State._secret else y`, which on 0.11 was always true, so the page always showed the same branch." |
| G-8 | L167 "...and so does a var read from a mixin state ... The error names the var and the fix: a regular state var ..., `default_value()` ..., or `ClassVar[...]`" | The mixin case prints a different message: `Var 'CountMixin.mcount' is declared on a mixin state, which has no frontend vars. Access it through a state that includes the mixin instead. ...` | Split the sentence: "A var read from a mixin state instead of a state that includes the mixin raises it too, with an error that says to read it through that state." |
| G-9 | L175 "`title()` starts a word after any character without case ..." under "Var operations follow Python" | `"ǆemal".title()` renders `Ǆemal` (Python `ǅemal`), `"ßa x".title()` renders `SSa X` (Python `Ssa X`), `"ﬁne"` renders `FIne`, on 0.11 and a2. `capitalize()` now matches Python for these. The `StringVar.title` docstring admits the ß case. | Add: "except characters whose title case differs from their upper case, such as `ǆ` or `ß`, which `title()` upper-cases." (Or fix `pyTitle` in `state.js` to use `toTitlecase`, as `pyCapitalize` does: follow-up issue.) |
| G-10 | L177 "where it rendered `data-urlCode`" | 0.11 compiled `data-urlCode`, but the DOM attribute was `data-urlcode` (browsers lower-case attribute names), and React logged a console error about it. The CSS advice is right. | "where it rendered `data-urlcode`". |
| G-11 | L67 "its other names still import ... `isinstance(self, StateProxy)` ... is always false" | Every name 0.11's module defined still imports (`MutableProxy`, `serialize_mutable_proxy`, `ImmutableStateError`); only incidental re-exports (`Field`, `EventContext`, ...) are gone. `from reflex.istate.proxy import StateProxy` raises `ImportError`, so the `isinstance` check is never reached. | "Code that imports them fails with `ImportError`; remove the import, and with it an `isinstance(self, StateProxy)` check used to tell a background task from a handler: nothing replaces it." |
| G-12 | L187 "`on_relayout` data uses `map.*` keys" | `rx.plotly`'s `on_relayout` is `EventHandler[no_args_event_spec]` on 0.11 and a2, so a Python handler never receives relayout data; the `map.*` keys are visible only to JavaScript or a subclass that redeclares the trigger. The same sentence is in the plotly changelog and `docs/library/graphing/other-charts/plotly.md:276`. | "JavaScript that reads `plotly_relayout` events now gets `map.*` keys." |

## Added from the deployment findings (FINDINGS.md)

| # | where | issue | suggested change |
|---|---|---|---|
| G-13 | guide "Before you deploy", and `docs/hosting/self-hosting.md` "API URL" | FINDING-021: behind a TLS-terminating proxy, a backend with neither `api_url` nor `deploy_url` rejects the session exchange on 0.12.0a2. | If the fix thread lands before the final, nothing. Otherwise add: "Behind a TLS-terminating proxy, set `deploy_url` (or `api_url`) to the public https URL on the backend, or every reload starts with fresh state and uploads return 403", and correct self-hosting.md. |
| G-14 | guide "Before you deploy" (key bullet) and `sessions.md` "Changing the key" | FINDING-020: step 1 of the rotation ("new,old" while other replicas still run "old") makes tabs loop between replicas. | Whatever the fix thread lands; at least a two-phase rotation: add the new key in second position on every replica, then move it first, then drop the old one. |

## Status (2026-12-08 05:26 UTC, from the guide thread)
Applied to PR #8125 as 7d57457c: G-1 and G-6 (one HTTPS bullet with the replay risk and the cross-site iframe case), G-7 to
G-12. G-2, G-3 and G-5 were already in 8a5c345f, which postdates the 51c853c14 this re-check read (G-5 as an "Upgrading xy"
section requiring xy 0.0.10, after Masen asked to align the guide with the train). G-4 waits on Masen. G-13 and G-14 wait on
#8165 and #8166. `plotly.md:276` (G-12's second copy) and `self-hosting.md` (G-13) are outside the guide and untouched.

Update 2026-12-08 16:40 UTC: #8165 (85a2f4e18) and #8166 (2939f9914) merged to main; neither is on the train yet, both
are meant for the final. G-13 needs no guide change: the guide never mentions `api_url`, and #8165 rewrote sessions.md's
"Origins, cookies, and embedding" to match self-hosting.md (no `api_url` behind a TLS proxy that keeps `Host`). G-14 needs
none either: the guide links key rotation to sessions.md, whose "Changing the key" #8166 rewrote as the 3-step rotation.
G-15 and G-16 are in b3bfb4e4. Only G-4 is open.

## Added from `upgrade_paths_a2` (rollback, mixed versions, EmbedPlugin; verifier confirmed)

| # | where | issue | suggested change |
|---|---|---|---|
| G-15 | guide "Before you deploy" (or the browser-sessions section); `sessions.md` upgrade checklist; the `cors_allowed_origins` docstring | FINDING-039: an EmbedPlugin app with `cors_allowed_origins=["*"]` (a valid 0.11 config) gets no session on 0.12: every host-page reload starts over and every `rx.upload` returns 403. Intended (fixation guard) and documented only in sessions.md "Origins, cookies, and embedding". | "If other sites embed your app with EmbedPlugin, list every host page origin in `cors_allowed_origins`, for example `cors_allowed_origins=["https://www.example.com"]`. Reflex 0.12 does not give a browser session to an origin that only `"*"` matches, so with `["*"]` the embedded app starts over on every reload of the host page and every upload fails with 403." |
| G-16 | guide "Before you deploy"; `self-hosting.md` next to the 0.9/0.10 store paragraph | FINDING-038 and FINDING-040: a 0.12 page whose socket reaches a 0.11 backend shows its initial values and ignores every click, with no error; re-upgrading after a rollback brings back pre-rollback state. No data corruption either way. | "Upgrade every backend of an app together, and do not serve the 0.12 frontend while 0.11 backends still take traffic: a 0.12 page sends its client token where 0.11 does not look for it, so a page connected to a 0.11 backend shows its initial values and ignores every click. If you roll back to 0.11, clear the state store (or point the app at a fresh one) and ask users to reload open tabs." |
