#!/usr/bin/env bash
# sdk136.sh : 1210/F-005, the documented upgrade path with an older opentelemetry-sdk, stock pip.
#  1. $SB/envs/$P-sdk136: reflex[db]==$NEW_VERSION, reflex-otel==$OLD_OTEL (0.2.1), opentelemetry-sdk and
#     -exporter-otlp-proto-http 1.36.0, reflex-workflow, psycopg  -> quickrun m1 (0.2.1 exports traces + metrics)
#  2. pip install -U $PIP_PRE reflex-otel (pip raises opentelemetry-api, keeps the SDK at 1.36.0)  -> quickrun m2: the
#     startup warning must name both versions and the import error; nothing is exported
#  3. pip install -U opentelemetry-sdk opentelemetry-exporter-otlp (the warning's advice)  -> quickrun m3: full export
# Postgres must be up (pg.sh start). PIP_PRE=--pre for an alpha reflex-otel.
set -u; . "$(dirname "$0")/lib.sh"
: "${NEW_VERSION:?set NEW_VERSION, e.g. 0.12.1}"; E=$SB/envs/$P-sdk136; OLD=${OLD_OTEL:-0.2.1}
rm -rf $E; ${PY:-python3.12} -m venv $E && $E/bin/python -m pip install -q -U pip
$E/bin/python -m pip install -q "reflex[db]==$NEW_VERSION" "reflex-otel==$OLD" reflex-workflow 'opentelemetry-sdk==1.36.0' \
  'opentelemetry-exporter-otlp-proto-http==1.36.0' 'psycopg[binary]' ${PYDANTIC_PIN:-}
ver() { $E/bin/python -I -c 'import importlib.metadata as m; print(" ".join(f"{p}={m.version(p)}" for p in ("reflex", "reflex-otel", "opentelemetry-api", "opentelemetry-sdk")))'; }
echo "m1: $(ver)"; $FX/quickrun.sh $P-sdk136 m1 "ping warn boom start_job small big"
$E/bin/python -m pip install -q -U ${PIP_PRE:-} reflex-otel 2> $W/sdk136-upgrade.err
echo "m2: $(ver)"; $FX/quickrun.sh $P-sdk136 m2 "ping warn boom start_job small big"
grep -A5 'OTEL_TRACES_EXPORTER' $W/runs/m2/server.log | head -6
$E/bin/python -m pip install -q -U opentelemetry-sdk opentelemetry-exporter-otlp
echo "m3: $(ver) $($E/bin/python -m pip check | tail -1)"; $FX/quickrun.sh $P-sdk136 m3 "ping warn boom start_job deliver split doomed small big"
for r in m1 m2 m3; do echo "== $r"; head -40 $W/runs/$r/summary.txt; done
