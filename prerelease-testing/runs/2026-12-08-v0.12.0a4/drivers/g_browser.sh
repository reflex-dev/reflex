#!/usr/bin/env bash
# g_browser.sh VER [all|041|fix] : Chromium through real nginx 1.24 / Caddy 2.6.2.
#   041: FINDING-041 shapes (Host-rewriting proxy + X-Forwarded-Host): nginx h1 (+restart), Caddy h1, nginx h0, nginx h1 + deploy_url
#   fix: cross-site fixation attempt through a pass-through nginx, backend hops 1 with cors_allowed_origins "*" (and default CORS)
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/a4gate/drivers/a4lib.sh
v=$1; what=${2:-all}
be_std $v
if [ $what = all ] || [ $what = 041 ]; then
  RESTART=1 run_px G1a_nginx_xfh_${v}_h1 sp_${v}_h1 nginx n_xfh https://$IP/
  run_px G1b_caddy_hostrw_${v}_h1 sp_${v}_h1 caddy c_hostrw https://$IP/
  run_px G1c_nginx_xfh_${v}_h0 sp_${v}_h0 nginx n_xfh https://$IP/ --no-ctx2
  run_px G1d_nginx_xfh_${v}_h1_deploy sp_${v}_h1_deploy nginx n_xfh https://$IP/ --no-ctx2
fi
if [ $what = all ] || [ $what = fix ]; then
  for be in sp_${v}_h1_cors sp_${v}_h1; do
    n0=$(cat $W/run/$be.n 2>/dev/null || echo 0)
    be_up $be > /dev/null; ngx_up n_pass > /dev/null
    : > $W/nginx/logs/n_pass.access.log
    echo "[G2_${be}] fixation attempt from https://$IP2/evil.html"
    $NOPX $PY $W/drivers/g2_xsite.py https://$IP https://$IP2/evil.html 2>&1 | sed 's/^/  /' | tee $W/out/G2_$be.txt
    echo "  nginx: $(grep -c . $W/nginx/logs/n_pass.access.log) lines"; grep "_reflex/session" $W/nginx/logs/n_pass.access.log | sed 's/^/  nginx: /' | cut -c1-220
    ngx_down n_pass > /dev/null; be_stop $be > /dev/null
    warns $(blogs $be $n0) | sed 's/^/  log: /'
  done
fi
