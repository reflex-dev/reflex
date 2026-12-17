# sessions-urls — reflex 0.12.1a1 (2026-12-16, macOS host)

Scope: #8187 (`router.session.backend_url`, `BackendEndpointVar`, backend-resolved `rx.download` / `rx.redirect`),
#8216, #8217, #8218, #8219, #8221, #8265; re-verify SESS-01/09, SESS-06/16, SESS-16 fixation.

Venvs: `$SB/envs/new` (reflex 0.12.1a1, reflex-base 0.12.1a1, reflex-components-core 0.12.1a1), `$SB/envs/prev`
(0.12.0 everywhere), `$SB/envs/driver` (playwright bundled Chromium). Ports 3100-3119 / 8100-8119.
Work dir `W=$SB/apps/sessions-urls`; `app_new` / `app_prev` are copies of `src/suapp`.

## Files

| file | what |
|---|---|
| `src/suapp/` | the app: every way of returning `rx.download` / `rx.redirect` with `rx.get_upload_url` from a handler (plain, `+`, f-string, `self` var, class var, yield, background, chained, upload handler buffered and streaming), the same from frontend triggers, `call_script` / `set_clipboard` / `toast` with an upload url, a handler that records what it sees of the router (`#seen`), per-page `on_load` counters, `/api/ctxinfo` |
| `drivers/d_urls.py` | clicks every button on one page URL in Chromium; records the frontend event the backend sent, the download Chromium started, the url afterwards, console, 4xx/5xx |
| `drivers/cmp.py` | diffs two `d_urls.py` outputs button by button |
| `drivers/d_hostile.py` | forges `backend_url` in the socket.io CONNECT packet (`route_web_socket`) and the `Reflex-Backend-Url` upload header for 42 hostile values, with an honest second context re-checked after each |

## Rerun

```bash
export SB=<scratch>; W=$SB/apps/sessions-urls
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$HOME/.bun/bin:$PATH
EXPECT_VENV=new $SB/bin/srv_start.sh $SB/envs/new $W/app_new $W/logs/dev_new.log http://localhost:3100/ 400 -- run --frontend-port 3100 --backend-port 8100 --loglevel debug
cd $W/drivers && $SB/envs/driver/bin/python -I d_urls.py http://localhost:3100/ $W/hello.txt --out $W/out/urls_dev_new_localhost.json
# same with prev / app_prev, then:
python3 cmp.py $W/out/urls_dev_prev_localhost.json $W/out/urls_dev_new_localhost.json
$SB/envs/driver/bin/python -I d_hostile.py http://localhost:3100/ $W/hello.txt --out $W/out/hostile_dev_new.json
```

## Results

### 1. dev, split ports (3100 / 8100), page on localhost — new vs prev (`out/urls_dev_*_localhost.json`)

- `router.session.backend_url` = `http://localhost:8100/` rendered, in socket handlers, and in upload handlers
  (buffered and streaming); the upload carries `Reflex-Backend-Url: http://localhost:8100/`.
- Handler-returned `rx.download(url=rx.get_upload_url(...))`: plain, `+ "?v=3"`, `self.fname`, a name with a space,
  from a `yield`, a background task, a chained handler, and from buffered / streaming upload handlers: the event now
  carries `http://localhost:8100/_upload/hello.txt` (prev: the source text `(getBackendURL(env.UPLOAD)+"/hello.txt")`).
  Chromium downloads the same url and bytes on both versions. PASS, no regression.
- Handler-returned `rx.redirect(rx.get_upload_url(...))` (with and without `is_external`, and from an upload handler):
  new reaches the file; prev navigated to a 404 (the source text as a path). Improvement.
- 0.12.0-style plain strings: `rx.download(url="/_upload/hello.txt")` (handler and frontend trigger),
  `rx.download(data=...)`, `rx.redirect("/other?...")`, `replace=True`, `rx.redirect(self.target)`, frontend
  `rx.redirect(State.var)` / f-string / `rx.cond`: identical on both. PASS.
