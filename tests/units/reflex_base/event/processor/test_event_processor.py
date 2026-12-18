"""Tests for EventProcessor lifecycle, task management, and error handling."""

import asyncio
import contextlib
import dataclasses
import logging
import re
import sys
import threading
import time
import traceback
from collections.abc import AsyncIterator, Generator, Mapping
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from opentelemetry.trace import SpanKind
from pytest_mock import MockerFixture
from reflex_base import constants, otel
from reflex_base.event.context import EventContext
from reflex_base.event.processor import event_processor as processor_module
from reflex_base.event.processor.browser_calls import ClientToken, RequestId
from reflex_base.event.processor.event_processor import (
    EventProcessor,
    QueueShutDown,
    _stream_queue_until_done,
)
from reflex_base.event.processor.future import EventFuture
from reflex_base.registry import RegistrationContext
from reflex_base.session import SessionToken
from reflex_base.utils.exceptions import BrowserDisconnectedError

from reflex.event import Event, EventHandler, EventSpec
from tests.units.conftest import active_tracer
from tests.units.reflex_base.event.processor.test_browser_calls import grace_expired

# Module-level log so event handlers can record what happened.
_CALL_LOG: list[dict[str, Any]] = []


async def _noop_handler():
    """A handler that does nothing."""


async def _slow_handler(delay: float = 0.5):
    """A handler that sleeps for *delay* seconds.

    Args:
        delay: How long to sleep in seconds.
    """
    await asyncio.sleep(delay)


# Set once the blocking monitor warns. The blocking handlers hold the loop until
# then, at most _MAX_BLOCK_SECONDS, so a slow runner cannot unblock it first.
_BLOCKING_REPORTED = threading.Event()
_MAX_BLOCK_SECONDS = 5


def _blocking_sync_handler():
    """Block the event loop in sleeps until the detector reports it."""
    deadline = time.monotonic() + _MAX_BLOCK_SECONDS
    while not _BLOCKING_REPORTED.is_set() and time.monotonic() < deadline:
        time.sleep(0.01)


def _blocking_stdlib_handler():
    """Block the event loop inside a stdlib call until the detector reports it."""
    _BLOCKING_REPORTED.wait(_MAX_BLOCK_SECONDS)


async def _error_handler():  # noqa: RUF029
    """A handler that always raises."""
    raise RuntimeError("boom")  # noqa: EM101


async def _recovery_handler():
    """Log recovery and emit a delta, as an event chained after a failure."""
    _CALL_LOG.append({"value": "recovered"})
    await EventContext.get().emit_delta({"state": {"recovered": True}})


async def _logging_handler(value: str = "default"):  # noqa: RUF029
    """A handler that records its invocation.

    Args:
        value: The value to log.
    """
    _CALL_LOG.append({"value": value})


async def _chaining_handler():
    """A handler that enqueues a logging event via the current EventContext."""
    ctx = EventContext.get()
    await ctx.enqueue(
        Event.from_event_type(logging_event("chained"))[0],
    )


async def _delta_handler():
    """A handler that emits a single delta."""
    ctx = EventContext.get()
    await ctx.emit_delta({"state": {"x": 1}})


async def _multi_delta_handler():
    """A handler that emits multiple deltas with a small pause between them."""
    ctx = EventContext.get()
    for i in range(3):
        await ctx.emit_delta({"state": {"i": i}})
        await asyncio.sleep(0.01)


async def _rapid_multi_delta_handler():
    """A handler that emits multiple deltas back-to-back with no intervening awaits.

    This is the pattern an ``@rx.event`` async-generator handler produces when
    it yields once early (emitting an intermediate state delta) and then runs
    to completion synchronously before the framework emits the final state
    delta on its behalf — exactly what ``rx.upload``-driven handlers do.
    """
    ctx = EventContext.get()
    for i in range(2):
        await ctx.emit_delta({"state": {"i": i}})


async def _delta_then_chain_handler():
    """A handler that emits a delta, then chains an event that emits another."""
    ctx = EventContext.get()
    await ctx.emit_delta({"state": {"x": 0}})
    await ctx.enqueue(Event.from_event_type(delta_event())[0])


async def _other_token_delta_handler():
    """A handler that emits a delta for another token, then one for its own."""
    ctx = EventContext.get()
    other_ctx = dataclasses.replace(ctx, token="other_token")
    await other_ctx.emit_delta({"state": {"other": 1}})
    await ctx.emit_delta({"state": {"own": 1}})


async def _slow_logging_handler(value: str = "default"):
    """A slow logging handler that pauses before recording.

    Args:
        value: The value to log.
    """
    await asyncio.sleep(0.05)
    _CALL_LOG.append({"value": value})


async def _multi_chaining_handler():
    """A handler that enqueues three slow logging events in sequence."""
    ctx = EventContext.get()
    for label in ("first", "second", "third"):
        await ctx.enqueue(
            Event.from_event_type(slow_logging_event(label))[0],
        )


async def _background_then_normal_handler():
    """A handler that enqueues a background event followed by a normal slow event."""
    ctx = EventContext.get()
    await ctx.enqueue(Event.from_event_type(background_slow_logging_event("bg"))[0])
    await ctx.enqueue(Event.from_event_type(slow_logging_event("normal"))[0])


async def _error_then_logging_handler():
    """A handler that enqueues an error event followed by a logging event."""
    ctx = EventContext.get()
    await ctx.enqueue(Event.from_event_type(error_event())[0])
    await ctx.enqueue(Event.from_event_type(logging_event("after_chain_error"))[0])


async def _background_slow_logging_handler(value: str = "default"):
    """A background version of the slow logging handler.

    Args:
        value: The value to log.
    """
    await asyncio.sleep(0.05)
    _CALL_LOG.append({"value": value})


_background_slow_logging_handler._reflex_background_task = True  # type: ignore[attr-defined]

# Gates for coordinating supersede tests; tests create loop-local events here.
_GATES: dict[str, asyncio.Event] = {}


async def _gated_logging_handler(value: str = "default"):
    """Wait for the gate named ``value`` (if any), then log.

    Args:
        value: The value to log; also names the gate to wait for.
    """
    gate = _GATES.get(value)
    if gate is not None:
        await gate.wait()
    _CALL_LOG.append({"value": value})


async def _gated_error_handler(value: str = "default"):
    """Wait for the gate named ``value``, then raise.

    Args:
        value: The name of the gate to wait for.

    Raises:
        RuntimeError: Always, once the gate opens.
    """
    await _GATES[value].wait()
    raise RuntimeError(value)


async def _gated_delta_handler(value: str = "default"):
    """Emit a delta, wait for the gate named ``value``, then emit another.

    Args:
        value: The key of the emitted deltas; also names the gate to wait for.
    """
    ctx = EventContext.get()
    await ctx.emit_delta({"state": {value: "started"}})
    await _GATES[value].wait()
    await ctx.emit_delta({"state": {value: "finished"}})


async def _cancellable_load_handler(value: str = "default"):
    """Log ``value``; if a gate named ``value`` exists, signal it and block.

    Args:
        value: The value to log; also names the gate to signal.
    """
    gate = _GATES.get(value)
    if gate is not None:
        gate.set()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            _CALL_LOG.append({"value": f"{value}_cancelled"})
            raise
    _CALL_LOG.append({"value": value})


async def _resurrecting_load_handler(value: str = "default"):
    """Signal the gate named ``value``, block, and chain an event when cancelled.

    Args:
        value: The value naming the gate to signal.
    """
    gate = _GATES.get(value)
    if gate is not None:
        gate.set()
    try:
        await asyncio.sleep(10)
    except asyncio.CancelledError:
        ctx = EventContext.get()
        await ctx.enqueue(Event.from_event_type(logging_event("resurrected"))[0])
        raise


async def _superseding_root_handler(value: str = "default", child: str = "load"):
    """A superseding handler that chains a load event, like on_load_internal.

    Args:
        value: Label forwarded to the chained load event.
        child: Which child handler to chain ("load" or "resurrect").
    """
    ctx = EventContext.get()
    child_event = (
        resurrecting_load_event if child == "resurrect" else cancellable_load_event
    )
    await ctx.enqueue(Event.from_event_type(child_event(value))[0])


_superseding_root_handler._reflex_supersedes = True  # type: ignore[attr-defined]


async def _polling_handler(tick: int = 0, ticks: int = 0):
    """Re-chain itself ``ticks`` times, then signal the ``poll`` gate and block.

    Each tick is a child of the previous one, so the chain grows one level
    deeper per tick like a self-chaining polling handler.

    Args:
        tick: The current tick number.
        ticks: How many ticks to run before blocking.
    """
    if tick < ticks:
        ctx = EventContext.get()
        await ctx.enqueue(Event.from_event_type(polling_event(tick + 1, ticks))[0])
        return
    _GATES["poll"].set()
    await asyncio.sleep(10)


async def _superseding_poll_root_handler(ticks: int = 0):
    """A superseding root that chains a polling loop, like on_load -> poll.

    Args:
        ticks: How many ticks the polling loop runs before blocking.
    """
    ctx = EventContext.get()
    await ctx.enqueue(Event.from_event_type(polling_event(0, ticks))[0])


_superseding_poll_root_handler._reflex_supersedes = True  # type: ignore[attr-defined]


async def _shared_refresh_handler(value: str = "default"):
    """A superseding background worker shared by several parents.

    If a gate named ``value`` exists, signal it and block until cancelled,
    logging the cancellation; otherwise log completion immediately.

    Args:
        value: The value to log; also names the gate to signal.
    """
    gate = _GATES.get(value)
    if gate is not None:
        gate.set()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            _CALL_LOG.append({"value": f"{value}_cancelled"})
            raise
    else:
        await asyncio.sleep(0)
    _CALL_LOG.append({"value": value})


_shared_refresh_handler._reflex_background_task = True  # type: ignore[attr-defined]
_shared_refresh_handler._reflex_supersedes = True  # type: ignore[attr-defined]


async def _refresh_spawner_handler(value: str = "default", gated: bool = False):
    """Chain the shared refresh handler, optionally waiting on a gate first.

    Args:
        value: Label forwarded to the shared refresh handler.
        gated: If True, wait for the gate named ``<value>_go`` before chaining.
    """
    if gated:
        await _GATES[f"{value}_go"].wait()
    ctx = EventContext.get()
    await ctx.enqueue(Event.from_event_type(shared_refresh_event(value))[0])


_refresh_spawner_handler._reflex_background_task = True  # type: ignore[attr-defined]


