# 0.12.0a4 re-gate (follows the a3 gate: ../2026-12-08-v0.12.0a3/)

Masen, 2026-12-08: FINDING-041 blocks the final (22:58 UTC); a4 takes every main fix since a3 (23:20 UTC) except
#8184 (reflex-build-sdk, 23:29 UTC). The train `r/pre-2026.12.04-47424220534` got the cherry-picks at 4a9e3c3b1:
#8176 (filelock, strict dynamic versioning), #8180 (SharedState links, GHSA-frxc-3wmw-x844 / GHSA-wphm-4h9g-wv5h),
#8182 (screenshot plugin and `/_all_routes` removed), #8181 (upload filenames), #8183 (script urls in redirect/download),
#8186 (FINDING-041 fix), #8185 (rx.html / rx.markdown sanitize state HTML).
Packages that must be published for a4: reflex 0.12.0a4, reflex-base 0.12.0a4 (#8180, #8182, #8183, #8186 docs),
reflex-components-core 0.12.0a2 (#8181, #8185), reflex-components-markdown 0.10.1a2 (#8185). Without the last two,
pip keeps core 0.12.0a1 / markdown 0.10.1a1, which lack those fixes.

## Status
- Dry run on a local build of the same source: PASS on every check below (2026-12-08 23:00-23:50 UTC).
- PyPI a4 (published 23:45-23:47 UTC, tags v0.12.0a4 / reflex-base-v0.12.0a4 / reflex-components-core-v0.12.0a2 /
  reflex-components-markdown-v0.10.1a2 at 6184c6fa7): **PASS**, identical to the dry run (`out/a4/`, 2026-12-08 23:51 -
  2026-12-09 00:10 UTC). Call: a4 is fit to become 0.12.0 final; what remains is docs and release mechanics (below).

## a4 results (`drivers/run_a4.sh`, out/a4/ and the *_a4* files in out/)
- Discovery: 21/21 published and installable at v0.12.0a4 (reflex/base 0.12.0a4, core 0.12.0a2, markdown 0.10.1a2, rest as a3).
- Sources = tags: reflex 12 changed files, core 19, markdown 19 identical in the venv; `state.js` byte-identical to the tag.
- .pyi audit: PASS, 122 stubs in wheel and sdist, no foreign stubs.
- Stock pip (no `--pre`, cold cache): `pip install reflex==0.12.0a4` resolves reflex/base a4, core 0.12.0a2, markdown
  0.10.1a2, also reflex-hosting-cli 0.2.7 / reflex-build-sdk 0.1.7 (released from main 23:37 UTC, not train packages);
  `pip check` clean. (A first attempt minutes after publishing saw core 0.12.0a1: pip's and uv's index caches, not the release.)
- Upgrade from a real a3 install (`reflex==0.12.0a3` with core 0.12.0a1 / markdown 0.10.1a1) via `pip install -U
  reflex==0.12.0a4`: core and markdown **stay at a1** (reflex a4 floors them at `>=0.12.0a1` / `>=0.10.1a1`; pip upgrades
  only if needed), so such an env lacks #8181 and #8185. `pip check` clean; `get_upload_url` is unchanged between core a1
  and a2, so nothing breaks. The final's wave 3 lifts those floors to the finals.
- Blank app (`reflex init --template blank`): dev and prod single port clean in Chromium.
- Probes (`probes_a4.txt`): identical to the dry run, line for line.
- FINDING-041 browser runs, fixation, 021 shapes, 020 loop count, cookie matrix, newer-fix checks: every line identical to
  the dry run (out/G1*_a4*, G2*_a4*, G4*_a4*, G6_020_a4*, G5_*_a4*, out/a4/fixes.txt).
- Downstream: xy 0.0.10 (`xy[reflex]`, prod single port) 8/8 PASS (`out/a4/xy-a4-prod.txt`); reflex-enterprise 0.9.15
  AG Grid (dev, CI=true) ModelWrapper + SSRM data 200 with rows, both cookies, no page errors (`out/a4/entgrid-a4-dev.txt`).
- CI on main for the merged commits: 45f74d69e (#8186) all gates green except integration (reflex-docs-macos 3.12 prerender
  timeout, known flake); 04118a374 (#8185) same docs-macos flake on 3.11 + 3.12 and unit-tests-macos 3.12
  `test_blocking_just_over_threshold_is_detected` (`assert 'state.blocking' in ''`, timing-sensitive event processor test;
  other legs green, #8185 does not touch that code).

## Before the final (no code)
- The upgrade guide PR #8125 (open, last updated 2026-12-08 16:02 UTC) does not mention a4's breaking changes: #8180
  (shared states: `MySharedState.shared_state_token(token)` replaces `rx.BaseStateToken(ident=token, cls=...)`; states saved
  earlier are not carried over), #8182 (`_ScreenshotPlugin`, `/_all_routes`, `REFLEX_ADD_ALL_ROUTES_ENDPOINT` removed), #8183
  (`rx.download` of an upload url built with other operations is refused), #8185 (rx.html / rx.markdown sanitize state
  HTML; `sanitize=False` opt-out). Add them before the final is announced.
- Still open from a3's plan: a2 docs items (FINDING-036, 035, a1 006, decision 7).
- Release mechanics unchanged: release-from-prerelease in three waves; markdown 0.10.1a2 is a leaf (wave 1), core 0.12.0a2
  wave 2, reflex wave 3 (lifts the component floors). Leave reflex-otel unselected.
- Safari/Firefox ran on a3 in the Mac thread; a4 adds browser-side code (DOMPurify in rx.html, rehype-sanitize, the
  redirect/download url checks), so a pass there on a4 is worth having.
- After wave 3: `pip install reflex==0.12.0` (no prerelease flag), init/run dev and prod, all-final graph, rxe 0.9.15 and
  xy 0.0.10 on the final; and `pip install -U reflex` from an a4 env picks up core/markdown finals.

## Harness (rerun)
Workspace `$SB/apps/a4gate` (`SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa`), drivers here in
`drivers/` (copy to `$W/drivers/`), apps `app/` (= proxies_a3 sessapp) and `fixapp/`, attacker page `evil/evil.html`.
`a4lib.sh` (helpers, adapted from proxies_a3 verify/v_lib.sh): versions `a3` = PyPI 0.12.0a3 (`$SB/envs/new`, control),
`pre` = local build (below), `fix1` = a3 + #8186's first commit only (no Sec-Fetch-Site guard; positive control for the
fixation check), `a4` = PyPI 0.12.0a4 (`$SB/envs/a4`). App proxies on 127.0.0.42:443, attacker site 127.0.0.43:443,
backend-only 8780, single-port 8781, Redis 8799 (`redis-server --port 8799 --bind 127.0.0.1 --save '' --daemonize yes`).
Real nginx 1.24 and Caddy 2.6.2, Chromium (`/opt/pw-browsers/chromium`).
Order: `export.sh V`, `setup_px.sh V`, then `g_probes.sh`, `g_browser.sh`, `g_shapes.sh`, `g_fixes.sh`, `g_020.sh`,
`g_cookie.sh` (each takes V). `run_a4.sh` runs all of them for a4 plus discovery, pip graphs, sources = tags, pyi audit
and the blank-app smoke.

Pre-a4 build: worktree `/home/user/reflex-a4pre` = train 7d0d2a0b4 + the same main commits cherry-picked (plus #8184, whose
reflex-build-sdk wheel is not installed); `git diff 4a9e3c3b1 HEAD -- reflex packages/*/src` lists only reflex-build-sdk files.
Wheels reflex, reflex-base, reflex-components-core, reflex-components-markdown installed `--no-deps` over the a3 freeze in
`$SB/envs/pre-a4`. Local build note: with #8176's `strict = true`, a shallow clone builds reflex as `0.11.0.dev0` even with
the tags present (dunamai refuses shallow repos in strict mode), so the reflex wheel was built with
`UV_DYNAMIC_VERSIONING_BYPASS=0.12.0a4.dev9`. Release workflows check out with `fetch-depth: 0`, so releases are unaffected.

## Dry-run results (pre = a4 source; a3 = control)
### FINDING-041 (Host-rewriting proxy + X-Forwarded-Host + trusted_proxy_hops) — fixed
`g_browser.sh V 041`, out/G1*: count 3, upload, reload / nav / back, new tab, second context, backend restart.
| shape | a3 | pre |
|---|---|---|
| nginx `proxy_pass` default Host + `X-Forwarded-Host $host`, hops 1 | session 403 x5, upload 403, 0 after reload | session 200, upload 200, 3/3/3, tab 1, ctx2 2, restart same token -> 4 |
| Caddy `header_up Host {upstream_hostport}`, hops 1 | 403, state lost | 200, 3/3/3 |
| same nginx, hops 0 | — | websocket refused, warning names trusted_proxy_hops (unchanged, documented) |
| same nginx, hops 1 + deploy_url | — | 200, 3/3/3 (workaround still works) |

### Cross-site session fixation (review finding on #8186) — refused
`g_browser.sh V fix`, out/G2*: an attacker context keeps a real WebSocket bootstrap credential; a page on
https://127.0.0.43 POSTs it to https://127.0.0.42/_reflex/session with `credentials: "include"` and its own
`X-Forwarded-Host`, through a pass-through nginx (`Host $http_host`, client X-Forwarded-* forwarded), backend hops 1.
| backend | fix1 (control) | a3 | pre |
|---|---|---|---|
| cors_allowed_origins `*` | preflight 200, POST **200**, victim jar gets `__Host-` cookie (partition https://127.0.0.43) | POST 403 | POST 403, no cookie |
| default CORS | — | preflight 405, POST never sent | same |

### Header probes through real nginx (`g_probes.sh`, out/probes_*; 401 = origin trusted, 403 = refused)
pre vs a3 differ only where intended: with the nginx Host rewrite, hops 1, `Origin: https://127.0.0.42` +
`Sec-Fetch-Site: same-origin` -> 401 (a3 403); without Sec-Fetch-Site or with cross-site -> 403 (plain-HTTP pages behind
such a proxy need deploy_url, documented in #8186). Through the pass-through proxy, a forged X-Forwarded-Host with
Sec-Fetch-Site none / cross-site / same-site -> 403 (fix1: 401). Only a client that claims `Sec-Fetch-Site: same-origin`
(which a browser page cannot forge) gets its X-Forwarded-Host counted, as designed; repeated X-Forwarded-Host lines are
joined and the last value counts. Websocket handshakes: identical across a3, pre and fix1 in all five shapes.

### FINDING-021 shapes — pass (`g_shapes.sh`, out/G4*)
Caddy production-compose Caddyfile (tag file) + static export + backend-only, hops 0 (+restart) and hops 1; nginx with
self-hosting.md headers, single port (+restart); split deployment (api_url https://api.qa.test + deploy_url, host rules);
backend_path /api. Every run: session 200 (+ctx2), upload 200, 3/3/3, tab 1, ctx2 2, restart keeps the token -> 4.

### FINDING-020 loop count — stays fixed (`g_020.sh`, out/G6*)
Two backend-only replicas with different keys behind strict round robin: per tab 2 session POSTs / 0 socket opens /
1 token in the 60 s idle window (reloads 1 and 2), 0 of 5 clicks lost, one `Session request failed: 401.` at first load.
Same as a3.

### Cookie matrix — unchanged from a3 (`g_cookie.sh`, out/G5*)
dev and prod single port, pages localhost / 127.0.0.1 / 192.0.2.2: count 3, upload, 3/3/3, new tab 0 -> 1. Set-Cookie
exactly `__Host-reflex_session_4327e90fea3a=...; Path=/; Max-Age=604800; HttpOnly; SameSite=None; Secure; Partitioned` +
`reflex_session_4327e90fea3a=...; Path=/; Max-Age=604800; HttpOnly; SameSite=Lax`; LAN page blocks `__Host-`
(InvalidPrefix) and keeps the plain cookie; one "not Secure" warning per worker for the LAN page.

### Newer main fixes (`g_fixes.sh`, out/G7*, G8*; fixapp)
| fix | a3 (control) | pre |
|---|---|---|
| #8183 `rx.redirect("javascript:...")` from a handler / on_click | alert dialog runs | `Blocked _redirect with a javascript: url.` |
| #8183 redirect `vbscript:` / `data:` / `is_external` javascript | browser refuses / about:blank popup | blocked with console error |
| #8183 `rx.download(url="/x;alert(..)//getBackendURL(env.UPLOAD)")` | evaluated (downloads `NaN`) | refused, console error |
| #8183 download upload url plain / `+ "?v=2"` / `self.fname` / on_click with state var / `data=` | download | download (same) |
| #8183 `rx.get_upload_url("HELLO.txt").to(str).lower()` from a handler | downloads | refused with console error (documented breaking) |
| #8181 upload names `CON.txt`, `NUL`, `a:b.txt`, `C:evil.txt`, `ctl\x01x.txt` | kept as is | `_CON.txt`, `_NUL`, `b.txt`, `evil.txt`, `ctl_x.txt` |
| #8182 `/_all_routes` with `REFLEX_ADD_ALL_ROUTES_ENDPOINT=1` | 200 `["index","other","404"]` | 404 |
| #8182 rxconfig listing `rx.plugins._ScreenshotPlugin()` | starts; `/_active_connections` 500 (TypeError) | AttributeError at startup (documented) |
| #8180 two contexts linked to one room; underscore link token | sync | sync |
| #8180 server code `Room.shared_state_token(t)` + SessionToken.SYSTEM | n/a (500, no such API) | linked tabs update |
| #8180 server code `rx.BaseStateToken(ident=t, cls=Room)` (old recipe) | linked tabs update | returns normally, linked tabs never update (documented breaking, silent) |
| #8185 `rx.html(State.html)` with img onerror / script / iframe / style | onerror runs, all kept | sanitized; `sanitize=False` keeps it; literal kept; literal + `sanitize=True` sanitized |
| #8185 `rx.markdown(State.md)` with raw HTML | kept | sanitized, ids get `user-content-`; `sanitize=False` and literal keep it |

## Observations (LOW, none blocks)
- O1 (#8180): server code that still uses `rx.BaseStateToken(ident=room, cls=SomeSharedState)` succeeds silently and writes a
  state no client sees. The breaking fragment gives the migration; a warning when modify_state targets a SharedState class
  without the shared prefix would catch it at runtime.
- O2 (#8181): a name whose first two characters are a letter and a colon (`a:b.txt`) loses that prefix on every OS
  (drive rule), while the fragment says colons become `_` (true elsewhere, per the code: `ab:c.txt` -> `ab_c.txt`).
- O3 (#8176): shallow clones build reflex as 0.11.0.dev0 although tags exist (see Harness). Contributor surprise only.
- Pre-existing, unchanged: `rx.download(url=<state Var>)` returned from a backend handler downloads a file named after the
  JS identifier (a3 too); literal markdown with an inline event handler logs React error #231 (a3 too); a websocket
  handshake carrying a client X-Forwarded-Host passes through a proxy that forwards it when hops is 1 (a3 too; a page
  cannot set that header on a websocket).
