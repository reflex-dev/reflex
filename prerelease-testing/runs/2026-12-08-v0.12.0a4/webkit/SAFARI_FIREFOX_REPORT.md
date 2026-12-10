# Safari and Firefox session matrix on reflex 0.12.0a4 (Masen's Mac)

Run 2026-12-08, 16:50 to 17:30 PST on qa-mac. macOS 26.6.2, Safari 26.6.2, Firefox 159.0.

Packages, from PyPI into a fresh uv venv on Python 3.13:

- reflex 0.12.0a4 and reflex-base 0.12.0a4.
- reflex-components-core 0.12.0a2 and reflex-components-markdown 0.10.1a2, pinned explicitly. Without the pins,
  the venv would keep the a1 components.

Baselines and controls: reflex 0.11.0 for the plain-HTTP baseline apps, and the a3 venv from the previous run for
controls. LAN address 192.168.1.244. The previous run on a3 is `SAFARI_FIREFOX_0.12.0a3.md`; the harness is the same.

## Verdict

No regressions against a3. All three browser-side changes in a4 work in both browsers.

- **Session matrix:** every case that passed on a3 passes on a4 in Safari and Firefox. The only failures are the known
  plain-HTTP cross-site embeds (FINDING-027), the same cases as before.
- **FINDING-041 (#8186):** a proxy that rewrites `Host` and sends `X-Forwarded-Host` now keeps sessions and uploads,
  with `trusted_proxy_hops=1`. That holds first party, in a cross-site iframe, in a same-site iframe, through renewal
  and through a restart.
  - Control: the same app on a3 fails (session 403, new token each reload, uploads 403).
  - Control: a4 with `trusted_proxy_hops=0` refuses the websocket and logs the hint to set `trusted_proxy_hops`.
- **#8185:** state-dependent `rx.html` and `rx.markdown` are sanitized in dev and prod.
  - The prerendered prod page holds an empty placeholder.
  - Neither browser logs a hydration error.
  - Literal HTML and `sanitize=False` still run.
  - KaTeX and footnote links still work.
- **#8183:** `rx.redirect` and `rx.download` refuse `javascript:` and `data:` redirects, `javascript:` downloads, and the
  injected upload-url string. Each refusal logs its documented console message. Valid redirects, upload-url downloads
  and `data=` downloads still work.

## Session matrix (same cases as a3)

The HTTPS 0.11.0 baseline (old H4 and H5) was dropped this round to free `https://192.168.1.244` for the
Host-rewriting proxy. It passed in both earlier runs and does not depend on the reflex version under test.

| # | case | Safari a3 | Safari a4 | Firefox a3 | Firefox a4 |
|---|---|---|---|---|---|
| P1-P3 | dev on `http://` localhost, 127.0.0.1, LAN IP | PASS | PASS | PASS | PASS |
| P4-P6 | prod 8312 (Redis, 8 workers) on the same three hosts | PASS | PASS | PASS | PASS |
| P7-P8 | 0.11.0 prod, localhost and LAN | PASS | PASS | PASS | PASS |
| I1 | plain-HTTP cross-site iframe, app on `localhost` | FAIL (FINDING-027) | FAIL, same | PASS | PASS |
| I2 | plain-HTTP cross-site iframe, app on LAN IP | FAIL (FINDING-027) | FAIL, same | FAIL (FINDING-027) | FAIL, same |
| I3-I4 | 0.11.0 in the same iframes | PASS | PASS | PASS | PASS |
| H1-H3 | `api_url` set behind Caddy: first party, cross-site iframe (the app-builder setup), same-site iframe | PASS | PASS | PASS | PASS |
| N1-N3 | no `api_url`, single port behind Caddy (FINDING-021): first party, cross-site, same-site | PASS | PASS | PASS | PASS |
| C1-C3 | no `api_url`, production-compose setup (static export plus `--backend-only`): first party, cross-site, same-site | PASS | PASS | PASS | PASS |
| X1-X3 | **new**: Caddy rewrites `Host` to the upstream (`header_up Host {upstream_hostport}`) and sends `X-Forwarded-Host`, `trusted_proxy_hops=1`, no `api_url`: first party, cross-site iframe, same-site iframe | n/a | **PASS** | n/a | **PASS** |

A pass means:

- The page shows `count 3` and `uploads 3`, with no toast.
- The server saw on_load 1, 2, 3 on one client token, and 3 uploads returned 200.

The cookie pattern is unchanged from a3:

- Safari keeps only the plain cookie over plain HTTP, even on localhost.
- Firefox keeps both cookies on loopback and only the plain cookie on the LAN IP.
- Over HTTPS, both browsers keep only the `__Host-` cookie, partitioned in a cross-site frame. For example, Firefox
  keys X2's cookie under `(https,127.0.0.1)`.

In I1 and I2, the toast still says "Upload failed. Your session has expired. Reload the page and try again."

### FINDING-041 controls

| build | `trusted_proxy_hops` | Safari X1 / X2 | Firefox X1 / X2 | backend log |
|---|---|---|---|---|
| a4 | 1 | PASS / PASS | PASS / PASS | nothing |
| a3 | 1 | FAIL / FAIL: session 403, count 1 every reload, uploads 403 | FAIL / FAIL, same | `Refused a browser session to the page at 'https://192.168.1.244' ...`, once per worker |
| a4 | 0 | X1 FAIL: websocket refused, page never connects (count 0) | X1 FAIL, same | `... ignored as trusted_proxy_hops is 0 ... set trusted_proxy_hops (REFLEX_TRUSTED_PROXY_HOPS) ...` |

Over 75 s with hops 0, Safari retried the websocket 41 times and Firefox 12 times. That is the expected
misconfiguration path, and the log line says how to fix it.

## a4 features (new page `/feat`, dev on 3320 and prod on 8319, both browsers)

All 14 checks passed in Safari prod, Safari dev, Firefox prod and Firefox dev. Every payload sets a `window` flag if
it runs.

**#8185, sanitizing:**

- State payloads, set both as a state default (prerendered in prod) and in `on_load`, did not run:
  - `rx.html`: `<img onerror>`.
  - `rx.markdown`: `<iframe srcdoc="<script>">`.
- The sanitized `rx.html` output is exact:
  - Default: `<b>bold</b><img src="x">`. The `style` attribute is dropped, and so is the `<style>` element (the body
    outline it set is `none`).
  - Dynamic: `<i>dyn</i><img src="y">`.
- The markdown iframe is gone in the default and dynamic cases. KaTeX renders. The footnote link
  `#user-content-fn-1` finds its target.
- The literal `rx.html` (trusted), `rx.html(..., sanitize=False)` and `rx.markdown(..., sanitize=False)` payloads did
  run. That is expected, and it shows the checks can detect a payload that runs.
- The prod page as served (curl) has an empty `<div id="h_default">` placeholder and neither payload anywhere in it.
- No console errors before the clicks in either browser. In prod, an inline script in the prerendered body records
  console errors from the first parse, so hydration errors would have shown here.

**#8183, script urls:**

- Ten buttons, in order, logged exactly these 8 console errors:
  - `Blocked _redirect with a javascript: url.` for `rx.redirect("javascript:...")`.
  - The same message for `" JaVaScRiPt:..."`.
  - `Blocked _redirect with a data: url.`
  - `Blocked _redirect with a javascript: url.` for a `?next=` query value redirected from a backend handler.
  - `Blocked _download with a javascript: url.` for a backend handler's `rx.download(url=rx.Var.create("javascript:..."))`.
  - `Blocked _download of an upload url that is not a string concatenation.` for
    `"/files/;...;getBackendURL(env.UPLOAD)"`.
  - `Blocked _redirect with a javascript: url.` for `rx.redirect(State.var)` on the frontend.
  - `Blocked _download with a javascript: url.` for `rx.download(url=State.var)` on the frontend.
- No flag ran and the page did not navigate.
- A Python handler returning `rx.download(url="javascript:...")` as a plain `str` never reaches the browser:
  `rx.download` raises `ValueError: The URL argument should start with a /`, as it did before a4.
- Valid cases still work:
  - `rx.download(url=rx.get_upload_url("a.txt"))` resolves to `http://localhost:8319/_upload/a.txt`, which returns
    200 `hello a`.
  - `rx.download(data=..., filename="h.txt")` produces a `blob:` url that returns 200 `hello data`.
  - `rx.redirect("/other")` lands on `/other`.
- I recorded download clicks with a page hook instead of saving files, so nothing was written to `~/Downloads`.

## Timed scenarios

| scenario | Safari a3 | Safari a4 | Firefox a3 | Firefox a4 |
|---|---|---|---|---|
| Renewal in a cross-site HTTPS iframe, TTL 40 s, refresh 10 s, 70 s: tls12, tlsna, and **xfh (new)** | PASS | PASS on all three: 7 renewals, each sends the previous partitioned cookie, one token, ticks run on | PASS | PASS on all three |
| Backend down 8 s, cross-site iframe open: tls12, tlsna, and **xfh (new)** | PASS | PASS on all three: same token, ticks clicked during the outage delivered | PASS | PASS on all three |
| Prod restart, first party on the LAN IP | PASS | PASS | PASS | PASS |
| Dev hot reload | PASS | PASS | PASS | PASS |
| Back/forward cache | PASS (`persisted=true`) | PASS (`persisted=true`) | fresh load, state kept (0.11.0 same) | same as a3 |

## Logs

- The plain-HTTP warning appeared only for the LAN pages: dev once, prod 7 times across workers.
- The only traceback is the `ValueError` above, from my first version of the download test.
- No new Caddy certificates were issued.

## Not covered

- Safari "Block all cookies" (FINDING-007), which needs a change to Masen's Safari settings.
- `rx.download` on iOS (#7853), since this Mac has no simulator.
- Safari hidden-tab freezing. It is Safari behavior and identical on 0.11.0.
- An a3 control for the #8183 checks: a3's components lack `sanitize`, so the feature app does not build there. The
  `sanitize=False` payloads show the checks detect a payload that runs. #8183's own tests ran the exploit strings
  against the old frontend.

## Left on the Mac

- Every server, Caddy, Redis, the helper servers and `safaridriver` are stopped.
- Firefox profiles were throwaway and are deleted. Masen's own browser profiles were not used.
- Scratch work is under
  `/private/tmp/claude-502/-Users-<user>-code-reflex-dev-reflex/38f6ec7e-5770-5e93-9e3b-9f361ace9850/scratchpad/`
  (a3 evidence in `a3results/`).
