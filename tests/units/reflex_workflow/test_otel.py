"""Tests for the reflex_workflow.otel trace points and metrics."""

from __future__ import annotations

import asyncio
import datetime
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Generator
from types import SimpleNamespace
from typing import Any
from unittest import mock

import pytest
from opentelemetry import trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode
from reflex_workflow import Cron, otel, step
from reflex_workflow.engine.execute import Scheduled
from reflex_workflow.model import Call

from tests.units.conftest import metric_points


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


@pytest.fixture
def metric_reader() -> Generator[InMemoryMetricReader, None, None]:
    """Enable the trace points with an in-memory metric reader.

    Yields:
        The reader.
    """
    reader = InMemoryMetricReader()
    otel.enable(
        tracer_provider=TracerProvider(),
        meter_provider=MeterProvider(metric_readers=[reader]),
    )
    try:
        yield reader
    finally:
        otel.disable()


@pytest.fixture
def tracer(exporter: InMemorySpanExporter) -> trace.Tracer:
    """A tracer on the enabled provider, for spans standing in for the app's.

    Args:
        exporter: The enabled exporter.

    Returns:
        The tracer.
    """
    return otel._tracer


@pytest.fixture
def reader() -> Generator[InMemoryMetricReader, None, None]:
    """Enable the metrics against an in-memory reader.

    Yields:
        The reader.
    """
    reader = InMemoryMetricReader()
    otel.enable(
        tracer_provider=TracerProvider(),
        meter_provider=MeterProvider(metric_readers=[reader]),
    )
    try:
        yield reader
    finally:
        otel.disable()


async def _noop(self) -> None:
    """A step body that does nothing."""


async def review(self) -> None:
    """A step body standing in for the one a transition names."""


REVIEW = Call(step(review), (), {})
RETRYING = step(retries=3, backoff=datetime.timedelta(seconds=2))(_noop)
WAKE_AT = datetime.datetime(2026, 12, 7, 17, 0, tzinfo=datetime.UTC)


def _columns(**values: Any) -> dict[str, Any]:
    """The scheduling columns a commit writes, with nothing scheduled by default.

    Args:
        **values: The columns to set.

    Returns:
        The columns.
    """
    return {
        "next_step": None,
        "waiting_for": None,
        "wake_at": None,
        "attempts": 0,
        **values,
    }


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
        otel.record_transition("failed", None, _columns(), None, False, None)
    with otel.step_span("t", "s", 1, None, None, [1], None, "evt") as span:
        assert span is None
    otel.record_claim("t", "stale")
    otel.record_claim_delay("t", datetime.timedelta(seconds=1))
    with otel.operation("deliver", "t", "s", restart=True) as operation:
        operation.record("accepted", otel.ATTR_ROWS, 1)
        operation.identify(event_key="evt")
        assert trace.get_current_span().get_span_context().is_valid is False
    assert trace.get_current_span().get_span_context().is_valid is False


def test_disabled_metrics_change_nothing():
    assert otel.enabled is False
    with otel.measuring("t", "s", "default") as attempt:
        attempt.outcome = "ok"
    with otel.measuring("t", "s", "default") as other:
        assert other is not attempt
        assert other.outcome is None
    otel.set_next_due(object(), datetime.timedelta())
    assert otel._next_due_at == {}
    otel.set_run_counts("t", {"due": 1})
    assert otel._run_counts == {}
    otel.flush()


@pytest.fixture
def identifying() -> Generator[InMemorySpanExporter, None, None]:
    """Enable the trace points with identifiers on, against an in-memory exporter.

    Yields:
        The exporter.
    """
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    otel.enable(tracer_provider=provider, identifiers=True)
    try:
        yield exporter
    finally:
        otel.disable()


BASE_ATTRIBUTES = {
    otel.ATTR_TABLE: "expense",
    otel.ATTR_STEP: "submit",
    otel.ATTR_ATTEMPT: 1,
}


def test_identifiers_are_off_by_default(exporter: InMemorySpanExporter):
    parent = {"table": "batch", "pk": [7], "fan_out": 3}
    with otel.step_span("expense", "submit", 1, None, None, [42], parent, "evt-1"):
        pass
    (span,) = exporter.get_finished_spans()
    assert span.attributes == BASE_ATTRIBUTES


