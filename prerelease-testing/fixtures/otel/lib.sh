# source me: shared settings of the otel fixture area.
#   SB (required) scratch root; W work dir (default $SB/apps/otel; app copy, runs/, pg data); P venv prefix (default otel)
#   QA_OTLP_PORT receiver (8848), QA_PG_PORT Postgres (8847), FP/BP dev (3840/8840), PP prod single port (3841)
FX=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); BIN=$(cd "$FX/../bin" && pwd)
: "${SB:?set SB to the scratch root}"
: "${W:=$SB/apps/otel}"; : "${P:=otel}"; : "${QA_OTLP_PORT:=8848}"; : "${QA_PG_PORT:=8847}"
: "${FP:=3840}"; : "${BP:=8840}"; : "${PP:=3841}"; : "${DRIVER:=driver}"
export SB W P QA_OTLP_PORT QA_PG_PORT REFLEX_TELEMETRY_ENABLED=false
RECV=$SB/envs/$P-recv/bin/python   # opentelemetry-proto: the receiver; summarize.py needs only the stdlib
DPY=$SB/envs/$DRIVER/bin/python
NP="env NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1"
