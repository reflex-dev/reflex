# Observability (OpenTelemetry)

Reflex has built-in [OpenTelemetry](https://opentelemetry.io) trace points and
metrics. They are inert (one boolean check) until you install the optional
`reflex-otel` package and turn them on. Any OpenTelemetry backend works:
Jaeger, Grafana Tempo, SigNoz, Honeycomb, Datadog, ...

## Backend: install and enable

```bash
pip install reflex-otel opentelemetry-sdk opentelemetry-exporter-otlp-proto-http
```

Enable the Reflex instrumentation at import time of your app module:

```python
from reflex_otel import ReflexInstrumentor

ReflexInstrumentor().instrument()
```

A second call is a silent no-op, so the line needs no guard. Configure the
SDK through the standard environment: when `OTEL_TRACES_EXPORTER`,
`OTEL_METRICS_EXPORTER` or `OTEL_LOGS_EXPORTER` names an exporter and no SDK
provider has been installed yet,
`instrument()` configures `opentelemetry-sdk` from the `OTEL_*` variables,
exactly as `opentelemetry-instrument` would:

```bash
OTEL_SERVICE_NAME=my_app OTEL_TRACES_EXPORTER=otlp OTEL_METRICS_EXPORTER=otlp \
  OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf \
  OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318 reflex run
```

The protocol setting selects the HTTP exporter installed above for every
signal. Without it, `otlp` defaults to gRPC and requires the separate gRPC
exporter package.

To build the providers yourself, pass them instead:
`instrument(tracer_provider=..., meter_provider=..., logger_provider=...)`, from a module that is
imported once (test harnesses re-import the app module, and the SDK warns
when a provider is overridden).

`ReflexInstrumentor` also registers the standard `opentelemetry_instrumentor`
entry point, so `opentelemetry-instrument reflex run` enables it with no code.

### What is traced

- One span per event handler run, named after the event, with
  `reflex.event.name`, `reflex.event.txid`, `reflex.event.background`,
  `session.id` and `code.function.name`. Exceptions are recorded on the span
  with their message and stack trace. Events sent by the browser are
  `CONSUMER` spans: a new trace, or a child of the browser's `PRODUCER` span
  when the frontend plugin (below) is active. Only string `traceparent` and
  `tracestate` fields are read from an event; the client's sampled flag is
  honoured by a parent-based sampler, so set `OTEL_TRACES_SAMPLER=always_on`
  (or a `ParentBased` sampler with explicit remote decisions) to keep
  sampling on the server.
- Events returned by a handler (chained events) are `INTERNAL` children of the
  span that produced them.
- HTTP requests and the websocket connection get spans and `http.server.*`
  metrics from the OpenTelemetry ASGI middleware, using the stable HTTP
  semantic conventions (`OTEL_SEMCONV_STABILITY_OPT_IN=http` is set unless
  you chose a value). The frontend's `/ping` poll and, when the backend
  serves the compiled frontend, its `/assets/` are excluded by default
  (`excluded_urls=` or `OTEL_PYTHON_REFLEX_EXCLUDED_URLS`).
- Each app compile is a `reflex.compile` span with the stages
  (`reflex.compile.pages`, `reflex.compile.write`, ...) as children.

### What leaves the process

Event and handler names, a pseudonymous `session.id` (a truncated SHA-256 of
the client token, never the token itself; the token is also redacted from
the websocket span's request attributes), exception types, messages and
stack traces of failed handlers, and the ASGI middleware's request
attributes. Event payloads and state are never recorded as such.

Exception messages and stack traces are exported as Python renders them, on
spans and, through the log bridge, on log records as `exception.message` and
`exception.stacktrace`, so whatever an exception quotes leaves with it. A
SQLAlchemy error renders its SQL statement and bound parameters, so a failed
database write exports the row values it tried to write: create the engine
with `hide_parameters=True` to keep them out of the message (this also hides
them from the terminal). To cap the length of every exported log attribute,
set `OTEL_LOGRECORD_ATTRIBUTE_VALUE_LENGTH_LIMIT` (or
`OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT`, which also caps span attributes).

### Metrics

| Instrument | Type | Unit | Attributes |
| --- | --- | --- | --- |
| `reflex.event.duration` | histogram | s | `reflex.event.name`, `reflex.event.background`, `error.type` |
| `reflex.state.acquire.duration` | histogram | s | `reflex.event.name` |
| `reflex.websocket.message.size` | histogram | By | `network.io.direction` |
| `reflex.websocket.connections` | up-down counter | `{connection}` | |

Pass `meter_provider=` to `instrument()` to export them (defaults to the global
meter provider).

### Logs

With JSON logging on (`REFLEX_LOG_JSON=true` or `--json`), every JSON record
Reflex writes inside a span (log records and plain console output alike)
carries that span's W3C ids, so a log line can be looked up in your tracing
backend and vice versa:

```json
{"level": "error", "message": "...", "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736", "span_id": "00f067aa0ba902b7", "trace_flags": "01"}
```

`trace_flags` is the span's [W3C trace flags](https://www.w3.org/TR/trace-context-2/#trace-flags)
as two hex digits. Its lowest bit is the sampled flag: an odd value (`"01"`,
`"03"`) means the span was sampled, an even one (`"00"`, `"02"`) means it was
not, so Reflex exported no spans for it and its ids won't be found in your
tracing backend.

Records emitted outside a span, or while the instrumentation is off, have no
`trace_id`/`span_id`/`trace_flags` fields.

### Sending Reflex's logs to a logs pipeline

Set `OTEL_LOGS_EXPORTER` (on its own or next to the traces and metrics
variables) or pass `logger_provider=` to `instrument()`:

```bash
OTEL_SERVICE_NAME=my_app OTEL_LOGS_EXPORTER=otlp \
  OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf \
  OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318 reflex run
```

Under the reflex CLI the `reflex` logger does not propagate to the root
logger, which keeps its terminal and `--json` output as they are, so a handler
installed on the root logger never sees a Reflex record. `instrument()`
therefore attaches its own handler to the `reflex` logger, which sends the
records of every package logger beneath it (`reflex_workflow` included) to the
logs pipeline. Each record carries the current span's ids, its code location
and Reflex's extras as `reflex.log.*` and `reflex.deprecation.*` attributes,
and a record logged with an exception carries it as `exception.type`,
`exception.message` and `exception.stacktrace`; hints that only drive the
terminal rendering are dropped. The handler is in addition to the terminal
output and exports `INFO` and above, with a deduplicated record (logged with
`extra={"dedupe": True}`) exported once, as it is printed. What is exported
does not depend on what the terminal shows: `--loglevel warning` still exports
`INFO`, and neither `--loglevel debug` nor `REFLEX_ENABLE_FULL_LOGGING` exports
`DEBUG`. To export another level, set `OTEL_PYTHON_REFLEX_LOG_LEVEL` to a
level name (`DEBUG`, `WARNING`, ...) or number, or pass `log_level=` to
`instrument()`; the CLI lowers the `reflex` logger to whichever of the two
levels is lower, and the terminal keeps filtering at the CLI log level. A
level set on a package logger itself, such as
`logging.getLogger("reflex_workflow").setLevel(logging.WARNING)`, applies to
both. If `instrument()` is given a tracer or meter provider but no
`logger_provider`, it does not configure the SDK from `OTEL_*`, so
`OTEL_LOGS_EXPORTER` alone exports nothing and Reflex logs a warning saying so;
pass `logger_provider=` too. The handler is removed at interpreter exit, before
the SDK shuts down. Outside the CLI the handler stays silent and
Reflex's records go wherever the application's logging sends them: while the
`reflex` logger propagates, to the root logger's handlers, or with none
anywhere, to stderr as Python's last-resort output.

With `reflex-workflow`, every step attempt whose result landed is one record on
the `reflex_workflow.attempts` logger at `INFO`, with `otel.event.name` set to
`reflex.workflow.attempt` and the attempt span's attributes
(`reflex.workflow.table`, `.step`, `.attempt`, `.lane`, `.outcome` and, on a
failure, `error.type`) as extras of its own, so a log pipeline can follow a
workflow without sampling. The bridge exports it at `INFO`, but the terminal
shows that logger's records only at `--loglevel debug` (in `--json` mode, as a
line with the attributes and `otel.event.name` as keys).

Extras of any record on a Reflex logger reach both the same way:
`extra={"order.id": 7}` is a key of the `--json` line (the standard keys win
over an extra of the same name) and an attribute of the exported record. Only
Reflex's own loggers (`reflex` and the packages under it, `reflex_workflow` and
`reflex_otel` included) add their extras to the `--json` line; other loggers
routed to it, such as Granian's, keep the standard keys only. Under the reflex CLI, whose bridge
does the export, `otel.event.name` (the attempt record's, or your own
`extra={"otel.event.name": "..."}`) also becomes the exported record's event
name; outside the CLI it stays an ordinary attribute.