async def _refresh_fanout_handler():
    """Chain the shared superseding refresh handler twice from one parent."""
    ctx = EventContext.get()
    await ctx.enqueue(Event.from_event_type(shared_refresh_event("fan_x"))[0])
    await ctx.enqueue(Event.from_event_type(shared_refresh_event("fan_y"))[0])


async def _lingering_refresh_handler(value: str = "default", chain: bool = False):
    """A superseding handler that either chains a slow child or gate-blocks.

    Args:
        value: The value to log; also names the gate to signal.
        chain: If True, chain a slow child so this invocation's future
            outlives its handler in the tracked futures.
    """
    if chain:
        ctx = EventContext.get()
        await ctx.enqueue(Event.from_event_type(slow_event(0.5))[0])
        return
    gate = _GATES.get(value)
    if gate is not None:
        gate.set()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            _CALL_LOG.append({"value": f"{value}_cancelled"})
            raise
    _CALL_LOG.append({"value": value})


_lingering_refresh_handler._reflex_background_task = True  # type: ignore[attr-defined]
_lingering_refresh_handler._reflex_supersedes = True  # type: ignore[attr-defined]


async def _counting_superseding_handler(tick: int = 0, limit: int = 3):
    """Re-chain itself until ``limit`` ticks, then log the final tick.

    Args:
        tick: The current tick number.
        limit: How many ticks to run before logging.
    """
    if tick < limit:
        ctx = EventContext.get()
        await ctx.enqueue(
            Event.from_event_type(counting_superseding_event(tick + 1, limit))[0]
        )
        return
    _CALL_LOG.append({"value": f"tick_{tick}"})


_counting_superseding_handler._reflex_supersedes = True  # type: ignore[attr-defined]


noop_event = EventHandler(fn=_noop_handler)
slow_event = EventHandler(fn=_slow_handler)
blocking_sync_event = EventHandler(fn=_blocking_sync_handler)
blocking_stdlib_event = EventHandler(fn=_blocking_stdlib_handler)
error_event = EventHandler(fn=_error_handler)
recovery_event = EventHandler(fn=_recovery_handler)
logging_event = EventHandler(fn=_logging_handler)
chaining_event = EventHandler(fn=_chaining_handler)
delta_event = EventHandler(fn=_delta_handler)
multi_delta_event = EventHandler(fn=_multi_delta_handler)
rapid_multi_delta_event = EventHandler(fn=_rapid_multi_delta_handler)
delta_then_chain_event = EventHandler(fn=_delta_then_chain_handler)
other_token_delta_event = EventHandler(fn=_other_token_delta_handler)
slow_logging_event = EventHandler(fn=_slow_logging_handler)
multi_chaining_event = EventHandler(fn=_multi_chaining_handler)
background_slow_logging_event = EventHandler(fn=_background_slow_logging_handler)
background_then_normal_event = EventHandler(fn=_background_then_normal_handler)
error_then_logging_event = EventHandler(fn=_error_then_logging_handler)
gated_logging_event = EventHandler(fn=_gated_logging_handler)
gated_error_event = EventHandler(fn=_gated_error_handler)
gated_delta_event = EventHandler(fn=_gated_delta_handler)
cancellable_load_event = EventHandler(fn=_cancellable_load_handler)
resurrecting_load_event = EventHandler(fn=_resurrecting_load_handler)
superseding_root_event = EventHandler(fn=_superseding_root_handler)
shared_refresh_event = EventHandler(fn=_shared_refresh_handler)
refresh_spawner_event = EventHandler(fn=_refresh_spawner_handler)
refresh_fanout_event = EventHandler(fn=_refresh_fanout_handler)
lingering_refresh_event = EventHandler(fn=_lingering_refresh_handler)
counting_superseding_event = EventHandler(fn=_counting_superseding_handler)
polling_event = EventHandler(fn=_polling_handler)
superseding_poll_root_event = EventHandler(fn=_superseding_poll_root_handler)


@pytest.fixture(autouse=True)
def _register_handlers(forked_registration_context: RegistrationContext):
    """Register all test event handlers and clear the call log.

    Args:
        forked_registration_context: Isolated registration context for the test.
    """
    _CALL_LOG.clear()
    _GATES.clear()
    for handler in (
        noop_event,
        slow_event,
        blocking_sync_event,
        blocking_stdlib_event,
        error_event,
        recovery_event,
        logging_event,
        chaining_event,
        delta_event,
        multi_delta_event,
        rapid_multi_delta_event,
        delta_then_chain_event,
        other_token_delta_event,
        slow_logging_event,
        multi_chaining_event,
        background_slow_logging_event,
        background_then_normal_event,
        error_then_logging_event,
        gated_logging_event,
        gated_error_event,
        gated_delta_event,
        cancellable_load_event,
        resurrecting_load_event,
        superseding_root_event,
        shared_refresh_event,
        refresh_spawner_event,
        refresh_fanout_event,
        lingering_refresh_event,
        counting_superseding_event,
        polling_event,
        superseding_poll_root_event,
    ):
        RegistrationContext.register_event_handler(handler)


@pytest.fixture
def processor() -> EventProcessor:
    """A bare EventProcessor with no backend_exception_handler.

    Returns:
        A fresh EventProcessor instance.
    """
    return EventProcessor(graceful_shutdown_timeout=2)


class _RecoveringProcessor(EventProcessor):
    """A processor whose backend exception handler chains a recovery event."""

    async def _handle_backend_exception(
        self, ex: Exception, ev_ctx: EventContext | None = None
    ) -> None:
        """Chain the recovery event from the failed event's context.

        Args:
            ex: The exception that was raised.
            ev_ctx: The failed event's context.
        """
        if ev_ctx is not None:
            EventContext.set(ev_ctx)
        await EventContext.get().enqueue(Event.from_event_type(recovery_event())[0])


def _record_root_deltas(ep: EventProcessor) -> list[tuple[str, Mapping[str, Any]]]:
    """Configure ``ep`` so the deltas its root context emits are recorded.

    Args:
        ep: The unconfigured event processor.

    Returns:
        The ``(token, delta)`` pairs emitted the usual way, in order.
    """
    emitted: list[tuple[str, Mapping[str, Any]]] = []

    async def _emit(token: str, delta: Mapping[str, Any]) -> None:  # noqa: RUF029
        emitted.append((token, delta))

    ep.configure()
    assert ep._root_context is not None
    ep._set_root_context(dataclasses.replace(ep._root_context, emit_delta_impl=_emit))
    return emitted


def test_configure_once(processor: EventProcessor):
    """Calling configure() twice raises RuntimeError.

    Args:
        processor: The event processor fixture.
    """
    processor.configure()
    with pytest.raises(RuntimeError, match="already configured"):
        processor.configure()


async def test_start_before_configure(processor: EventProcessor):
    """Starting before configure raises RuntimeError.

    Args:
        processor: The event processor fixture.
    """
    with pytest.raises(RuntimeError, match="not configured"):
        await processor.start()


async def test_start_twice(processor: EventProcessor):
    """Starting a second time raises RuntimeError.

    Args:
        processor: The event processor fixture.
    """
    processor.configure()
    await processor.start()
    try:
        with pytest.raises(RuntimeError, match="already started"):
            await processor.start()
    finally:
        await processor.stop()


async def test_start_attaches_the_root_context_as_system(processor: EventProcessor):
    """start() attaches the copy of the root context that runs as SessionToken.SYSTEM.

    configure() builds the copy, so every start attaches the same one, and a
    root context set after configure() gets a copy of its own.

    Args:
        processor: The event processor fixture.
    """

    def fields_of(ctx: EventContext) -> dict[str, Any]:
        """Collect the fields that a context is constructed with.

        Args:
            ctx: The event context.

        Returns:
            The value of each constructor field, by name.
        """
        return {f.name: getattr(ctx, f.name) for f in dataclasses.fields(ctx) if f.init}

    processor.configure()
    root = processor._root_context
    system_root = processor._system_root_context
    assert root is not None
    assert system_root is not None
    assert root.session_token is None
    assert fields_of(system_root) == {
        **fields_of(root),
        "session_token": SessionToken.SYSTEM,
    }
    for _ in range(2):
        async with processor:
            assert EventContext.get() is system_root

    other = dataclasses.replace(root, emit_delta_impl=None)
    processor._set_root_context(other)
    async with processor:
        assert processor._root_context is other
        assert fields_of(EventContext.get()) == {
            **fields_of(other),
            "session_token": SessionToken.SYSTEM,
        }


async def test_blocking_monitor_starts_only_in_development(
    processor: EventProcessor, monkeypatch: pytest.MonkeyPatch
):
    """Enable the loop monitor in dev and leave it off in production."""
    processor.event_loop_blocking_threshold = 0.05
    processor.configure()

    monkeypatch.setenv("REFLEX_ENV_MODE", constants.Env.PROD.value)
    await processor.start()
    assert processor._blocking_monitor is None
    await processor.stop()

    monkeypatch.setenv("REFLEX_ENV_MODE", constants.Env.DEV.value)
    dev_processor = EventProcessor(event_loop_blocking_threshold=0.05)
    dev_processor.configure()
    await dev_processor.start()
    assert dev_processor._blocking_monitor is not None
    await dev_processor.stop()
    assert dev_processor._blocking_monitor is None

    disabled_processor = EventProcessor(event_loop_blocking_threshold=0)
    disabled_processor.configure()
    await disabled_processor.start()
    assert disabled_processor._blocking_monitor is None
    await disabled_processor.stop()


async def test_stop_idempotent(processor: EventProcessor):
    """Stopping an already-stopped processor does not error.

    Args:
        processor: The event processor fixture.
    """
    processor.configure()
    await processor.start()
    await processor.stop()
    await processor.stop()


@pytest.mark.skipif(
    not hasattr(asyncio, "QueueShutDown"),
    reason="asyncio.Queue.shutdown() requires Python 3.13+",
)
async def test_native_queue_shutdown_is_suppressed(
    processor: EventProcessor, mocker: MockerFixture
):
    """Native queue shutdown exceptions do not surface as processor errors.

    Args:
        processor: The event processor fixture.
        mocker: The pytest mock fixture.
    """
    send_error = mocker.patch("reflex.utils.telemetry.send_error")
    console_error = mocker.patch("reflex.utils.console.error")
    queue: asyncio.Queue = asyncio.Queue()
    queue.shutdown()

    processor._queue = queue
    await processor._process_queue()

    processor._queue = None
    processor._queue_task = asyncio.create_task(queue.get())
    await asyncio.sleep(0)
    await processor.stop()

    send_error.assert_not_called()
    console_error.assert_not_called()


