"""OpenTelemetry trace points and metrics for the workflow engine.

The engine calls into this module where a step is scheduled and where one runs.
Every entry point checks the module-level ``enabled`` flag first, so with no
instrumentation installed the cost is one attribute read and nothing from
``opentelemetry`` is imported. ``reflex-otel`` flips the flag through
:func:`enable`, which also binds the API modules the trace points use and
creates the metric instruments on the ``reflex_workflow`` meter.
"""

from __future__ import annotations

import datetime
import logging
import threading
import time
from contextlib import contextmanager, nullcontext
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, MutableMapping
    from contextlib import AbstractContextManager

    from opentelemetry import context as context_api
    from opentelemetry import metrics, trace
    from opentelemetry.propagators.textmap import TextMapPropagator

logger = logging.getLogger(__name__)

INSTRUMENTATION_NAME = "reflex_workflow"

ATTR_TABLE = "reflex.workflow.table"
ATTR_STEP = "reflex.workflow.step"
ATTR_ATTEMPT = "reflex.workflow.attempt"
ATTR_LANE = "reflex.workflow.lane"
ATTR_OUTCOME = "reflex.workflow.outcome"
ATTR_ERROR_TYPE = "error.type"
ATTR_ROW_STATE = "reflex.workflow.state"

METRIC_STEP_DURATION = "reflex.workflow.step.duration"
METRIC_RUNNING = "reflex.workflow.running"
METRIC_NEXT_DUE = "reflex.workflow.next_due"
METRIC_ROWS = "reflex.workflow.rows"

# The states the rows gauge counts a table's unfinished runs in. They overlap.
ROW_STATES = ("due", "scheduled", "waiting", "held", "running")

# Seconds: the semconv HTTP duration buckets, extended to an hour since a step
# may call a slow provider or render media.
_DURATION_BUCKETS = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.075,
    0.1,
    0.25,
    0.5,
    0.75,
    1,
    2.5,
    5,
    7.5,
    10,
    30,
    60,
    120,
    300,
    600,
    1800,
    3600,
)

# Where a scheduled step's producer context is kept, among the arguments stored
# in ``next_args``. Written only while enabled; stripped before the step runs.
TRACE_KEY = "traceparent"

# Outcomes that mark the attempt's span as failed.
_ERROR_OUTCOMES = frozenset({"retry", "failed"})

# Read at every trace point; True only after enable() ran.
enabled: bool = False


class _NoOpInstrument:
    """Stand-in for the metric instruments while instrumentation is off."""

    __slots__ = ()

    def record(self, *args: Any, **kwargs: Any) -> None:
        """Drop a measurement.

        Args:
            *args: Ignored.
            **kwargs: Ignored.
        """

    def add(self, *args: Any, **kwargs: Any) -> None:
        """Drop an increment.

        Args:
            *args: Ignored.
            **kwargs: Ignored.
        """


_NOOP_INSTRUMENT = _NoOpInstrument()

# Bound by enable().
_tracer: trace.Tracer
_propagator: TextMapPropagator
_tracer_provider: trace.TracerProvider | None = None
_meter_provider: metrics.MeterProvider | None = None
_step_duration: metrics.Histogram | _NoOpInstrument = _NOOP_INSTRUMENT
_running: metrics.UpDownCounter | _NoOpInstrument = _NOOP_INSTRUMENT

# When the worker's next run comes due, on this process's monotonic clock, read
# by the next_due gauge; None when nothing is scheduled. Placed by the wait the
# database measured on its own clock, so skew between the two clocks cannot
# show up in the gauge.
_next_due_at: float | None = None

# The last count of each table's runs by state, read by the rows gauge. Replaced
# whole rather than changed in place, since the gauge reads it on the exporter's
# thread.
_row_counts: dict[str, dict[str, int]] = {}


