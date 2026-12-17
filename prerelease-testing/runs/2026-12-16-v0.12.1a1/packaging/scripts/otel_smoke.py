"""Instrument + emit one reflex log record through the OTel logs bridge with an in-memory exporter."""
import logging, os, sys
import reflex_otel
assert "/envs/" in reflex_otel.__file__, reflex_otel.__file__
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import SimpleLogRecordProcessor
try:
    from opentelemetry.sdk._logs.export import InMemoryLogExporter
except ImportError:
    from opentelemetry.sdk._logs.export.in_memory_log_exporter import InMemoryLogExporter
from reflex_otel import ReflexInstrumentor
exp = InMemoryLogExporter(); lp = LoggerProvider(); lp.add_log_record_processor(SimpleLogRecordProcessor(exp))
ReflexInstrumentor().instrument(logger_provider=lp)
logging.getLogger("reflex").warning("hello from reflex logger", extra={"otel.event.name": "qa.event"})
recs = exp.get_finished_logs()
print("records:", len(recs), [(getattr(r, "log_record", r).body, getattr(getattr(r, "log_record", r), "event_name", None)) for r in recs])
ReflexInstrumentor().uninstrument()
sys.exit(0 if recs else 1)