@pytest.mark.parametrize(
    ("pk", "parent", "event_key", "expected"),
    [
        pytest.param([42], None, None, {otel.ATTR_RUN: "[42]"}, id="one-column"),
        pytest.param(
            ["acme", uuid.UUID(int=1), 3],
            None,
            None,
            {otel.ATTR_RUN: '["acme", "00000000-0000-0000-0000-000000000001", 3]'},
            id="several-columns",
        ),
        pytest.param(
            [uuid.UUID(int=2)],
            {"table": "batch", "pk": ["acme", 7], "fan_out": 3},
            None,
            {
                otel.ATTR_RUN: '["00000000-0000-0000-0000-000000000002"]',
                otel.ATTR_PARENT_TABLE: "batch",
                otel.ATTR_PARENT_RUN: '["acme", 7]',
            },
            id="child",
        ),
        pytest.param(
            [42],
            None,
            "evt-1",
            {otel.ATTR_RUN: "[42]", otel.ATTR_EVENT_KEY: "evt-1"},
            id="keyed-event",
        ),
        pytest.param(["café"], None, None, {otel.ATTR_RUN: '["café"]'}, id="non-ascii"),
        pytest.param([object()], None, None, {}, id="key-json-cannot-hold"),
        pytest.param([float("nan")], None, None, {}, id="key-json-has-no-form-of"),
    ],
)
def test_identifiers_name_the_run_when_enabled(
    identifying: InMemorySpanExporter,
    pk: list[Any],
    parent: dict[str, Any] | None,
    event_key: str | None,
    expected: dict[str, Any],
):
    with otel.step_span("expense", "submit", 1, None, None, pk, parent, event_key):
        pass
    (span,) = identifying.get_finished_spans()
    assert span.attributes == {**BASE_ATTRIBUTES, **expected}


def test_stamp_event_writes_the_key_only_with_identifiers_on(
    exporter: InMemorySpanExporter,
):
    # Tracing without identifiers stores no key.
    assert otel.stamp_event({"args": []}, "evt-1") == {"args": []}
    otel.disable()
    assert otel.stamp_event({"args": []}, "evt-1") == {"args": []}
    otel.enable(identifiers=True)
    assert otel.stamp_event({"args": []}, "evt-1") == {
        "args": [],
        otel.EVENT_KEY: "evt-1",
    }
    assert otel.stamp_event({"args": []}, None) == {"args": []}


@pytest.mark.parametrize(
    ("target", "parent", "expected"),
    [
        ("reflex_workflow.engine.rows.json_pk", None, {otel.ATTR_EVENT_KEY: "evt-1"}),
        (
            None,
            {"table": "batch"},
            {otel.ATTR_RUN: "[42]", otel.ATTR_EVENT_KEY: "evt-1"},
        ),
    ],
    ids=["key-encoder-raises", "parent-without-a-key"],
)
def test_identifiers_that_cannot_be_read_never_fail_the_attempt(
    identifying: InMemorySpanExporter,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    target: str | None,
    parent: dict[str, Any] | None,
    expected: dict[str, Any],
):
    if target is not None:

        def broken(pk: Any) -> Any:
            msg = "boom"
            raise RuntimeError(msg)

        monkeypatch.setattr(target, broken)
    ran = False
    with otel.step_span("expense", "submit", 1, None, None, [42], parent, "evt-1"):
        ran = True
    assert ran
    (span,) = identifying.get_finished_spans()
    assert span.attributes is not None
    assert span.attributes == {**BASE_ATTRIBUTES, **expected}
    assert caplog.messages == ["reflex_workflow could not record _add_identifiers"]


def test_disable_turns_identifiers_off(identifying: InMemorySpanExporter):
    assert otel._identifiers is True
    otel.disable()
    assert otel._identifiers is False
    otel.enable()
    assert otel._identifiers is False


def test_enable_without_identifiers_keeps_them(identifying: InMemorySpanExporter):
    otel.enable()
    assert otel._identifiers is True
    otel.enable(identifiers=False)
    assert otel._identifiers is False


