<!-- target: new issue in reflex-dev/reflex; labels: release-train, priority: P3 -->
# Dev: with api_url on the LAN address and the page opened at localhost, sessions fail silently

## Problem

In dev, with `api_url` set to the machine's LAN address (`REFLEX_API_URL=http://192.0.2.2:8140`) and the page opened at the `http://localhost:3140/` that `reflex run` prints, the page and the backend are cross-site over plain HTTP. The browser refuses both session cookies: Chromium blocks the `__Host-` one with `InvalidPrefix` and the plain one with `SchemefulSameSiteLax`. So every reload starts with fresh state and every upload returns 403.

Nothing says why. The session exchange itself returns 200, the console shows only `Upload error: HTTP error! status: 403`, and the server logs nothing. 0.12.0a1 at least printed a generic startup warning about SameSite=Lax cookies, and #8132 removed it.

0.11.0 keeps state and accepts uploads in the same setup, so this is a regression, but only in dev. Opening the page at the api_url host works, and setting api_url to the LAN address is what users do to reach a dev server from another device. In prod the same setup was already refused by the origin checks on 0.11.

## Repro (0.12.0a2, Chromium)

1. `REFLEX_API_URL=http://<LAN IP>:8140 reflex run --frontend-port 3140 --backend-port 8140`.
2. Open `http://localhost:3140/`, bump a counter, reload: the counter is back at 0.
3. Upload a file with `rx.upload`: `POST http://<LAN IP>:8140/_upload` returns 403.

Driver (`d_cookie_matrix.py`) and results: [sessions_a2/NOTES.md](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-08-v0.12.0a2/sessions_a2/NOTES.md), "NEW ISSUE: dev with api_url set to the LAN address" and "VERIFICATION / ISSUE 1".

## Fix direction

A browser cannot keep a cookie from a cross-site plain-HTTP response, so the fix is a diagnostic. On a dev page served over plain HTTP whose host differs from the API host, log a console hint once: "the browser will not keep the session cookie because this page (localhost) and the backend (192.0.2.2) are different sites over plain HTTP; open the app at http://192.0.2.2:3140/".
