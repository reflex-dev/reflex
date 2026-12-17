#!/usr/bin/env bash
# build_grid_venv.sh [base-venv] [new-venv]: $SB/envs/<new-venv> (default comp-grid) = the exact package set of
# $SB/envs/<base-venv> (default new) + plotly==6.3.0 + pandas<3, for `run.sh grid <new-venv>` (gridapp imports plotly).
set -eu
: "${SB:?set SB to the scratch root}"; B=${1:-new}; N=${2:-comp-grid}
cd "$SB"   # never run uv from a reflex checkout
uv --no-config pip freeze --python envs/$B/bin/python > envs/$N.freeze.txt
uv --no-config venv -q --python "$(envs/$B/bin/python -c 'import sys; print("%d.%d" % sys.version_info[:2])')" envs/$N
uv --no-config pip install -q --python envs/$N/bin/python --prerelease=allow -r envs/$N.freeze.txt plotly==6.3.0 'pandas<3'
envs/$N/bin/python -I -c 'import importlib.metadata as m; print({p: m.version(p) for p in ("reflex", "reflex-components-dataeditor", "reflex-components-plotly", "plotly", "pandas")})'
