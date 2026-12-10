#!/usr/bin/env bash
# v_origin_probe.sh BE NGXCONF : POST {"session_token":"forged"} to https://127.0.0.41/_reflex/session with several Origins
# 401 = origin trusted (exchange attempted, forged token rejected); 403 = origin refused
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3_verify/drivers/v_lib.sh
be_up $1 > /dev/null; ngx_up $2 > /dev/null
for o in "https://$IP" "https://$IP:443" "https://$IP:3990" "http://$IP" "https://evil.example" "null" "https://$IP.evil.example"; do
  printf '%-34s %s\n' "Origin: $o" "$(curl --noproxy '*' -sk -m5 -o /dev/null -w '%{http_code}' -X POST -H "Origin: $o" -H 'Content-Type: application/json' --data '{"session_token":"forged"}' "https://$IP/_reflex/session")"
done
printf '%-34s %s\n' "(no Origin)" "$(curl --noproxy '*' -sk -m5 -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' --data '{"session_token":"forged"}' "https://$IP/_reflex/session")"
printf '%-34s %s\n' "Origin https://$IP, no token" "$(curl --noproxy '*' -sk -m5 -o /dev/null -w '%{http_code}' -X POST -H "Origin: https://$IP" -H 'Content-Type: application/json' --data '{}' "https://$IP/_reflex/session")"
ngx_down $2 > /dev/null; be_stop $1 > /dev/null
