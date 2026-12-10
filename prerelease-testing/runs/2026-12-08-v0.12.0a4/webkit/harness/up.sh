#!/bin/bash
S=/private/tmp/claude-502/-Users-<user>-code-reflex-dev-reflex/38f6ec7e-5770-5e93-9e3b-9f361ace9850/scratchpad
APPS="sqa_dev sqa_prod sqa_old sqa_tls12 sqa_tlsna sqa_cmp sqa_xfh sqa_feat sqa_featdev"
(cd $S/redis && redis-server --port 6391 --save "" --appendonly no --daemonize yes --logfile $S/redis/redis.log)
(nohup python3 -I $S/beacon_server.py 9399 $S/beacon.log > $S/logs/beacon_server.out 2>&1 &)
(nohup python3 -I -m http.server 9400 --directory $S/embed > $S/logs/embed_server.log 2>&1 &)
for a in $APPS; do echo "=== RUN $1 $(date +%T) ===" >> $S/apps/$a/qa.log; $S/start_app.sh $a $1; done
(cd $S/caddy && nohup caddy run --config $S/caddy/Caddyfile --adapter caddyfile > $S/caddy/caddy_$1.log 2>&1 &)
for i in $(seq 1 400); do
  n=0; for p in 3311 8312 8313 8314 8316 8317 8318 8319 3320; do [ "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:$p/)" = 200 ] && n=$((n+1)); done
  [ $n = 9 ] && break; sleep 1
done
echo "ready after $i s ($n/9)"
