<!-- target: new issue in reflex-dev/reflex; labels: release-train, priority: P3 -->
# An app in a cross-site iframe over plain HTTP loses its session, and the upload 403 tells the user to reload

## Problem

A Reflex app embedded in a cross-site iframe and served over plain HTTP gets no session cookie, because browsers do not send a plain (non-`Secure`) cookie to a cross-site frame. Every reload of the frame starts a fresh session, and every `rx.upload` returns 403. The sessions guide documents the limitation ("Browsers do not send the plain HTTP cookie to cross-site iframes"), and over HTTPS all three engines keep the partitioned `__Host-` cookie and work.

What misleads is the message. A production page shows the toast "Your session has expired. Reload the page and try again." (`utils/helpers/upload.js`), and reloading never helps in this setup.

Tested on 0.12.0a2:

| browser | app on a loopback address | app on a LAN address |
|---|---|---|
| Safari 26.6.2 | fails | fails |
| Firefox 159 | passes (keeps the `Secure` cookie on loopback) | fails |
| Chromium | passes (same reason) | not tested |

0.11.0 kept state in the same frame, since it had no session cookie.

## Repro (0.12.0a2, prod)

1. Serve the app on `http://<LAN IP>:3460/` and embed it in an iframe on a page from another origin, for example `http://localhost:3461/`.
2. Bump a counter in the frame and reload the parent page: the counter is back at 0.
3. Upload a file in the frame: the toast says "Your session has expired. Reload the page and try again."

Results and screenshots: [webkit/SAFARI_RESULTS.md](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-08-v0.12.0a2/webkit/SAFARI_RESULTS.md) (Safari, Firefox) and [deploy_gaps_a2/NOTES.md](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-08-v0.12.0a2/deploy_gaps_a2/NOTES.md) section 4 (Chromium).

## Fix direction

When the upload gets a 403 on a page that is framed (`window.top !== window.self`) and served over plain HTTP, say what will help instead: "This app cannot keep a session in an embedded frame over plain HTTP. Open it directly or serve it over HTTPS." Keep the current wording for every other 403.
