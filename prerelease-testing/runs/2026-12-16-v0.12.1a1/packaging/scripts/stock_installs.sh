#!/usr/bin/env bash
# Stock installs: pip (python -m venv, no --pre) and uv pip (no --prerelease flag), py3.11/3.12/3.14, plus pip -U from 0.12.0.
set -u
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
W=$SB/apps/packaging; cd $SB; E=$SB/envs
show() { echo "--- $1"; "$E/$1/bin/python" -I -m pip freeze 2>/dev/null | grep -iE '^(reflex|greenlet|sqlalchemy|sqlmodel|pydantic|alembic)' || uv --no-config pip freeze --python $E/$1/bin/python | grep -iE '^(reflex|greenlet|sqlalchemy|sqlmodel|pydantic|alembic)'; echo "prereleases: $( ("$E/$1/bin/python" -I -m pip freeze 2>/dev/null || uv --no-config pip freeze --python $E/$1/bin/python) | grep -E '[0-9](a|b|rc|\.dev)[0-9]' | tr '\n' ' ')"; }
for py in 3.11 3.12 3.14; do
  P=$(uv --no-config python find $py)
  n=packaging-pip$py; rm -rf $E/$n; $P -m venv $E/$n && $E/$n/bin/python -m pip install -q -U pip >/dev/null 2>&1
  $E/$n/bin/python -m pip install -q 'reflex[db]==0.12.1a1' > $W/logs/pip$py.log 2>&1; echo "pip $py rc=$?"; show $n; $E/$n/bin/python -m pip check
  n=packaging-uv$py; rm -rf $E/$n; uv --no-config venv -q --python $py $E/$n
  uv --no-config pip install -q --python $E/$n/bin/python 'reflex[db]==0.12.1a1' > $W/logs/uv$py.log 2>&1; echo "uv $py rc=$?"; tail -3 $W/logs/uv$py.log; show $n; uv --no-config pip check --python $E/$n/bin/python
done
# pip plain (no extras) 3.12
n=packaging-pipplain; rm -rf $E/$n; $(uv --no-config python find 3.12) -m venv $E/$n; $E/$n/bin/python -m pip install -q 'reflex==0.12.1a1' >$W/logs/pipplain.log 2>&1; echo "pip plain rc=$?"; show $n; $E/$n/bin/python -m pip check
# upgrade path
n=packaging-pipupg; rm -rf $E/$n; $(uv --no-config python find 3.12) -m venv $E/$n; $E/$n/bin/python -m pip install -q 'reflex==0.12.0' >/dev/null 2>&1; echo "before -U:"; show $n
$E/$n/bin/python -m pip install -q -U --pre reflex >$W/logs/pipupg.log 2>&1; echo "pip -U --pre reflex rc=$?"; show $n; $E/$n/bin/python -m pip check
