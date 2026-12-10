# Safari / WebKit results on 0.12.0a2 (relayed from thread "Validate Safari behavior on 0.12.0a2", Masen's Mac)

Safari 26.6.2, reflex 0.12.0a2, compared with 0.11.0. Run on Masen's Mac by that thread; this file records its summary as
relayed on 2026-12-08 02:37 and 02:59 UTC. The raw logs stay with that thread.

| behavior | result |
|---|---|
| Plain-HTTP session cookies (#8132, #8147) on `localhost`, `127.0.0.1` and a LAN IP, dev and prod | PASS. Safari drops the `__Host-` cookie even on `localhost` and keeps the plain `SameSite=Lax` one; state survives reloads; 9/9 uploads return 200. |
| Warning for a non-loopback plain-HTTP page | PASS. Only on the LAN page when the plain cookie arrives alone. In prod it appears once per worker that sees it (6 lines with 8 workers), as documented. |
| Reconnect after hot reload and after a prod restart | PASS |
| Back/forward cache | PASS |
| macOS platform smoke: blank template on Python 3.15, dev, prod, export | PASS, same as 0.11.0 |
| App in a cross-site iframe over plain HTTP | FAIL, regression vs 0.11.0: a fresh session on every iframe reload, and every upload returns 403. The upload error tells the user to reload, which does not help. Matches the a2 docs ("Browsers do not send the plain HTTP cookie to cross-site iframes"), so it is a documented limitation, but the upgrade guide does not mention embedding and the 403 message misleads. |
| Background tab | NOTE: Safari freezes background tabs after about 2 minutes and misses a server restart until the tab is refocused. Same on 0.11.0. |
| HTTPS (Caddy local CA): cross-site iframe with both pages on HTTPS, same-site iframe, direct HTTPS | PASS, same as 0.11.0. Safari keeps the partitioned `__Host-` cookie in the third-party frame; state survives iframe reloads; 3/3 uploads 200. The same page passes in Chromium. |
| Long-lived HTTPS iframe, session lifetime cut to 40 s | PASS: cookie renewed every 10 s, state kept; reconnects within 1 s after a backend restart. |
| Not tested | "Block all cookies" (FINDING-007), `rx.download` on iOS (#7853). |

## Firefox 159 (same thread, 2026-12-08 05:30 UTC; full report `SAFARI_FIREFOX_REPORT.md`)
Already-installed Firefox, driven headless through Marionette with a fresh profile and default cookie settings (ETP Standard,
Total Cookie Protection, CHIPS on); nothing was installed. Launching it applied Firefox's own pending update (158.0.1 -> 159.0).

| behavior | 0.12.0a2 | 0.11.0 |
|---|---|---|
| Plain HTTP on `localhost`, `127.0.0.1` (dev) | PASS: keeps both cookies (stores `Secure` on loopback, unlike Safari) and the server reads `__Host-`; count 3, 3/3 uploads | n/a |
| Plain HTTP on the LAN IP (dev), prod with Redis and 8 workers on all three hosts | PASS: plain cookie only on the LAN IP, warning logged; count 3, 12/12 uploads | PASS |
| Plain-HTTP cross-site iframe, app on `localhost` | PASS (Firefox keeps the `Secure` cookie on loopback; Safari fails here) | PASS |
| Plain-HTTP cross-site iframe, app on the LAN IP | **FAIL**, as in Safari: no cookie kept, new token per reload, uploads 403, toast "Your session has expired. Reload the page and try again." (`ff_ifr12_lan_toast.png`) | PASS |
| HTTPS first-party, cross-site iframe (partitioned under the top-level site), same-site iframe | PASS | PASS |
| Not run in Firefox | reconnect after a restart, back/forward cache, hidden tabs | |
