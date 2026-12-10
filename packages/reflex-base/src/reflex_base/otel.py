"""OpenTelemetry trace points and metrics for the Reflex runtime.

The framework calls into this module at a small number of fixed points (event
dispatch, event context forks, state acquisition, socket messages). Every entry
point checks the module-level ``enabled`` flag first, so with no
instrumentation installed the cost is one attribute read: no span is started,
nothing is recorded, and nothing from ``opentelemetry`` is imported.

The ``reflex-otel`` package flips the flag via :func:`enable` once a tracer
provider is available. ``enable`` also binds the OpenTelemetry API modules the
trace points use as globals of this module: a trace point runs per event, so
it must not carry an import statement, which costs a ``sys.modules`` lookup
even when the module is already loaded.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Awaitable, Callable, Generator, Mapping
from contextlib import contextmanager, nullcontext
from time import perf_counter
from typing import TYPE_CHECKING, Any

from reflex_base.constants.base import Reflex

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

    # opentelemetry-api is a dependency of reflex-otel, not of reflex-base: it
    # is imported by enable(), which binds ``context_api`` and ``trace`` here.
    from opentelemetry import context as context_api
    from opentelemetry import metrics, trace
    from opentelemetry.context import Context
    from opentelemetry.propagators.textmap import TextMapPropagator

    from reflex_base.event import Event
    from reflex_base.event.context import EventContext
    from reflex_base.registry import RegisteredEventHandler

INSTRUMENTATION_NAME = "reflex"

# Attribute keys emitted on Reflex spans and metrics.
ATTR_EVENT_NAME = "reflex.event.name"
ATTR_EVENT_TXID = "reflex.event.txid"
ATTR_EVENT_PARENT_TXID = "reflex.event.parent_txid"
ATTR_EVENT_BACKGROUND = "reflex.event.background"
ATTR_SESSION_ID = "session.id"
ATTR_CODE_FUNCTION_NAME = "code.function.name"
ATTR_ERROR_TYPE = "error.type"
ATTR_NETWORK_IO_DIRECTION = "network.io.direction"
ATTR_COMPILE_TRIGGER = "reflex.compile.trigger"
ATTR_COMPILE_DRY_RUN = "reflex.compile.dry_run"

# Span name of one full app compile; the compile stages nest under it.
COMPILE_SPAN_NAME = "reflex.compile"

# Metric instrument names.
METRIC_EVENT_DURATION = "reflex.event.duration"
METRIC_STATE_ACQUIRE_DURATION = "reflex.state.acquire.duration"
METRIC_WEBSOCKET_MESSAGE_SIZE = "reflex.websocket.message.size"
METRIC_WEBSOCKET_CONNECTIONS = "reflex.websocket.connections"

# Keys of the W3C trace context carried in an event payload sent by the frontend.
TRACEPARENT_FIELD = "traceparent"
TRACESTATE_FIELD = "tracestate"

# The event payload is unauthenticated client input, so only the W3C trace
# context is read from it (never the global propagator: a client could
# otherwise plant baggage that every instrumented downstream call forwards).
# Bound by enable().
_remote_propagator: TextMapPropagator

# Histogram bucket advisories: seconds (semconv http.server.request.duration) and bytes.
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
)
_SIZE_BUCKETS = (128, 512, 1024, 4096, 16384, 65536, 262144, 1048576, 4194304)

# An ASGI callable: (scope, receive, send) -> awaitable.
ASGIApp = Callable[..., Awaitable[None]]

# Read at every trace point; True only after enable() ran.
enabled: bool = False
# Wraps the app's ASGI callable when set (installed by enable()).
asgi_middleware: Callable[[ASGIApp], ASGIApp] | None = None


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

# Bound by enable(); the trace points only run while enabled.
_tracer: trace.Tracer
_tracer_provider: trace.TracerProvider | None
_event_duration: metrics.Histogram | _NoOpInstrument = _NOOP_INSTRUMENT
_state_acquire_duration: metrics.Histogram | _NoOpInstrument = _NOOP_INSTRUMENT
_message_size: metrics.Histogram | _NoOpInstrument = _NOOP_INSTRUMENT
_ws_connections: metrics.UpDownCounter | _NoOpInstrument = _NOOP_INSTRUMENT


def _create_instruments(meter: metrics.Meter) -> None:
    """Create the metric instruments on the given meter.

    Args:
        meter: The meter to create the instruments on.
    """
    global _event_duration, _state_acquire_duration, _message_size, _ws_connections
    _event_duration = meter.create_histogram(
        METRIC_EVENT_DURATION,
        unit="s",
        description="Duration of event handler executions.",
        explicit_bucket_boundaries_advisory=_DURATION_BUCKETS,
    )
    _state_acquire_duration = meter.create_histogram(
        METRIC_STATE_ACQUIRE_DURATION,
        unit="s",
        description="Time an event waited to acquire and load its session state.",
        explicit_bucket_boundaries_advisory=_DURATION_BUCKETS,
    )
    _message_size = meter.create_histogram(
        METRIC_WEBSOCKET_MESSAGE_SIZE,
        unit="By",
        description="Serialized size of socket messages exchanged with the client.",
        explicit_bucket_boundaries_advisory=_SIZE_BUCKETS,
    )
    _ws_connections = meter.create_up_down_counter(
        METRIC_WEBSOCKET_CONNECTIONS,
        unit="{connection}",
        description="Number of open client socket connections.",
    )


def enable(
    tracer_provider: trace.TracerProvider | None = None,
    meter_provider: metrics.MeterProvider | None = None,
    asgi_middleware_factory: Callable[[ASGIApp], ASGIApp] | None = None,
) -> None:
    """Turn the trace points and metrics on.

    A second call while enabled is ignored: call :func:`disable` first to
    switch providers.

    Args:
        tracer_provider: The provider to obtain the tracer from. Defaults to
            the global provider, which may be configured later; the returned
            proxy tracer picks it up automatically.
        meter_provider: The provider to obtain the meter from. Defaults to the
            global provider.
        asgi_middleware_factory: Callable that wraps the app's ASGI callable,
            e.g. the OpenTelemetry ASGI middleware. Applied by the app when it
            builds its ASGI app.
    """
    global \
        _tracer, \
        _tracer_provider, \
        _remote_propagator, \
        enabled, \
        asgi_middleware, \
        context_api, \
        trace
    if enabled:
        # Re-creating the instruments on another meter would log duplicate
        # instrument warnings; reconfiguring goes through disable() first.
        return
    # The API modules stay bound after disable(): the trace points only run
    # while enabled, and attach_context() may still see a captured context.
    from opentelemetry import context as context_api
    from opentelemetry import metrics, trace
    from opentelemetry.trace.propagation.tracecontext import (
        TraceContextTextMapPropagator,
    )

    _remote_propagator = TraceContextTextMapPropagator()
    _tracer_provider = tracer_provider
    _tracer = trace.get_tracer(
        INSTRUMENTATION_NAME, Reflex.VERSION, tracer_provider=tracer_provider
    )
    _create_instruments(
        metrics.get_meter(
            INSTRUMENTATION_NAME, Reflex.VERSION, meter_provider=meter_provider
        )
    )
    asgi_middleware = asgi_middleware_factory
    enabled = True


def disable() -> None:
    """Turn the trace points off and reset the metric instruments.

    The tracer, the propagator and the API modules stay bound: the trace
    points only run while enabled, and :func:`enable` rebinds them.
    """
    global \
        enabled, \
        asgi_middleware, \
        _event_duration, \
        _state_acquire_duration, \
        _message_size, \
        _ws_connections
    enabled = False
    asgi_middleware = None
    _event_duration = _state_acquire_duration = _NOOP_INSTRUMENT
    _message_size = _ws_connections = _NOOP_INSTRUMENT


def flush(timeout_millis: int = 5000) -> None:
    """Flush spans already ended by the current process, and the log records it wrote.

    Multiprocessing children exit with ``os._exit``. Before Python 3.13 that
    skips ``atexit`` entirely, and since 3.13 it only runs hooks registered
    after the fork, so the SDK's shutdown flush is skipped for any provider
    created before the worker started. The ``reflex`` logger's handlers are
    flushed too: reflex-otel's log bridge flushes its logger provider, whose
    batch processor would otherwise drop what it still holds.

    Args:
        timeout_millis: Maximum time to wait for exporters to flush.
    """
    if not enabled:
        return
    provider = _tracer_provider or trace.get_tracer_provider()
    force_flush = getattr(provider, "force_flush", None)
    if force_flush and not force_flush(timeout_millis=timeout_millis):
        logger.debug("OpenTelemetry span flush timed out after %d ms", timeout_millis)
    for handler in logging.getLogger("reflex").handlers:
        try:
            force_flush = getattr(handler, "force_flush", None)
            if force_flush is not None:
                force_flush(timeout_millis=timeout_millis)
            else:
                handler.flush()
        except Exception:
            logger.debug("Flushing log handler %r failed", handler, exc_info=True)


def capture_context() -> Context | None:
    """Snapshot the current OpenTelemetry context for a forked event context.

    Returns:
        The current context when tracing is enabled, otherwise None.
    """
    if not enabled:
        return None
    return context_api.get_current()


def trace_fields() -> dict[str, str] | None:
    """W3C ids of the current span, for correlating a log record with its trace.

    Returns:
        ``trace_id`` (32 hex digits), ``span_id`` (16 hex digits) and
        ``trace_flags`` (the W3C flags byte as 2 hex digits, whose lowest bit is
        set when the span is sampled) of the current span, or None when tracing
        is off or no valid span is current.
    """
    if not enabled:
        return None
    span_context = trace.get_current_span().get_span_context()
    if not span_context.is_valid:
        return None
    return {
        "trace_id": trace.format_trace_id(span_context.trace_id),
        "span_id": trace.format_span_id(span_context.span_id),
        "trace_flags": f"{span_context.trace_flags:02x}",
    }


def attach_context(context: Context | None) -> None:
    """Make a captured context current for the rest of the running task.

    Args:
        context: The context to attach; None is ignored.
    """
    if context is not None:
        context_api.attach(context)


class _AttachedContext:
    """Attach a context on enter and detach it on exit."""

    __slots__ = ("_context", "_token")

    def __init__(self, context: Context):
        """Store the context to attach.

        Args:
            context: The context to make current.
        """
        self._context = context

    def __enter__(self) -> None:
        """Attach the context."""
        self._token = context_api.attach(self._context)

    def __exit__(self, *exc_info: object) -> None:
        """Detach the context.

        Args:
            *exc_info: Ignored exception details.
        """
        context_api.detach(self._token)


def remote_context(carrier: Mapping[str, Any]) -> _AttachedContext:
    """Make the trace context carried by a frontend event the current context.

    Only call when ``enabled``. Events that carry no usable ``traceparent``
    start a new trace: the websocket connection span (if any) is deliberately
    not used as their parent. Only string ``traceparent``/``tracestate``
    fields are read; anything else a client sends is ignored, so this never
    raises on hostile input.

    Args:
        carrier: The raw event fields received from the frontend.

    Returns:
        A context manager to run the enqueue under.
    """
    fields: dict[str, str] = {}
    for key in (TRACEPARENT_FIELD, TRACESTATE_FIELD):
        if isinstance(value := carrier.get(key), str):
            fields[key] = value
    return _AttachedContext(
        _remote_propagator.extract(fields, context=context_api.Context())
    )


def _session_id(token: str) -> str:
    """Pseudonymous session id for a client token.

    The token authorizes access to the session's state, so it must not leave
    the process in telemetry; a truncated digest still correlates one
    session's spans.

    Args:
        token: The client token.

    Returns:
        The first 16 hex digits of the token's SHA-256.
    """
    return hashlib.sha256(token.encode()).hexdigest()[:16]


def _code_function_name(fn: Callable[..., Any], fallback: str) -> str:
    """Fully qualified name of a handler, per the ``code.*`` semantic conventions.

    Args:
        fn: The handler function.
        fallback: Value to use when the function has no qualified name.

    Returns:
        ``module.qualname``, or the fallback.
    """
    qualname = getattr(fn, "__qualname__", None)
    if qualname is None:
        return fallback
    module = getattr(fn, "__module__", None)
    return f"{module}.{qualname}" if module else qualname


def span(
    name: str, attributes: Mapping[str, Any] | None = None
) -> AbstractContextManager[trace.Span | None]:
    """Open an internal span, or do nothing when tracing is off.

    Used for coarse framework phases such as the compile stages; ``name``
    must be a static, low-cardinality identifier such as ``reflex.compile.pages``.

    Args:
        name: The span name.
        attributes: Attributes to set on the span.

    Returns:
        A context manager yielding the span (or None when tracing is off).
    """
    if not enabled:
        return nullcontext()
    return _tracer.start_as_current_span(name, attributes=attributes)


def compile_span(
    trigger: str | None, dry_run: bool
) -> AbstractContextManager[trace.Span | None]:
    """Open the span covering one app compile.

    Args:
        trigger: What initiated the compile, when known.
        dry_run: Whether the compile writes nothing to disk.

    Returns:
        A context manager yielding the span (or None when tracing is off).
    """
    if not enabled:
        return nullcontext()
    attributes: dict[str, Any] = {ATTR_COMPILE_DRY_RUN: dry_run}
    if trigger is not None:
        attributes[ATTR_COMPILE_TRIGGER] = trigger
    return _tracer.start_as_current_span(COMPILE_SPAN_NAME, attributes=attributes)


@contextmanager
def event_span(
    event: Event, ctx: EventContext, registered_handler: RegisteredEventHandler
) -> Generator[trace.Span, None, None]:
    """Open the span for one event handler execution and record its duration.

    Chained events are INTERNAL children of the span that enqueued them;
    events that arrive from the frontend are CONSUMER spans (a new trace, or
    a child of the browser's PRODUCER span): the browser fires an event over
    the socket and does not wait for it, which is messaging, not RPC.

    Args:
        event: The event being processed.
        ctx: The event context for this execution.
        registered_handler: The handler resolved for the event.

    Yields:
        The active span.
    """
    handler = registered_handler.handler
    metric_attributes = {
        ATTR_EVENT_NAME: event.name,
        ATTR_EVENT_BACKGROUND: handler.is_background,
    }
    attributes: dict[str, Any] = {
        **metric_attributes,
        ATTR_EVENT_TXID: ctx.txid,
        ATTR_SESSION_ID: _session_id(ctx.token),
        ATTR_CODE_FUNCTION_NAME: _code_function_name(handler.fn, event.name),
    }
    # An event whose parent span is local (a chained event) is an internal
    # step of that request; anything else is a new inbound message.
    parent = trace.get_current_span(ctx.otel_context).get_span_context()
    if parent.is_valid and not parent.is_remote:
        kind = trace.SpanKind.INTERNAL
        # Only a chained event has a parent event. A top-level event is forked
        # from the processor's root context, which belongs to no event.
        if ctx.parent_txid:
            attributes[ATTR_EVENT_PARENT_TXID] = ctx.parent_txid
    else:
        kind = trace.SpanKind.CONSUMER
    with _tracer.start_as_current_span(
        event.name, context=ctx.otel_context, kind=kind, attributes=attributes
    ) as span:
        # From here on the event context describes this event's execution:
        # anything chained from it, including the events the backend exception
        # handler returns after a failure, parents under this span. The
        # context is frozen; this is the one place that extends it.
        object.__setattr__(
            ctx, "otel_context", trace.set_span_in_context(span, ctx.otel_context)
        )
        # Record while the span is still current: exporter latency stays out
        # of the sample and exemplars keep the trace/span IDs.
        start = perf_counter()
        try:
            yield span
        except Exception as ex:
            metric_attributes[ATTR_ERROR_TYPE] = type(ex).__qualname__
            raise
        finally:
            _event_duration.record(perf_counter() - start, metric_attributes)


def record_state_acquired(start: float, event: Event) -> None:
    """Record how long an event waited for its session state.

    Args:
        start: ``perf_counter()`` value taken before the state was requested.
        event: The event that acquired the state.
    """
    _state_acquire_duration.record(
        perf_counter() - start, {ATTR_EVENT_NAME: event.name}
    )


def record_message_size(size: int, direction: str) -> None:
    """Record the serialized size of one socket message.

    Args:
        size: The message size in bytes.
        direction: ``"transmit"`` for server-to-client, ``"receive"`` otherwise.
    """
    _message_size.record(size, {ATTR_NETWORK_IO_DIRECTION: direction})


def record_connection(delta: int) -> None:
    """Adjust the open socket connection count.

    Args:
        delta: ``1`` on connect, ``-1`` on disconnect.
    """
    _ws_connections.add(delta)


__all__ = [
    "ATTR_CODE_FUNCTION_NAME",
    "ATTR_ERROR_TYPE",
    "ATTR_EVENT_BACKGROUND",
    "ATTR_EVENT_NAME",
    "ATTR_EVENT_PARENT_TXID",
    "ATTR_EVENT_TXID",
    "ATTR_NETWORK_IO_DIRECTION",
    "ATTR_SESSION_ID",
    "INSTRUMENTATION_NAME",
    "METRIC_EVENT_DURATION",
    "METRIC_STATE_ACQUIRE_DURATION",
    "METRIC_WEBSOCKET_CONNECTIONS",
    "METRIC_WEBSOCKET_MESSAGE_SIZE",
    "TRACEPARENT_FIELD",
    "TRACESTATE_FIELD",
    "ASGIApp",
    "asgi_middleware",
    "attach_context",
    "capture_context",
    "disable",
    "enable",
    "enabled",
    "event_span",
    "record_connection",
    "record_message_size",
    "record_state_acquired",
    "remote_context",
    "trace_fields",
]
