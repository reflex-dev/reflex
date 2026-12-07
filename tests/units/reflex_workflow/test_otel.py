"""Tests for the reflex_workflow.otel trace points."""

from __future__ import annotations

import logging
import subprocess
import sys
from collections.abc import Generator

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode
from reflex_workflow import otel, step
from reflex_workflow.model import Call


@pytest.fixture
def exporter() -> Generator[InMemorySpanExporter, None, None]:
    """Enable the trace points against an in-memory exporter.

    Yields:
        The exporter.
    """
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    otel.enable(tracer_provider=provider)
    try:
        yield exporter
    finally:
        otel.disable()


# Fields every record has, plus the one a Formatter adds.
_STANDARD_FIELDS = {
    *vars(logging.LogRecord("", logging.NOTSET, "", 0, "", (), None)),
    "message",
}


def _extras(record: logging.LogRecord) -> dict[str, object]:
    """The extras a record was written with.

    Args:
        record: The log record.

    Returns:
        Its fields other than the standard ones.
    """
    return {k: v for k, v in vars(record).items() if k not in _STANDARD_FIELDS}


@pytest.fixture
def attempt_records() -> Generator[list[logging.LogRecord], None, None]:
    """Collect the records of the attempt logger, at INFO.

    Yields:
        The records written so far.
    """
    records: list[logging.LogRecord] = []
    handler = logging.Handler()
    handler.emit = records.append  # pyright: ignore[reportAttributeAccessIssue]
    logger = otel.attempt_logger
    level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        yield records
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)


@pytest.fixture
def tracer(exporter: InMemorySpanExporter) -> trace.Tracer:
    """A tracer on the enabled provider, for spans standing in for the app's.

    Args:
        exporter: The enabled exporter.

    Returns:
        The tracer.
    """
    return otel._tracer


async def _noop(self) -> None:
    """A step body that does nothing."""


def _ids(context: trace.SpanContext | None) -> tuple[int, int]:
    """The identity of a span context, without the remote flag a link sets.

    Args:
        context: The span context.

    Returns:
        Its trace and span ids.
    """
    assert context is not None
    return context.trace_id, context.span_id


def test_disabled_path_imports_no_opentelemetry():
    """reflex-workflow does not depend on opentelemetry-api; nothing loads it until enable()."""
    code = (
        "import sys; import reflex_workflow; "
        "from reflex_workflow import otel; from reflex_workflow.model import Call; "
        "print(sorted(m for m in sys.modules if m.startswith('opentelemetry')))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], check=True, capture_output=True, text=True
    )
    assert out.stdout.strip() == "[]"


def test_disabled_trace_points_change_nothing():
    assert otel.enabled is False
    payload = {"args": [1], "kwargs": {}}
    assert otel.stamp(payload) is payload
    assert payload == {"args": [1], "kwargs": {}}
    with otel.step_span("t", "s", 1, "default", None) as span:
        assert span is None
        otel.record_failure(ValueError("x"))
        otel.record_outcome("failed")
    with otel.operation("deliver", "t", "s", restart=True) as operation:
        operation.record("accepted", otel.ATTR_ROWS, 1)
        assert trace.get_current_span().get_span_context().is_valid is False
    assert trace.get_current_span().get_span_context().is_valid is False


@pytest.mark.parametrize(
    ("lane", "outcome", "error_type", "extra"),
    [
        ("default", "ok", None, {otel.ATTR_LANE: "default"}),
        (None, "failed", "Boom", {otel.ATTR_ERROR_TYPE: "Boom"}),
    ],
)
def test_record_landed_carries_the_attempt_attributes(
    attempt_records: list[logging.LogRecord],
    lane: str | None,
    outcome: str,
    error_type: str | None,
    extra: dict[str, str],
):
    """The attempt record carries its message, event name and attributes with tracing off."""
    assert otel.enabled is False
    otel.record_landed("expense", "submit", 2, lane, outcome, error_type)
    (record,) = attempt_records
    assert record.levelno == logging.INFO
    assert record.getMessage() == f"expense.submit attempt 2: {outcome}"
    assert _extras(record) == {
        otel.ATTR_TABLE: "expense",
        otel.ATTR_STEP: "submit",
        otel.ATTR_ATTEMPT: 2,
        otel.ATTR_OUTCOME: outcome,
        **extra,
        otel.EVENT_NAME_KEY: otel.ATTEMPT_EVENT_NAME,
    }


