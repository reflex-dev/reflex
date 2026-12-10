#!/usr/bin/env bash
# build_envs.sh : stock-pip venvs for the post-release smoke of reflex $NEW. Run from a neutral directory.
#   NEW=0.12.0 PREV=0.11.0 PREV_CUTOFF=2026-12-03T00:00:00Z ALPHA=0.12.0a5 ALPHA_CUTOFF=2026-12-10T00:00:00Z \
#     SB=<scratch> bash build_envs.sh
# PREV_CUTOFF: a time before the train's first alpha was uploaded (pip rebuilds what a user had then).
# ALPHA_CUTOFF: a time after the last alpha and before the first final wave.
# XY_SPEC / ENT_SPEC: the downstream packages to check (default: their latest releases).
set -u
: "${NEW:?} ${PREV:?} ${PREV_CUTOFF:?} ${ALPHA:?} ${ALPHA_CUTOFF:?}"
FX=$(cd "$(dirname "$0")" && pwd); source $FX/lib.sh
XY_SPEC=${XY_SPEC:-xy[reflex]}; ENT_SPEC=${ENT_SPEC:-reflex-enterprise}; PY=${PYTHON:-python3}
mkv() { [ -x $E/$1/bin/pip ] || { $PY -m venv $E/$1 && $E/$1/bin/pip -q install -U pip; }; }
allpre() { $E/$1/bin/pip freeze | grep -E '==[0-9.]+(a|b|rc|\.dev)[0-9]+' | tr '\n' ' '; }
pc() { $E/$1/bin/pip check 2>&1 | tr '\n' ' '; }
report() { echo "[$1] reflex*: $(fr $1)"; echo "[$1] pre-releases in freeze: [$(allpre $1)]"; echo "[$1] pip check: $(pc $1)"; }
pipi() { local v=$1; shift; $E/$v/bin/pip -q --no-cache-dir install "$@" 2>&1 | tail -3; }
{
echo "=== $P-fresh: pip install reflex==$NEW (no --pre)"; mkv $P-fresh; pipi $P-fresh "reflex==$NEW"; report $P-fresh
echo "=== $P-fresh-db: pip install 'reflex[db]==$NEW'"; mkv $P-fresh-db; pipi $P-fresh-db "reflex[db]==$NEW"; report $P-fresh-db
echo "=== $P-fresh-unpinned: pip install reflex"; mkv $P-fresh-unpinned; pipi $P-fresh-unpinned reflex; report $P-fresh-unpinned
echo "=== $P-from-prev: reflex as of $PREV_CUTOFF (upgraded later by run_smoke.sh)"
mkv $P-from-prev; pipi $P-from-prev --uploaded-prior-to "$PREV_CUTOFF" reflex; echo "[$P-from-prev] before: $(fr $P-from-prev)"
echo "=== $P-from-alpha: reflex==$ALPHA as of $ALPHA_CUTOFF (upgraded later by run_smoke.sh)"
mkv $P-from-alpha; pipi $P-from-alpha --uploaded-prior-to "$ALPHA_CUTOFF" "reflex==$ALPHA"; echo "[$P-from-alpha] before: $(fr $P-from-alpha)"
echo "=== $P-prev-today: pip install reflex==$PREV today (what a pinned app gets on its next fresh install)"
mkv $P-prev-today; pipi $P-prev-today "reflex==$PREV"; report $P-prev-today
echo "=== $P-ds: reflex==$NEW + $XY_SPEC + $ENT_SPEC"; mkv $P-ds; pipi $P-ds "reflex==$NEW" "$XY_SPEC" "$ENT_SPEC"; report $P-ds
echo "[$P-ds] downstream: $($E/$P-ds/bin/pip freeze | grep -iE '^(xy|reflex-enterprise)==' | tr '\n' ' ')"
} 2>&1 | tee $O/envs.txt
echo "=== driver (uv venv with playwright; Chromium from /opt/pw-browsers)"
[ -x $E/driver/bin/python ] || { uv --no-config venv -q --python 3.12 $E/driver && uv --no-config pip install -q --python $E/driver/bin/python playwright httpx; }
$E/driver/bin/python -c 'import playwright; print("driver ok")'
