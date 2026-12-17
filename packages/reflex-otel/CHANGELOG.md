

<!-- towncrier release notes start -->

## v0.2.2a2 (2026-12-17)

### Bug Fixes

- When `opentelemetry-sdk` is installed but fails to load, for example because it is older than `opentelemetry-api`, `instrument()` now logs the import error and both versions instead of reporting the SDK as not installed. ([#8330](https://github.com/reflex-dev/reflex/issues/8330))

### Documentation


### Miscellaneous

- The `opentelemetry-instrumentation` and `opentelemetry-instrumentation-asgi` minimums are now 0.58b0, the oldest release that installs alongside `opentelemetry-api` 1.37. ([#8330](https://github.com/reflex-dev/reflex/issues/8330))


## v0.2.2a1 (2026-12-16)

### Breaking Changes

- `opentelemetry-api` 1.37 (September 2025) is now the minimum. `opentelemetry-sdk` and its exporters are not dependencies of reflex-otel, and each SDK release requires the API release of its own version, so an older SDK stops loading after the upgrade. Upgrade them together: `pip install -U reflex-otel opentelemetry-sdk opentelemetry-exporter-otlp`. ([#8115](https://github.com/reflex-dev/reflex/issues/8115), [#8330](https://github.com/reflex-dev/reflex/issues/8330))

### Features

- `ReflexInstrumentor` passes its `meter_provider` on to reflex-workflow, so the workflow engine's metrics go through the same provider as Reflex's own. ([#8111](https://github.com/reflex-dev/reflex/issues/8111))
- Reflex's own log records, including reflex-workflow's, now reach an OpenTelemetry logs pipeline. `ReflexInstrumentor().instrument()` attaches a handler to the `reflex` logger when `OTEL_LOGS_EXPORTER` names an exporter or a `logger_provider` is passed, and `OTEL_LOGS_EXPORTER` on its own now configures the SDK. Records at `INFO` and above are exported whatever the CLI log level; set `OTEL_PYTHON_REFLEX_LOG_LEVEL` or pass `log_level=` to choose another level. ([#8115](https://github.com/reflex-dev/reflex/issues/8115))
- The `reflex` log bridge exports a record's `otel.event.name` extra as the OTLP event name, as well as an attribute. ([#8117](https://github.com/reflex-dev/reflex/issues/8117))
- `ReflexInstrumentor().instrument(workflow_identifiers=True)`, or `OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS=true`, records each reflex-workflow attempt's run, parent and event keys on its span, so a run's history can be assembled from traces. It is off by default; turn it on when your keys are surrogate ids. ([#8118](https://github.com/reflex-dev/reflex/issues/8118))

### Bug Fixes

- An event the browser refuses to send because it is larger than `REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE` is now traced as an error span, not as a successful send. ([#8234](https://github.com/reflex-dev/reflex/issues/8234))


## v0.2.1 (2026-11-11)

### Features

- `ReflexInstrumentor().instrument()` also turns on the trace points of `reflex-workflow` when it is installed: one `CONSUMER` span per step attempt, linked to the span that scheduled it. ([#7635](https://github.com/reflex-dev/reflex/issues/7635))


## v0.2.0 (2026-10-08)

### Breaking Changes

- Require Python 3.11 or newer; Python 3.10 is no longer supported.
- Require `reflex-base` 0.10 or newer.


## v0.1.0 (2026-09-11)

### Features

- Add the `reflex-otel` package: an OpenTelemetry instrumentor that turns on the framework's built-in trace points and metrics (one span per event handler run, chained events parented under the enqueuing span, frontend `traceparent` propagation, event/state/websocket metrics, compile spans) and wraps the ASGI app in the OpenTelemetry ASGI middleware. `OtelPlugin(endpoint=...)` adds browser tracing (a `traceparent` on sampled events and uploads, web vitals, React render timing) to the compiled frontend; without an endpoint nothing is exported. Failed browser exports (for example a collector without CORS) are reported through the app's `frontend_exception_handler`. ([#6227](https://github.com/reflex-dev/reflex/issues/6227))

### Documentation

- Correct the environment-variable setup example to select HTTP/protobuf for the installed OTLP HTTP exporter. ([#7086](https://github.com/reflex-dev/reflex/issues/7086))
