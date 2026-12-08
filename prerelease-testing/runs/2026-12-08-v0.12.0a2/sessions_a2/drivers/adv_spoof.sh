#!/usr/bin/env bash
# usage: adv_spoof.sh <ip> <tls port> <direct backend port>  -- spoofed X-Forwarded-Proto / Origin vs the TLS proxy (trusted_proxy_hops=1)
IP=$1; T=$2; D=$3; C=reflex_session_4327e90fea3a
eio() { curl -sk --noproxy '*' -o /dev/null -w "%{http_code}" "$1/_event/?EIO=4&transport=polling" "${@:2}"; }
sess() { curl -sk --noproxy '*' -D - -o /dev/null -X POST "$1/_reflex/session" -H 'Content-Type: application/json' -d '{}' "${@:2}" | grep -i '^set-cookie' | cut -d= -f1 | tr '\n' ' '; }
echo "engine.io handshake via proxy, Origin https://$IP:$T:                $(eio https://$IP:$T -H "Origin: https://$IP:$T")"
echo "engine.io handshake via proxy, Origin http://$IP:$T:                 $(eio https://$IP:$T -H "Origin: http://$IP:$T")"
echo "engine.io via proxy, Origin http + client XFP: http:                 $(eio https://$IP:$T -H "Origin: http://$IP:$T" -H 'X-Forwarded-Proto: http')"
echo "engine.io DIRECT :$D (bypass proxy), Origin http://$IP:$D:           $(eio http://$IP:$D -H "Origin: http://$IP:$D")"
echo "engine.io DIRECT :$D, Origin http://$IP:$T + spoofed XFP https:      $(eio http://$IP:$D -H "Origin: http://$IP:$T" -H 'X-Forwarded-Proto: https')"
echo "engine.io DIRECT :$D, Origin https://$IP:$T + spoofed XFH $IP:$T:    $(eio http://$IP:$D -H "Origin: https://$IP:$T" -H "X-Forwarded-Host: $IP:$T")"
echo "session POST via proxy, Origin https:                               $(sess https://$IP:$T -H "Origin: https://$IP:$T")"
echo "session POST via proxy, Origin http (spoofed):                      $(sess https://$IP:$T -H "Origin: http://$IP:$T")"
echo "session POST via proxy, Origin https + client XFP http:             $(sess https://$IP:$T -H "Origin: https://$IP:$T" -H 'X-Forwarded-Proto: http')"
echo "session POST via proxy, no Origin:                                  $(sess https://$IP:$T)"
