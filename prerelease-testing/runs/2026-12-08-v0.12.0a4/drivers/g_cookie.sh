#!/usr/bin/env bash
# g_cookie.sh VER : session cookie matrix (sessions_a3 B.1 shape). dev (default api_url) and prod single port 1 worker
# (REFLEX_API_URL=http://localhost:3742, the frontend swaps the loopback host for the page's), pages on localhost,
# 127.0.0.1 and the LAN address 192.0.2.2, plain HTTP. d_cookie_matrix.py: Set-Cookie, jar, reload/nav/back, upload, tab.
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/a4gate/drivers/a4lib.sh
v=$1
be_def cm_dev_$v $v $W/dev_$v http://127.0.0.1:3740/ -- run --frontend-port 3740 --backend-port 8740
be_def cm_prod_$v $v $W/dev_$v http://127.0.0.1:3742/ REFLEX_API_URL=http://localhost:3742 -- run --env prod --single-port --frontend-port 3742 --backend-port 3742
matrix() { # be pageport backendport
  local be=$1 pp=$2 bp=$3 n0=$(cat $W/run/$1.n 2>/dev/null || echo 0)
  be_up $be > /dev/null 2>&1 || { echo "$be failed"; return; }
  for h in localhost 127.0.0.1 192.0.2.2; do
    (cd $W/drivers && env NO_PROXY=localhost,127.0.0.1,192.0.2.2 no_proxy=localhost,127.0.0.1,192.0.2.2 $SB/envs/driver/bin/python -I $W/drivers/d_cookie_matrix.py http://$h:$pp/ http://$h:$bp $W/hello.txt > $W/out/G5_${be}_$h.txt 2>&1)
    echo "[$be $h] $(grep -E '^(count|upload|after reload|after nav /other|after back|new tab count.*|new tab after inc):' $W/out/G5_${be}_$h.txt | sed 's/new tab count (fresh tab state expected 0)/tab2/' | tr '\n' '|' | cut -c1-300)"
    grep -E '^(set-cookie|blocked|jar|bad responses|console):' $W/out/G5_${be}_$h.txt | sed -E 's/=[A-Za-z0-9_.-]{20,}/=<v>/g' | cut -c1-420 | sed 's/^/    /'
  done
  be_stop $be > /dev/null
  grep -h "not Secure\|Refused\|Rejected\|Traceback" $(blogs $be $n0) | cut -c1-200 | sort | uniq -c | sed 's/^/    log: /'
}
matrix cm_dev_$v 3740 8740
matrix cm_prod_$v 3742 3742