def test_enable_that_cannot_import_leaves_identifiers_off(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setitem(
        sys.modules, "opentelemetry.trace.propagation.tracecontext", None
    )
    with pytest.raises(ImportError):
        otel.enable(identifiers=True)
    assert otel.enabled is False
    assert otel._identifiers is False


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


def measure(
    step: str, lane: str | None, outcome: str, error_type: str | None, seconds: float
) -> None:
    """Measure one attempt that took ``seconds`` on the monotonic clock.

    Args:
        step: The step's name.
        lane: Its lane.
        outcome: How it ended.
        error_type: What failed it.
        seconds: How long it took.
    """
    clock = iter((100.0, 100.0 + seconds))
    with (
        mock.patch.object(otel, "time", SimpleNamespace(monotonic=lambda: next(clock))),
        otel.measuring("expense", step, lane) as attempt,
    ):
        attempt.outcome, attempt.error_type = outcome, error_type


def test_each_attempt_is_one_point_under_how_it_ended(reader: InMemoryMetricReader):
    measure("submit", "media", "retry", "ConnectionError", 0.5)
    measure("submit", None, "ok", None, 2.0)
    measure("submit", None, "ok", None, 4000.0)
    by_outcome = {
        point.attributes[otel.ATTR_OUTCOME]: point
        for point in metric_points(
            reader, otel.METRIC_STEP_DURATION, otel.INSTRUMENTATION_NAME
        )
    }
    assert sorted(by_outcome) == ["ok", "retry"]
    retry, ok = by_outcome["retry"], by_outcome["ok"]
    assert dict(retry.attributes) == {
        otel.ATTR_TABLE: "expense",
        otel.ATTR_STEP: "submit",
        otel.ATTR_LANE: "media",
        otel.ATTR_OUTCOME: "retry",
        otel.ATTR_ERROR_TYPE: "ConnectionError",
    }
    assert dict(ok.attributes) == {
        otel.ATTR_TABLE: "expense",
        otel.ATTR_STEP: "submit",
        otel.ATTR_OUTCOME: "ok",
    }
    assert (retry.count, retry.sum, ok.count, ok.sum) == (1, 0.5, 2, 4002.0)
    assert tuple(ok.explicit_bounds) == otel._DURATION_BUCKETS
    assert otel._DURATION_BUCKETS[-1] == 3600
    # The attempt past an hour lands in the overflow bucket.
    assert ok.bucket_counts[-1] == 1


@pytest.mark.parametrize(
    ("raised", "named", "outcome", "error_type"),
    [
        (asyncio.CancelledError(), None, "cancelled", "CancelledError"),
        (ValueError("boom"), None, "failed", "ValueError"),
        (ValueError("boom"), "DataError", "failed", "DataError"),
    ],
)
def test_an_attempt_that_raises_is_measured_under_what_failed_it(
    reader: InMemoryMetricReader,
    raised: BaseException,
    named: str | None,
    outcome: str,
    error_type: str,
):
    with (
        pytest.raises(type(raised)),
        otel.measuring("expense", "submit", None) as attempt,
    ):
        # The outcome is overruled by what escapes the block.
        attempt.outcome, attempt.error_type = "retry", named
        raise raised
    (point,) = metric_points(
        reader, otel.METRIC_STEP_DURATION, otel.INSTRUMENTATION_NAME
    )
    assert dict(point.attributes) == {
        otel.ATTR_TABLE: "expense",
        otel.ATTR_STEP: "submit",
        otel.ATTR_OUTCOME: outcome,
        otel.ATTR_ERROR_TYPE: error_type,
    }
    assert point.count == 1


def test_an_active_attempt_is_counted_until_it_ends(reader: InMemoryMetricReader):
    def active() -> dict[tuple, int]:
        return {
            tuple(sorted(point.attributes.items())): point.value
            for point in metric_points(
                reader, otel.METRIC_STEP_ACTIVE, otel.INSTRUMENTATION_NAME
            )
        }

    media = ((otel.ATTR_LANE, "media"), (otel.ATTR_TABLE, "expense"))
    unlaned = ((otel.ATTR_TABLE, "expense"),)
    with otel.measuring("expense", "a", "media"), otel.measuring("expense", "b", None):
        assert active() == {media: 1, unlaned: 1}
    assert active() == {media: 0, unlaned: 0}
    with (
        pytest.raises(ValueError, match=r"^boom$"),
        otel.measuring("expense", "a", "media"),
    ):
        raise ValueError("boom")  # noqa: EM101
    assert active() == {media: 0, unlaned: 0}


def test_an_attempt_measured_before_a_disable_ends_on_the_same_instruments(
    reader: InMemoryMetricReader,
):
    added, recorded = [], []
    with (
        mock.patch.object(
            otel,
            "_step_active",
            type("Counting", (), {"add": lambda _, n, attributes: added.append(n)})(),
        ),
        mock.patch.object(
            otel,
            "_step_duration",
            type(
                "Recording",
                (),
                {"record": lambda _, n, attributes: recorded.append(attributes)},
            )(),
        ),
        otel.measuring("expense", "submit", None) as attempt,
    ):
        otel.disable()
        attempt.outcome = "ok"
    assert added == [1, -1]
    assert recorded == [
        {otel.ATTR_TABLE: "expense", otel.ATTR_STEP: "submit", otel.ATTR_OUTCOME: "ok"}
    ]


@pytest.fixture
def frozen_clock() -> Generator[None]:
    """Stop the monotonic clock ``otel`` reads, so the gauge reads exact.

    Yields:
        Nothing.
    """
    with mock.patch.object(otel, "time", SimpleNamespace(monotonic=lambda: 100.0)):
        yield


@pytest.mark.usefixtures("frozen_clock")
def test_next_due_reports_the_seconds_left_clamped_at_zero(
    reader: InMemoryMetricReader,
):
    worker = object()
    assert metric_points(reader, otel.METRIC_NEXT_DUE, otel.INSTRUMENTATION_NAME) == []
    otel.set_next_due(worker, datetime.timedelta(minutes=1))
    (point,) = metric_points(reader, otel.METRIC_NEXT_DUE, otel.INSTRUMENTATION_NAME)
    assert point.value == 60
    assert dict(point.attributes or {}) == {}
    otel.set_next_due(worker, -datetime.timedelta(hours=1))
    (point,) = metric_points(reader, otel.METRIC_NEXT_DUE, otel.INSTRUMENTATION_NAME)
    assert point.value == 0
    otel.set_next_due(worker, None)
    assert metric_points(reader, otel.METRIC_NEXT_DUE, otel.INSTRUMENTATION_NAME) == []


@pytest.mark.usefixtures("frozen_clock")
def test_next_due_is_the_soonest_of_the_workers_and_each_clears_only_its_own(
    reader: InMemoryMetricReader,
):
    soon, later = object(), object()
    otel.set_next_due(later, datetime.timedelta(minutes=10))
    otel.set_next_due(soon, datetime.timedelta(minutes=1))
    (point,) = metric_points(reader, otel.METRIC_NEXT_DUE, otel.INSTRUMENTATION_NAME)
    assert point.value == 60
    otel.set_next_due(soon, None)
    (point,) = metric_points(reader, otel.METRIC_NEXT_DUE, otel.INSTRUMENTATION_NAME)
    assert point.value == 600
    otel.set_next_due(soon, None)
    (point,) = metric_points(reader, otel.METRIC_NEXT_DUE, otel.INSTRUMENTATION_NAME)
    assert point.value == 600


def test_disable_forgets_the_next_due_instants(reader: InMemoryMetricReader):
    otel.set_next_due(object(), datetime.timedelta())
    otel.disable()
    assert otel._next_due_at == {}


def test_flush_exports_from_both_providers():
    flushed = []

    class Tracing(TracerProvider):
        def force_flush(self, timeout_millis: int = 30000) -> bool:
            flushed.append(("trace", timeout_millis))
            return True

    class Metering(MeterProvider):
        def force_flush(self, timeout_millis: float = 10_000) -> bool:
            flushed.append(("metrics", timeout_millis))
            return False

    otel.enable(tracer_provider=Tracing(), meter_provider=Metering())
    try:
        otel.flush(timeout_millis=250)
    finally:
        otel.disable()
    assert sorted(flushed) == [("metrics", 250), ("trace", 250)]


def test_a_flush_that_ignores_its_timeout_is_given_up_on_at_the_deadline(
    caplog: pytest.LogCaptureFixture,
):
    release = threading.Event()

    class Tracing(TracerProvider):
        def force_flush(self, timeout_millis: int = 30000) -> bool:
            # As the SDK's batch span processor does with a collector that is
            # not answering: the timeout is not passed on to the export.
            release.wait(30)
            return True

    class Metering(MeterProvider):
        def force_flush(self, timeout_millis: float = 10_000) -> bool:
            flushed.append("metrics")
            return True

    flushed: list[str] = []
    otel.enable(tracer_provider=Tracing(), meter_provider=Metering())
    try:
        began = time.monotonic()
        otel.flush(timeout_millis=200)
        took = time.monotonic() - began
    finally:
        release.set()
        otel.disable()
    assert took < 2
    # Side by side, so the stuck one did not keep the other from exporting.
    assert flushed == ["metrics"]
    assert caplog.messages == [
        "reflex_workflow gave up waiting for its telemetry to export after 200 ms"
    ]


def test_run_count_reports_the_last_count_of_each_table(reader: InMemoryMetricReader):
    assert metric_points(reader, otel.METRIC_RUN_COUNT, otel.INSTRUMENTATION_NAME) == []
    otel.set_run_counts("expense", {"due": 3, "running": 1})
    otel.set_run_counts("invoice", {"due": 0, "running": 0})
    otel.set_run_counts("expense", {"due": 2, "running": 2})
    observed = {
        (point.attributes[otel.ATTR_TABLE], point.attributes[otel.ATTR_RUN_STATE]): (
            point.value
        )
        for point in metric_points(
            reader, otel.METRIC_RUN_COUNT, otel.INSTRUMENTATION_NAME
        )
    }
    assert observed == {
        ("expense", "due"): 2,
        ("expense", "running"): 2,
        ("invoice", "due"): 0,
        ("invoice", "running"): 0,
    }
    otel.disable()
    assert otel._run_counts == {}


def test_forgotten_run_counts_leave_the_gauge(reader: InMemoryMetricReader):
    otel.set_run_counts("expense", {"due": 3})
    otel.set_run_counts("invoice", {"due": 1})
    otel.forget_run_counts("expense")
    otel.forget_run_counts("never-counted")
    assert {
        point.attributes[otel.ATTR_TABLE]
        for point in metric_points(
            reader, otel.METRIC_RUN_COUNT, otel.INSTRUMENTATION_NAME
        )
    } == {"invoice"}
    otel.forget_run_counts()
    assert metric_points(reader, otel.METRIC_RUN_COUNT, otel.INSTRUMENTATION_NAME) == []


def test_a_provider_that_cannot_flush_does_not_stop_the_other(
    caplog: pytest.LogCaptureFixture,
):
    flushed = []

    class Tracing(TracerProvider):
        def force_flush(self, timeout_millis: int = 30000) -> bool:
            msg = "collector down"
            raise ConnectionError(msg)

    class Metering(MeterProvider):
        def force_flush(self, timeout_millis: float = 10_000) -> bool:
            flushed.append(timeout_millis)
            return True

    otel.enable(tracer_provider=Tracing(), meter_provider=Metering())
    try:
        otel.flush(timeout_millis=250)
    finally:
        otel.disable()
    assert flushed == [250]
    assert [record.getMessage() for record in caplog.records] == [
        "reflex_workflow could not flush its telemetry"
    ]


def test_step_span_carries_how_late_its_claim_was(exporter: InMemorySpanExporter):
    with otel.step_span(
        "expense", "submit", 1, None, None, claim_delay=datetime.timedelta(seconds=2.5)
    ):
        pass
    (step,) = exporter.get_finished_spans()
    assert step.attributes is not None
    assert step.attributes[otel.ATTR_CLAIM_DELAY] == pytest.approx(2.5)


def test_claims_are_counted_by_table_and_result(metric_reader: InMemoryMetricReader):
    for result in ("executed", "executed", "stale", "missing"):
        otel.record_claim("expense", result)
    counts = {
        point.attributes[otel.ATTR_RESULT]: point.value
        for point in metric_points(
            metric_reader, otel.METRIC_CLAIMS, otel.INSTRUMENTATION_NAME
        )
    }
    assert counts == {"executed": 2, "stale": 1, "missing": 1}


def test_claim_delay_is_recorded_in_seconds(metric_reader: InMemoryMetricReader):
    otel.record_claim_delay("expense", datetime.timedelta(milliseconds=1500))
    otel.record_claim_delay("expense", None)
    (point,) = metric_points(
        metric_reader, otel.METRIC_CLAIM_DELAY, otel.INSTRUMENTATION_NAME
    )
    assert point.attributes == {otel.ATTR_TABLE: "expense"}
    assert point.count == 1
    assert point.sum == pytest.approx(1.5)


def test_sub_second_claim_delays_land_in_distinct_buckets(
    metric_reader: InMemoryMetricReader,
):
    for millis in (20, 200, 2000):
        otel.record_claim_delay("expense", datetime.timedelta(milliseconds=millis))
    (point,) = metric_points(
        metric_reader, otel.METRIC_CLAIM_DELAY, otel.INSTRUMENTATION_NAME
    )
    assert tuple(point.explicit_bounds) == otel._CLAIM_DELAY_BUCKETS
    filled = {index for index, count in enumerate(point.bucket_counts) if count}
    # (0.01, 0.025], (0.1, 0.25] and (1, 2.5].
    assert filled == {2, 6, 10}
    assert sum(point.bucket_counts) == 3


def test_step_span_marks_an_attempt_that_took_over_an_expired_lease(
    exporter: InMemorySpanExporter,
):
    with otel.step_span("expense", "submit", 1, None, None, reclaimed=True):
        pass
    with otel.step_span("expense", "submit", 1, None, None):
        pass
    reclaimed, fresh = exporter.get_finished_spans()
    assert reclaimed.attributes is not None
    assert reclaimed.attributes[otel.ATTR_RECLAIMED] is True
    assert otel.ATTR_RECLAIMED not in (fresh.attributes or {})


@pytest.mark.parametrize(
    ("outcome", "scheduled", "values", "started", "holding", "expected"),
    [
        pytest.param(
            "ok",
            Scheduled("step", REVIEW, datetime.timedelta()),
            _columns(next_step="review"),
            None,
            False,
            {
                otel.ATTR_NEXT_KIND: "step",
                otel.ATTR_NEXT_STEP: "review",
            },
            id="step",
        ),
        pytest.param(
            "ok",
            Scheduled("wake", REVIEW, datetime.timedelta(minutes=5)),
            _columns(next_step="review"),
            None,
            False,
            {
                otel.ATTR_NEXT_KIND: "wake",
                otel.ATTR_NEXT_STEP: "review",
                otel.ATTR_NEXT_DELAY: 300.0,
            },
            id="wake",
        ),
        pytest.param(
            "ok",
            Scheduled("wait", None, None, "approve"),
            _columns(waiting_for="approve"),
            None,
            False,
            {
                otel.ATTR_NEXT_KIND: "wait",
                otel.ATTR_WAIT_STEP: "approve",
            },
            id="wait",
        ),
        pytest.param(
            "ok",
            Scheduled("wait", REVIEW, datetime.timedelta(days=1), "approve"),
            _columns(next_step="review", waiting_for="approve"),
            None,
            False,
            {
                otel.ATTR_NEXT_KIND: "wait",
                otel.ATTR_WAIT_STEP: "approve",
                otel.ATTR_NEXT_STEP: "review",
                otel.ATTR_NEXT_DELAY: 86400.0,
            },
            id="wait-with-timeout",
        ),
        pytest.param(
            "ok",
            Scheduled("repeat", REVIEW, None, None, datetime.timedelta(hours=1)),
            _columns(next_step="review"),
            None,
            False,
            {
                otel.ATTR_NEXT_KIND: "repeat",
                otel.ATTR_NEXT_STEP: "review",
                otel.ATTR_SCHEDULE_KIND: "interval",
                otel.ATTR_NEXT_DELAY: 3600.0,
            },
            id="repeat-interval",
        ),
        pytest.param(
            "ok",
            Scheduled("repeat", REVIEW, None, None, Cron("0 9 * * MON-FRI")),
            _columns(next_step="review", wake_at=WAKE_AT),
            None,
            False,
            {
                otel.ATTR_NEXT_KIND: "repeat",
                otel.ATTR_NEXT_STEP: "review",
                otel.ATTR_SCHEDULE_KIND: "cron",
                otel.ATTR_SCHEDULE_EXPRESSION: "0 9 * * MON-FRI",
                otel.ATTR_NEXT_AT: "2026-12-07T17:00:00+00:00",
            },
            id="repeat-cron",
        ),
        pytest.param(
            "ok",
            Scheduled("repeat", REVIEW, None, None, lambda now: WAKE_AT),
            _columns(next_step="review", wake_at=WAKE_AT),
            None,
            False,
            {
                otel.ATTR_NEXT_KIND: "repeat",
                otel.ATTR_NEXT_STEP: "review",
                otel.ATTR_SCHEDULE_KIND: "custom",
                otel.ATTR_NEXT_AT: "2026-12-07T17:00:00+00:00",
            },
            id="repeat-custom",
        ),
        pytest.param(
            "ok",
            Scheduled("fan_out", REVIEW, None, None, None, ()),
            _columns(next_step="review"),
            0,
            False,
            {
                otel.ATTR_NEXT_KIND: "fan_out",
                otel.ATTR_NEXT_STEP: "review",
                otel.ATTR_CHILDREN: 0,
            },
            id="fan-out",
        ),
        pytest.param(
            "ok",
            Scheduled("wait", None, None, "approve"),
            _columns(waiting_for="approve"),
            None,
            True,
            {
                otel.ATTR_NEXT_KIND: "step",
                otel.ATTR_NEXT_STEP: "approve",
                otel.ATTR_WAIT_STEP: "approve",
            },
            id="wait-already-answered",
        ),
        pytest.param(
            "ok",
            Scheduled("wait", REVIEW, datetime.timedelta(days=1), "approve"),
            _columns(next_step="review", waiting_for="approve"),
            None,
            True,
            {
                otel.ATTR_NEXT_KIND: "step",
                otel.ATTR_NEXT_STEP: "approve",
                otel.ATTR_WAIT_STEP: "approve",
            },
            id="wait-with-timeout-already-answered",
        ),
        pytest.param(
            "ok",
            Scheduled("stop", None, None),
            _columns(),
            None,
            False,
            {otel.ATTR_NEXT_KIND: "stop"},
            id="stop",
        ),
        pytest.param(
            "failed",
            Scheduled("repeat", REVIEW, None, None, Cron("0 9 * * MON-FRI")),
            _columns(),
            None,
            False,
            {otel.ATTR_NEXT_KIND: "stop"},
            id="schedule-refused",
        ),
    ],
)
def test_landed_attempt_records_its_transition(
    exporter: InMemorySpanExporter,
    outcome: str,
    scheduled: Scheduled,
    values: dict[str, Any],
    started: int | None,
    holding: bool,
    expected: dict[str, Any],
):
    with otel.step_span("expense", "submit", 1, None, None):
        otel.record_transition(outcome, scheduled, values, started, holding, None)
    (span,) = exporter.get_finished_spans()
    assert span.attributes == {
        otel.ATTR_TABLE: "expense",
        otel.ATTR_STEP: "submit",
        otel.ATTR_ATTEMPT: 1,
        **expected,
    }


@pytest.mark.parametrize(
    ("outcome", "attempts", "expected"),
    [
        (
            "retry",
            2,
            {
                otel.ATTR_NEXT_KIND: "retry",
                otel.ATTR_NEXT_STEP: "_noop",
                otel.ATTR_NEXT_DELAY: 4.0,
            },
        ),
        ("failed", 4, {otel.ATTR_NEXT_KIND: "stop"}),
    ],
)
def test_failed_attempt_records_its_retry_or_stop(
    exporter: InMemorySpanExporter,
    outcome: str,
    attempts: int,
    expected: dict[str, Any],
):
    next_step = "_noop" if outcome == "retry" else None
    with otel.step_span("expense", "_noop", attempts, None, None):
        otel.record_transition(
            outcome,
            None,
            _columns(next_step=next_step, attempts=attempts),
            None,
            False,
            RETRYING,
        )
    (span,) = exporter.get_finished_spans()
    assert span.attributes == {
        otel.ATTR_TABLE: "expense",
        otel.ATTR_STEP: "_noop",
        otel.ATTR_ATTEMPT: attempts,
        **expected,
    }


def test_a_raising_trace_point_logs_instead_of_raising(
    exporter: InMemorySpanExporter,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    class Broken:
        def set_attributes(self, attributes: dict[str, Any]) -> None:
            msg = "exporter is down"
            raise RuntimeError(msg)

    monkeypatch.setattr(otel.trace, "get_current_span", Broken)
    with caplog.at_level("ERROR", logger=otel.logger.name):
        otel.record_transition("failed", None, _columns(), None, False, None)
    (record,) = caplog.records
    assert record.getMessage() == "reflex_workflow could not record record_transition"
    assert record.exc_info is not None
    assert isinstance(record.exc_info[1], RuntimeError)