Your application's own loggers go through the root logger, where the SDK
installs no handler by default: install
[`opentelemetry-instrumentation-logging`](https://opentelemetry-python-contrib.readthedocs.io/en/latest/instrumentation/logging/logging.html)
0.61b0 or later, which adds one when it is instrumented, by
`opentelemetry-instrument` or by `LoggingInstrumentor().instrument()` after
`ReflexInstrumentor().instrument()`. Leave
`OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED` unset: while it is `true`
the instrumentation skips its handler, so an SDK older than 1.46 installs its
deprecated one instead, and 1.46, which no longer honors the variable,
installs none. Two things to know once the root logger has a handler:

- The root logger's level defaults to `WARNING`, so `INFO` and `DEBUG`
  records of your loggers are dropped before any handler sees them. Lower it
  with `logging.getLogger().setLevel(logging.INFO)`.
- Once the root logger has a handler, Python stops printing its records to
  the terminal through its last-resort handler. With only an OpenTelemetry
  handler there, your loggers' output goes to the collector and no longer to
  the terminal; add a `logging.StreamHandler()` to keep both. Reflex's own
  terminal output is unaffected.

## Frontend: browser traces

Add the plugin to your config to trace the browser as well:

```python
# rxconfig.py
import reflex as rx
from reflex_otel import OtelPlugin

config = rx.Config(
    app_name="my_app",
    plugins=[OtelPlugin(endpoint="https://collector.example.com/v1/traces")],
)
```

The compiled frontend then

- sends a W3C `traceparent` with every event and file upload, so each user
  interaction is one trace: browser span → backend event span → chained
  events;
- reports web vitals (`web_vital.LCP`, `CLS`, `INP`, `FCP`, `TTFB`) as spans;
- with `render_timing=True`, reports React commits as `react.render` spans
  (one per commit; uses the `react-dom/profiling` build);
- records `socket.connect` / `socket.disconnect` spans.

`endpoint` is required to export: a URL the browser can reach that accepts
OTLP/HTTP (CORS). It has no default and the backend's `OTEL_EXPORTER_OTLP_*`
variables are not consulted, since they usually name a collector on a private
network. Without it the plugin installs no exporter and browser spans are
dropped. The first failed export on a page is reported through the app's
`frontend_exception_handler`, so a rejected collector shows up in the backend
terminal as an `OtelExportError`. `service_name` defaults to `<app_name>-frontend`. `headers` are
compiled into the public bundle, so never put secrets in them. `sample_rate`
(default `1.0`) samples browser traces at the root. Only sampled browser spans
send a `traceparent`, so the backend joins those traces and samples every
other event on its own; a low browser rate does not cap backend tracing.
