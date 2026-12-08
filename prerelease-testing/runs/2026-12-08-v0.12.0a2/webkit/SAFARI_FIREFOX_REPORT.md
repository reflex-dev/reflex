# Safari and Firefox QA for reflex 0.12.0a2 (Masen's Mac)

Run 2026-12-07, 18:10 to 19:25 PST. macOS 26.6.2, Safari 26.6.2, reflex 0.12.0a2 and reflex-base 0.12.0a2
from PyPI (uv venv, `--prerelease=allow`), baseline reflex 0.11.0. LAN address 192.168.1.244.

## How it was driven

Safari's "Allow remote automation" is off, so `safaridriver` could not start a session, and I did not change
Safari settings. Instead the test page drives itself: `open -g -a Safari <url>` opens it in a background tab,
and an `on_mount` script increments state, injects a file into `rx.upload` (DataTransfer plus a change event),
waits for the upload, and reloads the tab up to N times (`?auto=N`), or clicks a tick button every 2 s
(`?watch=2000`), or leaves for another page and comes back with `history.back()` (`?bf=1`).

Evidence comes from two places, no screenshots:

- A wrapper around `SessionMiddleware.__call__` (in the test app) logs, for every `/_reflex/session`,
  `/_event` and `/_upload` request, its Origin, which session cookies the browser sent (`HOST` = `__Host-`,
  `PLAIN` = `reflex_session_<hash>`, with a short hash of the value) and the status and `Set-Cookie`
  attributes of the response. Event handlers log the counter, upload count and client-token prefix.
- In-page beacons (`?beacon=<tag>`) post console lines, visibility changes, pagehide/pageshow and a heartbeat
  to a small logging server, so a tab's own view survives a backend outage.

App template, embed pages and helper scripts are in `app/`; raw logs are in `logs/`.

## Results

| # | Behavior | Result |
|---|---|---|
| 1 | Safari, `http://localhost`, dev (3311/8311): cookies issued | PASS. `/_reflex/session` sets both `__Host-…; SameSite=None; Secure; Partitioned` and `reflex_session_…; SameSite=Lax`, same credential. |
| 2 | Safari keeps which cookie on `http://localhost` | Only the plain one. Safari drops the `Secure` cookie even though `window.isSecureContext` is true there (WebKit 231035). Every later socket and upload carries `PLAIN` only. |
| 3 | Safari, `http://localhost` dev: state across reloads | PASS. Counter 1, 2, 3 over two reloads, same client token. 0.12.0a1 lost it here; this is the #8147 fix working. |
| 4 | Safari, `http://localhost` dev: uploads | PASS. 3 of 3 `POST /_upload` returned 200 with the plain cookie. |
| 5 | Safari, `http://127.0.0.1` dev | PASS. Same as 1 to 4. |
| 6 | Safari, `http://192.168.1.244` dev (LAN IP, default `api_url`) | PASS. Same as 1 to 4. Warning logged once. |
| 7 | Safari, prod single port 8312 (Redis, 8 workers), localhost and LAN IP | PASS. State kept over two reloads, 6 of 6 uploads 200, plain cookie only. |
| 8 | Chromium control on `http://localhost` | Keeps and sends both cookies; the server reads `__Host-`. |
| 9 | Warning text and where it shows | PASS. `Session cookies for the page at 'http://192.168.1.244:8312' are not Secure, because the page is served over plain HTTP, ...` appears in the `reflex run` terminal in dev and prod. |
| 10 | Warning fires only for a non-loopback http page that sends only the plain cookie | PASS. Safari on localhost and 127.0.0.1: no warning. curl probes, 16 requests each against 8 workers: loopback Origin with plain cookie 0, `https://` Origin with plain cookie 0, LAN Origin with both cookies 0, no Origin with plain cookie 0, foreign Origin without cookie 0; LAN Origin with only the plain cookie 6 (one per worker that served it). |
| 11 | Reconnect after dev hot reload | PASS for tabs Safari was still running: they reconnected within 2 s with the plain cookie and kept state (counters continued). See finding 2 for frozen tabs. |
| 12 | Reconnect after a full prod restart (same `REFLEX_SECRET_KEY`, Redis) | PASS, same as 11, identical to 0.11.0 in a side-by-side run. |
| 13 | Back/forward cache | PASS. Leaving the page gives `pagehide persisted=true`, Back gives `pageshow persisted=true`, the socket reconnects on visibility with the same token, and the ticker and counter continue. 0.11.0 behaves the same. |
| 14 | 0.11.0 baseline, Safari prod on localhost and LAN | State kept, uploads work. 0.12.0a2 now matches it on plain HTTP. |
| 15 | macOS smoke: fresh `python3 -m venv` (Python 3.15.2), `pip install reflex==0.12.0a2`, `reflex init --template blank`, `reflex run`, `reflex run --env prod`, `reflex export` | PASS. All exit 0; the page renders in dev and prod with no console errors; export writes `frontend.zip` (30 files, `index.html`, `404.html`) and `backend.zip` (15 files). |
| 16 | App in a cross-site iframe, plain HTTP | FAIL against 0.11.0, see finding 1. |

