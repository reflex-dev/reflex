#!/usr/bin/env bash
# usage: QA_BG=... loop_sigterm.sh <venv> <appdir> <tag> <runs> <first-pgid>
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; V=$SB/a2/apps/verify_runtime_gaps_a2
VENV=$1; APP=$2; TAG=$3; RUNS=$4; PG=$5
cd $V/scripts
for r in $(seq 1 $RUNS); do
  redis-cli -p 8959 flushall >/dev/null
  timeout 400 $SB/a2/envs/driver/bin/python t_sigterm_multi.py http://localhost:3940 $V/out/sigterm-$TAG-$r.json 6 $PG \
    "kill -TERM -- -$PG; for i in \$(seq 1 20); do kill -0 -- -$PG 2>/dev/null || break; sleep 0.5; done; kill -9 -- -$PG 2>/dev/null && echo SIGKILLED; true" \
    "$V/scripts/start_prod.sh $VENV $APP $V/logs/$TAG-srv-$r.log > $V/logs/$TAG-srv-$r.out 2>&1" > $V/logs/sigterm-$TAG-$r.drv 2>&1
  prevlog=$( [ $r = 1 ] && echo "${PREVLOG}" || echo $V/logs/$TAG-srv-$((r-1)).log )
  PG=$(grep -o 'PGID=[0-9]*' $V/logs/$TAG-srv-$r.out | cut -d= -f2)
  python3 - $V/out/sigterm-$TAG-$r.json "$prevlog" $r <<'PY'
import json, re, sys
res = json.load(open(sys.argv[1]))
log = open(sys.argv[2], errors="replace").read() if sys.argv[2] else ""
panics = re.findall(r"thread 'tokio-rt-worker' \((\d+)\) panicked", log)
tid2pid = {}
for line in res["threads"].splitlines()[1:]:
    f = line.split()
    tid2pid[f[1]] = f[0]
pan_pids = sorted({tid2pid.get(t, "?" + t) for t in panics})
rows = [(b["who"].split("|")[2], b["who"].split("|")[1], k) for b, k in zip(res["before"], res["kept"])]
lost_pids = sorted({pid for pid, tok, k in rows if not k})
print(f"run {sys.argv[3]}: panics in pids {pan_pids}; tabs(pid,tok,kept)={rows}; token lost in pids {lost_pids}; orphans after stop={len(res['redis_after_stop'])}")
PY
done
echo LASTPG=$PG