async def test_async_context_manager(processor: EventProcessor):
    """Entering/exiting via ``async with`` starts and stops the processor.

    Args:
        processor: The event processor fixture.
    """
    processor.configure()
    async with processor as ep:
        assert ep._queue is not None
    assert ep._queue is None
    assert ep._queue_task is None


async def test_enqueue_after_stop_raises(processor: EventProcessor):
    """Enqueueing after stop raises because the queue is gone.

    Args:
        processor: The event processor fixture.
    """
    processor.configure()
    async with processor:
        pass
    with pytest.raises(QueueShutDown, match="not running"):
        await processor.enqueue("tok", Event.from_event_type(noop_event())[0])


async def test_enqueue_before_start_raises(processor: EventProcessor):
    """Enqueueing before start raises because the queue doesn't exist.

    Args:
        processor: The event processor fixture.
    """
    processor.configure()
    with pytest.raises(QueueShutDown, match="not running"):
        await processor.enqueue("tok", Event.from_event_type(noop_event())[0])


async def test_events_are_processed(
    mock_event_processor: EventProcessor,
    emitted_deltas: list,
    token: str,
):
    """Events enqueued are actually processed.

    Args:
        mock_event_processor: The event processor with mock root context.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
    """
    async with mock_event_processor as ep:
        await ep.enqueue(token, Event.from_event_type(logging_event("hello"))[0])
    assert _CALL_LOG == [{"value": "hello"}]