def _create_instruments(meter: metrics.Meter) -> None:
    """Create the metric instruments on the given meter.

    Args:
        meter: The ``reflex_workflow`` meter.
    """
    global _step_duration, _running
    _step_duration = meter.create_histogram(
        METRIC_STEP_DURATION,
        unit="s",
        description="Duration of step attempts, from the step starting to its commit.",
        explicit_bucket_boundaries_advisory=_DURATION_BUCKETS,
    )
    _running = meter.create_up_down_counter(
        METRIC_RUNNING,
        unit="{step}",
        description="Steps this process is running.",
    )
    meter.create_observable_gauge(
        METRIC_NEXT_DUE,
        callbacks=[_observe_next_due],
        unit="s",
        description="Seconds until this worker's next run comes due.",
    )
    meter.create_observable_gauge(
        METRIC_ROWS,
        callbacks=[_observe_rows],
        unit="{run}",
        description="Unfinished runs of each workflow table, by state; the states overlap.",
    )


def enable(
    tracer_provider: trace.TracerProvider | None = None,
    meter_provider: metrics.MeterProvider | None = None,
) -> None:
    """Turn the trace points and metrics on.

    A second call while enabled is ignored: call :func:`disable` first to
    switch providers.

    Args:
        tracer_provider: The provider to obtain the tracer from. Defaults to
            the global provider.
        meter_provider: The provider to obtain the meter from. Defaults to the
            global provider.
    """
    global \
        _tracer, \
        _propagator, \
        _tracer_provider, \
        _meter_provider, \
        enabled, \
        context_api, \
        trace, \
        metrics
    if enabled:
        return
    from importlib.metadata import PackageNotFoundError, version

    from opentelemetry import context as context_api
    from opentelemetry import metrics, trace
    from opentelemetry.trace.propagation.tracecontext import (
        TraceContextTextMapPropagator,
    )

    try:
        package_version = version("reflex-workflow")
    except PackageNotFoundError:
        package_version = None
    _propagator = TraceContextTextMapPropagator()
    _tracer_provider = tracer_provider
    _meter_provider = meter_provider
    _tracer = trace.get_tracer(
        INSTRUMENTATION_NAME, package_version, tracer_provider=tracer_provider
    )
    _create_instruments(
        metrics.get_meter(
            INSTRUMENTATION_NAME, package_version or "", meter_provider=meter_provider
        )
    )
    enabled = True


def disable() -> None:
    """Turn the trace points off and reset the metric instruments."""
    global enabled, _step_duration, _running, _next_due_at, _row_counts
    enabled = False
    _step_duration = _running = _NOOP_INSTRUMENT
    _next_due_at = None
    _row_counts = {}


