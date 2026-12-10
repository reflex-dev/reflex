# Safari and Firefox session matrix on reflex 0.12.0a3 (Masen's Mac)

Run 2026-12-08, 11:50 to 12:25 PST on qa-mac. macOS 26.6.2, Safari 26.6.2, Firefox 159.0. reflex 0.12.0a3 and
reflex-base 0.12.0a3 from PyPI (uv venv, Python 3.13, `--prerelease=allow`; the other workspace packages resolve to
their 0.12.0a1 releases). Baseline reflex 0.11.0. Negative control reflex 0.12.0a2. LAN address 192.168.1.244.
Prior pass on a2: `qa-0.12.0a2/webkit/SAFARI_FIREFOX_REPORT.md`.

## Verdict

No regressions against the a2 pass, and FINDING-021 is fixed in both browsers.

- Every case that passed on a2 passes on a3 in Safari and Firefox.
- The only failures are the known plain-HTTP cross-site embeds (FINDING-027), and they fail exactly as before:
  - Safari: an app on `localhost` and an app on the LAN IP.
  - Firefox: an app on the LAN IP only.
- Behind a TLS-terminating Caddy with no `api_url` and no `deploy_url`, sessions and uploads now work in both browsers.
  I tested the self-hosting single-port shape and the `docker-example/production-compose` shape (#8168's Caddyfile),
  each first-party, in a cross-site iframe and in a same-site iframe.
- The same apps on 0.12.0a2 still fail (session 403, new token on every reload, uploads 403), so the harness catches
  the bug and #8165 is what fixes it.

## How it was driven

The harness is the one from the a2 pass, re-pointed at a3:

- Safari: `safaridriver`, with remote automation still on from the last pass. Each case gets a new WebDriver session,
  so each case starts with an empty cookie jar. Nothing was opened in Masen's own Safari windows.
- Firefox: headless, through Marionette, with a new throwaway profile per case. Cookie settings are the defaults, read
  from the browser: `cookieBehavior` 5 (Total Cookie Protection), CHIPS on, ETP Standard, OS roots trusted.
- The page drives itself. `?auto=2` loads, uploads a file, and reloads twice. `?watch=2000` clicks tick every 2 s.
  `?bf=1` leaves and comes back with `history.back()`.
- Pass means the page shows `count 3` and `uploads 3` and no toast. The server log confirms it: on_load counts
  1, 2, 3 on one client token, and 3 uploads.
- A wrapper on `SessionMiddleware.__call__` logs which session cookie each `/_reflex/session`, `/_event` and
  `/_upload` request carried, plus the status. `HOST` is the `__Host-` cookie and `PLAIN` is `reflex_session_<hash>`.

Apps:

| app | version | serving | port |
|---|---|---|---|
| dev | a3 | dev | 3311/8311 |
| prod | a3 | prod single port, Redis, 8 workers, fixed key | 8312 |
| old | 0.11.0 | prod | 8313 |
| tls12 | a3 | prod, `api_url`/`deploy_url` `https://localhost`, behind Caddy | 8314 |
| tls11 | 0.11.0 | prod, `api_url`/`deploy_url` `https://192.168.1.244`, behind Caddy | 8315 |
| tlsna (new) | a3 | prod single port, no `api_url`/`deploy_url`, behind Caddy at `https://127.0.0.1` | 8316 |
| cmp (new) | a3 | `reflex export --frontend-only` served by Caddy `file_server`, plus `--backend-only`, no `api_url`/`deploy_url`, at `https://qa-mac.local` | 8317 |

The cmp shape uses the production-compose Caddyfile from d31239f5f, which routes `/_reflex/*` to the backend.
Caddy used its local CA (`tls internal`), and every certificate verified in both browsers.

## Results

Cross-site means the outer page and the app are different sites:

- tls12 (H2): outer page `https://127.0.0.1:9443`, app `https://localhost`.
- tlsna (N2): outer page `https://localhost:9443`, app `https://127.0.0.1`.
- cmp (C2): outer page `https://127.0.0.1:9443`, app `https://qa-mac.local`.

Same-site means the outer page is the app's own host on port 9443.

| # | case | Safari a2 (prior) | Safari a3 | Firefox a2 (prior) | Firefox a3 |
|---|---|---|---|---|---|
| P1 | `http://localhost` dev | PASS | PASS, plain cookie only | PASS (F1) | PASS, both cookies, server reads `__Host-` |
| P2 | `http://127.0.0.1` dev | PASS | PASS, plain only | PASS (F2) | PASS, both cookies |
| P3 | `http://192.168.1.244` dev | PASS | PASS, plain only, warning | PASS (F3) | PASS, plain only |
| P4-P6 | prod 8312 (Redis, 8 workers) on localhost, 127.0.0.1, LAN | PASS | PASS, 9/9 uploads 200 | PASS (F4) | PASS, 9/9 uploads 200 |
| P7-P8 | 0.11.0 prod, localhost and LAN | PASS | PASS | PASS | PASS |
| I1 | plain-HTTP cross-site iframe, app on `localhost` | FAIL (FINDING-027) | FAIL, same: count 1 each reload, 3 tokens, uploads 403 | PASS (F5) | PASS, `__Host-` cookie partitioned under `(http,127.0.0.1)` |
| I2 | plain-HTTP cross-site iframe, app on LAN IP | FAIL | FAIL, same as I1 | FAIL (F6) | FAIL, same as before |
| I3-I4 | 0.11.0 in the same two iframes | PASS | PASS | PASS | PASS |
| H1 | `https://localhost` first party (tls12) | PASS | PASS, `__Host-` only | PASS (F7) | PASS |
| H2 | HTTPS cross-site iframe (tls12), the app-builder shape | PASS | PASS, partitioned `__Host-` sent on socket and uploads | PASS (F8) | PASS, partition key `(https,127.0.0.1)` |
| H3 | HTTPS same-site iframe (tls12) | PASS | PASS | PASS (F9) | PASS |
| H4-H5 | 0.11.0 HTTPS cross-site and same-site | PASS | PASS | PASS | PASS |
| N1 | no `api_url`, single port, first party | (FINDING-021: fails on a2) | **PASS**, session 200, 3/3 uploads 200 | (fails on a2) | **PASS** |
| N2 | no `api_url`, single port, cross-site iframe | (fails on a2) | **PASS** | (fails on a2) | **PASS**, partition key `(https,localhost)` |
| N3 | no `api_url`, single port, same-site iframe | not run before | **PASS** | not run before | **PASS** |
| C1-C3 | no `api_url`, production-compose shape: first party, cross-site, same-site | not run before | **PASS** all three | not run before | **PASS** all three |

In I1 and I2, the toast still reads "Upload failed. Your session has expired. Reload the page and try again." in both
browsers (`shots/*/toast_I2.png`). The console says `Upload error: HTTP error! status: 403`, and the server logs
nothing. This is unchanged from a2.

### Negative control: the no-api_url apps on 0.12.0a2

I swapped the tlsna backend to 0.12.0a2 and changed nothing else. N1 and N2 failed in both browsers:

- `POST /_reflex/session` returned 403 on every load.
- Each reload got a new token (count 1, 1, 1).
- 3/3 uploads returned 403.
- Firefox's console showed `Session request failed: 403. The backend does not trust the origin https://127.0.0.1; ...`.

Back on a3, N1 and N2 passed again in both browsers.

### Timed scenarios

| scenario | Safari a2 (prior) | Safari a3 | Firefox a3 (not run before) |
|---|---|---|---|
| Session renewal in a cross-site HTTPS iframe, `session_token_ttl=40`, refresh 10 s, 70 s run: tls12 | PASS | PASS: 7 renewals, each sends the previous partitioned cookie and gets a new one; one token; ticks 4 to 35 | PASS, same |
| Same, tlsna (no `api_url`) | n/a | PASS, same pattern, origin `https://127.0.0.1` | PASS |
| Backend down 8 s and back up, cross-site iframe open (same key, Redis): tls12 | PASS | PASS: "Cannot connect" toast during the outage, reconnected with the `__Host-` cookie, same token, ticks clicked during the outage delivered (5 to 16) | PASS, same |
| Same, tlsna | n/a | PASS, same | PASS |
| Prod restart, first party on the LAN IP | PASS | PASS, plain cookie, same token, ticks continue | PASS |
| Dev hot reload (edit the app file) | PASS | PASS, same token, ticks 3 to 13 | PASS |
| Back/forward cache | PASS | PASS: `pagehide persisted=true`, then `pageshow persisted=true`, socket reconnects, same token, ticks continue | Restored by a fresh load instead of the cache (`persisted=false`); state kept, same token. 0.11.0 behaves the same in this Firefox, so it is not a regression. |

The a2 pass saw "renewal sometimes doubled". It did not happen here: renewals came every 10 s, 7 per 70 s, in all
four runs.

### Plain-HTTP warning

The warning appeared only for the LAN page:

- dev: once, for `http://192.168.1.244:3311`.
- prod: 8 times for `http://192.168.1.244:8312`, across 8 workers and several LAN visits in both browsers.

It never appeared for localhost or 127.0.0.1, or for any HTTPS app. #8166's new "Refused a browser session to the page
at ..." warning never appeared, because no a3 exchange was refused in this matrix. No tracebacks or errors appeared in
any app log.

## Not covered (same as the a2 pass unless noted)

- Safari "Block all cookies" (FINDING-007). That needs a change to Masen's Safari settings.
- `rx.download` on iOS (#7853). This Mac has no simulator.
- Hidden-tab freezing in Safari. Not re-run; it is Safari behavior and identical on 0.11.0.
- FINDING-028 (forged `Origin`). It is curl-level and was not re-run here.
- #8170 (threads inheriting the session). It is server-side, with nothing a browser can observe.

## Left on the Mac

- Every test server, Caddy, Redis on 6391, the beacon and embed servers, and `safaridriver` are stopped.
- Firefox ran only with throwaway profiles, which are deleted. Masen's own Safari and Firefox profiles were not used.
- Caddy issued a new leaf certificate for `qa-mac.local` and renewed the ones for localhost, 127.0.0.1 and
  192.168.1.244, in `~/Library/Application Support/Caddy/certificates/local/`.
- Scratch work, including venvs and app builds, is under
  `/private/tmp/claude-502/-Users-<user>-code-reflex-dev-reflex/38f6ec7e-5770-5e93-9e3b-9f361ace9850/scratchpad/`.
- Harness, raw results (`results_*.jsonl`, `logs/*.json`), server and beacon logs, and screenshots are in the
  attached evidence zip.
