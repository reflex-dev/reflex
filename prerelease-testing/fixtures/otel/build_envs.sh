#!/usr/bin/env bash
# build_envs.sh : the venvs of this area (PyPI only, built from $SB, never from a checkout).
#   $P-recv    opentelemetry-proto, for tools/otlp_receiver.py
#   $P-new     reflex[db]==$NEW_VERSION + the latest reflex-otel, reflex-workflow, opentelemetry-sdk/-exporter-otlp, psycopg
#   ($P-sdk136, the stock-pip "older SDK" venv, is built by sdk136.sh itself; $P-floor-* by floors.sh)
# NEW_VERSION is required. PRE=--prerelease=allow for an alpha (uv); PYDANTIC_PIN adds a pin to both app venvs.
set -eu; . "$(dirname "$0")/lib.sh"
: "${NEW_VERSION:?set NEW_VERSION, e.g. 0.12.1}"
cd $SB
uv --no-config venv -q --python 3.12 envs/$P-recv && uv --no-config pip install -q --python envs/$P-recv/bin/python opentelemetry-proto
uv --no-config venv -q --python 3.12 envs/$P-new && uv --no-config pip install -q --python envs/$P-new/bin/python ${PRE:-} \
  "reflex[db]==$NEW_VERSION" reflex-otel reflex-workflow opentelemetry-sdk opentelemetry-exporter-otlp 'psycopg[binary]' ${PYDANTIC_PIN:-}
envs/$P-new/bin/python -I -c 'import importlib.metadata as m; print({p: m.version(p) for p in ("reflex", "reflex-otel", "reflex-workflow", "opentelemetry-api", "opentelemetry-sdk")})'