## HTTPS, including a cross-site HTTPS iframe (the flexgen app builder setup)

Run 18:52 to 18:58 PST after Masen approved using the local Caddy CA. Caddy (`app/https/Caddyfile`, default
storage, `tls internal`, `skip_install_trust`) served:

- `https://localhost` → 0.12.0a2 prod on 8314 (`api_url` and `deploy_url` `https://localhost`, Redis, fixed key)
- `https://192.168.1.244` → 0.11.0 prod on 8315 (`api_url` and `deploy_url` `https://192.168.1.244`)
- `https://127.0.0.1:9443`, `https://localhost:9443`, `https://192.168.1.244:9443` → static outer pages

Every certificate verified against the system trust store. "Cross-site" below means the outer page is on
`127.0.0.1` and the app on `localhost` (0.12) or `192.168.1.244` (0.11): different sites, so Safari treats the
app as a third-party frame. "Same-site" means the outer page is the same host on port 9443.

| # | Behavior | 0.12.0a2 | 0.11.0 |
|---|---|---|---|
| H1 | First-party `https://localhost`: cookie, state over 2 reloads, uploads | PASS. Only `__Host-…; SameSite=None; Secure; Partitioned` is issued; Safari keeps and sends it; counter 1, 2, 3; 3 of 3 uploads 200. | n/a (no cookie) |
| H2 | Cross-site HTTPS iframe: cookie, state over 2 iframe reloads, uploads | PASS. Safari stores the partitioned `__Host-` cookie inside the third-party frame and sends it on the socket and uploads; counter 1, 2, 3, same token; 3 of 3 uploads 200. | PASS (counter 1, 2, 3; 3 uploads) |
| H3 | Same-site cross-origin HTTPS iframe | PASS (same as H2) | PASS |
| H4 | Session renewal inside the cross-site iframe (`session_token_ttl=40`, refresh 10 s) | PASS. A visible iframe renews every 10 s; each renewal sends the previous partitioned cookie and gets a new one; the ticker ran 70 s, past the 40 s TTL, on one token without a reset. | not applicable |
| H5 | Backend restart while the cross-site iframe is open (8 s down, same key, Redis) | PASS. Reconnected 1 s after the server was up with the partitioned cookie, same token; ticks clicked during the outage were delivered and the counter kept. | not run |
| H6 | Chromium (Electron 45) control, same cross-site page | PASS, same as H2 | not run |

Notes: twice, two renewals came within 2 s of each other (18:56:32 right after the tab became visible again, and
18:58:00/02). This is harmless and matches the a1 "renewal sometimes doubled" anomaly. An iframe in a hidden
Safari tab stops renewing like any hidden tab (finding 2); it renewed again as soon as it was shown.

So the plain-HTTP iframe failure in finding 1 does not carry over to HTTPS: on Safari 26.6.2 a cross-site
HTTPS embed keeps its session through partitioned cookies.

## WebDriver follow-up (after Masen turned on remote automation)

Run 19:18 to 19:25 PST through `safaridriver` (`wd.py`, stdlib W3C client), which gives a fresh, throwaway
Safari profile with no cookies from earlier runs. Same apps as above (0.12.0a2 prod on 8312, 0.11.0 prod on 8313,
HTTPS through Caddy).

