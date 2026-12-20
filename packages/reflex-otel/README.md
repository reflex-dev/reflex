# reflex-otel

OpenTelemetry instrumentation for the Reflex framework.

```python
from reflex_otel import ReflexInstrumentor

ReflexInstrumentor().instrument()
```

Nothing in the app module needs guarding: a second `instrument()` is a silent
no-op, so the line above can run every time the module is imported.

`opentelemetry-sdk` and the exporters are not dependencies of this package:
install them yourself, 1.37 or later. Each SDK release requires the
`opentelemetry-api` release of the same version, and upgrading reflex-otel can
upgrade the API, so upgrade them together:
`pip install -U reflex-otel opentelemetry-sdk opentelemetry-exporter-otlp`.
An SDK older than the API it runs against does not work with it. When an
`OTEL_*_EXPORTER` variable makes `instrument()` configure the SDK and the SDK
fails to load, `instrument()` logs a warning with the import error, naming both
versions when they differ.

Configure the SDK the way you prefer:

- Set the standard variables and let `instrument()` do it. When
  `OTEL_TRACES_EXPORTER`, `OTEL_METRICS_EXPORTER` or `OTEL_LOGS_EXPORTER`
  names an exporter and no SDK provider has been installed yet, `instrument()` configures `opentelemetry-sdk` from
  the `OTEL_*` environment, exactly as `opentelemetry-instrument` would:

  ```bash
  OTEL_SERVICE_NAME=myapp OTEL_TRACES_EXPORTER=otlp OTEL_METRICS_EXPORTER=otlp \
    OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf \
    OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318 reflex run
  ```

  Install `opentelemetry-exporter-otlp-proto-http` for this HTTP/protobuf
  configuration. Without the protocol setting, `otlp` defaults to gRPC and
  requires the separate gRPC exporter package.

- Or build the providers yourself and pass them:
  `ReflexInstrumentor().instrument(tracer_provider=provider, meter_provider=meter_provider, logger_provider=logger_provider)`.
  Do that from a module that is imported once (not the app module, which
  test harnesses may re-import) or the SDK warns about overriding providers.

- Or use no code at all: the package registers an `opentelemetry_instrumentor`
  entry point, so `opentelemetry-instrument reflex run` enables it (the
  auto-instrumentation `sitecustomize` reaches the backend worker through the
  inherited `PYTHONPATH`).

## What you get

Traces:

- One span per event handler run, named after the event: `CONSUMER` for
  events sent by the frontend (a new trace, or a child of the browser's
  `PRODUCER` span when the event carries a `traceparent` field), `INTERNAL`
  for chained events, which are children of the span that enqueued them.
  Only string `traceparent`/`tracestate` fields are read from the event;
  they never reach the handler, and `baggage` or anything else a client
  sends is ignored. The sampled flag of a client `traceparent` is honoured
  by the SDK's default parent-based sampler, so a client decides whether its
  own events are recorded; use `ParentBased(root=..., remote_parent_sampled=...,
  remote_parent_not_sampled=...)` or `OTEL_TRACES_SAMPLER=always_on` to keep
  that decision on the server.
- HTTP requests and the websocket connection are wrapped in the standard
  OpenTelemetry ASGI middleware (per-message websocket spans are off).
- One `reflex.compile` span per app compile (`reflex.compile.trigger`,
  `reflex.compile.dry_run`) with the stages `reflex.compile.evaluate_pages`,
  `.pages`, `.copy_assets`, `.install_frontend_packages`, `.write` as
  child spans.

- With `reflex-workflow` installed, one `CONSUMER` span per step attempt,
  named `<table>.<step>`, with `reflex.workflow.table`, `.step`, `.attempt`,
  `.lane`, `.outcome` (`ok`, `retry`, `failed`, `fenced`) and, on a failed
  attempt, `error.type` and the exception. A step runs on whichever worker
  claims it, possibly long after it was scheduled, so its span is a trace root
  that *links* to the span that scheduled it — the `start`, `run` or
  `deliver` call, or the step that returned it — and a retry links to the
  attempt that failed. The `traceparent` travels in the row's `next_args` and
  is stripped before the step sees its arguments.
