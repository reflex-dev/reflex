#!/usr/bin/env bash
# lockrace.sh <venv> <granian|uvicorn> <label> : fresh copy of dgapp, `reflex export --frontend-only` (creates reflex.lock),
# then start the ASGI server directly with REFLEX_ENV_MODE=prod and 3 workers for 60 s; report worker deaths, the
# lockfile error count and reflex.lock checksums before/after.
set -u
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; W=$SB/a2/apps/deploy_gaps_a2
V=$1; SRV=$2; L=$3; D=$W/lockrace-$L; rm -rf $D; mkdir -p $D
cp -r $W/dgapp/rxconfig.py $W/dgapp/sessapp $W/dgapp/assets $W/dgapp/requirements.txt $D/; rm -rf $D/sessapp/__pycache__
cd $D && REFLEX_TELEMETRY_ENABLED=false REFLEX_API_URL=http://localhost:3460 timeout 600 $V/bin/reflex export --frontend-only --no-zip > $W/logs/lockrace-$L-export.log 2>&1; echo "export rc=$?"
echo "before:"; (cd $D && ls -la reflex.lock 2>/dev/null | tail -n +2; md5sum reflex.lock/* 2>/dev/null)
if [ $SRV = granian ]; then CMD="$V/bin/granian --interface asgi --factory --workers 3 --host 127.0.0.1 --port 8464 sessapp.sessapp:app"
else CMD="$SB/a2/envs/deploy_gaps_a2-uv/bin/uvicorn --factory --workers 3 --host 127.0.0.1 --port 8464 sessapp.sessapp:app"; fi
REFLEX_TELEMETRY_ENABLED=false REFLEX_ENV_MODE=prod REFLEX_REDIS_URL=redis://localhost:8519 REFLEX_SECRET_KEY=qa-$(printf 'a%.0s' {1..64}) setsid $CMD > $W/logs/lockrace-$L.log 2>&1 < /dev/null &
PG=$!; sleep 60
echo "ping: $(curl -s --noproxy '*' -m 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:8464/ping)"
kill -- -$PG; sleep 3; kill -9 -- -$PG 2>/dev/null
echo "lockfile errors: $(grep -c 'persisted lockfile' $W/logs/lockrace-$L.log)  worker deaths: $(grep -c -i 'died\|exited\|respawn' $W/logs/lockrace-$L.log)"
echo "after:"; (cd $D && ls -la reflex.lock | tail -n +2; md5sum reflex.lock/*)
