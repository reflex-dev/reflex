#!/bin/bash
# usage: pyver_smoke.sh <label> <uv python spec>
set -u
SB2=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2
label=$1; spec=$2
cd "$SB2"
log=$SB2/logs/pyver-$label.log
: > $log
{
  echo "== venv $spec"
  uv --no-config venv --seed --python "$spec" "$SB2/envs/py$label" 2>&1 | tail -2
  "$SB2/envs/py$label/bin/python" -VV
  "$SB2/envs/py$label/bin/python" -c "import sys; print('gil_enabled', getattr(sys,'_is_gil_enabled',lambda:True)())"
  echo "== pip install"
  "$SB2/envs/py$label/bin/pip" install -q 'reflex[db]==0.12.0a2' 2>&1 | tail -15
  echo "pip rc=${PIPESTATUS[0]}"
  "$SB2/envs/py$label/bin/pip" list 2>/dev/null | grep -i -E '^reflex|granian|pydantic |sqlalchemy|psutil|orjson|uvloop'
  mkdir -p "$SB2/apps/pv$label" && cd "$SB2/apps/pv$label"
  echo "== init"
  "$SB2/envs/py$label/bin/reflex" init --template blank 2>&1 | tail -5; echo "init rc=${PIPESTATUS[0]}"
  echo "== export"
  "$SB2/envs/py$label/bin/reflex" export --no-zip 2>&1 | tail -8; echo "export rc=${PIPESTATUS[0]}"
} >> $log 2>&1
echo DONE >> $log
