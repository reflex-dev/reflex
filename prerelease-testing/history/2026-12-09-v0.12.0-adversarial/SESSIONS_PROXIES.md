# Sessions and proxies: adversarial probe before 0.12.0 final (2026-12-09)

Target: reflex 0.12.0a4 from PyPI (= train `r/pre-2026.12.04-47424220534`), control reflex 0.11.0.
Real nginx 1.24, Apache 2.4.58, HAProxy 2.8, Redis, Chromium. Four parallel investigators (proxies, dev
forwarders, replicas/lifecycle, browser attacks) plus an orchestrator review. Per-lane repro notes are next
to this file (`*-NOTES.md`); the drivers and configs live in the sandbox under `/home/user/sb/<lane>/`
(lost with the container). Numbering continues the QA findings (001-041 are not repeated here).

## Call
- One possible blocker, pending a 5-minute check in a real Codespace: FINDING-042.
- One cheap code fix worth taking before final: FINDING-043 (clock leeway).
- Docs wording worth changing before final: FINDING-044, 045, 046, and the docs gaps at the end.
- No security hole found. Fixation, cross-origin websocket hijack, upload CSRF, token theft, JWT tricks
  and spoofed forwarded headers all held (list at the end).

## FINDING-042: GitHub Codespaces dev mode loses state on every reload (HIGH if the real forwarder matches, regression)
- Shape: `reflex run` in a Codespace, nothing configured. Reflex itself sets
  `api_url=https://<name>-<backend_port>.app.github.dev`; the page is on `https://<name>-<frontend_port>.app.github.dev`.
- Why: the page origin is not api_url, not a dev localhost origin and not the request Host (hostnames differ, so
  the dev any-port rule does not help). Checked directly: `_trusted_origin` returns False for
  Host `qa-8000.app.github.dev` or `localhost:8000` with Origin `https://qa-3000.app.github.dev`.
- Emulated (nginx TLS vhosts with the real hostnames; `CODESPACE_NAME=qa GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN=app.github.dev`):

| Forwarder variant | 0.12.0a4 | 0.11.0 |
|---|---|---|
| Host -> localhost, Origin -> `http(s)://localhost:<port>`, X-Forwarded-Host set (what Rails/Next.js/n8n users report for Codespaces) | websocket works; session POST and upload fail the CORS preflight; count 3 -> 0 on reload | state survives; upload fails the same way |
| Host -> localhost, Origin kept | session 403, upload 403, count 3 -> 0 on reload | state survives, upload works |
| Host and Origin kept | same 403s | state survives, upload works |

- Origin-rewrite variant: console says "Check that requests to /_reflex/session reach the backend, for example
  through your reverse proxy" (wrong direction), backend logs nothing, and neither `REFLEX_DEPLOY_URL` nor
  `REFLEX_CORS_ALLOWED_ORIGINS` fixes it (the latter kills the websocket). Only `--env prod --single-port` works.
- Origin-kept variants: the hint and the backend warning are right; `deploy_url`/`cors_allowed_origins` = page origin fixes it.
- Not verified: a real Codespace. The forwarder's header rewriting is taken from third-party reports
  (next.js#58019, discuss.rubyonrails.org t/84046, GitHub community discussion 15351 on private-port preflights).
- Fix direction: in Codespaces derive the frontend forward origin next to api_url, trust it for the exchange and
  answer CORS with it.
- Block final: yes if a real Codespace reproduces it (zero-config "try Reflex" path); otherwise it drops to 046.

## FINDING-043: Clock skew between replicas breaks sessions; zero leeway on iat/exp (MEDIUM, regression)
- Cause: `SessionTokenManager.decode` requires `issued_at <= int(time.time()) < expires_at`. A replica whose clock
  is behind rejects a cookie or exchange credential that a peer just issued (unit check: a backend 1 s behind
  rejects both; 61 s ahead rejects the exchange credential).
- Repro: two prod backends, same key, shared Redis, nginx round robin, one with `time.time` shifted.

| Skew of replica B | Observed (0.12.0a4) |
|---|---|
| 0 | 20/20 clean |
| -0.1 s, -0.3 s | 3/40 cold loads: session POST 401, retried after 1 s (console error only) |
| -1 s | 19/30 lose state on reload, 10/30 uploads 403 |
| +/-30 s | about 60% lose state on reload, about 55% uploads 403; a tab can stay broken (upload 403) until its next reload |

- 0.11.0 at -30 s: 8/8 clean. A single backend whose clock steps back 5 s: fresh state on a reload within the step.
- Messages: backend logs nothing; prod console `Session request failed: 401.`; the dev hint blames `REFLEX_SECRET_KEY`.
- Who: replicas on different hosts/VMs with unsynced or drifting clocks (multi-second skew for visible loss).
- Fix direction: accept iat up to ~60 s in the future and give exp the same leeway. A few lines in `decode`.
- Block final: no, but worth taking before final if anything else goes in.

## FINDING-044: A tab without the cookie loses its state on every websocket reconnect, not only on reload (MEDIUM, regression)
- Docs and the backend warning say such a page loses state "on every reload". It also resets mid-use on any
  socket drop: 4 s offline blip or an nginx reload -> new client token, count 3 -> 0, typed text gone, no toast.
- Affects every already-known cookie-less shape (proxy not forwarding `/_reflex/`, untrusted origin 403,
  FINDING-027, FINDING-039, browsers that drop the cookie). 0.11.0 keeps token and state across the same drops.
- Fix direction: for final, say "every reload and every reconnect" in sessions.md and the refused-origin warning.
  Later: let a cookie-less page resume its own in-band session on reconnect.
- Block final: no (docs wording).

## FINDING-045: Site served on both http and https with `api_url=https://...`: the http page loses state on reload (LOW-MEDIUM, regression)
- nginx with both listeners, no redirect, prod single-port, `REFLEX_API_URL=https://app.qa.test`, no deploy_url.
  From `http://app.qa.test/`: websocket accepted, but the session POST preflight gets 405 (CORS unconfigured),
  count 0 after reload. Backend logs nothing. 0.11.0 keeps the state.
- Workaround verified: `REFLEX_CORS_ALLOWED_ORIGINS=http://app.qa.test,https://app.qa.test`, or redirect http to https.
- Block final: no. One docs line (redirect http to https).

## FINDING-046: Dev behind a "one hostname per port" forwarder needs deploy_url now (MEDIUM, regression, good message)
- Gitpod-style, VS Code dev tunnels, Coder, two ngrok tunnels: page on another hostname than api_url ->
  session 403, upload 403, state lost on reload. Hint and warning are correct and `REFLEX_DEPLOY_URL` fixes it.
- Block final: no. Add to the upgrade notes.

## Low
- FINDING-047 (LOW, regression): plain-HTTP deployments only. A sibling subdomain or an on-path attacker adds a
  second `reflex_session_<hash>` cookie with `Domain=<parent>`; the victim's session is then always None (state
  lost on every reload, uploads 403) until cookies are cleared. Denial of service only: fixation by the same
  route is refused. Suggest logging the duplicate-cookie case once.