| # | Behavior | Result |
|---|---|---|
| W1 | Fresh profile, `?auto=2` on `http://localhost`, `http://127.0.0.1`, `http://192.168.1.244` (0.12.0a2 prod): Safari's cookie jar and the page itself | PASS. The DOM reads `count 3`, `uploads 3` on all three hosts. WebDriver's cookie list holds only `reflex_session_051a7f26b350` (HttpOnly, not Secure, SameSite=Lax); no `__Host-` cookie, even on localhost and 127.0.0.1 where `window.isSecureContext` is true. Screenshot `w1_lan.png`. |
| W2 | What a user sees in the plain-HTTP cross-site iframe (finding 1) | Confirmed: on 0.12.0a2 the frame shows a red toast "Upload failed. Your session has expired. Reload the page and try again." and stays at `count 1`, `uploads 0` after two reloads (`w2_embed12_http_first.png`). 0.11.0 in the same frame: `count 3`, `uploads 3`, no toast. |
| W3 | A frozen background tab after a server restart, once the user returns to it | PASS, same as 0.11.0. Both ticking tabs were sent to the background, stopped running within about 10 s, and stayed disconnected for 30 s after a restart of both servers. Selecting each tab again reconnected it in the same second with the same token; ticks and the counter continued (0.12: ticks 6 → 7, count 1 → 2 by the reconnect's on_load; 0.11 identical). |
| W4 | HTTPS cross-site iframe in a fresh profile (0.12.0a2 and 0.11.0) | PASS. The frame reads `count 3`, `uploads 3`, no toast, on both; the server saw the partitioned `__Host-` cookie on every 0.12 upload. WebDriver's cookie list for the frame shows only the top-level site's cookies, so it cannot display partitioned third-party cookies; the server log is the evidence there. |

The automation window was hidden partway through (from about 19:23), so the W3 and W4 screenshots came out black
and are not included; their results come from the DOM and the server logs.

## Firefox (added 21:30 to 21:35 PST)

Firefox was already installed; there is no geckodriver, and I installed nothing. I drove Firefox through its
built-in automation port (Marionette, `mn.py`, a stdlib client), headless, with a fresh throwaway profile.
Cookie settings were Firefox's defaults, which I read from the running browser:
- Enhanced Tracking Protection "Standard".
- Total Cookie Protection (`network.cookie.cookieBehavior` 5).
- CHIPS on.
- OS root store trusted, so the Caddy certificates verified.

I turned off Marionette's own automation preference overrides (`remote.prefs.recommended` false). Cookie names, flags and
partition keys below come from Firefox's own cookie store. I ran the same apps and pages as above, plus two new
outer pages that frame the app by LAN address (`embed12lan.html`, `embed11lan.html`).

Launching Firefox applied an update that Masen's Firefox had already downloaded, so this ran on Firefox 159.0
(it was 158.0.1). The updater then relaunched Firefox once in a visible window, using the test profile, and I closed it.

| # | Behavior | 0.12.0a2 | 0.11.0 |
|---|---|---|---|
| F1 | `http://localhost`, dev (3311/8311) | PASS. Count 3 after two reloads, same token; 3 of 3 uploads 200. Firefox keeps both cookies, `__Host-reflex_session_…` (Secure, SameSite=None, partitioned under `http://localhost`) and `reflex_session_…` (Lax), and sends both, so the server reads `__Host-`. Unlike Safari, Firefox stores the `Secure` cookie on `http://localhost`. | n/a |
| F2 | `http://127.0.0.1`, dev | PASS, same as F1 | n/a |
| F3 | `http://192.168.1.244`, dev | PASS. Count 3, 3 of 3 uploads 200. Not a secure context, so only the plain cookie is kept and sent. Warning logged once. | n/a |
| F4 | Prod 8312 (Redis, 8 workers) on localhost, 127.0.0.1 and the LAN IP | PASS. Count 3 on each host, 9 of 9 uploads 200; same cookie pattern as F1 to F3. Warning logged 3 times for the one LAN visit (once per worker that served it). | PASS on localhost and LAN (count 3, 3 uploads each) |
| F5 | Plain-HTTP cross-site iframe, app on `localhost` (outer page `http://127.0.0.1:9400`) | PASS, unlike Safari. Firefox keeps the `__Host-` cookie in the frame's partition because `http://localhost` is a secure context; count 3, 3 of 3 uploads 200. | PASS |
| F6 | Plain-HTTP cross-site iframe, app on the LAN IP (`http://192.168.1.244:8312`) | FAIL, the same failure as finding 1. The frame keeps neither cookie: each reload gets a new token (count 1), each upload returns 403, and the frame shows "Upload failed. Your session has expired. Reload the page and try again." (`ff_ifr12_lan_toast.png`). | PASS (count 3, 3 uploads) |
| F7 | HTTPS first-party `https://localhost` | PASS. Only `__Host-` is issued and kept; count 3, 3 of 3 uploads 200. | n/a |
| F8 | HTTPS cross-site iframe (outer `https://127.0.0.1:9443`, app `https://localhost`), the flexgen builder setup | PASS. The `__Host-` cookie is stored partitioned under `https://127.0.0.1`, separate from the first-party one; count 3, 3 of 3 uploads 200. | PASS (count 3, 3 uploads) |
| F9 | HTTPS same-site iframe (`https://localhost:9443` framing `https://localhost`) | PASS. The frame shares the first-party partition, so it continued the F7 session (same token, count 4, upload 4 returned 200). The tab's sessionStorage already held the reload count, so the frame did not repeat the reload loop. | PASS (count 3, 3 uploads) |

Not run in Firefox: reconnect after a restart, back/forward cache and hidden-tab behavior. Headless Firefox uses
the same cookie and network code as a windowed one, but it has no real window to hide.

## Findings

### 1. A plain-HTTP cross-site iframe loses state on every reload and every upload returns 403 (Safari, and Firefox for a non-loopback app host; regression from 0.11.0)

Parent page `http://127.0.0.1:9400/embed12.html` embeds `http://localhost:8312/?auto=2` (prod build).

- 0.12.0a2: the iframe sends no session cookie on any request. Each iframe reload starts a new session
  (counter 1 each time, new client token), and each `POST /_upload` returns 403. The page's console has only
  `Upload error: HTTP error! status: 403`; by the prod frontend's code path the toast reads "Your session has
  expired. Reload the page and try again.", which a reload does not fix. The server logs nothing.
- 0.11.0, same setup (`embed11.html`, port 8313): counter 1, 2, 3 across reloads, 3 of 3 uploads succeed.

Both cookies fail here: the `Secure` one cannot exist over http, and a `SameSite=Lax` cookie is not sent in a
cross-site iframe. An HTTPS embed uses the `SameSite=None; Secure; Partitioned` cookie instead, and that
works in Safari 26.6.2 (H2 above) and Firefox 159 (F8).

Firefox shows the same failure when the framed app is on a LAN address (F6). When the framed app is on
`http://localhost`, Firefox works (F5), because it stores `Secure` cookies there. Severity: low, limited to plain-HTTP embeds such as intranet dashboards
framed by another intranet tool. Cheap mitigations: name third-party cookie blocking or plain-HTTP embedding in
the 403 upload message, or have the frontend log one console error when it is in a cross-site frame and the
cookie exchange returned 200 but later requests carry no cookie.

### 2. Safari freezes hidden tabs, which then miss a server restart until shown (same as 0.11.0; informational)

Background tabs' timers slow from every 3 s to every 15 to 35 s, and after about one to two minutes hidden the
tab stops running entirely (beacon heartbeats stop). A frozen tab does not notice a backend restart and stays
disconnected until it is shown again; one tab came back on its own at 18:24:11 with its counter and ticks
intact, presumably when it became visible, which matches `checkVisibility` in `state.js`. A side-by-side run
froze the 0.11.0 and 0.12.0a2 tabs at the same point, so this is Safari behavior, not a regression.

### 3. Minor

- Prod with the default 8 workers prints the plain-HTTP warning up to once per worker: 6 identical warnings in
  the curl probe, 3 from one Safari LAN visit. As documented, but noisy.
- `reflex init` in a plain pip venv says "Install dependencies from `requirements.txt` with `uv pip install -r
  requirements.txt` (or your preferred installer) before running `uv run reflex run`."; the `uv run` part
  does not apply to a pip user.

## Not covered

- **Safari "Block all cookies"** (FINDING-007): needs a Safari privacy setting changed; I did not change it.
- **iOS `rx.download`** (#7853): no Xcode or `simctl` on this Mac, so no iOS Simulator.
- **Screenshots**: only from the WebDriver run (W1, W2) and the Firefox run (`shots/ff/`); earlier UI text was inferred from the frontend code, and W2 confirmed it.
- **Firefox**: reconnect, back/forward cache and windowed (non-headless) behavior.

## Left on the Mac

About 20 Safari tabs (http and https on localhost, 127.0.0.1 and 192.168.1.244), and test cookies
`reflex_session_*` for those hosts (HttpOnly, 7-day expiry). All test servers, Caddy, Redis on 6391 and the
helper servers are stopped. Firefox was updated from 158.0.1 to 159.0 by its own pending update when I launched it;
Masen's Firefox profile was not used, and the throwaway test profile is in the scratch folder. Caddy issued leaf certificates for localhost, 127.0.0.1 and 192.168.1.244 into its
default storage (`~/Library/Application Support/Caddy/certificates/local/`) and, as routine maintenance, deleted
an already expired leaf for 100.127.195.100 there. Scratch work is under `/private/tmp/claude-502/s/235304096123/scratchpad/`.
