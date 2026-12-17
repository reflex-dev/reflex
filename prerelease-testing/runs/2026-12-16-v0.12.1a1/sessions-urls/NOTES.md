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
