#!/usr/bin/env bash
# floors.sh <reflex-otel version> <declared instrumentation floor> [lower floor]   e.g. floors.sh 0.2.2 0.58b0 0.57b0
# 1210/F-011 with uv: pins opentelemetry-api to its floor 1.37.0 and opentelemetry-instrumentation(-asgi) to the declared
# floor (must resolve and import) and to a lower one (must be refused), then `--resolution lowest` of every dependency
# (must resolve and import). Venvs $SB/envs/$P-floor-*, rebuilt each run.
set -u; . "$(dirname "$0")/lib.sh"
V=${1:?reflex-otel version}; FL=${2:?declared floor}; LO=${3:-}
try() {  # try <name> <uv pip install args...>
  local n=$P-floor-$1 e=$SB/envs/$P-floor-$1; shift
  (cd $SB && rm -rf envs/$n && uv --no-config venv -q --python 3.12 envs/$n && uv --no-config pip install -q --python envs/$n/bin/python ${PRE:-} "$@") > $W/floors-$n.log 2>&1 \
    && echo "$n: resolved; $($e/bin/python -I -c 'import reflex_otel, importlib.metadata as m; print("import OK", {p: m.version(p) for p in ("opentelemetry-api", "opentelemetry-instrumentation", "reflex-base")})' 2>&1 | tail -1)" \
    || echo "$n: NOT resolvable: $(grep -m1 -iE 'because|unsatisfiable|no solution' $W/floors-$n.log | cut -c1-200)"
}
mkdir -p $W
try floor "reflex-otel==$V" opentelemetry-api==1.37.0 "opentelemetry-instrumentation==$FL" "opentelemetry-instrumentation-asgi==$FL"
[ -n "$LO" ] && try below "reflex-otel==$V" opentelemetry-api==1.37.0 "opentelemetry-instrumentation==$LO" "opentelemetry-instrumentation-asgi==$LO"
try lowest --resolution lowest "reflex-otel==$V"
