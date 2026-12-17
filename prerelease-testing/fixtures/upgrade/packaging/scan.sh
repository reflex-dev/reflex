#!/usr/bin/env bash
# packaging/scan.sh [hosting-cli version ...]   (default: 0.2.9 0.2.10): 1210/F-010, offline only.
# Builds $SB/envs/$VENV_PREFIX-hcli-<v> (reflex-hosting-cli==<v> alone) and calls `reflex_cli.v2.scan._zip_app_source`
# on a sample tree (scan_zip_probe.py) and on *.db edge cases (scan_db_edge.py), listing what would be archived.
# Nothing logs in and nothing is uploaded: the probes only build the zip in memory.
set -u; . "$(dirname "$0")/../bin/env.sh"
for v in ${@:-0.2.9 0.2.10}; do
  e=$VENV_PREFIX-hcli-$v; d=$W/packaging/scan-$v; rm -rf $d; mkdir -p $d
  [ -x $SB/envs/$e/bin/python ] || (cd $SB && uv --no-config venv -q --python 3.12 envs/$e && uv --no-config pip install -q --python envs/$e/bin/python "reflex-hosting-cli==$v") \
    || { echo "could not build $e"; continue; }
  echo "== reflex-hosting-cli $v"
  $SB/envs/$e/bin/python -I $UPG_ROOT/packaging/scan_zip_probe.py $d | sed 's/^/  /'
  $SB/envs/$e/bin/python -I $UPG_ROOT/packaging/scan_db_edge.py $d | sed 's/^/  /'
done
