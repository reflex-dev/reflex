# STATE-20/21: 0.11.0 prod saves state (Redis 8519 / disk), in-place switch to 0.12.0a1 (same app dir/.web/reflex.lock/store), stale tab + reload + new tab
. $W/up/bin/common.sh
Q=$W/q; P=3480
lsof -nP -iTCP:8519 -sTCP:LISTEN -t >/dev/null || (setsid redis-server --port 8519 --save '' --appendonly no > $Q/logs/redis.log 2>&1 < /dev/null & echo $! > $Q/run/redis.pid)
sleep 1
for MODE in redis disk; do
  A=$Q/run/sess-$MODE; rm -rf $A; mkdir -p $Q/run; cp -r $Q/sess $A
  export MODE A P LOGP=$Q/logs/sess-$MODE
  echo "### $MODE $(date +%T)"
  bash $Q/sess_phase.sh start_base || { echo "base start failed"; continue; }
  [ $MODE = redis ] && echo "redis keys before upgrade: $(redis-cli -p 8519 dbsize)"
  (cd $Q && $DRV $Q/drive_sess.py http://localhost:$P/ $Q/out sess-$MODE $Q/sess_phase.sh)
  [ $MODE = redis ] && echo "redis keys after: $(redis-cli -p 8519 dbsize)"
  [ $MODE = disk ] && ls -la $A/.states 2>&1 | head -5
  bash $Q/sess_phase.sh stop_up
  for t in base up; do echo "--- $MODE-$t log:"; logscan $Q/logs/sess-$MODE-$t.server.log; grep -n -E 'Traceback|SessionAuthorization|Unpickl|pickle|schema' $Q/logs/sess-$MODE-$t.server.log | head -5 | cut -c1-250; done
done
kill $(cat $Q/run/redis.pid) 2>/dev/null
