# proxies lane — reflex 0.12.0a4 vs 0.11.0 behind real nginx 1.24 / apache 2.4.58 / haproxy 2.8 (2026-12-09)

Work dir /home/user/sb/proxies. Proxies on 127.0.0.61, backends 127.0.0.1:8600-8619 (prod, --single-port, GRANIAN_WORKERS=1, fixed REFLEX_SECRET_KEY).
- `run.sh <dir> <a4|v011> <port> [ENV=..]` starts a backend (app = <dir>/pxapp/pxapp.py: counter, input, upload, client token).
- `site.sh <name> "<listen>" <backend> "<proxy_set_header ...>"` writes ngx/sites/<name>.conf (Upgrade/Connection always passed) and reloads the lane nginx.
- `sweep.sh "<label>" "<listen>" "<headers>" <url> <backends...>` = site + browser driver per backend; `chain.sh` = nginx:443 -> nginx:8640 -> backend.
- `drv/d.js <url> [--h2] [--second <url2>]` Chromium (args: --host-resolver-rules MAP *.qa.test 127.0.0.61, --proxy-server=direct://): 3 clicks, upload, reload, click; optional visit of url2 and back.
  NB in this sandbox `--no-proxy-server` is not enough, Chromium still used the egress proxy for hostnames; `--proxy-server=direct://` works.
- apache/gen.sh <backend> <On|Off> (ProxyPreserveHost) on 127.0.0.61:443; haproxy/haproxy.cfg.
- curl probes: session POST 401 = origin trusted, 403 = refused; ws handshake 101/403.

Backends: 8600 a4 | 8601 0.11 | 8602 a4 hops1 | 8603 0.11 hops1 (later deploy_url) | 8604 a4 hops2 (later deploy_url) | 8606/8607 api_url=https://app.qa.test:8443 |
8608/8609 api_url=http://app.qa.test hops1 | 8610/8611 api_url=https://app.qa.test | 8612/8613 frontend_path=/app (+backend_path=/app-api) | 8614 app pxtwo /two,/two-api |
8616/8617 transport=polling | 8618/8619 api_url=http://localhost:80 hops1 (= a backend listening on port 80).

## Results (a4 | 0.11.0), page https://app.qa.test unless noted; OK = count 3 kept over reload, session POST 200, upload 200
1. Non-standard public port (needs api_url=https://app.qa.test:8443 on BOTH versions, frontend drops the port on https pages / uses the backend port on http pages):
   `Host $host` -> websocket 403 on both versions (pre-existing); `Host $http_host` -> OK both. Not a regression.
2. XFP: http listener + hard-coded `X-Forwarded-Proto https`, hops1 -> ws refused on both (a4 warning names X-Forwarded-Proto; 0.11 generic). TLS + XFP http, hops 0/1 -> OK.
3. Chains nginx->nginx: outer rewrites Host+XFH, inner passes -> OK hops 2 and 1, refused hops 0 (warning names trusted_proxy_hops).
   inner overwrites XFH with its own $host -> refused (expected). inner appends -> OK hops 2, refused hops 1 (expected).
   curl probes (see transcript in report): forged XFH needs Sec-Fetch-Site: same-origin -> non-browser only; Forwarded: (RFC 7239) ignored; X-Forwarded-Port ignored.
4. ALB / ingress-nginx / Traefik emulation (Host kept) OK hops 0 and 1. Real Apache ProxyPreserveHost Off: refused hops0 (warning names trusted_proxy_hops), OK hops1; On: OK. Real HAProxy (h2): OK.
   Minimal nginx `proxy_pass` only + REFLEX_DEPLOY_URL: OK both versions.
5. frontend_path=/app alone OK; /app+/app-api and /two+/two-api (different app_name) on one origin: both keep state, cookies coexist.
6. Both schemes, no redirect:
   6a api_url=https://app.qa.test: http page on a4: /_reflex/session CORS-preflight fails (OPTIONS 405), state lost on reload; 0.11 keeps state. Upload CORS-blocked on both.
      Fix verified: REFLEX_CORS_ALLOWED_ORIGINS=http://app.qa.test,https://app.qa.test.
   6b backend on port 80 (no api_url needed), hops1 XFP $scheme: http->https->http and https->http->https all keep per-origin state; plain + __Host- cookies coexist.
7. Trailing-dot host with `Host $host` (nginx strips the dot): ws 403 both versions; `$http_host` OK. `Host $host:$server_port` on 443 OK. h2 OK. apex and www = separate sessions, both fine.
   IPv6: kernel has no IPv6 here; curl-only: Host [::1]:port / [2001:db8::1] trusted, non-canonical v6 spelling refused.
8. transport=polling through nginx OK both.
Extra: nginx cookie hardening (`proxy_cookie_flags ~ secure httponly samesite=strict`, `proxy_cookie_path / "/; HttpOnly; Secure; SameSite=Strict"`) OK.
   Sec-Fetch-Site stripped (`proxy_set_header Sec-Fetch-Site "";` = browsers without fetch metadata, Safari < 16.4) + Host rewritten + XFH + hops1: session 403, state lost, upload 403.
