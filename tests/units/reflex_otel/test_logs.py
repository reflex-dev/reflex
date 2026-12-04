"""Tests for the bridge from the reflex logger to the OpenTelemetry logs pipeline."""

import logging
import sys
import traceback
from collections.abc import Generator

import pytest
from opentelemetry._logs import SeverityNumber
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import (
    InMemoryLogRecordExporter,
    SimpleLogRecordProcessor,
)
from opentelemetry.sdk.trace import TracerProvider
from reflex_base.constants import LogLevel
from reflex_base.utils import log
from reflex_otel import ReflexInstrumentor
from reflex_otel.logs import ReflexLogHandler, severity_number

REFLEX_LOGGER = logging.getLogger("reflex")


@pytest.fixture
def exporter() -> InMemoryLogRecordExporter:
    return InMemoryLogRecordExporter()


@pytest.fixture
def logger_provider(exporter: InMemoryLogRecordExporter) -> LoggerProvider:
    provider = LoggerProvider()
    provider.add_log_record_processor(SimpleLogRecordProcessor(exporter))
    return provider


@pytest.fixture
def instrumentor() -> Generator[ReflexInstrumentor, None, None]:
    inst = ReflexInstrumentor()
    yield inst
    if inst._is_instrumented_by_opentelemetry:
        inst.uninstrument()


@pytest.fixture
def managed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure logging as the reflex CLI does: the reflex logger stops propagating."""
    monkeypatch.setenv(log._MANAGED_ENV_VAR, "true")
    monkeypatch.setattr(log, "_log_level", LogLevel.INFO)
    log.configure()


def _bridges() -> list[logging.Handler]:
    return [h for h in REFLEX_LOGGER.handlers if isinstance(h, ReflexLogHandler)]


@pytest.mark.usefixtures("managed")
def test_reflex_and_workflow_records_reach_the_logs_pipeline(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
):
    """Records of reflex.* and reflex_workflow.* loggers are exported in a CLI process."""
    tracer_provider = TracerProvider()
    instrumentor.instrument(
        tracer_provider=tracer_provider, logger_provider=logger_provider
    )
    assert REFLEX_LOGGER.propagate is False
    progress = object()
    with tracer_provider.get_tracer("test").start_as_current_span("work") as span:
        line = sys._getframe().f_lineno + 1
        logging.getLogger("reflex.state").warning(
            "[bold]state[/bold] %s",
            "lost",
            extra={
                "rich": True,
                "progress": progress,
                "dedupe": True,
                "kind": "deprecation",
                "feature_name": "f",
                "deprecation_version": "0.9",
                "removal_version": "1.0",
                "location": "app.py:3",
                "custom": 3,
                "tags": ["a", "b"],
                "unset": None,
            },
        )
        logging.getLogger("reflex_workflow.engine.execute").error("commit failed")

    (state_record, workflow_record) = exporter.get_finished_logs()
    context = span.get_span_context()

    assert state_record.instrumentation_scope is not None
    assert state_record.instrumentation_scope.name == "reflex.state"
    assert state_record.log_record.body == "state lost"
    assert state_record.log_record.severity_text == "WARN"
    assert state_record.log_record.severity_number == SeverityNumber.WARN
    assert state_record.log_record.trace_id == context.trace_id
    assert state_record.log_record.span_id == context.span_id
    assert dict(state_record.log_record.attributes or {}) == {
        "code.file.path": __file__,
        "code.function.name": (
            "test_reflex_and_workflow_records_reach_the_logs_pipeline"
        ),
        "code.line.number": line,
        "reflex.log.kind": "deprecation",
        "reflex.log.location": "app.py:3",
        "reflex.deprecation.feature_name": "f",
        "reflex.deprecation.version": "0.9",
        "reflex.deprecation.removal_version": "1.0",
        "custom": 3,
        "tags": ("a", "b"),
    }

    assert workflow_record.instrumentation_scope is not None
    assert workflow_record.instrumentation_scope.name == (
        "reflex_workflow.engine.execute"
    )
    assert workflow_record.log_record.body == "commit failed"
    assert workflow_record.log_record.severity_text == "ERROR"
    assert workflow_record.log_record.severity_number == SeverityNumber.ERROR
    assert workflow_record.log_record.trace_id == context.trace_id

    instrumentor.uninstrument()
    assert _bridges() == []
    logging.getLogger("reflex.state").warning("after")
    assert len(exporter.get_finished_logs()) == 2


@pytest.mark.usefixtures("managed")
def test_exception_is_exported_as_attributes(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
):
    instrumentor.instrument(
        tracer_provider=TracerProvider(), logger_provider=logger_provider
    )
    exc = ValueError("boom")
    try:
        raise exc
    except ValueError:
        logging.getLogger("reflex.app").exception("[Reflex Backend Exception]")
    (record,) = exporter.get_finished_logs()
    attributes = dict(record.log_record.attributes or {})
    assert record.log_record.body == "[Reflex Backend Exception]"
    assert {k: v for k, v in attributes.items() if k.startswith("exception.")} == {
        "exception.type": "ValueError",
        "exception.message": "boom",
        "exception.stacktrace": "".join(traceback.format_exception(exc)),
    }


@pytest.mark.usefixtures("managed")
@pytest.mark.parametrize("exporter_env", [None, "", "none"])
def test_no_bridge_without_a_logs_pipeline(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
    exporter_env: str | None,
):
    if exporter_env is None:
        monkeypatch.delenv("OTEL_LOGS_EXPORTER", raising=False)
    else:
        monkeypatch.setenv("OTEL_LOGS_EXPORTER", exporter_env)
    instrumentor.instrument(tracer_provider=TracerProvider())
    assert _bridges() == []


def test_no_bridge_outside_the_cli(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
):
    """Outside the CLI the reflex logger propagates; a root handler already sees its records."""
    assert not log.is_managed_mode()
    instrumentor.instrument(
        tracer_provider=TracerProvider(), logger_provider=logger_provider
    )
    assert _bridges() == []
    logging.getLogger("reflex.state").warning("propagates")
    assert exporter.get_finished_logs() == ()


@pytest.mark.parametrize(
    ("levelno", "expected"),
    [
        (logging.NOTSET, SeverityNumber.UNSPECIFIED),
        (5, SeverityNumber.UNSPECIFIED),
        (logging.DEBUG, SeverityNumber.DEBUG),
        (logging.INFO, SeverityNumber.INFO),
        (21, SeverityNumber.INFO2),
        (log.SUCCESS, SeverityNumber.INFO4),
        (logging.WARNING, SeverityNumber.WARN),
        (logging.ERROR, SeverityNumber.ERROR),
        (logging.CRITICAL, SeverityNumber.FATAL),
        (53, SeverityNumber.FATAL4),
        (99, SeverityNumber.FATAL4),
    ],
)
def test_severity_number(levelno: int, expected: SeverityNumber):
    assert severity_number(levelno) == expected