@pytest.fixture
def blocking_caplog(
    caplog: pytest.LogCaptureFixture,
) -> Generator[pytest.LogCaptureFixture, None, None]:
    """Capture the blocking monitor's warnings and release the blocking handlers at the first.

    Yields:
        The log capture fixture.
    """
    caplog.set_level(logging.WARNING, logger="reflex_base.event.processor.blocking")

    class _ReleaseOnWarning(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            """Release the blocking handlers.

            Args:
                record: The log record.
            """
            _BLOCKING_REPORTED.set()

    _BLOCKING_REPORTED.clear()
    handler = _ReleaseOnWarning(level=logging.WARNING)
    blocking_logger = logging.getLogger("reflex_base.event.processor.blocking")
    blocking_logger.addHandler(handler)
    try:
        yield caplog
    finally:
        blocking_logger.removeHandler(handler)


async def test_processor_reports_blocking_sync_handler(
    mock_event_processor: EventProcessor,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
    blocking_caplog: pytest.LogCaptureFixture,
):
    """Report blocking handlers executed through the event queue."""
    monkeypatch.setenv("REFLEX_ENV_MODE", constants.Env.DEV.value)
    mock_event_processor.event_loop_blocking_threshold = 0.04

    async with mock_event_processor as ep:
        await ep.enqueue(
            token,
            Event.from_event_type(blocking_sync_event())[0],
            session_token=SessionToken.SYSTEM,
        )

    # The probe that times the block lands up to a polling gap into it, so only
    # the report of a total is checked here; test_blocking checks its length
    # with a handler that blocks once a probe is queued.
    messages = [
        re.sub(
            r"(?<=line )\d+|(?<=\.py:)\d+|(?<=for )\d+\.\d+s", "N", record.getMessage()
        )
        for record in blocking_caplog.records
    ]
    subject = "Event handler _blocking_sync_handler"
    # The stack of the event task ends at the blocking line, without loop frames.
    assert messages == [
        (
            f"{subject} is blocking the event loop at "
            f"{Path(__file__).relative_to(Path.cwd())}:N in _blocking_sync_handler "
            "(threshold: 0.040s), including state updates such as computed vars. "
            "Move blocking I/O to a thread pool or use a non-blocking async API.\n"
            "Stack when the threshold was reached (most recent call last):\n"
            f'  File "{processor_module.__file__}", line N, in _process_event_queue_entry\n'
            "    return await run(entry=entry, registered_handler=registered_handler)\n"
            f'  File "{processor_module.__file__}", line N, in _execute_event\n'
            "    result = registered_handler.handler.fn(**event.payload)\n"
            f'  File "{__file__}", line N, in _blocking_sync_handler\n'
            "    time.sleep(0.01)"
        ),
        f"{subject} blocked the event loop for N in total.",
    ]


async def test_processor_reports_innermost_app_frame(
    mock_event_processor: EventProcessor,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
    blocking_caplog: pytest.LogCaptureFixture,
):
    """Name the app line that called the blocking library code."""
    monkeypatch.setenv("REFLEX_ENV_MODE", constants.Env.DEV.value)
    mock_event_processor.event_loop_blocking_threshold = 0.04

    async with mock_event_processor as ep:
        await ep.enqueue(token, Event.from_event_type(blocking_stdlib_event())[0])

    path = Path(
        "tests", "units", "reflex_base", "event", "processor", "test_event_processor.py"
    )
    assert f"is blocking the event loop at {path}:" in blocking_caplog.text
    assert "in _blocking_stdlib_handler (threshold" in blocking_caplog.text


async def test_processor_reports_blocking_after_handler_returns(
    mock_event_processor: EventProcessor,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
    blocking_caplog: pytest.LogCaptureFixture,
):
    """Attribute blocking in post-handler processing (e.g. computed vars) to the event."""
    execute_event = EventProcessor._execute_event

    async def _execute_event(self: EventProcessor, **kwargs):
        await execute_event(self, **kwargs)
        _blocking_sync_handler()

    monkeypatch.setenv("REFLEX_ENV_MODE", constants.Env.DEV.value)
    monkeypatch.setattr(EventProcessor, "_execute_event", _execute_event)
    mock_event_processor.event_loop_blocking_threshold = 0.04

    async with mock_event_processor as ep:
        await ep.enqueue(
            token,
            Event.from_event_type(noop_event())[0],
            session_token=SessionToken.SYSTEM,
        )

    messages = [
        re.sub(
            r"(?<=line )\d+|(?<=\.py:)\d+|(?<=for )\d+\.\d+s", "N", record.getMessage()
        )
        for record in blocking_caplog.records
    ]
    subject = "Event handler _noop_handler"
    assert messages == [
        (
            f"{subject} is blocking the event loop at "
            f"{Path(__file__).relative_to(Path.cwd())}:N in _blocking_sync_handler "
            "(threshold: 0.040s), including state updates such as computed vars. "
            "Move blocking I/O to a thread pool or use a non-blocking async API.\n"
            "Stack when the threshold was reached (most recent call last):\n"
            f'  File "{processor_module.__file__}", line N, in _process_event_queue_entry\n'
            "    return await run(entry=entry, registered_handler=registered_handler)\n"
            f'  File "{__file__}", line N, in _execute_event\n'
            "    _blocking_sync_handler()\n"
            f'  File "{__file__}", line N, in _blocking_sync_handler\n'
            "    time.sleep(0.01)"
        ),
        f"{subject} blocked the event loop for N in total.",
    ]


async def test_enqueue_returns_future(
    mock_event_processor: EventProcessor,
    token: str,
):
    """enqueue() returns a Future that resolves when the task finishes.

    Args:
        mock_event_processor: The event processor with mock root context.
        token: The client token.
    """
    async with mock_event_processor as ep:
        future = await ep.enqueue(token, Event.from_event_type(noop_event())[0])
        assert isinstance(future, asyncio.Future)
    assert future.done()


async def test_tasks_cleared_after_stop(
    mock_event_processor: EventProcessor,
    token: str,
):
    """After stop(), the internal _tasks dict is empty.

    Args:
        mock_event_processor: The event processor with mock root context.
        token: The client token.
    """
    async with mock_event_processor as ep:
        await ep.enqueue(token, Event.from_event_type(noop_event())[0])
    assert ep._tasks == {}


async def test_futures_cleared_after_stop(
    mock_event_processor: EventProcessor,
    token: str,
):
    """After stop(), the internal _futures dict is empty.

    Args:
        mock_event_processor: The event processor with mock root context.
        token: The client token.
    """
    async with mock_event_processor as ep:
        await ep.enqueue(token, Event.from_event_type(noop_event())[0])
    assert ep._futures == {}


async def test_slow_tasks_cancelled_on_stop(processor: EventProcessor):
    """Tasks that haven't finished by the graceful timeout are cancelled.

    Args:
        processor: The event processor fixture.
    """
    processor.graceful_shutdown_timeout = 0
    processor.configure()
    async with processor as ep:
        future = await ep.enqueue("tok", Event.from_event_type(slow_event(10.0))[0])
    assert future.cancelled()
    assert ep._tasks == {}


async def test_multiple_futures_cancelled_on_stop(processor: EventProcessor):
    """Unresolved futures are cancelled during stop.

    Args:
        processor: The event processor fixture.
    """
    processor.graceful_shutdown_timeout = 0
    processor.configure()
    async with processor as ep:
        f1 = await ep.enqueue("t1", Event.from_event_type(slow_event(10.0))[0])
        f2 = await ep.enqueue("t2", Event.from_event_type(slow_event(10.0))[0])
    for f in (f1, f2):
        assert f.done()
    assert ep._futures == {}


async def test_stop_drains_same_token_sequential_backlog(
    processor: EventProcessor,
    token: str,
):
    """Graceful stop drains queued same-token events within the shutdown budget.

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    processor.configure()
    async with processor as ep:
        futures = [
            await ep.enqueue(
                token, Event.from_event_type(slow_logging_event(str(i)))[0]
            )
            for i in range(10)
        ]

    assert [entry["value"] for entry in _CALL_LOG] == [str(i) for i in range(10)]
    assert all(future.done() and not future.cancelled() for future in futures)
    assert ep._tasks == {}
    assert ep._token_queues == {}
    assert ep._futures == {}


async def test_cancel_future_before_task_starts(
    mock_event_processor: EventProcessor,
    token: str,
):
    """Cancelling the future before the task starts skips processing.

    Args:
        mock_event_processor: The event processor with mock root context.
        token: The client token.
    """
    async with mock_event_processor as ep:
        future = await ep.enqueue(token, Event.from_event_type(slow_event(10.0))[0])
        future.cancel()
        await asyncio.sleep(0.05)
    assert ep._tasks == {}


@pytest.mark.parametrize(
    ("blocker", "release", "expected_log"),
    [
        (gated_logging_event, "open", [{"value": "blocker"}, {"value": "after"}]),
        (gated_error_event, "open", [{"value": "after"}]),
        (gated_logging_event, "cancel", [{"value": "after"}]),
    ],
    ids=["blocker_finishes", "blocker_raises", "blocker_cancelled"],
)
async def test_cancelled_sequential_backlog_does_not_stall_the_token(
    token: str,
    blocker: EventHandler,
    release: str,
    expected_log: list[dict[str, str]],
):
    """A long run of cancelled same-token events is skipped, and the token keeps going.

    The skip runs in the finished task's done callback, so it must not recurse
    per cancelled entry: a RecursionError there leaves the queue's head stuck
    and every later event for the token waiting behind it forever. Each way the
    blocking event can end goes through that callback.

    Args:
        token: The client token.
        blocker: The handler of the event the backlog queues behind.
        release: "open" to open the blocker's gate, "cancel" to cancel it.
        expected_log: The handler calls the processor must have logged.
    """
    _GATES["blocker"] = asyncio.Event()
    backlog = sys.getrecursionlimit() + 100
    ep = EventProcessor(
        backend_exception_handler=lambda ex: None, graceful_shutdown_timeout=2
    )
    ep.configure()
    async with ep:
        blocker_future = await ep.enqueue(
            token, Event.from_event_type(blocker("blocker"))[0]
        )
        cancelled = [
            await ep.enqueue(token, Event.from_event_type(logging_event(str(i)))[0])
            for i in range(backlog)
        ]
        await ep.join(timeout=5)
        for future in cancelled:
            future.cancel()
        if release == "open":
            _GATES["blocker"].set()
        else:
            blocker_future.cancel()

        after = await ep.enqueue(
            token, Event.from_event_type(logging_event("after"))[0]
        )
        await asyncio.wait_for(after, timeout=5)

    assert expected_log == _CALL_LOG
    assert ep._token_queues == {}


async def test_cancel_future_cancels_running_task(
    mock_event_processor: EventProcessor,
    token: str,
):
    """Cancelling the future cancels an already-running task.

    Args:
        mock_event_processor: The event processor with mock root context.
        token: The client token.
    """
    async with mock_event_processor as ep:
        future = await ep.enqueue(token, Event.from_event_type(slow_event(10.0))[0])
        await asyncio.sleep(0.05)
        future.cancel()
        await asyncio.sleep(0.05)
    assert ep._tasks == {}


async def test_exception_propagated_to_future(
    processor: EventProcessor,
    token: str,
):
    """An exception in the handler is set on the future.

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    processor.configure()
    async with processor as ep:
        future = await ep.enqueue(token, Event.from_event_type(error_event())[0])
    assert future.done()
    with pytest.raises(RuntimeError, match="boom"):
        future.result()


async def test_backend_exception_handler_called(token: str):
    """The backend_exception_handler receives the exception.

    Args:
        token: The client token.
    """
    caught: list[Exception] = []

    def _catch(ex: Exception) -> None:
        caught.append(ex)

    ep = EventProcessor(backend_exception_handler=_catch, graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        await ep.enqueue(token, Event.from_event_type(error_event())[0])
    assert len(caught) == 1
    assert isinstance(caught[0], RuntimeError)


async def test_backend_exception_handler_sees_handler_frames_when_future_awaited(
    token: str,
):
    """Awaiting the failed event's future does not strip the handler from the traceback.

    A caller awaiting the future (e.g. an upload stream) re-raises the exception
    before the exception handler task runs. CPython's C ``asyncio.Future`` gives
    that re-raise a traceback of the awaiting frames only, so without the
    restore the handler sees just this test's frame.

    Args:
        token: The client token.
    """
    seen: list[list[str]] = []

    def _catch(ex: Exception) -> None:
        seen.append([frame.name for frame in traceback.extract_tb(ex.__traceback__)])

    ep = EventProcessor(backend_exception_handler=_catch, graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        future = await ep.enqueue(token, Event.from_event_type(error_event())[0])
        with contextlib.suppress(RuntimeError):
            await future
        await asyncio.wait_for(ep.join(), timeout=1)
    (frames,) = seen
    assert "_error_handler" in frames


async def test_exception_handler_can_chain_recovery_events(token: str):
    """The backend exception handler task can enqueue recovery events.

    The failed future must not be retained in ``_futures`` during exception
    recovery, or the recovery event would find its done (non-cancelled) parent
    and ``add_child`` would raise instead of queuing the event.

    Args:
        token: The client token.
    """
    ep = _RecoveringProcessor(
        backend_exception_handler=lambda ex: None, graceful_shutdown_timeout=2
    )
    ep.configure()
    async with ep:
        await ep.enqueue(token, Event.from_event_type(error_event())[0])
        await asyncio.wait_for(ep.join(), timeout=1)
    assert _CALL_LOG == [{"value": "recovered"}]


async def test_error_does_not_stop_queue(
    processor: EventProcessor,
    token: str,
):
    """A failing event does not prevent subsequent events from processing.

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    processor.configure()
    async with processor as ep:
        await ep.enqueue(token, Event.from_event_type(error_event())[0])
        await ep.enqueue(token, Event.from_event_type(logging_event("after_error"))[0])
    assert _CALL_LOG == [{"value": "after_error"}]


async def test_chained_event_processed(token: str):
    """An event handler that enqueues another event via ctx.enqueue succeeds.

    Args:
        token: The client token.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        await ep.enqueue(token, Event.from_event_type(chaining_event())[0])
    assert _CALL_LOG == [{"value": "chained"}]


async def test_enqueue_child_of_done_parent_does_not_crash(
    mock_event_processor: EventProcessor,
    token: str,
):
    """Regression: a late-chained event whose parent future already completed
    still runs instead of crashing when registered as the parent's child.

    Args:
        mock_event_processor: The event processor with mock root context.
        token: The client token.
    """
    async with mock_event_processor as ep:
        done_parent = EventFuture(txid="parent-txid")
        done_parent.set_result(None)
        ep._futures["parent-txid"] = done_parent

        assert ep._root_context is not None
        child_ctx = dataclasses.replace(
            ep._root_context.fork(token=token), parent_txid="parent-txid"
        )
        future = await ep.enqueue(
            token,
            Event.from_event_type(logging_event("late-child"))[0],
            ev_ctx=child_ctx,
        )
        await future

    assert _CALL_LOG == [{"value": "late-child"}]
    # The child is not registered under the already-done parent.
    assert done_parent.children == []


async def test_join_when_not_started(processor: EventProcessor):
    """join() when not started is a no-op (queue is None).

    Args:
        processor: The event processor fixture.
    """
    processor.configure()
    await processor.join(timeout=1)


async def test_join_completes_after_processing(
    mock_event_processor: EventProcessor,
    token: str,
):
    """join() returns once all queued entries have been dequeued.

    Args:
        mock_event_processor: The event processor with mock root context.
        token: The client token.
    """
    async with mock_event_processor as ep:
        await ep.enqueue(token, Event.from_event_type(noop_event())[0])
        await ep.join(timeout=5)


async def test_stream_delta_yields_single_delta(token: str):
    """enqueue_stream_delta yields a delta emitted by the handler.

    Args:
        token: The client token.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        event = Event.from_event_type(delta_event())[0]
        collected = [d async for d in ep.enqueue_stream_delta(token, event)]
    assert collected == [{"state": {"x": 1}}]


async def test_stream_delta_forks_ambient_transaction(mocker: MockerFixture):
    """A buffered upload must not reuse the root transaction ID.

    Args:
        mocker: The mock fixture.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2).configure()
    enqueue = mocker.spy(EventProcessor, "enqueue")
    async with ep:
        parent = EventContext.get().fork(token="upload")
        with parent:
            event = Event.from_event_type(delta_event())[0]
            assert [d async for d in ep.enqueue_stream_delta("upload", event)]
        upload_context = enqueue.call_args.kwargs["ev_ctx"]
        assert ep._root_context is not None
        assert upload_context.txid != ep._root_context.txid
        assert upload_context.txid != parent.txid
        assert upload_context.parent_txid == parent.txid


async def test_stream_delta_yields_multiple_deltas(token: str):
    """enqueue_stream_delta yields all deltas in order.

    Args:
        token: The client token.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        event = Event.from_event_type(multi_delta_event())[0]
        collected = [d async for d in ep.enqueue_stream_delta(token, event)]
    assert collected == [
        {"state": {"i": 0}},
        {"state": {"i": 1}},
        {"state": {"i": 2}},
    ]


async def test_stream_delta_yields_rapid_back_to_back_deltas(token: str):
    """Regression: back-to-back deltas must not be dropped.

    When a handler emits multiple deltas without an intervening await that
    yields to the event loop, the final delta could race with the handler's
    own completion: during the ``as_completed`` tick that yields
    ``all_task_futures``, a pending ``deltas.get()`` task in ``waiting_for``
    could silently consume the last queued delta. The outer loop would then
    exit (``all_task_futures.done()`` and queue empty) and the ``finally``
    cancel would drop the delta held in that get-task's result.

    Args:
        token: The client token.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        event = Event.from_event_type(rapid_multi_delta_event())[0]
        collected = [d async for d in ep.enqueue_stream_delta(token, event)]
    assert collected == [
        {"state": {"i": 0}},
        {"state": {"i": 1}},
    ]


async def test_stream_delta_noop_handler_yields_nothing(token: str):
    """enqueue_stream_delta with a handler that emits no deltas yields nothing.

    Args:
        token: The client token.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        event = Event.from_event_type(noop_event())[0]
        collected = [d async for d in ep.enqueue_stream_delta(token, event)]
    assert collected == []


async def test_stream_delta_waits_for_chained_events(token: str):
    """The stream ends once the events its handler chains are done.

    The root context has no txid, so only a stream context with a txid of its
    own lets the chained events find the stream's future as their parent.

    Args:
        token: The client token.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        event = Event.from_event_type(multi_chaining_event())[0]
        assert [d async for d in ep.enqueue_stream_delta(token, event)] == []
        assert _CALL_LOG == [
            {"value": "first"},
            {"value": "second"},
            {"value": "third"},
        ]


async def test_stream_delta_not_configured_raises():
    """enqueue_stream_delta raises RuntimeError if processor is not configured."""
    ep = EventProcessor()
    with pytest.raises(RuntimeError, match="not configured"):
        async for _ in ep.enqueue_stream_delta("tok", Event(name="x", payload={})):
            pass


async def test_stream_delta_does_not_adopt_top_level_events(
    processor: EventProcessor,
):
    """Top-level events enqueued while a stream runs stay out of its chain.

    Every top-level event named the root context's txid as its parent, so a
    stream registered under that txid adopted them all: they were chained to
    it and cancelled with it when its consumer left early, e.g. an upload
    whose client disconnected.

    Args:
        processor: The event processor fixture.
    """
    _GATES["upload"] = asyncio.Event()
    _GATES["other"] = asyncio.Event()
    processor.configure()
    async with processor as ep:
        stream = ep.enqueue_stream_delta(
            "token_a", Event.from_event_type(gated_delta_event("upload"))[0]
        )
        assert await anext(stream) == {"state": {"upload": "started"}}
        other = await ep.enqueue(
            "token_b", Event.from_event_type(gated_logging_event("other"))[0]
        )
        assert other.parent is None
        await ep.join(timeout=1)

        await stream.aclose()
        assert not other.cancelled()
        _GATES["other"].set()
        await asyncio.wait_for(other, timeout=1)

    assert _CALL_LOG == [{"value": "other"}]


async def _drain(stream: AsyncIterator[Any]) -> list[Any]:
    """Collect the remaining items of an async iterator.

    Args:
        stream: The iterator to drain.

    Returns:
        The remaining items, in order.
    """
    return [item async for item in stream]


async def test_concurrent_stream_deltas_are_tracked_independently(
    processor: EventProcessor,
):
    """Concurrent streams each keep their own future and handler task.

    Streams sharing the root context's txid overwrote each other's tracking,
    so here the first handler to finish resolved the second stream's future,
    ending that stream early, and its own stream never ended.

    Args:
        processor: The event processor fixture.
    """
    _GATES["a"] = asyncio.Event()
    _GATES["b"] = asyncio.Event()
    processor.configure()
    async with processor as ep:
        stream_a = ep.enqueue_stream_delta(
            "token_a", Event.from_event_type(gated_delta_event("a"))[0]
        )
        stream_b = ep.enqueue_stream_delta(
            "token_b", Event.from_event_type(gated_delta_event("b"))[0]
        )
        assert await anext(stream_a) == {"state": {"a": "started"}}
        assert await anext(stream_b) == {"state": {"b": "started"}}
        assert len(ep._futures) == len(ep._tasks) == 2

        _GATES["a"].set()
        assert await asyncio.wait_for(_drain(stream_a), timeout=1) == [
            {"state": {"a": "finished"}}
        ]
        _GATES["b"].set()
        assert await asyncio.wait_for(_drain(stream_b), timeout=1) == [
            {"state": {"b": "finished"}}
        ]


async def test_stream_delta_yields_chained_event_deltas(token: str):
    """Deltas from events the handler chains are streamed too, in order.

    The whole chain's updates reach the caller over one channel, so a chained
    event's delta cannot overtake the handler's own on the way to the client.

    Args:
        token: The client token.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    emitted = _record_root_deltas(ep)
    async with ep:
        event = Event.from_event_type(delta_then_chain_event())[0]
        collected = [d async for d in ep.enqueue_stream_delta(token, event)]
    assert collected == [{"state": {"x": 0}}, {"state": {"x": 1}}]
    assert emitted == []


async def test_stream_delta_sends_other_tokens_deltas_normally(token: str):
    """A delta for another token goes out the usual way, never to the stream.

    Args:
        token: The client token.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    emitted = _record_root_deltas(ep)
    async with ep:
        event = Event.from_event_type(other_token_delta_event())[0]
        collected = [d async for d in ep.enqueue_stream_delta(token, event)]
    assert collected == [{"state": {"own": 1}}]
    assert emitted == [("other_token", {"state": {"other": 1}})]


async def test_stream_delta_emits_deltas_after_it_ends_normally(token: str):
    """Deltas emitted after the stream ended reach the client the usual way.

    A recovery event the backend exception handler chains after the streamed
    handler failed runs in a fork of the stream's context, so it inherited the
    stream's emitter and its deltas went to a queue nobody read anymore.

    Args:
        token: The client token.
    """
    ep = _RecoveringProcessor(
        backend_exception_handler=lambda ex: None, graceful_shutdown_timeout=2
    )
    emitted = _record_root_deltas(ep)
    async with ep:
        event = Event.from_event_type(error_event())[0]
        with pytest.raises(RuntimeError, match="boom"):
            async for _ in ep.enqueue_stream_delta(token, event):
                pass
    # Stopping the processor drained the recovery event.
    assert _CALL_LOG == [{"value": "recovered"}]
    assert emitted == [(token, {"state": {"recovered": True}})]


async def test_sequential_chained_events_run_in_order(token: str):
    """Chained events enqueued by a handler run in the order they were enqueued.

    Args:
        token: The client token.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        future = await ep.enqueue(
            token, Event.from_event_type(multi_chaining_event())[0]
        )
        await future.wait_all()
    assert [entry["value"] for entry in _CALL_LOG] == ["first", "second", "third"]


async def test_futures_cleaned_up_after_chained_events(token: str):
    """All futures are removed from _futures after chained events complete.

    Args:
        token: The client token.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        future = await ep.enqueue(
            token, Event.from_event_type(multi_chaining_event())[0]
        )
        await future.wait_all()
    assert ep._futures == {}


async def test_background_event_does_not_block_sequential_sibling(token: str):
    """A background event enqueued before a sequential sibling does not delay it.

    The background event (sequential=False) should execute concurrently while
    the normal sibling is free to start without waiting for the background
    event to finish first.

    Args:
        token: The client token.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        future = await ep.enqueue(
            token, Event.from_event_type(background_then_normal_event())[0]
        )
        await future.wait_all()
    # Both events should have been processed regardless of order.
    values = {entry["value"] for entry in _CALL_LOG}
    assert values == {"bg", "normal"}


async def test_sequential_chain_continues_after_error(token: str):
    """A sequential chained event still runs when the preceding sibling raised an exception.

    The error in the first chained event must not block the second chained
    event from executing.

    Args:
        token: The client token.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        future = await ep.enqueue(
            token, Event.from_event_type(error_then_logging_event())[0]
        )
        with contextlib.suppress(Exception):
            await future.wait_all()
    assert _CALL_LOG == [{"value": "after_chain_error"}]


async def test_stream_queue_until_done_yields_in_order():
    """Items are yielded in enqueue order until the watcher completes."""
    queue: asyncio.Queue[int] = asyncio.Queue()
    done_event = asyncio.Event()

    async def _watcher():
        await done_event.wait()

    async def _producer():
        for i in range(3):
            await queue.put(i)
            await asyncio.sleep(0)
        done_event.set()

    producer = asyncio.create_task(_producer())
    collected = [v async for v in _stream_queue_until_done(queue, _watcher())]
    await producer
    assert collected == [0, 1, 2]


async def test_stream_queue_until_done_drains_items_put_before_completion():
    """Items enqueued before the watcher completes are never lost."""
    queue: asyncio.Queue[int] = asyncio.Queue()

    async def _watcher():  # noqa: RUF029
        # Fill the queue synchronously then return immediately so the
        # watcher's done-callback fires in the same tick as the last put.
        for i in range(5):
            queue.put_nowait(i)

    collected = [v async for v in _stream_queue_until_done(queue, _watcher())]
    assert collected == [0, 1, 2, 3, 4]


async def test_stream_queue_until_done_empty_when_watcher_completes_immediately():
    """Watcher completing with no items produces an empty stream."""
    queue: asyncio.Queue[int] = asyncio.Queue()

    async def _watcher():  # noqa: RUF029
        return

    collected = [v async for v in _stream_queue_until_done(queue, _watcher())]
    assert collected == []


async def test_stream_queue_until_done_watcher_exception_still_terminates():
    """A watcher that raises still signals end-of-stream cleanly."""
    queue: asyncio.Queue[int] = asyncio.Queue()
    queue.put_nowait(42)

    async def _watcher():  # noqa: RUF029
        msg = "boom"
        raise RuntimeError(msg)

    collected = [v async for v in _stream_queue_until_done(queue, _watcher())]
    assert collected == [42]


async def test_stream_queue_until_done_cancels_watcher_on_early_exit():
    """Stopping iteration early cancels the in-flight watcher task."""
    queue: asyncio.Queue[int] = asyncio.Queue()
    watcher_started = asyncio.Event()
    watcher_cancelled = False

    async def _watcher():
        nonlocal watcher_cancelled
        watcher_started.set()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            watcher_cancelled = True
            raise

    queue.put_nowait(1)
    gen = _stream_queue_until_done(queue, _watcher())
    first = await gen.__anext__()
    await watcher_started.wait()
    await gen.aclose()
    # Give the cancelled watcher a tick to observe the cancellation.
    await asyncio.sleep(0)
    assert first == 1
    assert watcher_cancelled


async def test_stream_queue_until_done_handles_concurrent_put_and_completion():
    """Race regression: item put and watcher completion in the same tick.

    This is the exact scenario that motivated the helper — an item arriving
    at the queue in the same event-loop tick that the watcher resolves must
    still be yielded, not silently dropped.
    """
    queue: asyncio.Queue[int] = asyncio.Queue()

    async def _watcher():  # noqa: RUF029
        # No await — completes immediately after posting the final item.
        queue.put_nowait(99)

    collected = [v async for v in _stream_queue_until_done(queue, _watcher())]
    assert collected == [99]


async def _drain_superseded(ep: EventProcessor) -> None:
    """Wait for done callbacks to clean the supersession tracking.

    Callback cleanup completes in a bounded number of event-loop ticks, so
    failing to drain within the allotted ticks is a real bug, not a timing
    flake.

    Args:
        ep: The event processor to wait on.

    Raises:
        AssertionError: If the tracking dict is not cleaned up in time.
    """
    for _ in range(100):
        if not ep._superseded:
            return
        await asyncio.sleep(0)
    msg = f"supersession tracking was not cleaned up: {ep._superseded}"
    raise AssertionError(msg)


async def test_superseding_event_cancels_previous_chain(
    processor: EventProcessor,
    token: str,
):
    """A newer superseding event cancels the previous running chain (#6593).

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    _GATES["stale"] = asyncio.Event()
    processor.configure()
    async with processor as ep:
        stale = await ep.enqueue(
            token, Event.from_event_type(superseding_root_event("stale"))[0]
        )
        await asyncio.wait_for(_GATES["stale"].wait(), timeout=1)
        # The root handler returned after chaining, but the chain is live.
        assert stale.done()
        assert not stale.all_done()

        current = await ep.enqueue(
            token, Event.from_event_type(superseding_root_event("fresh"))[0]
        )
        await asyncio.wait_for(current.wait_all(), timeout=1)
        await _drain_superseded(ep)
        assert ep._superseded == {}

    assert _CALL_LOG == [{"value": "stale_cancelled"}, {"value": "fresh"}]


async def test_superseding_event_keeps_the_result_of_a_finished_run(
    processor: EventProcessor,
    token: str,
):
    """A run that finished before it was superseded resolves with its result.

    The newer invocation is enqueued after the older handler returned and
    before its task's done callback resolved the future. Only the events the
    finished run chained are cancelled.

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    release = asyncio.Event()
    returning = asyncio.Event()

    async def _search(value: str = "default", chain: bool = False) -> str:
        if chain:
            await EventContext.get().enqueue(
                Event.from_event_type(logging_event(f"{value}_chained"))[0]
            )
            await release.wait()
            # Wakes the superseding enqueue ahead of this task's done callbacks.
            returning.set()
        return value.upper()

    _search._reflex_supersedes = True  # type: ignore[attr-defined]
    search_event = EventHandler(fn=_search)
    RegistrationContext.register_event_handler(search_event)

    processor.configure()
    async with processor as ep:
        first = await ep.enqueue(
            token, Event.from_event_type(search_event("first", True))[0]
        )

        async def supersede() -> EventFuture:
            await returning.wait()
            assert ep._tasks[first.txid].done()
            assert not first.done()
            return await ep.enqueue(
                token, Event.from_event_type(search_event("second"))[0]
            )

        superseding = asyncio.create_task(supersede())
        # Park the superseding task on the gate before the handler sets it.
        await asyncio.sleep(0)
        release.set()
        second = await asyncio.wait_for(superseding, timeout=1)
        assert await asyncio.wait_for(first, timeout=1) == "FIRST"
        assert await asyncio.wait_for(second.wait_all(), timeout=1) == "SECOND"
        (chained,) = first.children
        assert chained.cancelled()
        await _drain_superseded(ep)
        assert ep._superseded == {}

    assert _CALL_LOG == []


async def test_queued_handler_superseding_a_finished_run_keeps_its_result(
    processor: EventProcessor,
    token: str,
):
    """The next queued handler cannot cancel the finished run it follows.

    The handler queued behind a superseding run starts as soon as that run's
    task finishes (eagerly on Python 3.12+), and supersedes it before
    suspending. The finished run still resolves with its result.

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    release = asyncio.Event()

    async def _search(value: str = "default") -> str:
        if value == "first":
            await release.wait()
        return value.upper()

    async def _search_again():
        await EventContext.get().enqueue(
            Event.from_event_type(search_event("second"))[0]
        )

    _search._reflex_supersedes = True  # type: ignore[attr-defined]
    search_event = EventHandler(fn=_search)
    search_again_event = EventHandler(fn=_search_again)
    RegistrationContext.register_event_handler(search_event)
    RegistrationContext.register_event_handler(search_again_event)

    processor.configure()
    async with processor as ep:
        first = await ep.enqueue(token, Event.from_event_type(search_event("first"))[0])
        again = await ep.enqueue(token, Event.from_event_type(search_again_event())[0])
        release.set()
        assert await asyncio.wait_for(first, timeout=1) == "FIRST"
        await asyncio.wait_for(again.wait_all(), timeout=1)
        (second,) = again.children
        assert second.result() == "SECOND"


async def test_superseding_event_logs_debug_on_cancel(
    processor: EventProcessor,
    token: str,
    caplog: pytest.LogCaptureFixture,
):
    """Cancelling a stale chain emits a debug log naming the handler (#6593).

    Args:
        processor: The event processor fixture.
        token: The client token.
        caplog: Pytest log capture fixture.
    """
    caplog.set_level(
        logging.DEBUG, logger="reflex_base.event.processor.event_processor"
    )
    _GATES["stale"] = asyncio.Event()
    stale_event = Event.from_event_type(superseding_root_event("stale"))[0]
    processor.configure()
    async with processor as ep:
        await ep.enqueue(token, stale_event)
        await asyncio.wait_for(_GATES["stale"].wait(), timeout=1)
        # Nothing was superseded yet, so nothing is logged.
        assert caplog.messages == []

        current = await ep.enqueue(
            token, Event.from_event_type(superseding_root_event("fresh"))[0]
        )
        await asyncio.wait_for(current.wait_all(), timeout=1)

    assert len(caplog.messages) == 1
    assert stale_event.name in caplog.messages[0]
    assert token in caplog.messages[0]


async def test_superseding_event_skips_queued_stale_chain(
    processor: EventProcessor,
    token: str,
):
    """A superseded chain that never started is skipped, not executed.

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    _GATES["blocker"] = asyncio.Event()
    processor.configure()
    async with processor as ep:
        await ep.enqueue(
            token, Event.from_event_type(gated_logging_event("blocker"))[0]
        )
        stale = await ep.enqueue(
            token, Event.from_event_type(superseding_root_event("stale"))[0]
        )
        # Let the stale entry reach the per-token queue before superseding it.
        await ep.join(timeout=1)
        current = await ep.enqueue(
            token, Event.from_event_type(superseding_root_event("fresh"))[0]
        )
        # The root already completed, so superseding it cancels the pending leaf.
        assert stale.all_done()
        _GATES["blocker"].set()
        await asyncio.wait_for(current.wait_all(), timeout=1)

    # The stale root handler never ran at all.
    assert _CALL_LOG == [{"value": "blocker"}, {"value": "fresh"}]


async def test_superseded_chain_cannot_chain_new_events(
    processor: EventProcessor,
    token: str,
):
    """A cancelled chain cannot resurrect itself by chaining during unwind.

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    _GATES["stale"] = asyncio.Event()
    processor.configure()
    async with processor as ep:
        await ep.enqueue(
            token,
            Event.from_event_type(superseding_root_event("stale", "resurrect"))[0],
        )
        await asyncio.wait_for(_GATES["stale"].wait(), timeout=1)

        current = await ep.enqueue(
            token, Event.from_event_type(superseding_root_event("fresh"))[0]
        )
        await asyncio.wait_for(current.wait_all(), timeout=1)
        # Drain anything the unwinding stale chain may have enqueued.
        await asyncio.wait_for(ep.join(), timeout=1)

    assert {"value": "resurrected"} not in _CALL_LOG
    assert {"value": "fresh"} in _CALL_LOG


async def test_superseding_child_shared_by_distinct_roots_is_cancelled(
    processor: EventProcessor,
    token: str,
):
    """A newer chain's invocation of a shared superseding child cancels the older one (#7041).

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    _GATES["held"] = asyncio.Event()
    processor.configure()
    async with processor as ep:
        first = await ep.enqueue(
            token, Event.from_event_type(refresh_spawner_event("held"))[0]
        )
        await asyncio.wait_for(_GATES["held"].wait(), timeout=1)
        assert not first.all_done()

        second = await ep.enqueue(
            token, Event.from_event_type(refresh_spawner_event("fresh"))[0]
        )
        await asyncio.wait_for(second.wait_all(), timeout=1)
        await _drain_superseded(ep)

        # The cancelled task logs during its unwind, shortly after its future
        # is cancelled; poll briefly instead of racing it.
        for _ in range(100):
            if {"value": "held_cancelled"} in _CALL_LOG:
                break
            await asyncio.sleep(0.01)
        assert {"value": "held_cancelled"} in _CALL_LOG
        assert {"value": "fresh"} in _CALL_LOG
        assert {"value": "held"} not in _CALL_LOG


async def test_self_chaining_superseding_handler_continues(
    processor: EventProcessor,
    token: str,
):
    """Invocations of the same chain coexist, so a superseding handler can re-chain itself.

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    processor.configure()
    async with processor as ep:
        root = await ep.enqueue(
            token, Event.from_event_type(counting_superseding_event())[0]
        )
        await asyncio.wait_for(root.wait_all(), timeout=1)
        await _drain_superseded(ep)

    assert {"value": "tick_3"} in _CALL_LOG


async def test_superseding_siblings_from_one_parent_all_run(
    processor: EventProcessor,
    token: str,
):
    """Sibling invocations yielded by one parent share a generation and all run.

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    processor.configure()
    async with processor as ep:
        root = await ep.enqueue(token, Event.from_event_type(refresh_fanout_event())[0])
        await asyncio.wait_for(root.wait_all(), timeout=1)
        await _drain_superseded(ep)

    assert {"value": "fan_x"} in _CALL_LOG
    assert {"value": "fan_y"} in _CALL_LOG


async def test_late_chained_invocation_stays_cancellable(
    processor: EventProcessor,
    token: str,
):
    """An invocation late-chained to a done parent registers for cancellation.

    A late-chained event is not attached to its completed parent's cancellation
    tree, so it must register in the supersession slot itself or a newer
    generation could never cancel it.

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    _GATES["late"] = asyncio.Event()
    processor.configure()
    async with processor as ep:
        first = await ep.enqueue(
            token,
            Event.from_event_type(lingering_refresh_event("first", chain=True))[0],
        )
        # The handler is done but its future is retained for the slow child.
        await asyncio.wait_for(asyncio.shield(first), timeout=1)
        assert first.done()
        assert first.txid in ep._futures

        late_ctx = dataclasses.replace(
            ep._root_context.fork(token=token),  # pyright: ignore[reportOptionalMemberAccess]
            parent_txid=first.txid,
        )
        late = await ep.enqueue(
            token,
            Event.from_event_type(lingering_refresh_event("late"))[0],
            ev_ctx=late_ctx,
        )
        await asyncio.wait_for(_GATES["late"].wait(), timeout=1)

        newer = await ep.enqueue(
            token, Event.from_event_type(lingering_refresh_event("winner"))[0]
        )
        await asyncio.wait_for(newer.wait_all(), timeout=1)

        assert late.cancelled()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(late.wait_all(), timeout=1)
        await _drain_superseded(ep)

    assert {"value": "late_cancelled"} in _CALL_LOG
    assert {"value": "winner"} in _CALL_LOG


async def test_stale_chain_late_enqueue_is_dropped(
    processor: EventProcessor,
    token: str,
):
    """A stale chain enqueuing the shared child late does not cancel newer work.

    Args:
        processor: The event processor fixture.
        token: The client token.
    """
    _GATES["late_go"] = asyncio.Event()
    _GATES["late"] = asyncio.Event()
    _GATES["live"] = asyncio.Event()
    processor.configure()
    async with processor as ep:
        stale_root = await ep.enqueue(
            token, Event.from_event_type(refresh_spawner_event("late", gated=True))[0]
        )
        newer_root = await ep.enqueue(
            token, Event.from_event_type(refresh_spawner_event("live"))[0]
        )
        await asyncio.wait_for(_GATES["live"].wait(), timeout=1)

        # The stale chain now enqueues the shared child after the newer chain.
        _GATES["late_go"].set()
        await asyncio.wait_for(stale_root.wait_all(), timeout=1)
        await asyncio.sleep(0.1)

        # The dropped invocation never starts (it would signal its gate), and
        # the newer chain's work is untouched.
        assert not _GATES["late"].is_set()
        assert not newer_root.all_done()
        assert {"value": "late"} not in _CALL_LOG
        assert {"value": "late_cancelled"} not in _CALL_LOG

        newer_root.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(newer_root.wait_all(), timeout=1)
        await _drain_superseded(ep)

    assert {"value": "live_cancelled"} in _CALL_LOG


async def test_deep_self_chaining_poll_loop_under_superseding_root(
    processor: EventProcessor,
    token: str,
    caplog: pytest.LogCaptureFixture,
):
    """A polling loop chained deeper than the recursion limit keeps working (#7145).

    A handler that re-chains itself on every tick (a polling loop started from
    ``on_load``) builds a linear chain of futures one level deeper per tick.
    Walking that chain recursively blows the stack in the cleanup callbacks and
    in ``_supersede_previous`` on the client's next navigation.

    Args:
        processor: The event processor fixture.
        token: The client token.
        caplog: Log capture fixture.
    """
    _GATES["poll"] = asyncio.Event()
    ticks = sys.getrecursionlimit() + 100
    processor.configure()
    async with processor as ep:
        stale = await ep.enqueue(
            token, Event.from_event_type(superseding_poll_root_event(ticks))[0]
        )
        await asyncio.wait_for(_GATES["poll"].wait(), timeout=10)
        assert stale.done()
        assert not stale.all_done()
        assert [f for slot in ep._superseded.values() for f in slot.values()] == [stale]

        # The next navigation supersedes the running poll loop.
        _GATES["poll"] = asyncio.Event()
        current = await ep.enqueue(
            token, Event.from_event_type(superseding_poll_root_event(0))[0]
        )
        # The root already completed, so superseding it cancels the pending leaf.
        assert stale.all_done()
        await asyncio.wait_for(_GATES["poll"].wait(), timeout=1)
        current.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(current.wait_all(), timeout=1)
        await _drain_superseded(ep)

    assert not [r for r in caplog.records if r.levelno >= logging.ERROR], [
        r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR
    ]


async def test_no_spans_when_otel_disabled(
    mock_event_processor: EventProcessor, token: str, monkeypatch
):
    """With tracing off the processor never touches the tracer.

    Args:
        mock_event_processor: The event processor with mock root context.
        token: The client token.
        monkeypatch: Pytest monkeypatch fixture.
    """
    assert otel.enabled is False
    tracer = Mock()
    # Nothing has bound the tracer yet in a process that never enabled tracing.
    monkeypatch.setattr(otel, "_tracer", tracer, raising=False)
    async with mock_event_processor as ep:
        await ep.enqueue(token, Event.from_event_type(noop_event())[0])
    tracer.start_as_current_span.assert_not_called()


async def test_stream_delta_span_nests_under_caller(token: str, otel_exporter):
    """enqueue_stream_delta captures the caller's trace context like enqueue().

    Args:
        token: The client token.
        otel_exporter: In-memory span exporter with tracing enabled.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        event = Event.from_event_type(delta_event())[0]
        with active_tracer().start_as_current_span("POST /_upload") as http_span:
            async for _ in ep.enqueue_stream_delta(token, event):
                pass
    spans = {s.name: s for s in otel_exporter.get_finished_spans()}
    handler = spans[event.name]
    assert handler.parent is not None
    assert handler.parent.span_id == http_span.get_span_context().span_id
    assert handler.kind == SpanKind.INTERNAL
    # A top-level event: no parent event, even though its span has a parent.
    assert handler.attributes is not None
    assert otel.ATTR_EVENT_PARENT_TXID not in handler.attributes


async def test_event_spans_chain_parent_child(token: str, otel_exporter):
    """Each event gets a span; chained events are children of the enqueuing span.

    Args:
        token: The client token.
        otel_exporter: In-memory span exporter with tracing enabled.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        await ep.enqueue(token, Event.from_event_type(chaining_event())[0])
    assert _CALL_LOG == [{"value": "chained"}]
    spans = {s.name.rsplit(".", 1)[-1]: s for s in otel_exporter.get_finished_spans()}
    parent = spans["_chaining_handler"]
    child = spans["_logging_handler"]
    assert parent.parent is None
    assert parent.kind == SpanKind.CONSUMER
    assert child.parent is not None
    assert child.parent.span_id == parent.context.span_id
    assert child.kind == SpanKind.INTERNAL
    assert (
        child.attributes[otel.ATTR_EVENT_PARENT_TXID]
        == parent.attributes[otel.ATTR_EVENT_TXID]
    )
    assert child.attributes[otel.ATTR_SESSION_ID] == otel._session_id(token)


async def test_top_level_event_under_local_span_names_no_parent_event(
    token: str, otel_exporter
):
    """A top-level event enqueued under a local span has no parent event.

    An event a request enqueues (a custom API route, a chunked upload) is an
    INTERNAL child of the request's span, but it is forked from the
    processor's root context, which belongs to no event. The events it chains
    still name it as their parent event.

    Args:
        token: The client token.
        otel_exporter: In-memory span exporter with tracing enabled.
    """
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    async with ep:
        with active_tracer().start_as_current_span("POST /api") as http_span:
            future = await ep.enqueue(token, Event.from_event_type(chaining_event())[0])
        await asyncio.wait_for(future.wait_all(), timeout=1)
    assert _CALL_LOG == [{"value": "chained"}]
    assert future.parent is None
    (chained_future,) = future.children
    assert chained_future.parent is future
    spans = {s.name.rsplit(".", 1)[-1]: s for s in otel_exporter.get_finished_spans()}
    top = spans["_chaining_handler"]
    chained = spans["_logging_handler"]
    assert top.parent is not None
    assert top.parent.span_id == http_span.get_span_context().span_id
    assert top.kind == SpanKind.INTERNAL
    assert top.attributes is not None
    assert otel.ATTR_EVENT_PARENT_TXID not in top.attributes
    assert chained.attributes is not None
    assert (
        chained.attributes[otel.ATTR_EVENT_PARENT_TXID]
        == top.attributes[otel.ATTR_EVENT_TXID]
        == future.txid
    )


async def test_bare_handler_return_value_resolves_future(
    mock_event_processor: EventProcessor,
    token: str,
):
    """A bare handler's return value resolves its future.

    A returned EventSpec is a description of an event, not work for the base
    processor to run, so the handler it names must not be executed.

    Args:
        mock_event_processor: The event processor with mock root context.
        token: The client token.
    """

    def _returns_value() -> int:
        return 7

    async def _returns_spec() -> EventSpec:  # noqa: RUF029
        return logging_event("not run")

    value_event = EventHandler(fn=_returns_value)
    spec_event = EventHandler(fn=_returns_spec)
    RegistrationContext.register_event_handler(value_event)
    RegistrationContext.register_event_handler(spec_event)
    async with mock_event_processor as ep:
        value_future = await ep.enqueue(token, Event.from_event_type(value_event())[0])
        assert await value_future == 7
        spec_future = await ep.enqueue(token, Event.from_event_type(spec_event())[0])
        spec = await spec_future
        assert isinstance(spec, EventSpec)
    assert _CALL_LOG == []


async def test_bare_handler_returned_future_is_awaited(
    mock_event_processor: EventProcessor,
    token: str,
):
    """A bare handler returning a Future still has it awaited; only event specs are not.

    Args:
        mock_event_processor: The event processor with mock root context.
        token: The client token.
    """

    def _returns_future() -> asyncio.Future[int]:
        future: asyncio.Future[int] = asyncio.get_running_loop().create_future()
        asyncio.get_running_loop().call_soon(future.set_result, 11)
        return future

    future_event = EventHandler(fn=_returns_future)
    RegistrationContext.register_event_handler(future_event)
    async with mock_event_processor as ep:
        event_future = await ep.enqueue(token, Event.from_event_type(future_event())[0])
        assert await event_future == 11


class _FakeEventNamespace:
    """Records the updates sent to the clients it reports as connected."""

    def __init__(self, **pages: str):
        """Connect the given tokens.

        Args:
            pages: The page load each connected client token connected from.
        """
        self.pages = pages
        self.updates: list[tuple[str, Any]] = []
        self.sent = asyncio.Event()

    def _page_of(self, token: str) -> str | None:
        """Get the page load of a connected client.

        Args:
            token: The client token.

        Returns:
            The page id, or None when the token is not connected.
        """
        return self.pages.get(token)

    async def emit_update(self, update: Any, token: str) -> None:
        """Record an update sent to a client.

        Args:
            update: The state update.
            token: The client token.
        """
        self.updates.append((token, update))
        self.sent.set()

    async def next_rid(self) -> RequestId:
        """Wait for the next update and return the request id of its event.

        Returns:
            The request id the event was sent with.
        """
        await self.sent.wait()
        self.sent.clear()
        return self.updates[-1][1].events[0].payload["rid"]


async def test_call_frontend_sends_the_event_and_awaits_its_result(
    processor: EventProcessor,
):
    """The configured call_frontend sends the event with a rid and resolves with the result.

    A call to a tab that is not connected fails at once; a tab disconnecting
    fails its calls after the processor's grace period; stopping the
    processor cancels the calls still waiting.

    Args:
        processor: The event processor fixture.
    """
    event = Event(name="_call_script", payload={"javascript_code": "1"})
    namespace = _FakeEventNamespace(tok="p1")
    processor.browser_call_grace_period = 0.01
    processor.configure(event_namespace=namespace)  # pyright: ignore[reportArgumentType]
    assert processor._root_context is not None
    call_frontend = processor._root_context.call_frontend_impl
    assert call_frontend is not None

    async with processor:
        with pytest.raises(BrowserDisconnectedError) as exc_info:
            await call_frontend(ClientToken("gone"), event, 1)
        assert str(exc_info.value) == (
            "`_call_script` cannot run in the browser tab: the tab is not "
            "connected to this backend worker, because it was closed, is "
            "reconnecting, or reconnected to another worker. Catch "
            "BrowserDisconnectedError where the tab may be gone; with several "
            "backend workers, route each tab to one worker (sticky sessions)."
        )

        token = ClientToken("tok")
        answered = asyncio.create_task(call_frontend(token, event, 1))
        rid = await namespace.next_rid()
        assert [(token, update.events) for token, update in namespace.updates] == [
            ("tok", [dataclasses.replace(event, payload={**event.payload, "rid": rid})])
        ]
        processor._browser_calls.resolve(rid, {"json": "[1]"})
        assert await answered == [1]

        abandoned = asyncio.create_task(call_frontend(token, event, 1))
        await namespace.next_rid()
        processor._on_disconnect("tok")
        with pytest.raises(BrowserDisconnectedError) as exc_info:
            await abandoned
        assert str(exc_info.value) == grace_expired(0.01)

        pending = asyncio.create_task(call_frontend(token, event, None))
        await namespace.next_rid()
    with pytest.raises(asyncio.CancelledError):
        await pending


class _DisconnectTestNamespace(_FakeEventNamespace):
    """Fake namespace backed by a real LocalTokenManager for disconnect tests."""

    def __init__(self):
        """Initialize the fake namespace with a local token manager."""
        from reflex.utils.token_manager import LocalTokenManager

        super().__init__()
        self._token_manager = LocalTokenManager()


def _make_handler(
    fn: Any, *, background: bool = False, cancel: Any = None
) -> EventHandler:
    """Create and register an EventHandler for disconnect-cancellation tests.

    Args:
        fn: The handler function.
        background: Whether to mark the handler as a background task.
        cancel: Optional cancellation policy marker to attach to ``fn``.

    Returns:
        The registered EventHandler instance.
    """
    from reflex_base.event import BACKGROUND_TASK_MARKER, CANCEL_MARKER

    if background:
        setattr(fn, BACKGROUND_TASK_MARKER, True)
    if cancel is not None:
        setattr(fn, CANCEL_MARKER, cancel)
    handler = EventHandler(fn=fn)
    RegistrationContext.register_event_handler(handler)
    return handler


async def test_cancel_on_disconnect_background_handler(processor: EventProcessor):
    """A background handler with cancel=Cancel.ON_DISCONNECT is cancelled on disconnect."""
    from reflex_base.event import Cancel

    started = asyncio.Event()
    cleaned_up = asyncio.Event()
    cancelled = False

    async def _long_bg():
        nonlocal cancelled
        started.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancelled = True
            raise
        finally:
            cleaned_up.set()

    long_bg = _make_handler(_long_bg, background=True, cancel=Cancel.ON_DISCONNECT)
    namespace = _DisconnectTestNamespace()
    await namespace._token_manager.link_token_to_sid("tok1", "sid1")
    processor.configure(event_namespace=namespace)  # pyright: ignore[reportArgumentType]

    async with processor:
        future = await processor.enqueue("tok1", Event.from_event_type(long_bg())[0])
        await started.wait()
        assert len(processor._disconnect_watchers) == 1

        await namespace._token_manager.disconnect_token("tok1", "sid1")
        await cleaned_up.wait()
        with pytest.raises(asyncio.CancelledError):
            await future
        await asyncio.sleep(0)
        assert cancelled is True
        assert processor._disconnect_watchers == set()


async def test_cancel_on_disconnect_normal_completion_and_error_cleanup(
    processor: EventProcessor,
):
    """Normal completion and handler errors clean up disconnect watchers without cancelling."""
    from reflex_base.event import Cancel

    async def _quick_ok() -> str:
        await asyncio.sleep(0)
        return "done"

    async def _quick_fail():
        await asyncio.sleep(0)
        msg = "boom"
        raise RuntimeError(msg)

    quick_ok = _make_handler(_quick_ok, background=True, cancel=Cancel.ON_DISCONNECT)
    quick_fail = _make_handler(_quick_fail, cancel=Cancel.ON_DISCONNECT)
    namespace = _DisconnectTestNamespace()
    await namespace._token_manager.link_token_to_sid("tok1", "sid1")
    processor.configure(event_namespace=namespace)  # pyright: ignore[reportArgumentType]

    async with processor:
        ok_future = await processor.enqueue(
            "tok1", Event.from_event_type(quick_ok())[0]
        )
        assert await ok_future == "done"
        await asyncio.gather(
            *tuple(processor._disconnect_watchers), return_exceptions=True
        )
        assert processor._disconnect_watchers == set()

        fail_future = await processor.enqueue(
            "tok1", Event.from_event_type(quick_fail())[0]
        )
        with pytest.raises(RuntimeError) as exc_info:
            await fail_future
        assert str(exc_info.value) == "boom"
        await asyncio.gather(
            *tuple(processor._disconnect_watchers), return_exceptions=True
        )
        assert processor._disconnect_watchers == set()


async def test_cancel_on_disconnect_foreground_handler(processor: EventProcessor):
    """An async foreground handler with cancel=Cancel.ON_DISCONNECT is cancelled on disconnect."""
    from reflex_base.event import Cancel

    started = asyncio.Event()
    cleaned_up = asyncio.Event()
    after_ran = asyncio.Event()

    async def _long_fg():
        started.set()
        try:
            await asyncio.sleep(60)
        finally:
            cleaned_up.set()

    def _after_fg():
        after_ran.set()

    long_fg = _make_handler(_long_fg, cancel=Cancel.ON_DISCONNECT)
    after_fg = _make_handler(_after_fg)
    namespace = _DisconnectTestNamespace()
    await namespace._token_manager.link_token_to_sid("tok1", "sid1")
    processor.configure(event_namespace=namespace)  # pyright: ignore[reportArgumentType]

    async with processor:
        future = await processor.enqueue("tok1", Event.from_event_type(long_fg())[0])
        await started.wait()
        await namespace._token_manager.disconnect_token("tok1", "sid1")
        await cleaned_up.wait()
        with pytest.raises(asyncio.CancelledError):
            await future

        # Subsequent events for the same token can still execute.
        after_future = await processor.enqueue(
            "tok1", Event.from_event_type(after_fg())[0]
        )
        await after_future
        assert after_ran.is_set()
        assert processor._disconnect_watchers == set()


async def test_cancel_on_disconnect_multiple_clients_stale_sid_and_reconnect(
    processor: EventProcessor,
):
    """Disconnecting one client or a stale sid does not cancel other connected work; reconnect does not revive."""
    from reflex_base.event import Cancel

    started_1 = asyncio.Event()
    started_2 = asyncio.Event()
    cleaned_1 = asyncio.Event()
    release_2 = asyncio.Event()

    async def _work(client: int):
        if client == 1:
            started_1.set()
            try:
                await asyncio.sleep(60)
            finally:
                cleaned_1.set()
        else:
            started_2.set()
            await release_2.wait()
            return "client2_done"

    work = _make_handler(_work, background=True, cancel=Cancel.ON_DISCONNECT)
    namespace = _DisconnectTestNamespace()
    await namespace._token_manager.link_token_to_sid("tok1", "sid1")
    await namespace._token_manager.link_token_to_sid("tok2", "sid2")
    processor.configure(event_namespace=namespace)  # pyright: ignore[reportArgumentType]

    async with processor:
        f1 = await processor.enqueue("tok1", Event.from_event_type(work(1))[0])
        f2 = await processor.enqueue("tok2", Event.from_event_type(work(2))[0])
        await started_1.wait()
        await started_2.wait()

        # Stale sid disconnect for tok2 must not cancel tok2's work.
        await namespace._token_manager.disconnect_token("tok2", "stale_sid")
        await asyncio.sleep(0)
        assert not f2.done()

        # Disconnecting tok1 cancels f1, leaves f2 running.
        await namespace._token_manager.disconnect_token("tok1", "sid1")
        await cleaned_1.wait()
        with pytest.raises(asyncio.CancelledError):
            await f1
        assert not f2.done()

        # Reconnecting tok1 does not revive f1.
        await namespace._token_manager.link_token_to_sid("tok1", "sid1_new")
        await asyncio.sleep(0)
        assert f1.cancelled()

        # tok2 finishes normally.
        release_2.set()
        assert await f2 == "client2_done"
        await asyncio.gather(
            *tuple(processor._disconnect_watchers), return_exceptions=True
        )
        assert processor._disconnect_watchers == set()


async def test_cancel_on_disconnect_opt_in_and_chaining(processor: EventProcessor):
    """Handlers without cancel=Cancel.ON_DISCONNECT are unaffected; chained children cancel with parent."""
    from reflex_base.event import Cancel

    bg_started = asyncio.Event()
    bg_release = asyncio.Event()
    parent_started = asyncio.Event()
    child_started = asyncio.Event()
    child_cleaned = asyncio.Event()

    async def _regular_bg():
        bg_started.set()
        await bg_release.wait()
        return "regular_done"

    async def _child_handler():
        child_started.set()
        try:
            await asyncio.sleep(60)
        finally:
            child_cleaned.set()

    child_handler = _make_handler(_child_handler)

    async def _parent_handler():
        parent_started.set()
        ctx = EventContext.get()
        await ctx.enqueue(Event.from_event_type(child_handler())[0])
        await asyncio.sleep(60)

    regular_bg = _make_handler(_regular_bg, background=True)
    parent_handler = _make_handler(
        _parent_handler, background=True, cancel=Cancel.ON_DISCONNECT
    )
    namespace = _DisconnectTestNamespace()
    await namespace._token_manager.link_token_to_sid("tok1", "sid1")
    processor.configure(event_namespace=namespace)  # pyright: ignore[reportArgumentType]

    async with processor:
        regular_future = await processor.enqueue(
            "tok1", Event.from_event_type(regular_bg())[0]
        )
        parent_future = await processor.enqueue(
            "tok1", Event.from_event_type(parent_handler())[0]
        )
        await bg_started.wait()
        await parent_started.wait()
        await child_started.wait()

        await namespace._token_manager.disconnect_token("tok1", "sid1")
        await child_cleaned.wait()
        with pytest.raises(asyncio.CancelledError):
            await parent_future
        assert parent_future.children[0].cancelled()

        # Handler without cancel=Cancel.ON_DISCONNECT still finishes.
        assert not regular_future.done()
        bg_release.set()
        assert await regular_future == "regular_done"
        await asyncio.sleep(0)
        assert processor._disconnect_watchers == set()