- FINDING-048 (LOW): cold tabs wait on a `navigator.locks` lock until the first tab's exchange ends. If that POST
  stalls (not fails), the other tabs sit unhydrated with no feedback for 10 s each, serially (6 tabs: up to 50 s).
- FINDING-049 (LOW): max age is not enforced on a live socket. Events keep working after expiry while uploads
  return 403; at defaults that window can last up to 3.5 days for a tab open across first visit + 7 days.
- FINDING-050 (LOW): behind a Host-rewriting proxy with X-Forwarded-Host and trusted_proxy_hops, a browser that
  sends no `Sec-Fetch-Site` (Safari before 16.4, or a WAF stripping it) gets session 403. Emulated by stripping
  the header; needs deploy_url. One docs clause.
- FINDING-051 (LOW): after restarting `reflex run` without a key, the backend prints "Unrecognized session signing
  key. Backend instances may be using different REFLEX_SECRET_KEY values", which points away from the restart.
- Wording (pre-existing): with nginx `Host $host` on a non-standard public port the websocket is refused on both
  versions; the warning shows the Host and origin but never mentions the port or `$http_host`.
- PR #8197 review: correct, opens nothing. One narrow behaviour change: an http page with `deploy_url=http://...`
  behind a proxy that hard-codes `X-Forwarded-Proto https` with trusted hops would stop getting the plain cookie.

## Docs gaps and untested shapes (orchestrator)
- `docs/hosting/scaling.md` shows the multi-replica start command without `REFLEX_SECRET_KEY`; only self-hosting.md
  mentions the key. `deploy-to-gcp.md` (Cloud Run) and `databricks.md` do not mention it either.
- Reflex Cloud: not testable from here. Open question: does the platform inject one stable `REFLEX_SECRET_KEY` per
  app across machines, regions and restarts? If not, every cold start resets sessions and machines reject each other's.
- Databricks Apps: the proxy sets `X-Forwarded-Host`; whether it keeps `Host` is not documented. If it rewrites
  Host, the documented recipe needs `trusted_proxy_hops=1`.

## Held up
- Same-site sibling attacker (partitioned cookie is sent): websocket hijack 403, credentialed fetch to
  `/_reflex/session` and `/_upload` CORS-blocked, fresh-victim fixation by cookie tossing refused, a victim client
  token on an attacker socket gets a new token and empty state.
- JWT codec: alg none, wrong key, unknown kid, other app_name with the same key, exchange/cookie confusion, oversized tokens: all rejected.
- Spoofed X-Forwarded-Host/Proto: only non-browser clients can use them; a victim's browser cannot.
- Proxies: ALB-, ingress-nginx- and Traefik-style headers, real Apache (ProxyPreserveHost On/Off), real HAProxy with
  HTTP/2, two-proxy chains at the right hop count, frontend_path subpaths, two apps on one origin, polling
  transport, nginx cookie-hardening recipes, hard-coded X-Forwarded-Proto (clear warning).
- Lifecycle: nginx default 60 s read timeout does not drop the socket; cross-site HTTPS split deployment and
  iframe keep the partitioned cookie; upload right after hydrate across replicas; documented max-age rollover.
- No client token or cookie in backend or nginx logs.
