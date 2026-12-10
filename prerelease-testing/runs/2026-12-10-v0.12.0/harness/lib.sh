SB=/tmp/claude-0/-home-user/9fe2e055-2efd-530d-b676-ac190ef54721/scratchpad/qa; E=$SB/envs; O=$SB/out; A=$SB/apps
export REFLEX_TELEMETRY_ENABLED=false NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
# start NAME ENV APPDIR WAITURL TIMEOUT -- reflex args : background server in its own process group
start() { local n=$1 env=$2 app=$3 url=$4 to=$5; shift 6
  (cd $app && setsid $E/$env/bin/reflex "$@" > $SB/logs/$n.log 2>&1 < /dev/null & echo $! > $SB/logs/$n.pid)
  local t=0; until curl -s -o /dev/null -m 3 "$url"; do sleep 2; t=$((t+2)); [ $t -ge $to ] && { echo "$n: not up after ${to}s"; tail -20 $SB/logs/$n.log; return 1; }; done
  echo "$n: up after ${t}s"; }
stop() { local pid=$(cat $SB/logs/$1.pid 2>/dev/null); [ -n "$pid" ] && { kill -TERM -$pid 2>/dev/null; sleep 3; kill -KILL -$pid 2>/dev/null; }; true; }
drive() { $E/driver/bin/python -I $SB/drivers/drive_smoke.py "$1" "$2" $O; }
errs() { grep -iE "error|traceback|exception|warn" $SB/logs/$1.log | grep -v "^\s*$" | cut -c1-240 | sort | uniq -c | head -15; }
fr() { $E/$1/bin/pip freeze | grep -iE '^(reflex|xy)' | tr '\n' ' '; }
# robust stop: the recorded pid may be setsid's parent; kill every process group under it
stop() { local pid=$(cat $SB/logs/$1.pid 2>/dev/null) g; [ -z "$pid" ] && return 0
  local gs=$( { ps -o pgid= -p $pid; ps -o pgid= --ppid $pid; } 2>/dev/null | sort -u)
  for g in $gs; do kill -TERM -$g 2>/dev/null; done; sleep 3; for g in $gs; do kill -KILL -$g 2>/dev/null; done; : > $SB/logs/$1.pid; }
portfree() { for p in "$@"; do ss -ltnp | grep -q ":$p " && { echo "port $p busy"; ss -ltnp | grep ":$p "; return 1; }; done; return 0; }
portfree() { for p in "$@"; do (exec 3<>/dev/tcp/127.0.0.1/$p) 2>/dev/null && { echo "port $p busy"; return 1; }; done; return 0; }
