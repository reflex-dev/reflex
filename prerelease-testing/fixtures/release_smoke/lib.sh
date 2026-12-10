# source me: helpers of the release_smoke fixture (bash).
# SB is the scratch root (required); W the work dir; E the venv dir; O the results dir.
: "${SB:?set SB to the scratch root}"
W=${W:-$SB/apps/release_smoke}; E=$SB/envs; O=$W/out; L=$W/logs
P=${VENV_PREFIX:-rs}
mkdir -p $W/apps $O $L $W/shots
export REFLEX_TELEMETRY_ENABLED=false
NP="env NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1"

# start NAME VENV APPDIR WAITURL TIMEOUT -- <reflex args> : server in its own session, its pid (= session id) in $L/NAME.pid
start() {
  local n=$1 env=$2 app=$3 url=$4 to=$5; shift 6
  (cd $app && setsid bash -c 'echo $$ > "$0"; exec "$@"' $L/$n.pid $E/$env/bin/reflex "$@" > $L/$n.log 2>&1 < /dev/null &)
  local t=0
  until curl --noproxy '*' -s -o /dev/null -m 3 "$url"; do
    sleep 2; t=$((t + 2))
    [ $t -ge $to ] && { echo "$n: not up after ${to}s"; tail -20 $L/$n.log; return 1; }
  done
  echo "$n: up after ${t}s"
}
# bg NAME APPDIR WAITURL -- <command> : any other background process (static server), same bookkeeping
bg() {
  local n=$1 dir=$2 url=$3; shift 4
  (cd $dir && setsid bash -c 'echo $$ > "$0"; exec "$@"' $L/$n.pid "$@" > $L/$n.log 2>&1 < /dev/null &)
  local t=0; until curl --noproxy '*' -s -o /dev/null -m 3 "$url"; do sleep 1; t=$((t + 1)); [ $t -ge 30 ] && return 1; done
}
# stop NAME : TERM every process in the session the recorded pid leads (children that made their own group included),
# then KILL what is left after 10 s. The pid is written by the session leader itself, so it is the session id.
stop() {
  local sid=$(cat $L/$1.pid 2>/dev/null) i
  [ -z "$sid" ] || [ "$sid" = "$(ps -o sid= -p $$ | tr -d ' ')" ] && return 0
  local pids=$(ps -eo pid=,sid= | awk -v s=$sid '$2 == s {print $1}')
  [ -n "$pids" ] && kill -TERM $pids 2>/dev/null
  for i in $(seq 1 20); do [ -z "$(ps -eo sid= | awk -v s=$sid '$1 == s')" ] && break; sleep 0.5; done
  pids=$(ps -eo pid=,sid= | awk -v s=$sid '$2 == s {print $1}'); [ -n "$pids" ] && kill -KILL $pids 2>/dev/null
  : > $L/$1.pid
}
portfree() { for p in "$@"; do (exec 3<>/dev/tcp/127.0.0.1/$p) 2>/dev/null && { echo "port $p busy"; return 1; }; done; return 0; }
drive() { (cd $W && $NP $E/driver/bin/python -I $W/drivers/drive_smoke.py "$1" "$2" $O) | grep -E '^\[FAIL\]|^RESULT'; }
errs() { grep -iE "error|traceback|exception" $L/$1.log | cut -c1-240 | sort | uniq -c | head -10; }
fr() { $E/$1/bin/pip freeze | grep -iE '^(reflex|xy)' | tr '\n' ' '; }
# app NAME VENV : $W/apps/NAME, a blank app initialized by that venv's reflex, with the smoke page as its module
app() {
  local d=$W/apps/$1
  [ -f $d/rxconfig.py ] || { mkdir -p $d && (cd $d && $E/$2/bin/reflex init --template blank > $L/init-$1.log 2>&1) || { tail -20 $L/init-$1.log; return 1; }; }
  cp $W/smoke_app.py $d/$1/$1.py
}
