# devfwd lane notes (reflex 0.12.0a4 vs 0.11.0), 2026-12-09

Files: app.sh (start/stop a `reflex run`), mkngx.sh (TLS forwarder on 127.0.0.62:443, header variants),
run.sh (forwarder variant + browser run + summary), drive.js (load, 3 clicks, reload, upload, new tab),
live.js (keep a tab open across a shell command), fwd.js (TCP port remap 8720->8700, 8721->8701), out/*.json (raw results).
Chromium must run with the proxy env vars unset (`env -u HTTPS_PROXY -u https_proxy ...`), curl with `--noproxy '*'`.

Forwarder variants (mkngx.sh): cs_http / cs_https = Host: localhost:<port>, Origin rewritten to http(s)://localhost:<port>,
X-Forwarded-Host/Proto (Codespaces / dev tunnels as reported by Rails, Next.js, n8n users); xfh = Host localhost + XFH, Origin kept;
bare = Host localhost only; hostkept = transparent (Gitpod/ngrok default); hostkept_orw = Host kept, Origin rewritten.

Codespaces emulation: `./app.sh start cs_a4 a4app a4 8700 8701 CODESPACE_NAME=qa GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN=app.github.dev REFLEX_VITE_ALLOWED_HOSTS=true`
then `./run.sh <label> <variant> qa-8700.app.github.dev 8700 qa-8701.app.github.dev 8701`.
Results (a4, default config): every variant loses state on reload. cs_*: CORS preflight failure (ACAO echoes rewritten Origin),
hint points at reverse proxy. xfh/bare/hostkept: 403 on /_reflex/session and /_upload, hint names deploy_url/cors_allowed_origins (works).
0.11.0 (ports 8702/8703): state survives reload in all variants; upload fails only in cs_* (same CORS echo, pre-existing).
Fix attempts on a4: REFLEX_CORS_ALLOWED_ORIGINS or REFLEX_DEPLOY_URL = page origin fixes xfh/hostkept; on cs_http deploy_url changes nothing
and cors_allowed_origins=<page origin> makes the websocket 403 (app dead).

Others: tun2 (two hostnames on ngrok-free.app, cross-site): 403 until deploy_url set, then OK with partitioned cookie.
Frontend-only tunnel: no websocket on both versions. Prod --single-port behind a tunnel (t3.ngrok-free.app -> 8710): hostkept OK;
Host rewritten -> websocket 403 with an accurate backend warning, REFLEX_DEPLOY_URL fixes it; cs_http/cs_https OK.
devbox.local:8700 with backend hot reload OK; port remap (fwd.js, REFLEX_API_URL=http://localhost:8721) OK on localhost and 127.0.0.1;
restart without REFLEX_SECRET_KEY and switching apps on the same ports: one state reset, no loop, uploads OK.
