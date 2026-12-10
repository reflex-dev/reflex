"""OpenTelemetry trace points and metrics for the workflow engine.

The engine calls into this module where a step is scheduled, where one is
claimed and where one runs, and where application code starts, runs, delivers
to or cancels runs.
Every entry point checks the module-level ``enabled`` flag first, so with no
instrumentation installed the cost is one attribute read and nothing from
``opentelemetry`` is imported. ``reflex-otel`` flips the flag through
:func:`enable`, which also binds the API modules the trace points use and
creates the metric instruments on the ``reflex_workflow`` meter.

Each landed attempt is also one record on the ``reflex_workflow.attempts``
logger (:func:`record_landed`), whether or not tracing is on, for consumers that
read an event stream rather than spans.

Row identifiers -- the run's primary key, its parent's, the key of the event it
runs -- are recorded only when :func:`enable` is told to, since a key can be a
value the app would not want to leave the process.
"""

from __future__ import annotations

import asyncio
import dataclasses
import datetime
import functools
import json
import logging
import threading
import time
from contextlib import contextmanager, nullcontext, suppress
from typing import TYPE_CHECKING, Any, ParamSpec

from reflex_workflow.cron import Cron

if TYPE_CHECKING:
    from collections.abc import (
        Callable,
        Generator,
        Iterable,
        Mapping,
        MutableMapping,
        Sequence,
    )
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
ATTR_RUN_STATE = "reflex.workflow.run.state"
ATTR_NEXT_KIND = "reflex.workflow.next.kind"
ATTR_NEXT_STEP = "reflex.workflow.next.step"
ATTR_NEXT_DELAY = "reflex.workflow.next.delay"
ATTR_NEXT_AT = "reflex.workflow.next.at"
ATTR_WAIT_STEP = "reflex.workflow.wait.step"
ATTR_SCHEDULE_KIND = "reflex.workflow.schedule.kind"
ATTR_SCHEDULE_EXPRESSION = "reflex.workflow.schedule.expression"
ATTR_CHILDREN = "reflex.workflow.children"
ATTR_RUN = "reflex.workflow.run"
ATTR_PARENT_TABLE = "reflex.workflow.parent.table"
ATTR_PARENT_RUN = "reflex.workflow.parent.run"
ATTR_EVENT_KEY = "reflex.workflow.event.key"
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

METRIC_STEP_DURATION = "reflex.workflow.step.duration"
METRIC_STEP_ACTIVE = "reflex.workflow.step.active"
METRIC_NEXT_DUE = "reflex.workflow.next_due"
METRIC_RUN_COUNT = "reflex.workflow.run.count"

# The states the run count gauge counts a table's unfinished runs in, each run
# in exactly one.
RUN_STATES = ("running", "due", "waiting", "scheduled", "parked")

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

# The attempt record's event name, which the reflex-otel log bridge exports as
# the OTLP event_name.
ATTEMPT_EVENT_NAME = "reflex.workflow.attempt"
# The log record extra that names its event: reflex_base.utils.log's
# EVENT_NAME_EXTRA, restated because this package depends on no Reflex package.
EVENT_NAME_KEY = "otel.event.name"

attempt_logger = logging.getLogger("reflex_workflow.attempts")
logger = logging.getLogger(__name__)

# Where a delivered event's key is kept among the arguments of the step it
# runs, for that step's span and its retries'. Written only by a process with
# identifiers on; the step itself is called with only the arguments' args and
# kwargs.
EVENT_KEY = "delivered_key"

# Outcomes that mark the attempt's span as failed.
_ERROR_OUTCOMES = frozenset({"retry", "failed"})

_P = ParamSpec("_P")


