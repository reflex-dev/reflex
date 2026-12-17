# otel-workflow (Opus medium) — #8111/#8115/#8117/#8118/#8234 span pass in dev, prod, prod+Redis 3 workers; traces/metrics match baseline; mixed graphs fine.
- O1 (medium, REGRESSION): pip install reflex-otel==0.2.2a1 next to opentelemetry-sdk 1.36 → api upgraded to 1.46, SDK stays 1.36, SDK import fails (opentelemetry._events), caught as ImportError → "opentelemetry-sdk is not installed; nothing is exported": zero backend telemetry. Changelog describes only log export failure.
- O2 (low): logs warning explanation wrong when app set global tracer provider and called instrument() with no args.
- O3 (low, pre-existing): README recommends OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED, rejected by current SDKs.
- related packaging P4: instrumentation floors >=0.49b0 unsatisfiable with api>=1.37 (real floor 0.58b0).
