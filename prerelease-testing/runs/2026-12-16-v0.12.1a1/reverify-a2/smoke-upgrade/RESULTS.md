# reverify-a2 / smoke-upgrade — results (reflex 0.12.1a2 vs 0.12.1a1)

Verdict: **no regression and no new issue in a2.** Every check that passed on a1 passes on a2. Every a1 FAIL or ANOMALY
recurs on a2 with the same cause, and it also shows on the 0.12.0 baseline. One a1 finding is fixed: stock-pip
upgrades now move all the sibling packages (FINDING-002 / PKG-05).

Counts are pass/fail/anomaly from the a1 `upgrade` harness drivers. The a1 numbers are from `../../upgrade/NOTES.md`.

| check | a1 | a2 | verdict | evidence path |
|---|---|---|---|---|
| `reflex init --template blank` (py3.13) | clean (orchestrator smoke) | rc 0, 1.2 s | OK | `logs/blank-init.log` |
| blank + counter/toast/about, dev: click, toast, client nav, full reload | clean | clean: 0 page errors, 0 failed requests; only console line is the pre-existing `Disconnect websocket on page navigation` log (same string in 0.12.0 / a1 state.js) | OK | `ev/blank-dev.json`, `ev/blank-dev.png` |
| same, `--env prod` single port | clean | clean; shutdown via process-group SIGTERM: no `Unexpected exit from worker` (a2 #8334) | OK | `ev/blank-prod.json`, `logs/blank-prod.trimmed.log` |
| `reflex export` (frontend.zip + backend.zip) | — | rc 0; frontend has index/about/404/__spa-fallback html + sitemap; file list identical to an a1 export of the same app (hash-normalised) | OK | `logs/blank-export.log` |
| exported frontend served statically (`/`, `/about/`, client nav) | — | renders; only errors are the expected ws `ERR_CONNECTION_REFUSED` (no backend) | OK | `ev/blank-export-static.json` |
| static `/about.html` URL | React #418 hydration error | React #418 hydration error | OK (same on a1; hosting artefact: `/about.html` is not a route) | `ev/a1-export-abouthtml.json`, `ev/a2-export-abouthtml.json` |
| remote GitHub template `reflex init --template https://github.com/reflex-dev/reflex-chat` (a2 timeout fix path) | — | rc 0 in 1.1 s | OK | `logs/tmpl-init.log` |
| that template: compile + dev load on Python 3.14.11 | — | compile rc 0 (app-level deprecation warnings only); page loads clean | OK | `logs/tmpl-compile-py314.log`, `ev/tmpl-py314-dev.json` |
| blank init + compile on Python 3.11.18 | — | rc 0, 0.73 s | OK | `logs/py311-compile.log` |
| stock `pip install -U --pre reflex` from 0.12.0 | **only reflex/base/core move; radix/sonner/dataeditor/plotly stay 0.12.0-era (FINDING-002)** | reflex/base/radix 0.12.1a2, core 0.12.1a1, sonner 0.10.2a1, dataeditor 0.10.3a1, plotly 0.11.1a1; `pip check` clean | **FIXED** (FINDING-002 / PKG-05) | `logs/pip-freeze-base.txt`, `logs/pip-freeze-up.txt` |
| in-place `.web` migration on first upgraded run | package.json: vite 8.3.4 -> 8.3.8 only; + `message_size.js`, `show_error.js` | package.json: react-router, @react-router/{node,dev,fs-routes} 8.5.3 -> 8.5.5, postcss 8.5.30 -> 8.5.35, vite 8.3.4 -> 8.3.8; same 2 new helper files; `reflex.lock/package.json == .web/package.json`; up -> cold identical in all 6 apps | OK (expected a2 pins; postcss bump resolves FINDING-008) | `logs/run_upgrades.out`, `logs/run_fd.out` |
| upload: base / up / prod / cold | 20/1/0 ×4 | 20/1/0, **21/0/0**, 20/1/0, **21/0/0** | OK | `logs/run_upgrades.out` |
| nba (plotly + gridjs): base / up / prod / cold | 13/1/0, 12/1/1, 13/1/0, 13/1/0 | 13/1/0 ×4 (no Grid.js reload race this time) | OK | `logs/run_upgrades.out` |
| local-component: base / up / prod / cold | 15/0/0 ×4 | 15/0/0 ×4 | OK | `logs/run_upgrades.out` |
| reflexle: base / up / prod / cold | 19/0/0 ×4 | 19/0/0 ×4; server-log warnings identical to base | OK | `logs/run_upgrades.out` |
| data_visualisation (SQLModel, `db init`): base / up-persist / up / prod / cold | 10/3/1, 5/0/0, 12/2/0, 12/2/0, 12/2/0 | 10/3/1, 5/0/0, 12/2/0, 12/2/0, 12/2/0; `db status/makemigrations/migrate` after upgrade: no new revision | OK | `logs/run_upgrades.out` |
| form-designer (db + reflex-local-auth, dialogs in forms): base full/entry, up/entry, prod up/entry, cold, fresh full/entry | 18/0/2, 14/0/1; 12/0/1, 14/0/1; 12/0/1, 15/0/0; 12/0/1; 18/0/2, 14/0/1 | identical counts; prod routes `/edit/form/1` `/form/1` `/responses/1` 200, `/nope` 404, `/login` 307; makemigrations: no new revision | OK | `logs/run_fd.out` |
| form-designer websocket event sequence (fresh full run) | 101 out-events | identical sequence to a1, event for event (`set_options_editor_open` close, then `handle_submit` from the field form) | OK | `upgrade-out/shots-json.tgz` (`fd-new-full.json`) |
| routing probe dev: static, `/post/[pid]` client nav + same-route new arg, back/forward, `[[...splat]]`, client 404, full reloads, F5, encoded arg, `/post/` | — | all as expected; on_load fires on every route entry incl. back/forward and same-route arg change | OK: **a1 and a2 JSON byte-identical** | `ev/routing-{new,a2}-dev.json` |
| routing probe prod | — | same; HTTP `/post/1` 200, `/files/a/b` 200, `/missing/page` 404, `/post/` 404, `/about` 307 -> `/about/` | OK: **a1 and a2 JSON byte-identical** | `ev/routing-{new,a2}-prod.json`, `logs/run_routing-*.out` |
| prod build prerender output | prerenders `/`, `/about`, SPA fallback; debug note "dynamic/splat params cannot be prerendered" | identical lines; build times equal (≈0.6 s client, 0.2 s ssr) | OK | `logs/routing-{new,a2}-prod.trimmed.log` |

## Problems
None of the problems below is new in a2. They are listed so nobody re-investigates them.

1. **Upload "cancel hides 'Uploading...'" check is flaky.** It failed on base 0.12.0 and on prod, and passed on
   up and cold in this run. On a1 it failed in all 4 runs. The cancelled file is never saved, and 0.12.0 fails the
   same way, so this is a timing flake in the app or driver, not an a2 change.
   Repro: `FP=4220 BP=9220 bash $W/up/bin/seq_app.sh upload`.
2. **data_visualisation edit does not persist.** This is an app bug on every version: `'Covid' object has no
   attribute 'update'` and `'Covid' object is not subscriptable`, with the same tracebacks on 0.12.0, a1 and a2. The
   base run's extra FAIL and ANOMALY come from the empty seed table (openpyxl is missing from the app's
   requirements).
3. **nba grid "of 320" FAIL.** The driver expects 320 rows, but the real CSV has 458. Same on every version.
4. **form-designer ANOMALYs.** The login page does not redirect after login (TP-05, pre-existing). The entry page logs
   React DOM-nesting console errors, the same on base. The storage probe's "changing writes" FAIL counts the
   framework's own `token` and `expires_at` keys; a1 recorded the same as not a finding.
5. **Routing note (same on a1).** `router.page.params` includes query parameters (`/?q=1` gives `[('q','1')]`), and
   splat params appear as `MutableProxy([...])` in `repr`. Both are pre-existing behaviour, not checked further.
6. **a2's new dev-mode warning for untyped `rx.dialog.close` submitters (#8328) did not fire in form-designer.** That
   is correct: the app's untyped "Done" button only closes the options dialog, and the event stream shows no extra
   submit. a2 gives the same sequence as a1 and 0.12.0. The targeted reduced-motion and order checks for #8328 belong
   to the components re-verification, not this item.

Not covered: twitter / github-stats / basic_crud (not rerun; a1 had no regressions there), Redis-backed prod, WebKit/Firefox.
