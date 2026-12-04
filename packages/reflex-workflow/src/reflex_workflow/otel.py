"""OpenTelemetry trace points for the workflow engine.

The engine calls into this module where a step is scheduled and where one runs,
and where application code starts, runs, delivers to or cancels runs.
Every entry point checks the module-level ``enabled`` flag first, so with no
instrumentation installed the cost is one attribute read and nothing from
``opentelemetry`` is imported. ``reflex-otel`` flips the flag through
:func:`enable`, which also binds the API modules the trace points use.
"""

from __future__ import annotations

import datetime
import functools
import logging
from contextlib import nullcontext
from typing import TYPE_CHECKING, Any, ParamSpec

from reflex_workflow.cron import Cron

if TYPE_CHECKING:
    from collections.abc import Callable, MutableMapping
    from contextlib import AbstractContextManager
    from types import TracebackType

    from opentelemetry import context as context_api
    from opentelemetry import metrics, trace
    from opentelemetry.propagators.textmap import TextMapPropagator

    from reflex_workflow.engine.execute import Scheduled
    from reflex_workflow.model import Step

INSTRUMENTATION_NAME = "reflex_workflow"

ATTR_TABLE = "reflex.workflow.table"
ATTR_STEP = "reflex.workflow.step"
ATTR_ATTEMPT = "reflex.workflow.attempt"
ATTR_LANE = "reflex.workflow.lane"
ATTR_OUTCOME = "reflex.workflow.outcome"
ATTR_ERROR_TYPE = "error.type"
ATTR_NEXT_KIND = "reflex.workflow.next.kind"
ATTR_NEXT_STEP = "reflex.workflow.next.step"
ATTR_NEXT_DELAY = "reflex.workflow.next.delay"
ATTR_NEXT_AT = "reflex.workflow.next.at"
ATTR_WAIT_STEP = "reflex.workflow.wait.step"
ATTR_SCHEDULE_KIND = "reflex.workflow.schedule.kind"
ATTR_SCHEDULE_EXPRESSION = "reflex.workflow.schedule.expression"
ATTR_CHILDREN = "reflex.workflow.children"
ATTR_MESSAGING_SYSTEM = "messaging.system"
ATTR_MESSAGING_DESTINATION = "messaging.destination.name"
ATTR_MESSAGING_OPERATION_TYPE = "messaging.operation.type"
ATTR_OPERATION = "messaging.operation.name"
ATTR_RESULT = "reflex.workflow.result"
ATTR_STARTED = "reflex.workflow.started"
ATTR_ROWS = "reflex.workflow.rows"
ATTR_RESTART = "reflex.workflow.restart"

OPERATIONS_METRIC = "reflex.workflow.operations"

# The messaging.system the producer spans name.
MESSAGING_SYSTEM = "reflex_workflow"

# The result counted for a call that raised.
RESULT_ERROR = "error"

# Where a scheduled step's producer context is kept, among the arguments stored
# in ``next_args``. Written only while enabled; stripped before the step runs.
TRACE_KEY = "traceparent"

# Outcomes that mark the attempt's span as failed.
_ERROR_OUTCOMES = frozenset({"retry", "failed"})

logger = logging.getLogger(__name__)

_P = ParamSpec("_P")


def _harmless(record: Callable[_P, None]) -> Callable[_P, None]:
    """Keep a recording trace point from raising into the engine.

    These run after an attempt's commit has landed, so an exception escaping
    one would turn a committed attempt into a failed ``execute()``.

    Args:
        record: The trace point to guard.

    Returns:
        The trace point, logging whatever it raises instead.
    """

    @functools.wraps(record)
    def guarded(*args: _P.args, **kwargs: _P.kwargs) -> None:
        try:
            record(*args, **kwargs)
        except Exception:
            logger.exception("reflex_workflow could not record %s", record.__name__)

    return guarded


def _instant(wake_at: object) -> str | None:
    """Render a schedule's wake time for ``reflex.workflow.next.at``.

    An aware time is given in UTC, so two spans compare as strings. A naive one
    is given as it is: the driver and the database's session timezone decide
    what instant it is stored as, which Python cannot see. Anything else a
    custom schedule returned is passed to the database as it is, so it is
    recorded as its string, and None as nothing.

    Args:
        wake_at: What the schedule answered.

    Returns:
        The ISO 8601 string, or None when there is no time to record.
    """
    if wake_at is None:
        return None
    if isinstance(wake_at, datetime.datetime):
        if wake_at.tzinfo is not None:
            wake_at = wake_at.astimezone(datetime.UTC)
        return wake_at.isoformat()
    return str(wake_at)


# Read at every trace point; True only after enable() ran.
enabled: bool = False

# Bound by enable().
_tracer: trace.Tracer
_propagator: TextMapPropagator
_operations: metrics.Counter
_tracer_provider: trace.TracerProvider | None = None
_meter_provider: metrics.MeterProvider | None = None


