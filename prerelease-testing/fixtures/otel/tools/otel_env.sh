# source me: the OTLP/HTTP env-var configuration from the reflex-otel README, pointed at the local receiver
export OTEL_SERVICE_NAME=otelwf-backend
export OTEL_TRACES_EXPORTER=otlp OTEL_METRICS_EXPORTER=otlp OTEL_LOGS_EXPORTER=otlp
export OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:${QA_OTLP_PORT:-8848}
export OTEL_METRIC_EXPORT_INTERVAL=2000 OTEL_BSP_SCHEDULE_DELAY=500 OTEL_BLRP_SCHEDULE_DELAY=500
export REFLEX_TELEMETRY_ENABLED=false
