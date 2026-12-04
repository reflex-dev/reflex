"""OpenTelemetry trace points and metrics for the workflow engine.

The engine calls into this module where a step is scheduled, where one is
claimed and where one runs.
Every entry point checks the module-level ``enabled`` flag first, so with no
instrumentation installed the cost is one attribute read and nothing from
``opentelemetry`` is imported. ``reflex-otel`` flips the flag through
:func:`enable`, which also binds the API modules the trace points use.
"""

from __future__ import annotations

from contextlib import nullcontext
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import datetime
    from collections.abc import MutableMapping
    from contextlib import AbstractContextManager

    from opentelemetry import context as context_api
    from opentelemetry import metrics, trace
    from opentelemetry.propagators.textmap import TextMapPropagator

INSTRUMENTATION_NAME = "reflex_workflow"

ATTR_TABLE = "reflex.workflow.table"
ATTR_STEP = "reflex.workflow.step"
ATTR_ATTEMPT = "reflex.workflow.attempt"
ATTR_LANE = "reflex.workflow.lane"
ATTR_OUTCOME = "reflex.workflow.outcome"
ATTR_ERROR_TYPE = "error.type"
ATTR_RESULT = "reflex.workflow.result"
ATTR_CLAIM_DELAY = "reflex.workflow.claim.delay"
ATTR_RECLAIMED = "reflex.workflow.reclaimed"

METRIC_CLAIM_DELAY = "reflex.workflow.claim.delay"
METRIC_CLAIMS = "reflex.workflow.claims"

# Seconds: the semconv HTTP duration buckets, extended to an hour since a row
# can sit due that long behind a busy lane or a stopped fleet.
_CLAIM_DELAY_BUCKETS = (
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

# Bound by enable().
_tracer: trace.Tracer
_propagator: TextMapPropagator
_claim_delay: metrics.Histogram
_claims: metrics.Counter


def enable(
    tracer_provider: trace.TracerProvider | None = None,
    meter_provider: metrics.MeterProvider | None = None,
) -> None:
    """Turn the trace points on.

    Args:
        tracer_provider: The provider to obtain the tracer from. Defaults to
            the global provider.
        meter_provider: The provider to obtain the meter from. Defaults to
            the global provider.
    """
    global \
        _tracer, \
        _propagator, \
        _claim_delay, \
        _claims, \
        enabled, \
        context_api, \
        metrics, \
        trace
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
    _tracer = trace.get_tracer(
        INSTRUMENTATION_NAME, package_version, tracer_provider=tracer_provider
    )
    meter = metrics.get_meter(
        INSTRUMENTATION_NAME, package_version or "", meter_provider=meter_provider
    )
    _claim_delay = meter.create_histogram(
        METRIC_CLAIM_DELAY,
        unit="s",
        description="How long a claimed step was due before a worker took it.",
        explicit_bucket_boundaries_advisory=_CLAIM_DELAY_BUCKETS,
    )
    _claims = meter.create_counter(
        METRIC_CLAIMS,
        unit="{claim}",
        description="Claimed steps, by whether they started, the row had moved on, or the row was gone.",
    )
    enabled = True


def disable() -> None:
    """Turn the trace points off."""
    global enabled
    enabled = False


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
    claim_delay: datetime.timedelta | None = None,
    reclaimed: bool = False,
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
        claim_delay: How long the row was due before it was claimed, when the
            claim said.
        reclaimed: Whether the claim took the row over from a lease whose step
            did not finish under it.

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
    if claim_delay is not None:
        attributes[ATTR_CLAIM_DELAY] = claim_delay.total_seconds()
    if reclaimed:
        attributes[ATTR_RECLAIMED] = True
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


def record_claim_delay(table: str, delay: datetime.timedelta | None) -> None:
    """Record how long a row was due before a worker claimed it.

    The delay is how long the row was due with no worker holding it: from the
    later of its ``wake_at`` and the end of the lease the claim replaced, so a
    row claimed again after a dead worker's lease reads the time since that
    lease ran out, not the earlier attempt's run. A row claimed to run an event
    it held is made due by the claim, so its delay is zero however long the
    event waited.

    Args:
        table: The workflow's table name.
        delay: The claim's delay as :class:`~reflex_workflow.engine.claim.Claimed`
            reads it, or None when the row had no ``wake_at``.
    """
    if not enabled or delay is None:
        return
    _claim_delay.record(delay.total_seconds(), {ATTR_TABLE: table})


def record_claim(table: str, result: str) -> None:
    """Count a claimed row by what became of it.

    Args:
        table: The workflow's table name.
        result: executed when the claim was still valid and its step
            started, recorded before the step runs, so an attempt whose commit
            is fenced later counts here too; stale when the row had moved on
            since the claim, so nothing ran; missing when it was gone.
    """
    if not enabled:
        return
    _claims.add(1, {ATTR_TABLE: table, ATTR_RESULT: result})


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


__all__ = [
    "ATTR_ATTEMPT",
    "ATTR_CLAIM_DELAY",
    "ATTR_ERROR_TYPE",
    "ATTR_LANE",
    "ATTR_OUTCOME",
    "ATTR_RECLAIMED",
    "ATTR_RESULT",
    "ATTR_STEP",
    "ATTR_TABLE",
    "INSTRUMENTATION_NAME",
    "METRIC_CLAIMS",
    "METRIC_CLAIM_DELAY",
    "TRACE_KEY",
    "disable",
    "enable",
    "enabled",
    "record_claim",
    "record_claim_delay",
    "record_failure",
    "record_outcome",
    "stamp",
    "step_span",
]