def test_record_landed_builds_nothing_above_info(
    attempt_records: list[logging.LogRecord], monkeypatch: pytest.MonkeyPatch
):
    """Above INFO and with tracing off, record_landed builds no attributes."""

    def fail(*args: object) -> None:
        raise AssertionError

    monkeypatch.setattr(otel, "attempt_attributes", fail)
    otel.attempt_logger.setLevel(logging.WARNING)
    otel.record_landed("expense", "submit", 1, None, "ok")
    assert attempt_records == []


def test_record_landed_survives_a_handler_that_raises_on_every_record(
    attempt_records: list[logging.LogRecord],
):
    """A handler that also refuses the fallback error record still leaves the attempt alone."""
    seen: list[str] = []

    def refuse(record: logging.LogRecord) -> bool:
        """Raise on any record, as a broken filter would.

        Args:
            record: The record being filtered.

        Raises:
            RuntimeError: Always.
        """
        seen.append(record.name)
        msg = "handler broke"
        raise RuntimeError(msg)

    handler = logging.Handler()
    handler.emit = lambda record: None  # pyright: ignore[reportAttributeAccessIssue]
    handler.addFilter(refuse)
    parent = logging.getLogger("reflex_workflow")
    parent.addHandler(handler)
    try:
        otel.record_landed("expense", "submit", 1, None, "ok")
    finally:
        parent.removeHandler(handler)
    assert seen == [otel.attempt_logger.name, otel.logger.name]


def test_record_landed_survives_a_raising_filter(
    attempt_records: list[logging.LogRecord], caplog: pytest.LogCaptureFixture
):
    """A filter that raises on the record is logged instead of raised."""

    def refuse(record: logging.LogRecord) -> bool:
        """Raise on any record, as a broken filter would.

        Args:
            record: The record being filtered.

        Raises:
            RuntimeError: Always.
        """
        msg = "filter broke"
        raise RuntimeError(msg)

    otel.attempt_logger.addFilter(refuse)
    try:
        with caplog.at_level(logging.ERROR, logger=otel.logger.name):
            otel.record_landed("expense", "submit", 1, None, "ok")
    finally:
        otel.attempt_logger.removeFilter(refuse)
    assert attempt_records == []
    assert [
        (record.name, record.getMessage(), record.exc_info and record.exc_info[0])
        for record in caplog.records
    ] == [
        (
            otel.logger.name,
            "reflex_workflow could not record attempt 1 of expense.submit",
            RuntimeError,
        )
    ]


def test_the_event_name_extra_is_the_one_reflex_reads():
    """The event name extra reflex-workflow restates is the one Reflex's log bridge reads."""
    from reflex_base.utils import log

    assert otel.EVENT_NAME_KEY == log.EVENT_NAME_EXTRA


def test_enable_twice_keeps_the_first_tracer(exporter: InMemorySpanExporter):
    tracer = otel._tracer
    otel.enable(tracer_provider=TracerProvider())
    assert otel._tracer is tracer


def test_stamp_writes_the_current_span_and_encode_carries_it(tracer: trace.Tracer):
    assert otel.stamp({"args": []}) == {"args": []}
    call = Call(step(_noop), (), {})
    with tracer.start_as_current_span("producer") as producer:
        payload = call.encode()
        ctx = producer.get_span_context()
    traceparent = payload.pop(otel.TRACE_KEY)
    assert payload == {"args": [], "kwargs": {}}
    assert (
        traceparent
        == f"00-{ctx.trace_id:032x}-{ctx.span_id:016x}-{ctx.trace_flags:02x}"
    )


