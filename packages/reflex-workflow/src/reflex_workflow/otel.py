"""OpenTelemetry trace points and metrics for the workflow engine.

The engine calls into this module where a step is scheduled, where one is
claimed and where one runs, and where application code starts, runs, delivers
to or cancels runs.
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
    from types import TracebackType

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
ATTR_MESSAGING_SYSTEM = "messaging.system"
ATTR_MESSAGING_DESTINATION = "messaging.destination.name"
ATTR_MESSAGING_OPERATION_TYPE = "messaging.operation.type"
ATTR_OPERATION = "messaging.operation.name"
ATTR_RESULT = "reflex.workflow.result"
ATTR_STARTED = "reflex.workflow.started"
ATTR_ROWS = "reflex.workflow.rows"
ATTR_RESTART = "reflex.workflow.restart"
ATTR_CLAIM_DELAY = "reflex.workflow.claim.delay"
ATTR_RECLAIMED = "reflex.workflow.reclaimed"

OPERATIONS_METRIC = "reflex.workflow.operations"
METRIC_CLAIM_DELAY = "reflex.workflow.claim.delay"
METRIC_CLAIMS = "reflex.workflow.claims"

# What became of a claimed row, as the claims counter records it.
CLAIM_EXECUTED = "executed"
CLAIM_STALE = "stale"
CLAIM_MISSING = "missing"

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

# The messaging.system the producer spans name.
MESSAGING_SYSTEM = "reflex_workflow"

# The result counted for a call that raised.
RESULT_ERROR = "error"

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
_operations: metrics.Counter
_claim_delay: metrics.Histogram
_claims: metrics.Counter
_tracer_provider: trace.TracerProvider | None = None
_meter_provider: metrics.MeterProvider | None = None


def _create_instruments(meter: metrics.Meter) -> None:
    """Create the metric instruments on the given meter.

    Args:
        meter: The ``reflex_workflow`` meter.
    """
    global _operations, _claim_delay, _claims
    _operations = meter.create_counter(
        OPERATIONS_METRIC,
        unit="{operation}",  # noqa: RUF027
        description="Runs started, run, delivered to or cancelled from application code.",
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


def enable(
    tracer_provider: trace.TracerProvider | None = None,
    meter_provider: metrics.MeterProvider | None = None,
) -> None:
    """Turn the trace points on.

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


class _Operation:
    """The span and count of one call that starts, runs, delivers to or cancels runs.

    Entered around everything the call does, so the arguments it stamps carry
    this span, and the steps it schedules link to it.
    """

    __slots__ = (
        "_attributes",
        "_kind",
        "_name",
        "_result",
        "_scope",
        "_span",
        "_span_attributes",
    )

    def __init__(
        self, operation: str, table: str, step: str | None, restart: bool | None
    ) -> None:
        """Describe the call.

        Args:
            operation: start, run, deliver or cancel.
            table: The workflow's table name.
            step: The step the call schedules, or None for a cancel.
            restart: Whether a delivery restarts finished runs, or None for
                anything but a delivery.
        """
        self._name = f"{operation} {table}"
        self._attributes: dict[str, Any] = {
            ATTR_TABLE: table,
            ATTR_OPERATION: operation,
        }
        if step is not None:
            self._attributes[ATTR_STEP] = step
        self._span_attributes: dict[str, Any] = {
            **self._attributes,
            ATTR_MESSAGING_SYSTEM: MESSAGING_SYSTEM,
            ATTR_MESSAGING_DESTINATION: table,
        }
        # A cancel schedules nothing, so it sends no message.
        self._kind = trace.SpanKind.CLIENT
        if step is not None:
            self._kind = trace.SpanKind.PRODUCER
            self._span_attributes[ATTR_MESSAGING_OPERATION_TYPE] = "send"
        if restart is not None:
            self._span_attributes[ATTR_RESTART] = restart
        self._result: str | None = None

    def __enter__(self) -> _Operation:
        """Open the call's span in the caller's context.

        Returns:
            This operation.
        """
        self._scope = _tracer.start_as_current_span(
            self._name, kind=self._kind, attributes=self._span_attributes
        )
        self._span = self._scope.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """End the call's span and count the call, recording what it raised.

        Args:
            exc_type: The type of what the call raised, if anything.
            exc: What the call raised, if anything.
            tb: Its traceback.
        """
        attributes = self._attributes
        if exc_type is not None:
            error_type = exc_type.__qualname__
            self._span.set_attribute(ATTR_ERROR_TYPE, error_type)
            attributes = {
                **attributes,
                ATTR_RESULT: RESULT_ERROR,
                ATTR_ERROR_TYPE: error_type,
            }
        elif self._result is not None:
            attributes = {**attributes, ATTR_RESULT: self._result}
        # Counted while the span is still current, so exemplars carry it.
        try:
            _operations.add(1, attributes)
        finally:
            self._scope.__exit__(exc_type, exc, tb)

    def record(self, result: str, attribute: str, value: bool | int) -> None:
        """Record what the call did, on its span and for its count.

        Args:
            result: started or exists, matched or none, accepted or refused.
            attribute: The span attribute carrying what the call returned.
            value: What the call returned.
        """
        self._span.set_attribute(attribute, value)
        self._result = result


class _NoOperation:
    """What :func:`operation` returns while the trace points are off."""

    __slots__ = ()

    def __enter__(self) -> _NoOperation:
        """Enter without opening a span.

        Returns:
            This operation.
        """
        return self

    def __exit__(self, *exc: object) -> None:
        """Exit without recording or suppressing what the call raised.

        Args:
            *exc: Ignored.
        """

    def record(self, result: str, attribute: str, value: bool | int) -> None:
        """Record nothing.

        Args:
            result: Ignored.
            attribute: Ignored.
            value: Ignored.
        """


_NO_OPERATION = _NoOperation()


def operation(
    operation: str, table: str, step: str | None, *, restart: bool | None = None
) -> _Operation | _NoOperation:
    """Trace and count one call that starts, runs, delivers to or cancels runs.

    Args:
        operation: start, run, deliver or cancel.
        table: The workflow's table name.
        step: The step the call schedules, or None for a cancel.
        restart: Whether a delivery restarts finished runs, or None for
            anything but a delivery.

    Returns:
        A context manager to wrap the call in, whose ``record`` reports what it
        did.
    """
    if not enabled:
        return _NO_OPERATION
    return _Operation(operation, table, step, restart)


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
    "ATTR_MESSAGING_DESTINATION",
    "ATTR_MESSAGING_OPERATION_TYPE",
    "ATTR_MESSAGING_SYSTEM",
    "ATTR_OPERATION",
    "ATTR_OUTCOME",
    "ATTR_RECLAIMED",
    "ATTR_RESTART",
    "ATTR_RESULT",
    "ATTR_ROWS",
    "ATTR_STARTED",
    "ATTR_STEP",
    "ATTR_TABLE",
    "CLAIM_EXECUTED",
    "CLAIM_MISSING",
    "CLAIM_STALE",
    "INSTRUMENTATION_NAME",
    "MESSAGING_SYSTEM",
    "METRIC_CLAIMS",
    "METRIC_CLAIM_DELAY",
    "OPERATIONS_METRIC",
    "RESULT_ERROR",
    "TRACE_KEY",
    "disable",
    "enable",
    "enabled",
    "operation",
    "record_claim",
    "record_claim_delay",
    "record_failure",
    "record_outcome",
    "stamp",
    "step_span",
]
