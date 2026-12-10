#!/usr/bin/env bash
# v_soft404.sh: both docker-example Caddyfiles at v0.12.0a3 (real Caddy 2.6.2) in front of an a3 backend-only; curl unforwarded paths
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3_verify/drivers/v_lib.sh
caddy_mk prod_a3 docker-example/production/Caddyfile 127.0.0.1:8980 $W/static/def_a3
be_up be_a3_h0 > /dev/null
DOMAIN=$IP caddy_up compose_a3
PORT=3991 caddy_up prod_a3
OUT=$W/out/soft404.body
for u in "https://$IP/api/ctxinfo" "https://$IP/does-not-exist" "https://$IP/other" "https://$IP/_reflex/does-not-exist" "http://$IP:3991/api/ctxinfo" "http://$IP:3991/does-not-exist" "http://127.0.0.1:8980/api/ctxinfo"; do
  meta=$(curl --noproxy '*' -sk -m5 -o "$OUT" -w '%{http_code} %{content_type}' "$u")
  if cmp -s "$W/static/def_a3/404.html" "$OUT"; then same=yes; else same=no; fi
  echo "$u -> $meta | bytes=$(wc -c < "$OUT") | body==404.html: $same | head=$(head -c 70 "$OUT" | tr -d '\n')"
done
echo "POST https://$IP/api/ctxinfo -> $(curl --noproxy '*' -sk -m5 -o /dev/null -w '%{http_code}' -X POST "https://$IP/api/ctxinfo")"
caddy_down compose_a3; caddy_down prod_a3; be_stop be_a3_h0 > /dev/null
