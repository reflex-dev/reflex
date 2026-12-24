import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";
import { createContext, SourceTextModule, SyntheticModule } from "node:vm";

// otel.js as the plugin installs it, with the OpenTelemetry SDK replaced by a
// tracer that records what each span is told.
const source = fs.readFileSync(process.argv[2], "utf8");

const spans = [];
class Span {
  calls = [];
  constructor(name) {
    this.name = name;
    spans.push(this);
  }
  spanContext() {
    return { traceFlags: 0 };
  }
  recordException(error) {
    this.calls.push(["recordException", error.message]);
  }
  setStatus({ code, message }) {
    this.calls.push(["setStatus", code, message]);
  }
  end() {
    this.calls.push(["end"]);
  }
}
class Stub {}
const window = {};
const context = createContext({ window, queueMicrotask, performance });
const imports = {
  react: { createElement() {}, Profiler: Stub },
  "@opentelemetry/api": {
    context: { active() {} },
    SpanKind: { PRODUCER: 3 },
    SpanStatusCode: { ERROR: 2 },
    trace: { setSpan() {} },
    TraceFlags: { SAMPLED: 1 },
  },
  "@opentelemetry/core": {
    setGlobalErrorHandler() {},
    W3CTraceContextPropagator: Stub,
  },
  "@opentelemetry/exporter-trace-otlp-http": { OTLPTraceExporter: Stub },
  "@opentelemetry/resources": { resourceFromAttributes() {} },
  "@opentelemetry/sdk-trace-web": {
    AlwaysOffSampler: Stub,
    BatchSpanProcessor: Stub,
    ParentBasedSampler: Stub,
    TraceIdRatioBasedSampler: Stub,
    WebTracerProvider: class {
      getTracer() {
        return { startSpan: (name) => new Span(name) };
      }
    },
  },
  "web-vitals": {
    onCLS() {},
    onFCP() {},
    onINP() {},
    onLCP() {},
    onTTFB() {},
  },
  "$/env.json": { default: {} },
};
const module = new SourceTextModule(source, { context });
// Node before 22.21 and 24.6 lets go of a linked module once linking is done
// and segfaults evaluating one the GC freed since (nodejs/node#59117), so
// keep every one alive.
const linked = [];
await module.link((specifier) => {
  const dependency = new SyntheticModule(
    Object.keys(imports[specifier]),
    function () {
      for (const [name, value] of Object.entries(imports[specifier]))
        this.setExport(name, value);
    },
    { context },
  );
  linked.push(dependency);
  return dependency;
});
await module.evaluate();
const hooks = window.__reflex_otel;

const settle = () => new Promise((resolve) => setImmediate(resolve));

test("an event's send span ends once the task that sends it is done", async () => {
  spans.length = 0;
  const event = { name: "state.handler" };
  hooks.onEventSend(event);
  assert.deepEqual(spans[0].calls, []);
  await settle();
  assert.deepEqual(
    spans.map((span) => [span.name, span.calls]),
    [["state.handler", [["end"]]]],
  );
});

test("an event rejected in the task that sends it ends its span as an error, once", async () => {
  spans.length = 0;
  const event = { name: "state.handler" };
  hooks.onEventSend(event);
  hooks.onEventRejected(event, new RangeError("too large"));
  await settle();
  assert.deepEqual(
    spans.map((span) => [span.name, span.calls]),
    [
      [
        "state.handler",
        [
          ["recordException", "too large"],
          ["setStatus", 2, "too large"],
          ["end"],
        ],
      ],
    ],
  );
});

test("a rejection after the span ended, or of an event never sent, changes nothing", async () => {
  spans.length = 0;
  const event = { name: "state.handler" };
  hooks.onEventSend(event);
  await settle();
  hooks.onEventRejected(event, new RangeError("late"));
  hooks.onEventRejected({ name: "other" }, new RangeError("unsent"));
  assert.deepEqual(
    spans.map((span) => [span.name, span.calls]),
    [["state.handler", [["end"]]]],
  );
});

test("an upload's send span ends at once", () => {
  spans.length = 0;
  hooks.onUploadSend("state.upload", {});
  assert.deepEqual(
    spans.map((span) => [span.name, span.calls]),
    [["state.upload", [["end"]]]],
  );
});
