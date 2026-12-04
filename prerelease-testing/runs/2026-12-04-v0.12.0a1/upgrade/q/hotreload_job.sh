# #7743: REFLEX_HOT_RELOAD_EXCLUDE_PATHS listing a missing path; backend-only dev on 8476, app = the blank app from init_probe
Q=$W/q
for v in prev new; do
  A=$Q/run/init-$v/c1/qinit
  echo "### $v $(date +%T)"
  (cd $A && REFLEX_HOT_RELOAD_EXCLUDE_PATHS=/nonexistent/qa_missing:$A/assets setsid $SB/envs/$v/bin/reflex run --backend-only --backend-port 8476 --loglevel debug > $Q/logs/hotreload-$v.log 2>&1 < /dev/null & echo $! > $Q/run/hr.pid)
  ok=0; for i in $(seq 1 40); do [ "$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' http://localhost:8476/ping)" = 200 ] && { ok=1; break; }; kill -0 $(cat $Q/run/hr.pid) 2>/dev/null || break; sleep 1; done
  echo "$v backend /ping ok=$ok after ${i}s"
  kill -TERM -- -$(cat $Q/run/hr.pid) 2>/dev/null; sleep 3; kill -KILL -- -$(cat $Q/run/hr.pid) 2>/dev/null
  grep -iE 'exclude|nonexistent|error|traceback|warn' $Q/logs/hotreload-$v.log | cut -c1-250 | head -8
done
