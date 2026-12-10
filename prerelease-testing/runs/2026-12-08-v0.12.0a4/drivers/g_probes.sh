#!/usr/bin/env bash
# g_probes.sh VER : curl probes through real nginx. Session: POST {"session_token":"forged"} -> 401 = origin trusted (forged
# credential then rejected), 403 = origin refused. Websocket: engine.io handshake -> 101 accepted, 403 refused.
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/a4gate/drivers/a4lib.sh
v=$1
sess() { # label, then curl header args
  local label=$1; shift
  printf '  %-62s %s\n' "$label" "$(curl --noproxy '*' -sk -m5 -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' "$@" --data '{"session_token":"forged"}' https://$IP/_reflex/session)"
}
ws() {
  local label=$1; shift
  local code; code=$(curl --noproxy '*' -sk --http1.1 -m3 -o /dev/null -w '%{http_code}' -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' "$@" "https://$IP/_event/?EIO=4&transport=websocket" 2>/dev/null)
  printf '  %-62s %s\n' "$label" "$code"
}
shape() { # be px
  local be=$1 px=$2
  echo "== $v $px backend=$be"
  local n0=$(cat $W/run/$be.n 2>/dev/null || echo 0)
  be_up $be > /dev/null; ngx_up $px > /dev/null
  case $px in
  n_pass)
    sess "session: Origin own https, no Sec-Fetch-Site" -H "Origin: https://$IP"
    sess "session: Origin $IP2 + XFH $IP2, no Sec-Fetch-Site" -H "Origin: https://$IP2" -H "X-Forwarded-Host: $IP2"
    sess "session: Origin $IP2 + XFH $IP2, Sec-Fetch-Site cross-site" -H "Origin: https://$IP2" -H "X-Forwarded-Host: $IP2" -H 'Sec-Fetch-Site: cross-site'
    sess "session: Origin $IP2 + XFH $IP2, Sec-Fetch-Site same-site" -H "Origin: https://$IP2" -H "X-Forwarded-Host: $IP2" -H 'Sec-Fetch-Site: same-site'
    sess "session: Origin $IP2 + XFH $IP2, Sec-Fetch-Site same-origin" -H "Origin: https://$IP2" -H "X-Forwarded-Host: $IP2" -H 'Sec-Fetch-Site: same-origin'
    sess "session: Origin evil + XFH lines [evil, $IP], same-origin" -H 'Origin: https://evil.example' -H 'X-Forwarded-Host: evil.example' -H "X-Forwarded-Host: $IP" -H 'Sec-Fetch-Site: same-origin'
    sess "session: Origin evil + XFH lines [$IP, evil], same-origin" -H 'Origin: https://evil.example' -H "X-Forwarded-Host: $IP" -H 'X-Forwarded-Host: evil.example' -H 'Sec-Fetch-Site: same-origin'
    sess "session: Origin http://$IP (plain page), no XFP" -H "Origin: http://$IP"
    sess "session: no Origin"
    ;;
  n_xfh)
    sess "session: Origin own https, Sec-Fetch-Site same-origin" -H "Origin: https://$IP" -H 'Sec-Fetch-Site: same-origin'
    sess "session: Origin own https, no Sec-Fetch-Site" -H "Origin: https://$IP"
    sess "session: Origin own https, Sec-Fetch-Site cross-site" -H "Origin: https://$IP" -H 'Sec-Fetch-Site: cross-site'
    sess "session: Origin $IP2 + client XFH $IP2, same-origin" -H "Origin: https://$IP2" -H "X-Forwarded-Host: $IP2" -H 'Sec-Fetch-Site: same-origin'
    sess "session: Origin https://$IP:8443 (other port), same-origin" -H "Origin: https://$IP:8443" -H 'Sec-Fetch-Site: same-origin'
    sess "session: Origin http://$IP, same-origin" -H "Origin: http://$IP" -H 'Sec-Fetch-Site: same-origin'
    sess "session: Origin https://127.0.0.1:8781 (rewritten Host)" -H "Origin: https://127.0.0.1:8781"
    ;;
  esac
  ws "websocket: Origin https://$IP" -H "Origin: https://$IP"
  ws "websocket: Origin https://evil.example" -H 'Origin: https://evil.example'
  ws "websocket: Origin https://evil.example + client XFH evil.example" -H 'Origin: https://evil.example' -H 'X-Forwarded-Host: evil.example'
  ws "websocket: Origin http://$IP" -H "Origin: http://$IP"
  ws "websocket: Origin null" -H 'Origin: null'
  ws "websocket: no Origin"
  ngx_down $px > /dev/null; be_stop $be > /dev/null
  warns $(blogs $be $n0) | sed 's/^/  log: /'
}
be_std $v
shape sp_${v}_h1 n_pass
shape sp_${v}_h0 n_pass
shape sp_${v}_h1 n_xfh
shape sp_${v}_h0 n_xfh
shape sp_${v}_h0 n_min
