#!/usr/bin/env bash
# run_routing.sh <venv-name> : routing probe dev (4220/9220) + prod (4221) with the given venv; out ev/routing-<venv>-<mode>.json
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa; R=$SB/rv/smoke
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH
V=$1; A=$R/routing; rm -rf $A/.web $A/.states $A/reflex.lock
export QA_EXPECT_VENV=$V
out=$($SB/bin/srv_start.sh $SB/envs/$V $A $R/logs/routing-$V-dev.log http://localhost:9220/ping 400 -- run --frontend-port 4220 --backend-port 9220 --loglevel debug); echo "$out"; PG=$(echo "$out" | sed -n 's/PGID=//p'); echo "$out" | grep -q '^UP' || { $SB/bin/srv_stop.sh $PG; exit 1; }
until curl -s --noproxy '*' -o /dev/null -w '%{http_code}' http://localhost:4220/ | grep -q 200; do sleep 2; done
NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python $R/scripts/drive_routing.py http://localhost:4220 $R/ev/routing-$V-dev.json > $R/ev/routing-$V-dev.out 2>&1; echo "dev drive rc=$?"
$SB/bin/srv_stop.sh $PG
out=$(REFLEX_API_URL=http://localhost:4221 $SB/bin/srv_start.sh $SB/envs/$V $A $R/logs/routing-$V-prod.log http://localhost:4221/ping 400 -- run --env prod --frontend-port 4221 --backend-port 4221 --loglevel debug); echo "$out"; PG=$(echo "$out" | sed -n 's/PGID=//p'); echo "$out" | grep -q '^UP' || { $SB/bin/srv_stop.sh $PG; exit 1; }
until curl -s --noproxy '*' -o /dev/null -w '%{http_code}' http://localhost:4221/ | grep -q 200; do sleep 2; done
for p in / /about /post/1 /files/a/b /missing/page /post/; do echo "curl $p $(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' http://localhost:4221$p)"; done
ls $A/.web/build/client | tr '\n' ' '; echo
NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python $R/scripts/drive_routing.py http://localhost:4221 $R/ev/routing-$V-prod.json > $R/ev/routing-$V-prod.out 2>&1; echo "prod drive rc=$?"
$SB/bin/srv_stop.sh $PG