def flush(timeout_millis: int = 5000) -> None:
    """Export the spans and metrics recorded so far, for at most ``timeout_millis``.

    Each provider is flushed on a daemon thread of its own, and this stops
    waiting for them at the deadline: not every exporter honours the timeout it
    is handed (the SDK's batch span processor does not), and one stuck on a
    collector that is not answering must hold up neither a stopping worker nor
    the other provider. Blocks until then, so call it off the event loop.

    Args:
        timeout_millis: The longest to wait for both providers, which flush
            side by side.
    """
    if not enabled:
        return
    flushes = [
        force_flush
        for provider in (
            _tracer_provider or trace.get_tracer_provider(),
            _meter_provider or metrics.get_meter_provider(),
        )
        if (force_flush := getattr(provider, "force_flush", None)) is not None
    ]
    if not flushes:
        return
    deadline = time.monotonic() + timeout_millis / 1000

    def flush_one(force_flush: Callable[..., Any]) -> None:
        """Flush one provider with the time there is.

        Args:
            force_flush: The provider's flush.
        """
        try:
            flushed = force_flush(timeout_millis=timeout_millis)
        except Exception:
            # Telemetry that cannot leave is no reason to stop a worker's
            # shutdown short of the cleanup that follows it.
            logger.exception("reflex_workflow could not flush its telemetry")
            return
        if flushed is False:
            logger.debug(
                "reflex_workflow telemetry flush timed out after %d ms",
                timeout_millis,
            )

    threads = [
        threading.Thread(
            target=flush_one,
            args=(force_flush,),
            name="reflex_workflow-flush",
            daemon=True,
        )
        for force_flush in flushes
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    if any(thread.is_alive() for thread in threads):
        logger.warning(
            "reflex_workflow gave up waiting for its telemetry to export after %d ms",
            timeout_millis,
        )


def stamp(payload: dict[str, Any]) -> dict[str, Any]:
    """Add the current trace context to a step's stored arguments.

    Args:
        payload: The arguments about to be written to ``next_args``.

    Returns:
        The payload, carrying a ``traceparent`` when a span is current.
    """
    if not enabled:
        return payload
    # Typed as the propagator's default setter wants it.
    carrier: MutableMapping[str, list[str] | str] = {}
    _propagator.inject(carrier)
    if isinstance(traceparent := carrier.get(TRACE_KEY), str):
        payload[TRACE_KEY] = traceparent
    return payload


def step_span(
    table: str,
    step: str,
    attempt: int,
    lane: str | None,
    traceparent: object,
) -> AbstractContextManager[trace.Span | None]:
    """Open the span for one attempt of a step.

    The span is a trace root: a step runs on whichever worker claims it,
    possibly long after it was scheduled, so it links to the span that scheduled
    it instead of nesting under it, and never under whatever context the worker
    happened to inherit.

    Args:
        table: The workflow's table name.
        step: The step's name.
        attempt: Which attempt this is, counting from 1.
        lane: The lane the step runs in, when its class still declares it.
        traceparent: The ``traceparent`` stored with the step, if any.

    Returns:
        A context manager yielding the span (or None when tracing is off).
    """
    if not enabled:
        return nullcontext()
    attributes: dict[str, Any] = {
        ATTR_TABLE: table,
        ATTR_STEP: step,
        ATTR_ATTEMPT: attempt,
    }
    if lane is not None:
        attributes[ATTR_LANE] = lane
    links = []
    if isinstance(traceparent, str):
        producer = trace.get_current_span(
            _propagator.extract({TRACE_KEY: traceparent}, context=context_api.Context())
        ).get_span_context()
        if producer.is_valid:
            links.append(trace.Link(producer))
    return _tracer.start_as_current_span(
        f"{table}.{step}",
        context=context_api.Context(),
        kind=trace.SpanKind.CONSUMER,
        attributes=attributes,
        links=links,
    )


def record_failure(err: BaseException) -> None:
    """Record the exception that failed the current attempt on its span.

    Args:
        err: The exception the step raised, or that refused its commit.
    """
    if not enabled:
        return
    span = trace.get_current_span()
    span.record_exception(err)
    span.set_attribute(ATTR_ERROR_TYPE, type(err).__qualname__)


def record_outcome(outcome: str) -> None:
    """Record how the current attempt ended on its span.

    Args:
        outcome: ok, retry, failed, or fenced.
    """
    if not enabled:
        return
    span = trace.get_current_span()
    span.set_attribute(ATTR_OUTCOME, outcome)
    if outcome in _ERROR_OUTCOMES:
        span.set_status(trace.StatusCode.ERROR, outcome)


def record_attempt(
    table: str,
    step: str,
    lane: str | None,
    outcome: str,
    error_type: str | None,
    seconds: float,
) -> None:
    """Record how long one attempt of a step took.

    Args:
        table: The workflow's table name.
        step: The step's name.
        lane: The lane the step runs in, when its class still declares it.
        outcome: How the attempt ended.
        error_type: The qualified name of the exception that failed it, if any.
        seconds: How long it took.
    """
    if not enabled:
        return
    attributes = {ATTR_TABLE: table, ATTR_STEP: step, ATTR_OUTCOME: outcome}
    if lane is not None:
        attributes[ATTR_LANE] = lane
    if error_type is not None:
        attributes[ATTR_ERROR_TYPE] = error_type
    _step_duration.record(seconds, attributes)


@contextmanager
def _counting(
    counter: metrics.UpDownCounter | _NoOpInstrument, attributes: dict[str, str]
) -> Iterator[None]:
    """Count one running step for as long as the block runs.

    Args:
        counter: The instrument current when the step started, so a disable
            meanwhile cannot leave the count unbalanced.
        attributes: The step's attributes.

    Yields:
        Nothing.
    """
    counter.add(1, attributes)
    try:
        yield
    finally:
        counter.add(-1, attributes)


def running(table: str, lane: str | None) -> AbstractContextManager[None]:
    """Count a step as running while the returned block runs.

    Args:
        table: The workflow's table name.
        lane: The lane the step runs in, when its class still declares it.

    Returns:
        A context manager that holds the count up while it is entered.
    """
    if not enabled:
        return nullcontext()
    attributes = {ATTR_TABLE: table}
    if lane is not None:
        attributes[ATTR_LANE] = lane
    return _counting(_running, attributes)


def set_next_due(away: datetime.timedelta | None) -> None:
    """Remember when this worker's next run comes due, for the next_due gauge.

    Args:
        away: How long until then, as the database measured it just now, or
            None when nothing is scheduled.
    """
    global _next_due_at
    if enabled:
        _next_due_at = None if away is None else time.monotonic() + away.total_seconds()


def _observe_next_due(
    options: metrics.CallbackOptions,
) -> Iterable[metrics.Observation]:
    """Report the seconds until the next run, clamped at zero.

    Args:
        options: The collection's options; unused.

    Returns:
        One observation, or none when nothing is scheduled.
    """
    at = _next_due_at
    if at is None:
        return []
    return [metrics.Observation(max(0.0, at - time.monotonic()))]


def set_row_counts(table: str, counts: dict[str, int]) -> None:
    """Remember a table's count of runs by state, for the rows gauge.

    Args:
        table: The workflow's table name.
        counts: How many of its unfinished runs are in each state.
    """
    global _row_counts
    if enabled:
        _row_counts = {**_row_counts, table: counts}


def forget_row_counts(table: str | None = None) -> None:
    """Drop a table's count from the rows gauge, or every table's.

    Args:
        table: The workflow's table name, or None for all of them.
    """
    global _row_counts
    if table is None:
        _row_counts = {}
    elif table in _row_counts:
        _row_counts = {
            name: counts for name, counts in _row_counts.items() if name != table
        }


def _observe_rows(options: metrics.CallbackOptions) -> Iterable[metrics.Observation]:
    """Report the last count of each table's runs by state.

    Args:
        options: The collection's options; unused.

    Returns:
        One observation per table and state.
    """
    return [
        metrics.Observation(count, {ATTR_TABLE: table, ATTR_ROW_STATE: state})
        for table, counts in _row_counts.items()
        for state, count in counts.items()
    ]


__all__ = [
    "ATTR_ATTEMPT",
    "ATTR_ERROR_TYPE",
    "ATTR_LANE",
    "ATTR_OUTCOME",
    "ATTR_ROW_STATE",
    "ATTR_STEP",
    "ATTR_TABLE",
    "INSTRUMENTATION_NAME",
    "METRIC_NEXT_DUE",
    "METRIC_ROWS",
    "METRIC_RUNNING",
    "METRIC_STEP_DURATION",
    "ROW_STATES",
    "TRACE_KEY",
    "disable",
    "enable",
    "enabled",
    "flush",
    "forget_row_counts",
    "record_attempt",
    "record_failure",
    "record_outcome",
    "running",
    "set_next_due",
    "set_row_counts",
    "stamp",
    "step_span",
]
