# FINDING-041: a proxy that rewrites Host and sends X-Forwarded-Host, with trusted_proxy_hops set as the docs say, still loses every session (0.12.0a3)

Found in the 0.12.0a3 release-gate pass (2026-12-08), independently by two clusters: `sessions_a3` (hand-written TLS proxy) and
`proxies_a3` (real nginx 1.24). **CONFIRMED HIGH by the independent verifier** with real nginx 1.24 (default `Host $proxy_host`,
and `Host backend.internal:3900`) and real Caddy 2.6.2 (`header_up Host {upstream_hostport}`; Caddy adds X-Forwarded-Host itself):
same 403s on a3 and a2, 0.11.0 passes behind both. `trusted_proxy_hops=2` and `X-Forwarded-Port: 443` do not help;
`REFLEX_DEPLOY_URL` does. Verifier evidence and scripts: `sessions_a3/NOTES.md` "VERIFICATION (independent)", `sessions_a3/verify/`.
Likely affected (reasoned, not tested): Azure Front Door, Apache httpd mod_proxy with defaults (`ProxyPreserveHost Off` plus
automatic X-Forwarded-Host), nginx on its default `$proxy_host` with an X-Forwarded-Host line, Caddy with a Host override.
Not affected: Host-keeping proxies (Traefik, ingress-nginx, ALB, Cloud Run, Fly, Render, Heroku).

## What happens
Page `https://<host>`, TLS terminated by a proxy that **rewrites `Host`** to the upstream address (nginx's default
`$proxy_host`, Azure Front Door's default origin host header) and sends the original host as `X-Forwarded-Host`, plus
`X-Forwarded-Proto`. Backend `reflex run --env prod` (single port or backend-only), `REFLEX_TRUSTED_PROXY_HOPS=1`, no
`api_url`/`deploy_url`.
- The event websocket connects (its origin check reads the trusted `X-Forwarded-Host`), so events work.
- `POST /_reflex/session` returns 403 on every load, so the tab never gets a session cookie: state resets on every
  reload, navigation and back, and every `POST /_upload` returns 403. An API route sees `session: null`.
- Production console: `Session request failed: 403.`. Backend (once per worker): `Refused a browser session to the page at
  'https://<host>', whose origin the backend does not trust ... Add the origin to deploy_url or cors_allowed_origins.`
- At `trusted_proxy_hops=0` the backend first says to set `trusted_proxy_hops`; after following that advice it says to set
  `deploy_url`. The two warnings contradict each other.
- 0.12.0a2: same failure. **0.11.0: state kept, uploads 200** (regression since 0.12.0a1). `REFLEX_DEPLOY_URL=https://<host>`
  works around it on a3.

## Documented as working
- `docs/advanced_onboarding/configuration.md` (v0.12.0a3, CORS): "So does a reverse proxy that rewrites `Host`, unless it
  sends the original host as `X-Forwarded-Host` and `trusted_proxy_hops` is set (e.g. Azure Front Door)".
- `docs/hosting/self-hosting.md` (v0.12.0a3): "A proxy that sends the original host as `X-Forwarded-Host` instead works when
  the backend trusts it through `trusted_proxy_hops`".
- `reflex_base/config.py:174` (`trusted_proxy_hops` docstring) and the hops-0 websocket warning point users at this setting.
- `docs/changelog/upgrading/upgrading-to-0-11.md:119`: "Proxy that rewrites Host and sends the original as X-Forwarded-Host,
  such as Azure Front Door | Set trusted_proxy_hops".

## Cause (read, not fixed)
`reflex/session_middleware.py` `_trusted_origin` (v0.12.0a3 ~297-332, the function #8165 changed) compares the Origin with
`request.url.hostname`/`request.url.port`, which Starlette builds from the rewritten `Host`, and never reads the trusted
`X-Forwarded-Host`. The websocket check, `reflex/app.py` `_SocketOriginCheck.__call__` (~775-800) with
`_origin_matches_request` (~709) and `_trusted_forwarded_value`, accepts the trusted forwarded host through
`trusted_proxy_hops`. The session exchange should accept the same origins the websocket accepts.

## Repro (real nginx)
Files: `proxies_a3/nginx/sp_xfh.conf`, `proxies_a3/run/sp_*_h1.sh`, `proxies_a3/drivers/{lib.sh,d_shape.py}`; NOTES:
`proxies_a3/NOTES.md` "ISSUES / X" (Setup prelude at the top of that file).
```
# nginx: listen <ip>:443 ssl; location / { proxy_pass http://127.0.0.1:8610;   # Host stays nginx's default $proxy_host
#   proxy_http_version 1.1; Upgrade/Connection; proxy_set_header X-Forwarded-Host $host;
#   proxy_set_header X-Forwarded-Proto $scheme; proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for; }
REFLEX_TRUSTED_PROXY_HOPS=1 REFLEX_SECRET_KEY=qa-<64 hex> reflex run --env prod --single-port --frontend-port 8610 --backend-port 8610
# Chromium (ignore cert errors): open https://<ip>/, click to count 3, reload -> 0; upload -> 403
```
Evidence: `proxies_a3/out/C_nginx_sp_xfh_{a3_h1,a2_h1,011_h1,a3_h1_deployurl}.txt`, `proxies_a3/evidence/xfh_backend_warnings.txt`;
hand-proxy version `sessions_a3/evidence/tls20-*-xfh-*.txt` (`sessions_a3/drivers/tls_proxy3.py` with `QA_HOST_REWRITE=1`).

## For a fix
- Regression test first: a session exchange from an `https` Origin whose host matches a trusted `X-Forwarded-Host`
  (hops=1) is accepted; the same with hops=0 is refused; an untrusted extra `X-Forwarded-Host` entry beyond the hop count is
  ignored (as the websocket does).
- Keep the session exchange and the websocket origin check on one rule, so they cannot drift again.
- The backend warnings should not give contradicting advice once the fix lands.