def _harmless(record: Callable[_P, None]) -> Callable[_P, None]:
    """Keep a recording trace point from raising into the engine.

    Most run after an attempt's commit has landed, so an exception escaping
    one would turn a committed attempt into a failed ``execute()``; the rest run
    as the attempt's span opens, where one would fail it before its step ran.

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
            logger.exception("reflex_workflow could not record %s", record.__name__)  # ty:ignore[missing-attribute]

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

# Whether attempt spans carry the run, parent and event key identifiers.
_identifiers: bool = False

# Bound by enable().
_tracer: trace.Tracer
_propagator: TextMapPropagator
_operations: metrics.Counter
_claim_delay: metrics.Histogram
_claims: metrics.Counter
_tracer_provider: trace.TracerProvider | None = None
_meter_provider: metrics.MeterProvider | None = None
_step_duration: metrics.Histogram
_step_active: metrics.UpDownCounter

# When each worker's next run comes due, on this process's monotonic clock, read
# by the next_due gauge; a worker with nothing scheduled, or that could not
# ask, has no entry. Placed by the wait the database measured on its own clock,
# so skew between the two clocks cannot show up in the gauge. Replaced whole
# rather than changed in place, since the gauge reads it on the exporter's
# thread.
_next_due_at: dict[object, float] = {}

# The last count of each table's runs by state, read by the run count gauge. Replaced
# whole rather than changed in place, since the gauge reads it on the exporter's
# thread.
_run_counts: dict[str, dict[str, int]] = {}


def _create_instruments(meter: metrics.Meter) -> None:
    """Create the metric instruments on the given meter.

    Args:
        meter: The ``reflex_workflow`` meter.
    """
    global _operations, _claim_delay, _claims, _step_duration, _step_active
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
    _step_duration = meter.create_histogram(
        METRIC_STEP_DURATION,
        unit="s",
        description="Duration of step attempts, from the step starting to its commit.",
        explicit_bucket_boundaries_advisory=_DURATION_BUCKETS,
    )
    _step_active = meter.create_up_down_counter(
        METRIC_STEP_ACTIVE,
        unit="{step}",
        description="Step attempts this process is running.",
    )
    meter.create_observable_gauge(
        METRIC_NEXT_DUE,
        callbacks=[_observe_next_due],
        unit="s",
        description=(
            "Seconds until the soonest run a worker in this process could take comes due."
        ),
    )
    meter.create_observable_gauge(
        METRIC_RUN_COUNT,
        callbacks=[_observe_run_counts],
        unit="{run}",
        description=(
            "Unfinished runs of each workflow table, by state. Every worker of a "
            "table reports the whole table: combine instances with max, not sum."
        ),
    )


def enable(
    tracer_provider: trace.TracerProvider | None = None,
    meter_provider: metrics.MeterProvider | None = None,
    identifiers: bool | None = None,
) -> None:
    """Turn the trace points and metrics on.

    A second call while enabled changes only ``identifiers``: call
    :func:`disable` first to switch providers.

    Args:
        tracer_provider: The provider to obtain the tracer from. Defaults to
            the global provider.
        meter_provider: The provider to obtain the meter from. Defaults to the
            global provider.
        identifiers: Whether attempt spans record the run's primary key, its
            parent's, and the key of the event it runs. Left as it was when
            not given.
    """
    global \
        _tracer, \
        _propagator, \
        _tracer_provider, \
        _meter_provider, \
        _identifiers, \
        enabled, \
        context_api, \
        trace, \
        metrics
    if enabled:
        if identifiers is not None:
            _identifiers = identifiers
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
    if identifiers is not None:
        _identifiers = identifiers
    enabled = True


def disable() -> None:
    """Turn the trace points off, identifiers with them, and reset the metrics."""
    global enabled, _identifiers, _next_due_at, _run_counts
    enabled = False
    _identifiers = False
    _next_due_at = {}
    _run_counts = {}


def flush(timeout_millis: int = 5000) -> None:
    """Export the spans and metrics recorded so far, for at most ``timeout_millis``.

    Each provider is flushed on a daemon thread of its own, and this stops
    waiting for them at the deadline: not every exporter honours the timeout it
    is handed (the SDK's batch span processor does not), and one stuck on a
    collector that is not answering must hold up neither a stopping worker nor
    the other provider. A thread abandoned that way stays inside the exporter,
    where the SDK's own ``shutdown()`` at exit may wait on it in turn. Blocks
    until the deadline, so call it off the event loop.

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


def stamp_event(payload: dict[str, Any], key: str | None) -> dict[str, Any]:
    """Add a delivered event's key to the arguments of the step it runs.

    Written only while this process records identifiers, so an app that never
    turns them on stores no event key beyond what the engine already keeps.
    Steps are called with only the payload's args and kwargs, so it never
    reaches one.

    Args:
        payload: The arguments about to be written to ``next_args``.
        key: The event's key, if it has one.

    Returns:
        The payload, carrying the key when there is one and identifiers are on.
    """
    if key is not None and enabled and _identifiers:
        payload[EVENT_KEY] = key
    return payload


@dataclasses.dataclass
class Attempt:
    """One attempt of a step, as its span and its log record identify it.

    Attributes:
        table: The workflow's table name.
        step: The step's name.
        number: Which attempt this is, counting from 1.
        lane: The lane the step runs in, when its class still declares it.
        pk: The row's primary key values, recorded only with identifiers on.
        parent: The run that fanned this one out, if any, as the row points at
            it; recorded only with identifiers on.
        event_key: The key of the event this attempt runs, if it has one;
            recorded only with identifiers on.
        claim_delay: How long the row was due before it was claimed, when the
            claim said.
        reclaimed: Whether the claim took the row over from a lease whose step
            did not finish under it.
    """

    table: str
    step: str
    number: int
    lane: str | None = None
    pk: Sequence[Any] = ()
    parent: Mapping[str, Any] | None = None
    event_key: str | None = None
    claim_delay: datetime.timedelta | None = None
    reclaimed: bool = False

    @functools.cached_property
    def attributes(self) -> dict[str, Any]:
        """Build the attempt's attributes, once for its span and its log record.

        Returns:
            The attributes; callers copy them rather than add to them.
        """
        attributes: dict[str, Any] = {
            ATTR_TABLE: self.table,
            ATTR_STEP: self.step,
            ATTR_ATTEMPT: self.number,
        }
        if self.lane is not None:
            attributes[ATTR_LANE] = self.lane
        if _identifiers:
            _add_identifiers(attributes, self.pk, self.parent, self.event_key)
        if self.claim_delay is not None:
            attributes[ATTR_CLAIM_DELAY] = self.claim_delay.total_seconds()
        if self.reclaimed:
            attributes[ATTR_RECLAIMED] = True
        return attributes


def step_span(
    attempt: Attempt,
    traceparent: object,
) -> AbstractContextManager[trace.Span | None]:
    """Open the span for one attempt of a step.

    The span is a trace root: a step runs on whichever worker claims it,
    possibly long after it was scheduled, so it links to the span that scheduled
    it instead of nesting under it, and never under whatever context the worker
    happened to inherit.

    Args:
        attempt: The attempt, whose attributes the span starts with.
        traceparent: The ``traceparent`` stored with the step, if any.

    Returns:
        A context manager yielding the span (or None when tracing is off).
    """
    if not enabled:
        return nullcontext()
    links = []
    if isinstance(traceparent, str):
        producer = trace.get_current_span(
            _propagator.extract({TRACE_KEY: traceparent}, context=context_api.Context())
        ).get_span_context()
        if producer.is_valid:
            links.append(trace.Link(producer))
    return _tracer.start_as_current_span(
        f"{attempt.table}.{attempt.step}",
        context=context_api.Context(),
        kind=trace.SpanKind.CONSUMER,
        attributes=attempt.attributes,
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


def _run_id(pk: Sequence[Any]) -> str:
    """Name a run by its primary key, the way its span records it.

    Args:
        pk: The key's values in column order, in the form the engine's json
            columns hold them.

    Returns:
        The key as a json array in column order, even for one column: the text
        of the attempt history's jsonb ``run`` column, so the two join.
    """
    return json.dumps(list(pk), ensure_ascii=False)


@_harmless
def _add_identifiers(
    attributes: dict[str, Any],
    pk: Sequence[Any],
    parent: Mapping[str, Any] | None,
    event_key: str | None,
) -> None:
    """Add the run, parent and event key identifiers to an attempt's attributes.

    Args:
        attributes: The span's attributes, which this adds to.
        pk: The row's primary key values.
        parent: The run that fanned this one out, if any.
        event_key: The key of the event the attempt runs, if it has one.
    """
    # Imported here: the engine imports this module.
    from reflex_workflow.engine.rows import json_pk
    from reflex_workflow.model import PARENT_KEY, PARENT_TABLE

    # First: it needs no encoding, so a key or parent that fails keeps it.
    if event_key is not None:
        attributes[ATTR_EVENT_KEY] = event_key
    # A key json cannot hold fails the attempt's commit, not its span.
    with suppress(TypeError):
        attributes[ATTR_RUN] = _run_id(json_pk(pk))
    if parent is not None:
        attributes |= {
            ATTR_PARENT_TABLE: parent[PARENT_TABLE],
            ATTR_PARENT_RUN: _run_id(parent[PARENT_KEY]),
        }


@_harmless
def _identify(span: trace.Span, row: Any, event_key: str | None) -> None:
    """Set the run and event key identifiers on an operation's span.

    Args:
        span: The operation's span.
        row: The run it started, if any.
        event_key: The key of the event it delivered, if any.
    """
    # Imported here: the engine imports this module.
    from reflex_workflow.engine.rows import pk_of

    attributes: dict[str, Any] = {}
    if row is not None:
        _add_identifiers(attributes, pk_of(row), None, None)
    if event_key is not None:
        attributes[ATTR_EVENT_KEY] = event_key
    span.set_attributes(attributes)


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

    def identify(self, row: Any = None, event_key: str | None = None) -> None:
        """Name the run a start created, or the event a delivery carried, on the span.

        Recorded only while identifiers are on, and never counted, since keys
        are unbounded.

        Args:
            row: The run a start inserted, once its key is set.
            event_key: The key of the event a delivery carried, if it has one.
        """
        if _identifiers:
            _identify(self._span, row, event_key)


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

    def identify(self, row: Any = None, event_key: str | None = None) -> None:
        """Record nothing.

        Args:
            row: Ignored.
            event_key: Ignored.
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


class AttemptEnd:
    """How one attempt of a step ended, filled in by the caller for its point."""

    __slots__ = ("error_type", "outcome")

    def __init__(self) -> None:
        """Start as an attempt that has not ended."""
        self.outcome: str | None = None
        self.error_type: str | None = None


@contextmanager
def _measuring(
    duration: metrics.Histogram,
    active: metrics.UpDownCounter,
    table: str,
    step: str,
    lane: str | None,
) -> Generator[AttemptEnd, None, None]:
    """Count one active attempt while the block runs, and record its duration.

    Args:
        duration: The histogram current when the attempt started.
        active: The counter current when it started, so a disable meanwhile
            cannot leave the count unbalanced.
        table: The workflow's table name.
        step: The step's name.
        lane: The lane the step runs in, when its class still declares it.

    Yields:
        The attempt, whose outcome and error type the block fills in.

    Raises:
        BaseException: Whatever the block raised, once it is recorded.
    """
    attempt = AttemptEnd()
    attributes = {ATTR_TABLE: table}
    if lane is not None:
        attributes[ATTR_LANE] = lane
    began = time.monotonic()
    active.add(1, attributes)
    try:
        yield attempt
    except BaseException as err:
        # An attempt cancelled on the way out, or whose giving up raised, ran
        # all the same.
        attempt.outcome = (
            "cancelled" if isinstance(err, asyncio.CancelledError) else "failed"
        )
        # Under what failed it, if that came first: what went wrong giving it
        # up afterwards is not what failed it.
        attempt.error_type = attempt.error_type or type(err).__qualname__
        raise
    finally:
        active.add(-1, attributes)
        point = {
            **attributes,
            ATTR_STEP: step,
            ATTR_OUTCOME: attempt.outcome or "failed",
        }
        if attempt.error_type is not None:
            point[ATTR_ERROR_TYPE] = attempt.error_type
        duration.record(time.monotonic() - began, point)


def measuring(
    table: str, step: str, lane: str | None
) -> AbstractContextManager[AttemptEnd]:
    """Count a step attempt as active while the block runs, and record how long it took.

    The block fills in the attempt's outcome, and the qualified name of the
    exception that failed it if any; one that raises is recorded as
    ``cancelled`` or ``failed``, under the exception's name unless the block
    named one first.

    Args:
        table: The workflow's table name.
        step: The step's name.
        lane: The lane the step runs in, when its class still declares it.

    Returns:
        A context manager yielding the attempt to fill in.
    """
    if not enabled:
        return nullcontext(AttemptEnd())
    return _measuring(_step_duration, _step_active, table, step, lane)


def set_next_due(worker: object, away: datetime.timedelta | None) -> None:
    """Remember when a worker's next run comes due, for the next_due gauge.

    Args:
        worker: The worker it is for; each worker in the process keeps its own.
        away: How long until then, as the database measured it just now, or
            None when nothing is scheduled or the worker could not ask.
    """
    global _next_due_at
    if away is None:
        if worker in _next_due_at:
            remaining = dict(_next_due_at)
            del remaining[worker]
            _next_due_at = remaining
    elif enabled:
        _next_due_at = {
            **_next_due_at,
            worker: time.monotonic() + away.total_seconds(),
        }


def _observe_next_due(
    options: metrics.CallbackOptions,
) -> Iterable[metrics.Observation]:
    """Report the seconds until the soonest of the workers' next runs, clamped at zero.

    Args:
        options: The collection's options; unused.

    Returns:
        One observation, or none when no worker has anything scheduled.
    """
    at = _next_due_at
    if not at:
        return []
    return [metrics.Observation(max(0.0, min(at.values()) - time.monotonic()))]


def set_run_counts(table: str, counts: dict[str, int]) -> None:
    """Remember a table's count of runs by state, for the run count gauge.

    Args:
        table: The workflow's table name.
        counts: How many of its unfinished runs are in each state.
    """
    global _run_counts
    if enabled:
        _run_counts = {**_run_counts, table: counts}


def forget_run_counts(table: str | None = None) -> None:
    """Drop a table's count from the run count gauge, or every table's.

    Args:
        table: The workflow's table name, or None for all of them.
    """
    global _run_counts
    if table is None:
        _run_counts = {}
    elif table in _run_counts:
        _run_counts = {
            name: counts for name, counts in _run_counts.items() if name != table
        }


def _observe_run_counts(
    options: metrics.CallbackOptions,
) -> Iterable[metrics.Observation]:
    """Report the last count of each table's runs by state.

    Args:
        options: The collection's options; unused.

    Returns:
        One observation per table and state.
    """
    return [
        metrics.Observation(count, {ATTR_TABLE: table, ATTR_RUN_STATE: state})
        for table, counts in _run_counts.items()
        for state, count in counts.items()
    ]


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


def transition_attributes(
    outcome: str,
    scheduled: Scheduled | None,
    values: dict[str, Any],
    started: int | None,
    holding: bool,
    spec: Step[Any, Any] | None,
) -> dict[str, Any]:
    """Describe what a landed attempt left the run to do next.

    Only for an attempt whose commit landed: a fenced attempt asked for
    something that did not stand, so it has none of this.

    Args:
        outcome: ok, retry, or failed.
        scheduled: What the step asked for, or None when the attempt failed.
        values: The scheduling columns the commit wrote.
        started: How many children the commit started, when the step fanned out.
        holding: Whether the committed row holds an event. Consulted only for
            a wait, where it means the event arrived first and the run is due.
        spec: The step, when its class still declares it.

    Returns:
        The transition's attributes.
    """
    if outcome == "retry" and spec is not None:
        # Imported here: the engine imports this module.
        from reflex_workflow.engine.execute import backoff_for

        return {
            ATTR_NEXT_KIND: "retry",
            ATTR_NEXT_STEP: spec.name,
            ATTR_NEXT_DELAY: backoff_for(spec, values["attempts"]).total_seconds(),
        }
    if outcome == "ok" and scheduled is not None:
        return _scheduled_attributes(scheduled, values, started, holding)
    # A failed step, or a schedule that could not say when, stops the run.
    return {ATTR_NEXT_KIND: "stop"}


def record_landed(
    attempt: Attempt,
    outcome: str,
    error_type: str | None = None,
    *,
    transition: Callable[[], dict[str, Any]] | None = None,
) -> None:
    """Record an attempt whose result landed, on its span and as a log record.

    The attributes are built once -- the attempt's own (:attr:`Attempt.attributes`,
    which its span started with), its outcome, ``error.type`` and what it left
    the run to do next -- then set on the attempt's span when tracing is on,
    and passed as the extras of one INFO record on ``reflex_workflow.attempts``,
    whose event name is ``reflex.workflow.attempt``. As plain extras, any
    handler that exports a record's extras as attributes (Reflex's log bridge,
    or the OpenTelemetry SDK's own) exports them as the span has them. Written
    inside the attempt's span, so a bridged record carries that span's ids. It
    runs after the attempt's commit landed, so whatever a span, filter or
    handler raises is logged here rather than failing the attempt, and a span
    that raises does not keep the record from being written.

    Args:
        attempt: The attempt.
        outcome: ok, retry, or failed.
        error_type: The type of the exception that failed the attempt, if one did.
        transition: Builds what the attempt left the run to do next
            (:func:`transition_attributes`); called only when something
            records it.
    """
    logged = attempt_logger.isEnabledFor(logging.INFO)
    if not (enabled or logged):
        return
    try:
        attributes = dict(attempt.attributes)
        attributes[ATTR_OUTCOME] = outcome
        if error_type is not None:
            attributes[ATTR_ERROR_TYPE] = error_type
        if transition is not None:
            attributes |= transition()
    except Exception as err:
        _could_not_record(attempt, err)
        return
    if enabled:
        try:
            trace.get_current_span().set_attributes(attributes)
        except Exception as err:
            _could_not_record(attempt, err)
    if logged:
        try:
            attempt_logger.info(
                "%s.%s attempt %d: %s",
                attempt.table,
                attempt.step,
                attempt.number,
                outcome,
                extra={**attributes, EVENT_NAME_KEY: ATTEMPT_EVENT_NAME},
            )
        except Exception as err:
            _could_not_record(attempt, err)


def _could_not_record(attempt: Attempt, err: Exception) -> None:
    """Log that an attempt was not fully recorded.

    Args:
        attempt: The attempt.
        err: What went wrong.
    """
    with suppress(Exception):
        logger.error(
            "reflex_workflow could not record attempt %d of %s.%s",
            attempt.number,
            attempt.table,
            attempt.step,
            exc_info=err,
        )


__all__ = [
    "ATTEMPT_EVENT_NAME",
    "ATTR_ATTEMPT",
    "ATTR_CHILDREN",
    "ATTR_CLAIM_DELAY",
    "ATTR_ERROR_TYPE",
    "ATTR_EVENT_KEY",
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
    "ATTR_PARENT_RUN",
    "ATTR_PARENT_TABLE",
    "ATTR_RECLAIMED",
    "ATTR_RESTART",
    "ATTR_RESULT",
    "ATTR_ROWS",
    "ATTR_RUN",
    "ATTR_RUN_STATE",
    "ATTR_SCHEDULE_EXPRESSION",
    "ATTR_SCHEDULE_KIND",
    "ATTR_STARTED",
    "ATTR_STEP",
    "ATTR_TABLE",
    "ATTR_WAIT_STEP",
    "CLAIM_EXECUTED",
    "CLAIM_MISSING",
    "CLAIM_STALE",
    "EVENT_KEY",
    "EVENT_NAME_KEY",
    "INSTRUMENTATION_NAME",
    "MESSAGING_SYSTEM",
    "METRIC_CLAIMS",
    "METRIC_CLAIM_DELAY",
    "METRIC_NEXT_DUE",
    "METRIC_RUN_COUNT",
    "METRIC_STEP_ACTIVE",
    "METRIC_STEP_DURATION",
    "OPERATIONS_METRIC",
    "RESULT_ERROR",
    "RUN_STATES",
    "TRACE_KEY",
    "Attempt",
    "AttemptEnd",
    "attempt_logger",
    "disable",
    "enable",
    "enabled",
    "flush",
    "forget_run_counts",
    "measuring",
    "operation",
    "record_claim",
    "record_claim_delay",
    "record_failure",
    "record_landed",
    "record_outcome",
    "set_next_due",
    "set_run_counts",
    "stamp",
    "stamp_event",
    "step_span",
    "transition_attributes",
]