- Same on both versions (context, not regressions):
  - `rx.download(url=f"{rx.get_upload_url('hello.txt')}?v=2")` in a handler raises
    `ValueError: The URL argument should start with a /` (an f-string of a Var is a plain `str` there); `+ "?v=2"` works.
  - `rx.download(url="http://localhost:8100/_upload/hello.txt")` (absolute string) raises the same ValueError.
  - `rx.call_script` / `rx.set_clipboard` / `rx.toast` returned from a handler with `rx.get_upload_url(...)` fail in the
    browser with `ReferenceError: env is not defined` (the source text runs in `state.js`, which has no `env` binding in
    eval scope).
  - `rx.download(url=rx.get_upload_url(S.fname))` (class var) from a handler is refused with a console error (new text:
    "Blocked _download of an upload url the backend could not resolve."); `rx.redirect(S.target)` from a handler
    navigates to the var's JS name (404).

## More files

| file | what |
|---|---|
| `drivers/d_upload_probe.py` | upload endpoint with a real browser session: cross-client forging (victim's token, no / attacker's cookie), #8217 malformed multipart bodies, forged / missing `Reflex-Backend-Url` on the client's own uploads |
| `drivers/d_proxy.py` | one deployment shape end to end (session exchange, cookies, reload / nav / back, upload, reported backend url, downloads, redirects, `/other` without trailing slash, second context); `--map host=ip:port` gives the page a :443 URL without binding 443 |
| `drivers/d_cookie_matrix.py`, `g2_xsite.py` | the `fixtures/sessions` drivers, adapted to bundled Chromium (and a host-resolver argument for g2) |
| `drivers/d_embed.py` | #8265: upload 403 toast, top level and in a cross-site iframe |
| `drivers/d_restart.py` | one tab across a dev hot reload and a full restart (#8219 wording) |
| `drivers/d_rehydrate.py` | Redis: delete the client's state keys with the tab open on `/other`, then upload-first or click-first |
| `drivers/d_timing.py`, `summ.py`, `caddy_up.sh` | helpers |
| `caddy/c_hostrw.Caddyfile` | Host-rewriting TLS proxy (3110), attacker site (3113), pass-through proxy (3114) in front of prod on 3101 |
| `caddy/c_static.Caddyfile` | static exports on 3112 / 3115 (plain HTTP) and the `backend_path=/api` origin on 3111 |

Driver caveat: `d_urls.py` outputs recorded before its fix (`urls_dev_*`, `urls_prod_new_*`) read `url_after` and `bu`
without pumping Playwright events, so those two fields are stale there (`bu` empty in prod, `url_after` unchanged after
a redirect). The `event` and `downloads` fields are reliable; `d_timing.py` and `d_proxy.py` confirm the rendered value
and the redirects.

## Results (continued)

### 2. dev, page on 127.0.0.1 (`out/urls_dev_new_127.json`)

`backend_url` = `http://127.0.0.1:8100/` (differs from the configured `http://localhost:8100`); every handler-returned
download / redirect, chained and background ones included, carries `http://127.0.0.1:8100/_upload/...`. PASS.

### 3. Hostile `backend_url` (`out/hostile_dev_new.json`, 42 values, dev new)

- Refused (recorded as `""`, downloads fall back to the configured url): `javascript:`, `data:`, `ws:`, `ftp:`, `file:`,
  scheme-relative, no trailing slash, userinfo (`@`, also after a backslash), raw CR/LF, tab, space, NUL, non-ASCII host,
  2049 characters, `?`, `#`, port 99999 / `abc`, empty host, unbalanced `[`, empty, number, list, dict, null, bool.
- Accepted as documented (shape only): any other http(s) origin, `https://evil.example/a/b/`, `HTTP://EVIL.example/`,
  `http://evil.example\.localhost:8100/`, percent-encoded CR/LF, paths holding `"><svg/onload=...>`, `'`, backticks,
  `..`, `xn--` hosts, `[::1]`, exactly 2048 characters. These reach only the forging client's own state, its own
  rendered `router.session.backend_url` (React text, no markup executed, no dialog), and its own `_download` /
  `_redirect` events (`http://evil.example/.../_upload/hello.txt`). A value containing `getBackendURL(env.` makes that
  client's own downloads refuse ("Blocked _download of an upload url the backend could not resolve.").
  For accepted values the driver's page really navigates to the forged origin, so several `A_events` / `B_*` fields of
  those rows are driver timeouts; `source_text`, the rendered and handler values, and section 4 show the flow.
- The honest second context was `clean` after every one of the 42 values (rendered value, handler value, download url).
- Nothing of the forged value is written to the server log at `--loglevel debug` (0 lines matching `evil`).
- Forged `Reflex-Backend-Url` on the client's own upload: same validation; the value is merged into that client's
  state, the upload handler and its `rx.download` see it, and the next websocket event restores the socket's value.

### 4. Upload endpoint (`out/upload_probe_dev_{new,prev}.json`)

- Cross-client: the victim's client token with no cookie, or with the attacker's own session cookie, and
  `Reflex-Backend-Url: http://evil.example/` -> 403 "The session does not authorize this client token." on both
  versions; the victim's `backend_url` and download url unchanged. PASS.
- #8217 (control reproduced on prev): a plain form field named `files` (alone, after a file, before a file, or as a
  urlencoded body) -> new 400 `Each files part must be a file.`, no traceback, field content not logged; prev 500 with a
  traceback ending `UploadValueError: Uploaded file is not an UploadFile.SECRET-FIELD-CONTENT-12345`
  (`logs/dev_prev_probe_8217_traceback.txt`). FIXED.
