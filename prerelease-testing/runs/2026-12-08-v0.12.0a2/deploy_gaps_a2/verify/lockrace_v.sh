#!/usr/bin/env bash
# verifier copy of lockrace.sh: own workdir/ports. usage: lockrace_v.sh <venv-with-uvicorn-or-granian> <granian|uvicorn> <label> [secs]
set -u
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; W=$SB/a2/apps/verify_deploy_gaps_a2
SRC=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/deploy_gaps_a2/dgapp
VENV=$1; SRV=$2; L=$3; SECS=${4:-60}; D=$W/lockrace-$L; rm -rf $D; mkdir -p $D
cp -r $SRC/* $D/; rm -rf $D/sessapp/__pycache__
cd $D && REFLEX_TELEMETRY_ENABLED=false REFLEX_API_URL=http://localhost:4000 timeout 600 $VENV/bin/reflex export --frontend-only --no-zip > $W/logs/lockrace-$L-export.log 2>&1; echo "export rc=$?"
echo "before:"; (cd $D && ls -la reflex.lock 2>/dev/null | tail -n +2; md5sum reflex.lock/* .web/bun.lock 2>/dev/null)
if [ $SRV = granian ]; then CMD="$VENV/bin/granian --interface asgi --factory --workers 3 --host 127.0.0.1 --port 9008 sessapp.sessapp:app"
else CMD="$VENV/bin/uvicorn --factory --workers 3 --host 127.0.0.1 --port 9008 sessapp.sessapp:app"; fi
curl -s --noproxy '*' -m 2 -o /dev/null http://127.0.0.1:9008/ping && { echo "PORT 9008 BUSY"; exit 1; }
REFLEX_TELEMETRY_ENABLED=false REFLEX_ENV_MODE=prod REFLEX_REDIS_URL=redis://localhost:9019/6 REFLEX_SECRET_KEY=qa-$(printf 'a%.0s' {1..64}) setsid $CMD > $W/logs/lockrace-$L.log 2>&1 < /dev/null &
PG=$!; sleep $SECS
echo "ping: $(curl -s --noproxy '*' -m 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:9008/ping)"
kill -- -$PG; sleep 3; kill -9 -- -$PG 2>/dev/null
echo "lockfile errors: $(grep -c 'persisted lockfile' $W/logs/lockrace-$L.log)  worker deaths: $(grep -c -i 'died\|exited\|respawn' $W/logs/lockrace-$L.log)  tracebacks: $(grep -c 'Traceback' $W/logs/lockrace-$L.log)"
grep -h -E '^[A-Za-z]*Error|Exception:' $W/logs/lockrace-$L.log | sort | uniq -c | head -5
echo "after:"; (cd $D && ls -la reflex.lock | tail -n +2; md5sum reflex.lock/* .web/bun.lock 2>/dev/null)