- With `reflex-workflow` installed, one span per `start`, `run`, `deliver` and
  `cancel` call, inside the caller's span, named `<operation> <table>` after
  the OpenTelemetry messaging conventions (`PRODUCER` for the three that
  schedule a step, `CLIENT` for `cancel`), and a `reflex.workflow.operations`
  counter of those calls by operation, table, step and result (`error`, with
  `error.type`, for a call that raised). The counter records through the
  `meter_provider` passed to `instrument()`. See the reflex-workflow README for
  the attributes.
- With `reflex-workflow` installed, the `reflex.workflow.claim.delay` histogram
  (seconds, by `reflex.workflow.table`, also set on the attempt's span): how
  long a claimed row had been due with no worker holding it, from the later of
  its `wake_at` and the end of the lease the claim replaced. A row claimed for
  an event it held reads zero.
- `reflex.workflow.reclaimed=true` on an attempt whose claim took the row over
  from a lease whose step did not finish: it expired (the worker died or
  overran it) or the worker cancelled the step while shutting down on a row
  nothing had moved on. The step usually runs again under the same attempt
  number. `run`, `cancel`, and a `deliver` that runs its step now or restarts
  a finished run drop a lease that has already ended, since the step it
  covered is replaced. A `deliver` that holds its event for a wait not yet
  armed keeps it, since that step still repeats. A live lease is kept, and the
  running step stops renewing it: a step that outlives that lease marks the
  next claim while it still runs, and is fenced when it commits.
- The `reflex.workflow.claims` counter, by table and
  `reflex.workflow.result`: `executed` when the claim was still valid and its
  step started (counted before the step runs, so an attempt fenced at commit
  is `executed` too), `stale` when `run`, `deliver` or `cancel` moved the row on
  after the claim, `missing` when the row was deleted. Workers competing for
  rows do not produce `stale`, since a claim skips rows another holds; that
  contention shows only in the delay.

What leaves the process: event and handler names, a pseudonymous
`session.id` (a truncated SHA-256 of the client token, never the token
itself), exception types, messages and stack traces of failed handlers and step attempts, and
the ASGI middleware's request attributes with the `token` query parameter of
the websocket URL redacted, and workflow table, step and lane names. Event
payloads, state, step arguments and row columns are never recorded as such,
though an exception message that quotes them leaves with the exception: a
SQLAlchemy error quotes its statement and bound parameters unless the engine
is created with `hide_parameters=True`. `OTEL_LOGRECORD_ATTRIBUTE_VALUE_LENGTH_LIMIT`
caps the length of every exported log attribute, `exception.stacktrace` included.
The one opt-in exception is `workflow_identifiers`, which records a workflow run's
primary key, its parent's, and the key of the event it runs.
The log bridge exports Reflex's log messages as written, and a few of them
(an unfinished event's task name, a lock or stale-event warning) name the
client token. Under the default `enforce` session mode a token alone does not
give access to the tab's state; detach the bridge where `warn` or `off` is set.

Metrics:

| Instrument | Type | Unit | Attributes |
| --- | --- | --- | --- |
| `reflex.event.duration` | histogram | s | `reflex.event.name`, `reflex.event.background`, `error.type` |
| `reflex.state.acquire.duration` | histogram | s | `reflex.event.name` |
| `reflex.websocket.message.size` | histogram | By | `network.io.direction` (`transmit`/`receive`); default `sio` only |
| `reflex.websocket.connections` | up-down counter | `{connection}` | |

Plus the ASGI middleware's `http.server.*` metrics. The instrumentor opts the
middleware into the stable HTTP semantic conventions
(`OTEL_SEMCONV_STABILITY_OPT_IN=http`) unless that variable is already set,
so request attributes use the same generation of names as Reflex's own.

Logs:

With a logs pipeline configured (`OTEL_LOGS_EXPORTER` naming an exporter, or
`logger_provider=`), a process run by the reflex CLI sends the records of the
`reflex` logger and every package logger under it (`reflex_workflow`
included) to it, in addition to the terminal output. It exports `INFO` and
above, once each for a record the terminal deduplicates, whatever the CLI log
level (`--loglevel`) or `REFLEX_ENABLE_FULL_LOGGING`. To export another
level, set `OTEL_PYTHON_REFLEX_LOG_LEVEL` (a level name such as `WARNING`, or
a number) or pass `log_level=` to `instrument()`; the CLI lowers the `reflex`
logger to that level when it is below the CLI log level, and the terminal
keeps filtering at the CLI log level. Given a tracer or meter provider but no
`logger_provider`, or called after the app set a tracer provider itself,
`instrument()` does not configure the SDK, so `OTEL_LOGS_EXPORTER` alone
exports nothing; it logs a warning saying so. The
handler is removed at interpreter exit, before the SDK shuts down. Under the CLI that logger does not propagate to
the root logger, so the instrumentor attaches a handler to it directly; each
record carries the current span's ids, its code location, Reflex's extras as
`reflex.log.*` / `reflex.deprecation.*` and, when logged with an exception,
`exception.*` attributes, with terminal-only rendering hints dropped. Outside
the CLI the handler stays silent and the application's logging applies: the
root logger's handlers while the `reflex` logger propagates, or, with no
handler anywhere, Python's last-resort stderr output.

For the application's own loggers, install
`opentelemetry-instrumentation-logging` 0.61b0 or later, which adds a handler
to the root logger when it is instrumented: by `opentelemetry-instrument`, or
by `LoggingInstrumentor().instrument()` after `ReflexInstrumentor().instrument()`.
Unset `OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED`, the SDK's older,
deprecated switch for such a handler: while it is `true` the instrumentation
skips its handler, so an SDK older than 1.46 installs its deprecated one
instead, and 1.46, which no longer honors the variable, installs none. The
root logger defaults to
`WARNING`, so lower its level for `INFO` records, and once it has only an
OpenTelemetry handler those records stop printing to the terminal; add a
`logging.StreamHandler()` to keep both.

## Browser (frontend) tracing

```python
# rxconfig.py
from reflex_otel import OtelPlugin

config = rx.Config(
    app_name="myapp",
    plugins=[OtelPlugin(endpoint="https://collector.example.com/v1/traces")],
)
```

The plugin compiles a small OpenTelemetry web bundle into the frontend:

- every event sent to the backend gets a `PRODUCER` span and a W3C
  `traceparent`, so the backend event span joins the browser trace (one trace
  per interaction, browser → backend → chained events);
- web vitals (`web_vital.LCP`, `CLS`, `INP`, `FCP`, `TTFB`) as spans with
  `web_vital.value` / `web_vital.rating`;
- with `render_timing=True`, React commits as `react.render` spans
  (`react.render.phase`, `react.render.actual_duration_ms`); this aliases
  `react-dom/client` to the `react-dom/profiling` build and emits one span per
  commit, so it is off by default;
- `socket.connect` / `socket.disconnect` spans for reconnect tracking
  (unintentional disconnects are marked as errors).

Options: `endpoint` (OTLP/HTTP traces URL reachable from the browser; required
to export, with no default and no `OTEL_EXPORTER_OTLP_*` fallback: without it
no exporter is installed and browser spans are dropped), `service_name` (default
`<app_name>-frontend`), `headers` (compiled into the public bundle — no
secrets), `web_vitals`, `render_timing`. The endpoint must allow CORS from the
app origin.

## Options

`instrument()` accepts `tracer_provider`, `meter_provider`, `logger_provider`, `excluded_urls`
(comma-separated URL patterns skipped by the ASGI middleware; defaults to
`OTEL_PYTHON_REFLEX_EXCLUDED_URLS`, else `OTEL_PYTHON_EXCLUDED_URLS`, else
`/ping` plus the compiled frontend's `/assets/` when the backend serves it,
as `reflex run --env prod` does on one port; pass `""`, or set the variable
to an empty string, to exclude nothing), `workflow_identifiers` (record each
reflex-workflow attempt's run, parent and event keys on its span; defaults to
`OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS`, true when it is `true`; with neither set,
reflex-workflow keeps its own setting, off unless turned on) and the ASGI hooks
`server_request_hook`, `client_request_hook`, `client_response_hook`.
Call `instrument()` before the app is served: `uninstrument()` turns the
framework trace points off again, but an ASGI middleware that was already
installed stays until the process restarts.