- Same on both versions: a streaming handler given a plain `files` field answers 202 `{}`; a non-upload handler name
  answers 500 with an `UploadValueError` traceback (no body content); empty / JSON / part-less bodies call the handler
  with no files (200).
- Minor, new only: an upload WITHOUT a valid `Reflex-Backend-Url` (a non-browser client, or a frontend older than
  0.12.1) has no value of its own, so `self.router.session.backend_url` in the handler is whatever the state last held
  (the socket's value, or a value an earlier upload reported) while `rx.download(url=rx.get_upload_url(...))` from the
  same handler falls back to the configured `api_url`: the two disagree (`own_then_no_header`, `own_no_header_dl`).

### 5. prod single port 3101 (`out/urls_prod_*`, `cookie_prod_new.txt`)

- new vs prev on localhost: every download identical; handler `rx.redirect(..., is_external=True)` to an upload url now
  works (prev: nothing). `backend_url` and every resolved url follow the page host: `http://localhost:3101/`,
  `http://127.0.0.1:3101/`, `http://192.168.0.105:3101/`. PASS.
- Same on both: a non-external redirect or `rx.link` to a same-origin upload url is a client-side navigation to
  `/_upload/hello.txt` (the app's 404 page), as the PR says.
- #8216 (control reproduced on prev): `GET /other` -> 307 `Location: /other/` (prev `http://localhost:3101/other/`, and
  `http://internal-upstream:9999/other/` with a rewritten Host); query kept (`/other/?x=1&y=%20z`);
  `//evil.example/../other` -> `/evil.example/../other/` (no protocol-relative Location); same through the
  Host-rewriting Caddy. FIXED.

### 6. Proxies and exports (new)

- Host-rewriting Caddy on TLS (`header_up Host {upstream_hostport}`), `trusted_proxy_hops=1`, no `api_url`
  (`out/proxy_hostrw_new_h1.txt`): session POST 200, `__Host-` cookie, count 3 across reload / nav / back, upload 200,
  second context fresh; backend sees `host=127.0.0.1:3101` and reports `backend_url=https://app.qa.test/`; all
  downloads `https://app.qa.test/_upload/hello.txt` with the right bytes; `/other` -> `/other/` stays on the origin. PASS.
- Fixation (`out/G2_new.txt`): attacker page on another site, stolen bootstrap credential, with and without
  `X-Forwarded-Host`, pass-through proxy, hops 1: 403 "Session exchange requires a trusted Origin." under
  `cors_allowed_origins="*"`, failed preflight without it; no cookie planted. Identical to `expected/browser-0.12.0.txt`.
  (The curl lines in that file are not comparable with the fixture's table: my proxy listens on 3114 while the page
  origin has no port.) No positive control (the a3 build) was run.
- Static export (`api_url=http://localhost:8103` baked in) served by Caddy on plain HTTP 3112, backend-only prod on 8103
  with the default config and the page origins in `cors_allowed_origins` (`out/proxy_split_new_*.txt`): pages on
  127.0.0.1, 192.168.0.105 and localhost report `http://<page host>:8103/`; uploads carry the header; every
  handler-returned url is `http://<page host>:8103/_upload/hello.txt`, bytes correct. Without the origins listed the
  backend refuses the websocket with an accurate warning. PASS. Not run on prev.
- `backend_path=/api`: static export + backend-only on 8102 behind one Caddy TLS origin (`out/proxy_bp_new.txt`):
  `backend_url=https://app.qa.test/api/`, downloads `https://app.qa.test/api/_upload/hello.txt`, session / reload / nav
  / upload fine. PASS. Not run on prev.
- Environment note: `getBackendURL` drops the port on an https page (identical code on prev, `out/getBackendURL_new.js`),
  so a TLS proxy on a non-443 port cannot work without `api_url`; the drivers map `app.qa.test:443` to the real port
  inside Chromium instead of binding 443.

### 7. Cookie matrix (SESS-01 / SESS-09)

- dev (3100 / 8100) and prod single port (3101), pages on localhost / 127.0.0.1 / 192.168.0.105
  (`out/cookie_dev_new.txt`, `cookie_prod_new.txt`): identical to `expected/cookie-0.12.0.txt` — both cookies on
  loopback, only the plain `SameSite=Lax` cookie on the LAN page (`__Host-` blocked: `InvalidPrefix`), the not-Secure
  warning once, count 3 across reload / nav / back, upload 200, new tab 0 -> 1. No cross-site console warning. SESS-01 holds.
- SESS-09 shape, dev with `api_url=http://192.168.0.105:8100` (`out/cookie_dev_lanapi_{new,prev}.txt`): pages on
  localhost / 127.0.0.1 still lose both cookies (count 0 after reload, upload 403) on both versions; new now logs in the
  browser console (#8218): "The browser will not keep the session cookie because this page (localhost) and the backend
  (192.168.0.105) are different sites over plain HTTP. Open the app at http://192.168.0.105:3100/." The suggested URL
  works (third row). prev logs nothing. STILL BROKEN, CHANGED (now explained).

### 8. Messages

- #8218: fires only in the SESS-09 shape above; not on localhost / 127.0.0.1 / LAN pages with the default api_url, in
  dev or prod, nor on the split export. It appears twice in one driver run because the driver reloads the page (once
  per page load).
- #8219 dev: "Warning: REFLEX_SECRET_KEY is not set, so Reflex generated a temporary key: browser sessions reset when
  the backend restarts, and backend processes that do not share the key reject each other's sessions."
  (prev: "REFLEX_SECRET_KEY is not set; browser sessions reset when `reflex run` restarts.") Checked: a hot reload keeps
  the session (count 4, same token), a full restart resets it (new token) on both versions (`out/restart_*.txt`).
  The prod text is unchanged from prev ("... ALL BROWSER SESSIONS RESET ON EVERY RESTART ...").
- #8221: `REFLEX_SECRET_KEY=short reflex run` (dev, prod, backend-only; also 31 bytes, and a 32-byte key followed by a
  short one) exits 1 with two lines: "REFLEX_SECRET_KEY keys must each be at least 32 bytes. Generate one with:" /
  `python -c "import secrets; print(secrets.token_hex(32))"`. prev: a traceback ending in the ValueError
  (`logs/key_short_dev_{new,prev}.log`). 16 two-byte characters (32 bytes) and 32 ASCII characters start. An empty or
  blank value counts as unset.
- #8265 is prod only (dev shows the server's words: "The server rejected the upload (403): The session does not
  authorize this client token."). prod new, app at `http://192.168.0.105:3101/` in an iframe of a page on
  `http://localhost:3112` (`out/embed_prod_new.txt`, screenshot): "Upload failed. Your session may have expired. Reload
  the page and try again. If this frame cannot keep a session over HTTP, open the app directly or use HTTPS." — reload
  still 403, opening directly works, so the text is accurate. Top level (cookies cleared) keeps "Your session has
  expired. Reload the page and try again." and a reload fixes it. A loopback app in a cross-site iframe uploads fine
  (partitioned `__Host-` cookie). prev shows the short text in the iframe too (`out/embed_prod_prev.txt`).

### 9. State expiry with Redis, prod, 2 workers (`out/rehydrate_{new,prev}.txt`)

Tab open on `/other`, the client's two state keys deleted, then (A) upload first, (B) click first: identical on new and
prev. (A) the upload runs no `on_load`; the next click runs `on_load_other` once, never the index page's. Same on both:
that first upload's handler sees an empty router (`path=''`, no token, no headers).

## Cleanup

All servers, both Caddy instances and Redis stopped; nothing listens on 3100-3119 / 8100-8119; `.web`, `.states`,
static exports and Caddy data removed.

## Rerun, other shapes

```bash
# prod single port (add QA_HOPS=1 behind the Host-rewriting proxy, QA_CORS='*' for the fixation run)
EXPECT_VENV=new $SB/bin/srv_start.sh $SB/envs/new $W/app_new $W/logs/prod_new.log http://localhost:3101/ 400 -- run --env prod --single-port --frontend-port 3101 --backend-port 3101
curl -s --path-as-is -D - -o /dev/null http://localhost:3101/other            # #8216
$W/drivers/caddy_up.sh c_hostrw                                               # Caddyfiles: replace $W with the work dir
$SB/envs/driver/bin/python -I d_proxy.py https://app.qa.test/ $W/hello.txt --map app.qa.test=127.0.0.1:3110
$SB/envs/driver/bin/python -I g2_xsite.py https://pass.qa.test https://evil.qa-other.test/evil.html "MAP pass.qa.test 127.0.0.1:3114, MAP evil.qa-other.test 127.0.0.1:3113"
# exports: (cd $W/app_new && QA_API_URL=http://localhost:8103 reflex export --frontend-only --no-zip) -> copy .web/build/client to $W/static/split_new
#          QA_BACKEND_PATH=/api for static/bp_new; embed.html (iframe whose src is ?src=) goes into static/split_new
QA_CORS=http://127.0.0.1:3112,http://192.168.0.105:3112,http://localhost:3112 ... run --env prod --backend-only --backend-port 8103
QA_BACKEND_PATH=/api ... run --env prod --backend-only --backend-port 8102    # page https://app.qa.test/ --map app.qa.test=127.0.0.1:3111
$SB/envs/driver/bin/python -I d_cookie_matrix.py http://<host>:<page port>/ http://<host>:<backend port> $W/hello.txt
QA_API_URL=http://<LAN ip>:8100 ... run --frontend-port 3100 --backend-port 8100          # SESS-09 / #8218
$SB/envs/driver/bin/python -I d_embed.py http://<LAN ip>:3101/ http://localhost:3112/embed.html http://localhost:3101/ http://127.0.0.1:3112/embed.html $W/hello.txt $W/out
REFLEX_SECRET_KEY=short $SB/envs/new/bin/reflex run --frontend-port 3100 --backend-port 8100   # #8221
redis-server --port 8119 --save '' --appendonly no &   # then REFLEX_REDIS_URL=redis://localhost:8119 GRANIAN_WORKERS=2 prod, d_rehydrate.py http://127.0.0.1:3101/ $W/hello.txt 8119
```