def _create_instruments(meter: metrics.Meter) -> None:
    """Create the metric instruments on the given meter.

    Args:
        meter: The ``reflex_workflow`` meter.
    """
    global _operations
    _operations = meter.create_counter(
        OPERATIONS_METRIC,
        unit="{operation}",  # noqa: RUF027
        description="Runs started, run, delivered to or cancelled from application code.",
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


@_harmless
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


@_harmless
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


def _repeat_attributes(repeat: object, wake_at: object) -> dict[str, Any]:
    """Describe the schedule a repeating step runs on.

    Args:
        repeat: The step's schedule.
        wake_at: The wake time the commit wrote.

    Returns:
        The schedule's kind, and its interval or next time.
    """
    if isinstance(repeat, datetime.timedelta):
        return {
            ATTR_SCHEDULE_KIND: "interval",
            ATTR_NEXT_DELAY: repeat.total_seconds(),
        }
    attributes: dict[str, Any] = {ATTR_SCHEDULE_KIND: "custom"}
    if isinstance(repeat, Cron):
        attributes[ATTR_SCHEDULE_KIND] = "cron"
        attributes[ATTR_SCHEDULE_EXPRESSION] = repeat.expression
    if (at := _instant(wake_at)) is not None:
        attributes[ATTR_NEXT_AT] = at
    return attributes


def _scheduled_attributes(
    scheduled: Scheduled, values: dict[str, Any], started: int | None, holding: bool
) -> dict[str, Any]:
    """Describe what a step that succeeded asked the run to do next.

    Args:
        scheduled: What the step asked for.
        values: The scheduling columns the commit wrote.
        started: How many children the commit started, when the step fanned out.
        holding: Whether the committed row holds an event. Consulted only for
            a wait, where it means the event arrived first and the run is due.

    Returns:
        The transition's attributes.
    """
    kind, call, waiting = scheduled.kind, scheduled.call, scheduled.waiting_for
    attributes: dict[str, Any] = {ATTR_NEXT_KIND: kind}
    if waiting is not None:
        attributes[ATTR_WAIT_STEP] = waiting
        if holding:
            # The event this wait is for arrived first, so the row is due now
            # and its claim runs the event's step.
            attributes[ATTR_NEXT_KIND] = "step"
            attributes[ATTR_NEXT_STEP] = waiting
            return attributes
    if call is None or (kind == "wait" and scheduled.delay is None):
        # Stopped, or waiting with no timeout step to run on its own.
        return attributes
    attributes[ATTR_NEXT_STEP] = call.step.name
    if kind == "fan_out":
        attributes[ATTR_CHILDREN] = started or 0
    elif kind == "repeat":
        attributes |= _repeat_attributes(scheduled.repeat, values["wake_at"])
    elif kind != "step" and scheduled.delay is not None:
        attributes[ATTR_NEXT_DELAY] = scheduled.delay.total_seconds()
    return attributes


@_harmless
def record_transition(
    outcome: str,
    scheduled: Scheduled | None,
    values: dict[str, Any],
    started: int | None,
    holding: bool,
    spec: Step[Any, Any] | None,
) -> None:
    """Record what a landed attempt left the run to do next on its span.

    Called only once the attempt's commit has landed: a fenced attempt asked for
    something that did not stand, so it records none of this.

    Args:
        outcome: ok, retry, or failed.
        scheduled: What the step asked for, or None when the attempt failed.
        values: The scheduling columns the commit wrote.
        started: How many children the commit started, when the step fanned out.
        holding: Whether the committed row holds an event. Consulted only for
            a wait, where it means the event arrived first and the run is due.
        spec: The step, when its class still declares it.
    """
    if not enabled:
        return
    if outcome == "retry" and spec is not None:
        # Imported here: the engine imports this module.
        from reflex_workflow.engine.execute import backoff_for

        attributes: dict[str, Any] = {
            ATTR_NEXT_KIND: "retry",
            ATTR_NEXT_STEP: spec.name,
            ATTR_NEXT_DELAY: backoff_for(spec, values["attempts"]).total_seconds(),
        }
    elif outcome == "ok" and scheduled is not None:
        attributes = _scheduled_attributes(scheduled, values, started, holding)
    else:
        # A failed step, or a schedule that could not say when, stops the run.
        attributes = {ATTR_NEXT_KIND: "stop"}
    trace.get_current_span().set_attributes(attributes)


__all__ = [
    "ATTR_ATTEMPT",
    "ATTR_CHILDREN",
    "ATTR_ERROR_TYPE",
    "ATTR_LANE",
    "ATTR_MESSAGING_DESTINATION",
    "ATTR_MESSAGING_OPERATION_TYPE",
    "ATTR_MESSAGING_SYSTEM",
    "ATTR_NEXT_AT",
    "ATTR_NEXT_DELAY",
    "ATTR_NEXT_KIND",
    "ATTR_NEXT_STEP",
    "ATTR_OPERATION",
    "ATTR_OUTCOME",
    "ATTR_RESTART",
    "ATTR_RESULT",
    "ATTR_ROWS",
    "ATTR_SCHEDULE_EXPRESSION",
    "ATTR_SCHEDULE_KIND",
    "ATTR_STARTED",
    "ATTR_STEP",
    "ATTR_TABLE",
    "ATTR_WAIT_STEP",
    "INSTRUMENTATION_NAME",
    "MESSAGING_SYSTEM",
    "OPERATIONS_METRIC",
    "RESULT_ERROR",
    "TRACE_KEY",
    "disable",
    "enable",
    "enabled",
    "operation",
    "record_failure",
    "record_outcome",
    "record_transition",
    "stamp",
    "step_span",
]