def test_step_span_is_a_root_linked_to_its_producer(
    exporter: InMemorySpanExporter, tracer: trace.Tracer
):
    with tracer.start_as_current_span("producer"):
        traceparent = otel.stamp({})[otel.TRACE_KEY]
    # Entered under an unrelated span, as a worker inherits one from its lifespan.
    with (
        tracer.start_as_current_span("inherited") as inherited,
        otel.step_span("expense", "submit", 2, "media", traceparent) as span,
    ):
        assert span is not None
        assert trace.get_current_span() is span
        otel.record_outcome("ok")
    producer, step, _ = exporter.get_finished_spans()
    assert step.name == "expense.submit"
    assert step.kind is SpanKind.CONSUMER
    assert step.parent is None
    assert _ids(step.get_span_context())[0] != inherited.get_span_context().trace_id
    assert [_ids(link.context) for link in step.links] == [_ids(producer.context)]
    assert step.attributes == {
        otel.ATTR_TABLE: "expense",
        otel.ATTR_STEP: "submit",
        otel.ATTR_ATTEMPT: 2,
        otel.ATTR_LANE: "media",
        otel.ATTR_OUTCOME: "ok",
    }
    assert step.status.status_code is StatusCode.UNSET


@pytest.mark.parametrize(
    "traceparent", [None, 42, "garbage", "00-" + "0" * 32 + "-" + "0" * 16 + "-01"]
)
def test_step_span_without_a_usable_producer_has_no_link(
    exporter: InMemorySpanExporter, traceparent: object
):
    with otel.step_span("expense", "submit", 1, None, traceparent):
        pass
    (step,) = exporter.get_finished_spans()
    assert step.links == ()
    assert otel.ATTR_LANE not in (step.attributes or {})


@pytest.mark.parametrize("outcome", ["retry", "failed"])
def test_failed_attempt_records_the_error(exporter: InMemorySpanExporter, outcome: str):
    with otel.step_span("expense", "submit", 1, "default", None):
        otel.record_failure(ConnectionError("provider timed out"))
        otel.record_outcome(outcome)
    (step,) = exporter.get_finished_spans()
    assert step.status.status_code is StatusCode.ERROR
    assert step.status.description == outcome
    assert step.attributes is not None
    assert step.attributes[otel.ATTR_ERROR_TYPE] == "ConnectionError"
    assert step.attributes[otel.ATTR_OUTCOME] == outcome
    (event,) = step.events
    assert event.name == "exception"
    assert event.attributes is not None
    assert event.attributes["exception.type"] == "ConnectionError"


@pytest.mark.parametrize("logged", [True, False])
def test_record_landed_gives_the_span_and_the_record_one_set_of_attributes(
    exporter: InMemorySpanExporter,
    attempt_records: list[logging.LogRecord],
    logged: bool,
):
    """With tracing on, the span gets the attributes the record carries, logged or not."""
    if not logged:
        otel.attempt_logger.setLevel(logging.WARNING)
    with otel.step_span("expense", "submit", 2, "default", None):
        otel.record_landed("expense", "submit", 2, "default", "failed", "Boom")
    (step,) = exporter.get_finished_spans()
    expected = {
        otel.ATTR_TABLE: "expense",
        otel.ATTR_STEP: "submit",
        otel.ATTR_ATTEMPT: 2,
        otel.ATTR_LANE: "default",
        otel.ATTR_OUTCOME: "failed",
        otel.ATTR_ERROR_TYPE: "Boom",
    }
    assert dict(step.attributes or {}) == expected
    if logged:
        (record,) = attempt_records
        assert _extras(record) == {
            **expected,
            otel.EVENT_NAME_KEY: otel.ATTEMPT_EVENT_NAME,
        }
    else:
        assert attempt_records == []
