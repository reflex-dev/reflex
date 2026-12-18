"""Base EventProcessor class for handling backend event queue."""

from __future__ import annotations

import asyncio
import collections
import contextlib
import dataclasses
import functools
import inspect
import itertools
import logging
import sys
import time
from collections.abc import (
    AsyncGenerator,
    Callable,
    Coroutine,
    Iterator,
    Mapping,
    Sequence,
)
from contextvars import Token, copy_context
from types import TracebackType
from typing import TYPE_CHECKING, Any, Self, TypeVar, cast

from reflex.app_mixins.middleware import MiddlewareMixin
from reflex.istate.manager import StateManager
from reflex_base import constants, otel
from reflex_base.environment import environment
from reflex_base.event import Cancel, EventHandler, EventSpec
from reflex_base.event.context import EventContext
from reflex_base.event.processor.blocking import (
    EVENT_TASK_PREFIX,
    EventLoopBlockingMonitor,
)
from reflex_base.event.processor.browser_calls import BrowserCalls, ClientToken
from reflex_base.event.processor.future import EventFuture
from reflex_base.event.processor.timeout import DrainTimeoutManager
from reflex_base.registry import RegisteredEventHandler, RegistrationContext
from reflex_base.session import SessionToken
from reflex_base.utils.compat import MISSING_TYPE
from reflex_base.utils.exceptions import BrowserDisconnectedError

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from reflex.app import EventNamespace
    from reflex.event import Event
    from reflex.utils.token_manager import TokenManager

if hasattr(asyncio, "QueueShutDown"):

    class QueueShutDown(asyncio.QueueShutDown):  # pyright: ignore[reportRedeclaration]
        """Exception raised when trying to put an item into a shut down queue."""

    _QUEUE_SHUTDOWN_ERRORS: tuple[type[BaseException], ...] = (asyncio.QueueShutDown,)

else:

    class QueueShutDown(Exception):  # noqa: N818
        """Exception raised when trying to put an item into a shut down queue."""

    _QUEUE_SHUTDOWN_ERRORS = (QueueShutDown,)


_StreamItemT = TypeVar("_StreamItemT")


# Keys of the result records answering a frontend request (see utils/event_results.js).
_RESULT_ID = "id"
_RESULT_VALUE = "value"
_RESULT_DONE = "done"
_RESULT_ERROR = "error"
_RESULT_CANCELLED = "cancelled"


def _value_record(request_id: str, value: Any) -> dict[str, Any]:
    """A result record carrying one value a handler yielded.

    Args:
        request_id: The frontend's id for the request.
        value: The value.

    Returns:
        The record.
    """
    return {_RESULT_ID: request_id, _RESULT_VALUE: value}


def _done_record(request_id: str, value: Any = None) -> dict[str, Any]:
    """A result record completing a request, with the handler's return value if any.

    Args:
        request_id: The frontend's id for the request.
        value: The handler's return value, omitted when None.

    Returns:
        The record.
    """
    if value is None:
        return {_RESULT_ID: request_id, _RESULT_DONE: True}
    return {_RESULT_ID: request_id, _RESULT_VALUE: value, _RESULT_DONE: True}


def _error_record(request_id: str, ex: BaseException) -> dict[str, Any]:
    """A result record failing a request with an exception.

    Outside prod mode the text names the exception, as the default backend
    exception handler does; in prod mode it reveals nothing about it.

    Args:
        request_id: The frontend's id for the request.
        ex: The exception the handler raised.

    Returns:
        The record.
    """
    if environment.REFLEX_ENV_MODE.get() == constants.Env.PROD:
        error = "Contact the website administrator."
    else:
        error = f"{type(ex).__name__}: {ex}"
    return {_RESULT_ID: request_id, _RESULT_ERROR: error}


def _cancelled_record(request_id: str) -> dict[str, Any]:
    """A result record completing a request whose handler was cancelled.

    Args:
        request_id: The frontend's id for the request.

    Returns:
        The record.
    """
    return {_RESULT_ID: request_id, _RESULT_DONE: True, _RESULT_CANCELLED: True}


async def _stream_queue_until_done(
    queue: asyncio.Queue[_StreamItemT],
    done_when: Coroutine[Any, Any, Any],
) -> AsyncGenerator[_StreamItemT]:
    """Yield items from ``queue`` until ``done_when`` completes.

    Items are yielded in the order they were enqueued. Completion of
    ``done_when`` is signalled through the same queue via a private sentinel,
    so items enqueued before completion are never lost to a race between
    "watcher done" and "item available".

    Args:
        queue: The queue to drain.
        done_when: Coroutine whose completion marks end-of-stream. Wrapped in
            a task owned by this helper and cancelled on exit.

    Yields:
        Each item pulled from the queue, in order.
    """
    end_of_stream: Any = object()
    watcher = asyncio.create_task(done_when)
    watcher.add_done_callback(lambda _: queue.put_nowait(end_of_stream))
    try:
        while True:
            item = await queue.get()
            if item is end_of_stream:
                return
            yield item
    finally:
        watcher.cancel()


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class EventQueueEntry:
    """An entry in the event queue."""

    event: Event
    ctx: EventContext


@dataclasses.dataclass(kw_only=True, slots=True)
class EventProcessor:
    """Responsible for queuing and processing events.

    Attributes:
        middleware: An optional middleware mixin to apply to all events processed by this processor.
        backend_exception_handler: An optional function to handle exceptions raised during event processing. The function should take an Exception as input and return an EventSpec or list of EventSpecs to be emitted in response, or None to not emit any events.
        graceful_shutdown_timeout: An optional amount of time in seconds to wait for the queue to drain before forcefully cancelling tasks when stopping the processor. If None, the processor will not wait and will cancel tasks immediately.
        browser_call_grace_period: Seconds an awaited browser call waits for its disconnected tab to reconnect before it fails.

        _queue: The asyncio queue for events to be processed.
        _queue_task: The task responsible for processing the event queue.
        _root_context: The root event context to use for events enqueued without an explicit context. It has no session.
        _system_root_context: The root event context as SessionToken.SYSTEM, which start() attaches to the context that starts the processor.
        _attached_root_context_token: The context variable token for the context that start() attached, used to reset the context variable on shutdown.
        _tasks: A mapping of active transaction ids to their corresponding event handler tasks, used for tracking and cancellation on shutdown.
    """

    middleware: MiddlewareMixin | None = None
    backend_exception_handler: (
        Callable[[Exception], EventSpec | list[EventSpec] | None] | None
    ) = None
    graceful_shutdown_timeout: float | None = None
    event_loop_blocking_threshold: float = 0
    browser_call_grace_period: float = 5.0

    _queue: asyncio.Queue[EventQueueEntry] | None = dataclasses.field(
        default=None, init=False
    )
    _queue_task: asyncio.Task | None = dataclasses.field(default=None, init=False)
    _root_context: EventContext | None = dataclasses.field(default=None, init=False)
    _system_root_context: EventContext | None = dataclasses.field(
        default=None, init=False
    )
    _attached_root_context_token: Token | None = dataclasses.field(
        default=None, init=False
    )
    _tasks: dict[str, asyncio.Task] = dataclasses.field(
        default_factory=dict, init=False
    )
    _futures: dict[str, EventFuture] = dataclasses.field(
        default_factory=dict, init=False
    )
    # Latest-wins tracking for superseding handlers: (event name, token) -> the
    # live invocation futures of the newest root generation, keyed by txid.
    _superseded: dict[tuple[str, str], dict[str, EventFuture]] = dataclasses.field(
        default_factory=dict, init=False
    )
    # Monotonic stamp handed to each root enqueue; a global counter keeps
    # per-token ordering without per-token state.
    _root_gen_counter: itertools.count = dataclasses.field(
        default_factory=lambda: itertools.count(1), init=False, repr=False
    )
    _token_queues: dict[
        str,
        collections.deque[tuple[EventQueueEntry, RegisteredEventHandler]],
    ] = dataclasses.field(default_factory=dict, init=False)
    _blocking_monitor: EventLoopBlockingMonitor | None = dataclasses.field(
        default=None, init=False, repr=False
    )
    # Tasks reporting an unfinished frontend request, kept alive until sent.
    _result_tasks: set[asyncio.Task] = dataclasses.field(
        default_factory=set, init=False, repr=False
    )
    _browser_calls: BrowserCalls = dataclasses.field(
        default_factory=BrowserCalls, init=False, repr=False
    )
    _token_manager: TokenManager | None = dataclasses.field(
        default=None, init=False, repr=False
    )
    _disconnect_watchers: set[asyncio.Task] = dataclasses.field(
        default_factory=set, init=False, repr=False
    )
    _watched_disconnects: dict[tuple[asyncio.Task, str], asyncio.Task] = (
        dataclasses.field(default_factory=dict, init=False, repr=False)
    )

    def configure(
        self,
        *,
        state_manager: StateManager | None = None,
        event_namespace: EventNamespace | None = None,
    ) -> Self:
        """Set up the event processor.

        Before an event processor can be used, it must be configured with a
        state manager and optionally an event namespace to communicate with the
        frontend.

        Args:
            state_manager: The state manager to use for processing events.
            event_namespace: The event namespace to use for processing events.

        Returns:
            The event processor instance.
        """
        from reflex.istate.manager.memory import StateManagerMemory
        from reflex.state import StateUpdate
        from reflex.utils.token_manager import TokenManager

        if self._root_context is not None:
            msg = (
                "Event processor is already configured, call .configure(...) only once."
            )
            raise RuntimeError(msg)

        emit_delta_impl = emit_event_impl = emit_result_impl = call_frontend_impl = None
        if event_namespace is not None:
            token_manager = getattr(event_namespace, "_token_manager", None)
            if isinstance(token_manager, TokenManager):
                self._token_manager = token_manager

            async def emit_delta(
                token: str, delta: Mapping[str, Mapping[str, Any]]
            ) -> None:
                """Emit a delta to the frontend.

                Args:
                    token: The client token to emit the delta to.
                    delta: The delta to emit, mapping client tokens to variable updates.
                """
                await event_namespace.emit_update(
                    update=StateUpdate(delta=delta),
                    token=token,
                )

            emit_delta_impl = emit_delta

            async def emit_event(token: str, *events: Event) -> None:
                """Emit an event to be processed on the frontend.

                If no such handler exists, the event will not be processed.

                Args:
                    token: The client token to emit the event to.
                    events: The events to emit.
                """
                await event_namespace.emit_update(
                    update=StateUpdate(events=list(events)),
                    token=token,
                )

            emit_event_impl = emit_event

            async def emit_result(
                token: str,
                results: Sequence[Mapping[str, Any]],
                delta: Mapping[str, Mapping[str, Any]] | None = None,
            ) -> None:
                """Emit result records to the frontend, after a delta.

                Args:
                    token: The client token to emit the records to.
                    results: The result records.
                    delta: A delta to apply before the records.
                """
                await event_namespace.emit_update(
                    update=StateUpdate(delta=delta or {}, results=results),
                    token=token,
                )

            emit_result_impl = emit_result

            async def call_frontend(
                token: ClientToken, event: Event, timeout: float | None
            ) -> Any:
                """Run a frontend event in the browser and wait for its result.

                Args:
                    token: The client token whose browser runs the event.
                    event: The frontend event to run.
                    timeout: Seconds to wait for the result, or None to wait until it arrives.

                Returns:
                    The value the browser sent back.

                Raises:
                    BrowserDisconnectedError: If the client is not connected to
                        this backend, or runs a frontend that cannot return a result.
                """
                if (page := event_namespace._page_of(token)) is None:
                    msg = (
                        f"`{event.name}` cannot run in the browser tab: the tab "
                        "is not connected to this backend worker, because it "
                        "was closed, is reconnecting, or reconnected to another "
                        "worker. Catch BrowserDisconnectedError where the tab may "
                        "be gone; with several backend workers, route each tab "
                        "to one worker (sticky sessions)."
                    )
                    raise BrowserDisconnectedError(msg)
                # Only a frontend that returns results sends a page id.
                if not page:
                    msg = (
                        f"`{event.name}` cannot run in the browser tab: the page "
                        "runs a frontend built by an older version of Reflex, "
                        "which cannot return a result. Rebuild the frontend "
                        "(restart `reflex run`, or export the app again) and "
                        "reload the page."
                    )
                    raise BrowserDisconnectedError(msg)
                return await self._browser_calls.call(
                    token, page, event, timeout, emit_event
                )

            call_frontend_impl = call_frontend

        if state_manager is None:
            # For testing use cases, default to a new in-memory state manager if one is not provided.
            state_manager = StateManagerMemory()

        self._set_root_context(
            EventContext(
                token="",
                # Code outside any request or event falls back to this context. It
                # has no session, so it reaches a client's state only with a
                # session that it passes.
                session_token=None,
                # Belongs to no event: the events forked from it are top-level.
                txid="",
                parent_txid=None,
                state_manager=state_manager,
                enqueue_impl=self.enqueue_many,
                emit_delta_impl=emit_delta_impl,
                emit_event_impl=emit_event_impl,
                emit_result_impl=emit_result_impl,
                call_frontend_impl=call_frontend_impl,
                watch_disconnect_impl=self._watch_disconnect_scope,
                middleware=self.middleware,
            )
        )
        return self

    def _set_root_context(self, root: EventContext) -> None:
        """Set the root context and its copy as SessionToken.SYSTEM, which start() attaches.

        Replace the root context only through here, so that the copy matches it.
        Building the copy here means that starting the processor builds no context.

        Args:
            root: The root event context.
        """
        self._root_context = root
        self._system_root_context = dataclasses.replace(
            root, session_token=SessionToken.SYSTEM
        )

    async def __aenter__(self) -> Self:
        """Enter the event processor context manager.

        Returns:
            The event processor instance.
        """
        await self.start()
        return self

    async def __aexit__(self, *exc_info) -> None:
        """Exit the event processor context manager and stop the processor."""
        await self.stop()

    async def start(self) -> None:
        """Start the event processor.

        The context that starts the processor, and the tasks it starts later,
        such as the server's lifespan tasks, run as ``SessionToken.SYSTEM``.
        """
        if (system_root_context := self._system_root_context) is None:
            msg = "Event processor is not configured, call .configure(...) first."
            raise RuntimeError(msg)
        if self._queue is not None:
            msg = "Event processor is already started"
            raise RuntimeError(msg)
        if self._attached_root_context_token is not None:
            msg = "EventProcessor context cannot be nested."
            raise RuntimeError(msg)
        self._attached_root_context_token = EventContext.set(system_root_context)
        self._queue = asyncio.Queue()
        if (
            self.event_loop_blocking_threshold
            and environment.REFLEX_ENV_MODE.get() == constants.Env.DEV
        ):
            self._blocking_monitor = EventLoopBlockingMonitor(
                asyncio.get_running_loop(),
                self.event_loop_blocking_threshold,
                RegistrationContext.get().event_handlers,
            )
            self._blocking_monitor.start()
        self._ensure_queue_task()

    async def _stop_tasks(self, timeout: float | None = None) -> None:
        """Stop all running tasks with an optional drain time.

        Args:
            timeout: An optional amount of time in seconds to wait for the
                queue to drain before cancelling tasks. If None, the processor will
                not wait and will cancel tasks immediately.
        """
        # Graceful drain time, wait for tasks to finish and handle any exceptions.
        if timeout is not None:
            deadline = time.monotonic() + timeout
            while self._tasks:
                remaining_time = deadline - time.monotonic()
                if remaining_time <= 0:
                    break
                finished_tasks, _ = await asyncio.wait(
                    tuple(self._tasks.values()),
                    timeout=remaining_time,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if not finished_tasks:
                    break
                for task in finished_tasks:
                    # Exceptions are handled in _finish_task and ignored here.
                    with contextlib.suppress(Exception, asyncio.CancelledError):
                        await task
        # Cancel all outstanding event handler tasks.
        outstanding_tasks = list(self._tasks.values())
        for task in outstanding_tasks:
            task.cancel()
        # Wait for all tasks to finish and log any exceptions that were raised.
        for task in outstanding_tasks:
            with contextlib.suppress(Exception, asyncio.CancelledError):
                # Exceptions are handled in _finish_task.
                await task

    async def stop(self, graceful_shutdown_timeout: float | None = None) -> None:
        """Stop the event processor and cancel all running tasks.

        Args:
            graceful_shutdown_timeout: An optional amount of time in seconds to wait for the
                queue to drain before cancelling tasks. If None, the processor will
                not wait and will cancel tasks immediately.
        """
        from reflex.utils import telemetry

        if self._attached_root_context_token is not None:
            EventContext.reset(self._attached_root_context_token)
            self._attached_root_context_token = None
        # Optional grace period for tasks to finish before cancellation.
        if graceful_shutdown_timeout is None:
            graceful_shutdown_timeout = self.graceful_shutdown_timeout
        drain_timeout = DrainTimeoutManager.with_timeout(graceful_shutdown_timeout)
        with drain_timeout as remaining_time, contextlib.suppress(asyncio.TimeoutError):
            if remaining_time > 0:
                # Drain the queue first of any pending events.
                await self.join(timeout=remaining_time)
        # Stopping tasks may raise exceptions and chain additional deltas so the queue remains open.
        with drain_timeout as remaining_time, contextlib.suppress(asyncio.TimeoutError):
            await self._stop_tasks(timeout=remaining_time)
        # Cancel queue processing now that all tasks have been cancelled.
        queue = self._queue
        if self._queue is not None:
            if sys.version_info >= (3, 13):
                self._queue.shutdown()
            self._queue = None
        with drain_timeout as remaining_time, contextlib.suppress(asyncio.TimeoutError):
            if remaining_time > 0:
                await self.join(timeout=remaining_time, queue=queue)
        with drain_timeout as remaining_time, contextlib.suppress(asyncio.TimeoutError):
            # Stop all tasks again now that the queue is shut down, no additional events can be queued.
            await self._stop_tasks(timeout=remaining_time)
        if self._queue_task is not None:
            self._queue_task.cancel()
            try:
                await self._queue_task
            except (
                asyncio.CancelledError,
                RuntimeError,
                *_QUEUE_SHUTDOWN_ERRORS,
            ):
                pass
            except Exception as ex:
                telemetry.send_error(ex, context="backend")
                logger.exception("Error in event processor queue task during shutdown:")
            self._queue_task = None
        # Discard any pending per-token queue entries.
        self._token_queues.clear()
        self._superseded.clear()
        # Cancel any remaining unresolved futures.
        for future in self._futures.values():
            if not future.done():
                future.cancel()
        self._futures.clear()
        # A future's done callbacks run on the next loop iteration, so yield
        # once for the unfinished requests' reports to be created, then let
        # them go out before the loop that runs them goes away.
        await asyncio.sleep(0)
        while self._result_tasks:
            await asyncio.gather(*tuple(self._result_tasks), return_exceptions=True)
        for watcher in tuple(self._disconnect_watchers):
            watcher.cancel()
        while self._disconnect_watchers:
            await asyncio.gather(
                *tuple(self._disconnect_watchers), return_exceptions=True
            )
        self._browser_calls.close()
        if self._blocking_monitor is not None:
            self._blocking_monitor.stop()
            self._blocking_monitor = None

    async def join(
        self, timeout: float | None = None, queue: asyncio.Queue | None = None
    ) -> None:
        """Wait for the event processor to finish processing all events in the queue.

        Args:
            timeout: An optional amount of time in seconds to wait for the queue to
                drain before returning. If None, this method will wait indefinitely
                until the queue is fully drained.
            queue: An optional queue to wait for instead of the processor's main
                queue. This can be used to wait for a specific queue to drain, such
                as when using a separate queue for testing.
        """
        if queue is None:
            queue = self._queue
        if queue is not None:
            await asyncio.wait_for(queue.join(), timeout=timeout)

    def _ensure_queue_task(self) -> asyncio.Queue[EventQueueEntry]:
        """Ensure the queue processing task is running.

        Returns:
            The event queue.

        Raises:
            RuntimeError: If the event processor is not running and no queue is provided.
        """
        if self._root_context is None:
            msg = "Event processor is not configured, call .configure(...) first."
            raise RuntimeError(msg)
        if self._queue is None:
            msg = "Event processor is not running, call .start(...) first."
            raise QueueShutDown(msg)
        if self._queue_task is None:
            task_context = copy_context()
            task_context.run(EventContext.set, self._root_context)
            self._queue_task = task_context.run(
                asyncio.create_task,
                self._process_queue(),
                name=f"reflex_event_queue_processor|{time.time()}",
            )
        return self._queue

    async def enqueue(
        self,
        token: str,
        event: Event,
        ev_ctx: EventContext | None = None,
        *,
        request_id: str | None = None,
        session_token: SessionToken | MISSING_TYPE | None = dataclasses.MISSING,
    ) -> EventFuture:
        """Enqueue an event to be processed.

        Args:
            token: The client token associated with the event.
            event: The event to be enqueued.
            ev_ctx: The event context to use for this event.
            request_id: The frontend's id for the event, so the values its
                handler yields or returns are sent back to the caller and the
                request is completed exactly once. Applies to a context created
                here, not to an ``ev_ctx`` passed in.
            session_token: The session authorizing the event, or omitted to inherit it.

        Returns:
            An EventFuture that resolves to the result of the associated task.
            If the event was chained from an already-cancelled chain, or is a
            superseding handler enqueued by a chain older than one that
            already enqueued it, the returned future is already cancelled and
            the event is dropped.
        """
        # The event's router_data is bound before the entry exists, so entry.ctx
        # is what the handler, the task metadata, and every event it yields all read.
        if ev_ctx is None:
            try:
                ev_ctx = EventContext.get().fork(
                    token=token,
                    router_data=event.router_data,
                    request_id=request_id,
                    session_token=session_token,
                )
            except LookupError as le:
                if self._root_context is not None:
                    ev_ctx = self._root_context.fork(
                        token=token,
                        router_data=event.router_data,
                        request_id=request_id,
                        session_token=session_token,
                    )
                else:
                    msg = "Event processor is not running, call .start(...) first."
                    raise RuntimeError(msg) from le
        elif event.router_data:
            ev_ctx = dataclasses.replace(ev_ctx, router_data=event.router_data)
        queue = self._ensure_queue_task()
        txid = ev_ctx.txid
        parent_future = (
            self._futures.get(ev_ctx.parent_txid)
            if ev_ctx.parent_txid is not None
            else None
        )
        tracked = EventFuture(
            parent=parent_future,
            txid=txid,
            root_gen=(
                parent_future.root_gen
                if parent_future is not None
                else next(self._root_gen_counter)
            ),
            # A late-chained event (done parent) is not attached to the
            # parent's cancellation tree, so it must not count as covered by
            # a registered ancestor or a newer generation could not cancel it.
            covered_supersede_keys=(
                parent_future.covered_supersede_keys
                if parent_future is not None and not parent_future.done()
                else frozenset()
            ),
        )
        self._futures[txid] = tracked
        tracked.add_done_callback(self._try_clean_future)
        tracked.add_done_callback(self._on_future_done)
        if ev_ctx.request_id is not None:
            tracked.add_done_callback(
                functools.partial(self._report_unfinished_request, ev_ctx)
            )
        # If this context has a parent, register as a child of the parent's future.
        if parent_future is not None:
            if parent_future.cancelled():
                # The chain this event belongs to was cancelled, so cancel the
                # tracker since this event will never enter the queue.
                tracked.cancel()
                return tracked
            # Skip registration if the parent is already done (late-chained
            # event) so the child runs instead of crashing.
            if not parent_future.done():
                parent_future.add_child(tracked)
        if not self._supersede_previous(token=token, event=event, tracked=tracked):
            return tracked
        await queue.put(EventQueueEntry(event=event, ctx=ev_ctx))
        return tracked

    def _on_disconnect(self, token: str) -> None:
        """Handle a client disconnect without cancelling independent event work.

        Subclasses may cancel work tied to the disconnected page's lifecycle.
        The browser calls awaiting the client's results get a grace period to
        reconnect in.

        Args:
            token: The disconnected client token.
        """
        self._browser_calls.disconnect(
            ClientToken(token), self.browser_call_grace_period
        )

    async def enqueue_many(self, token: str, *events: Event) -> Sequence[EventFuture]:
        """Enqueue multiple events to be processed.

        Args:
            token: The client token associated with the events.
            events: Remaining positional args are events to be enqueued.

        Returns:
            A list of EventFutures corresponding to each enqueued event.
        """
        return [await self.enqueue(token, event) for event in events]

    async def enqueue_stream_delta(
        self,
        token: str,
        event: Event,
        *,
        session_token: SessionToken | MISSING_TYPE | None = dataclasses.MISSING,
    ) -> AsyncGenerator[Mapping[str, Any]]:
        """Enqueue an event and yield the deltas its chain emits for ``token``.

        Until the event and every event it chains have finished, their deltas
        for ``token`` are yielded from this generator in the order they are
        emitted, instead of being sent to the client the usual way, so the
        caller receives the whole chain's updates in order over one channel.
        Deltas for other tokens, frontend events, and deltas emitted after the
        stream ended (e.g. by events the backend exception handler chains after
        a failure) are sent the usual way.

        If the consumer stops iterating early, the in-flight event future is
        cancelled so the handler chain does not continue running in the
        background.

        Args:
            token: The client token associated with the event.
            event: The event to be enqueued.
            session_token: The session authorizing the event, or omitted to inherit it.

        Yields:
            Deltas for the token emitted by the event handler and the events it chains.
        """
        if (root := self._root_context) is None:
            msg = "Event processor is not configured, call .configure(...) first."
            raise RuntimeError(msg)

        deltas = asyncio.Queue()
        # Cleared once the chain finishes or the consumer leaves: a later delta
        # would land behind the end of the stream, where nothing reads it.
        streaming = True
        stream_token = token

        async def _emit_delta_impl(
            token: str, delta: Mapping[str, Mapping[str, Any]]
        ) -> None:
            if streaming and token == stream_token:
                await deltas.put(delta)
            elif root.emit_delta_impl is not None:
                # Other tokens' deltas, and any emitted after the stream ended,
                # go to the client the usual way.
                await root.emit_delta_impl(token, delta)

        try:
            parent_context = EventContext.get()
        except LookupError:
            parent_context = root
        task_future = await self.enqueue(
            token,
            event,
            ev_ctx=dataclasses.replace(
                parent_context.fork(
                    token=token,
                    router_data=event.router_data,
                    session_token=session_token,
                ),
                emit_delta_impl=_emit_delta_impl,
                emit_event_impl=root.emit_event_impl,
                call_frontend_impl=root.call_frontend_impl,
                middleware=root.middleware,
                # Like fork(): the handler span nests under the caller's span
                # (the upload request, a custom route).
                otel_context=otel.capture_context(),
            ),
        )

        async def _wait_for_chain() -> None:
            nonlocal streaming
            try:
                await task_future.wait_all()
            finally:
                streaming = False

        try:
            async for delta in _stream_queue_until_done(
                queue=deltas, done_when=_wait_for_chain()
            ):
                yield delta
        finally:
            streaming = False
            # Cancel the event chain if the streaming consumer exits early.
            if not task_future.done():
                task_future.cancel()
        # Raise any exceptions for the caller, waiting for all chained events.
        await task_future.wait_all()

    def _try_clean_future(self, future: EventFuture) -> None:  # type: ignore[override]
        """Pop a future from _futures when it and all immediate children are done.

        After popping, cascade the check upward: if the parent future is also
        done and all its immediate children are done, pop the parent as well.
        The cascade is a loop rather than recursion because a self-chaining
        handler nests its futures one level deeper per event.

        This keeps parent futures alive in ``_futures`` while any child still
        needs them for ``wait_all`` and cleanup.

        Args:
            future: The EventFuture to check.
        """
        while True:
            if not future.done():
                return
            if future.cancelled() and future.txid in self._tasks:
                # The cancelled handler task is still unwinding; keep the future
                # so late-chained events can find their cancelled parent. Failed
                # futures are not retained, so a backend exception handler task
                # reusing the txid can chain recovery events normally.
                return
            # Not checking future.all_done() to avoid waiting for grandchildren here.
            if (children := future.children) and not all(c.done() for c in children):
                return
            parent = future.parent
            self._futures.pop(future.txid, None)
            if future.supersede_key is not None and future.all_done():
                # Inline page loads can also have their own supersession key.
                for key in future.covered_supersede_keys:
                    if (slot := self._superseded.get(key)) is not None and slot.get(
                        future.txid
                    ) is future:
                        del slot[future.txid]
                        if not slot:
                            del self._superseded[key]
            if parent is None or not parent.txid:
                return
            future = parent

    def _supersede_previous(
        self, *, token: str, event: Event, tracked: EventFuture
    ) -> bool:
        """Apply latest-wins supersession for a superseding event handler.

        Handlers marked with ``supersedes`` use latest-wins semantics ordered
        by root generation: the invocation belonging to the newest
        user-initiated chain wins. Enqueuing from a newer chain cancels every
        live invocation of an older chain, invocations of the same chain
        (self-chains and sibling fan-out from one parent) coexist, and an
        older chain enqueuing after a newer chain already has is dropped
        instead of cancelling the newer work.

        Args:
            token: The client token associated with the event.
            event: The event being enqueued.
            tracked: The future of the event being enqueued.

        Returns:
            True if the event should be queued, False if it was dropped as a
            stale invocation (``tracked`` is cancelled in that case).
        """
        try:
            registered = RegistrationContext.get().event_handlers.get(event.name)
        except LookupError:
            return True
        if registered is None or not registered.handler.supersedes:
            return True
        key = (event.name, token)
        slot = self._superseded.get(key)
        if slot:
            current_gen = next(iter(slot.values())).root_gen
            if tracked.root_gen < current_gen:
                logger.debug(
                    f"Dropping stale {event.name} invocation for token {token}, "
                    f"already superseded by a newer chain."
                )
                tracked.cancel()
                return False
            if tracked.root_gen > current_gen:
                self._cancel_older_chains(key, tracked.root_gen)
            elif key in tracked.covered_supersede_keys:
                # Same chain, and an ancestor invocation is already
                # registered: cancelling that ancestor cascades here, so
                # re-registering would only grow the slot per self-chain tick.
                return True
        elif slot is None:
            slot = self._superseded[key] = {}
        slot[tracked.txid] = tracked
        tracked.supersede_key = key
        tracked.covered_supersede_keys |= {key}
        return True

    def _cancel_older_chains(self, key: tuple[str, str], root_gen: int) -> None:
        """Cancel the unfinished superseding chains registered under ``key``.

        Only chains from a root generation older than ``root_gen`` are
        cancelled; the slot is left alone when its chains are at least as new.

        Args:
            key: The (event name, token) the chains are registered under.
            root_gen: The root generation of the chain superseding them.
        """
        slot = self._superseded.get(key)
        if not slot or root_gen <= next(iter(slot.values())).root_gen:
            return
        logger.debug(
            f"Cancelling the previous unfinished {key[0]} chain for token "
            f"{key[1]}, superseded by a newer invocation."
        )
        for previous in slot.values():
            task = self._tasks.get(previous.txid)
            if task is not None and task.done() and not previous.done():
                # The run finished, and its done callback has yet to resolve
                # the future with its outcome: only the events it chained
                # are left to supersede.
                for child in previous.children:
                    child.cancel()
            else:
                previous.cancel()
        slot.clear()

    def _on_future_done(self, future: EventFuture) -> None:  # type: ignore[override]
        """Callback invoked when an enqueued future completes.

        If the future was cancelled externally, cancel the running task
        and all child futures.  If the task has not started yet,
        ``_process_queue`` will check the future and skip it when the
        entry is dequeued.

        Args:
            future: The EventFuture that completed.
        """
        if not future.cancelled():
            return
        # Cascade cancellation to all child futures.
        for child in future.children:
            child.cancel()
        task = self._tasks.get(future.txid)
        if task is not None:
            task.cancel()

    async def _execute_event(
        self, *, entry: EventQueueEntry, registered_handler: RegisteredEventHandler
    ) -> Any:
        """Execute the handler for a single event queue entry.

        This method contains the actual event-processing logic.  The base
        implementation simply invokes the registered handler function with the
        event payload.  Subclasses (e.g. ``BaseStateEventProcessor``) override
        this method to add state management, delta emission, and middleware.

        ``_process_event_queue_entry`` is responsible for setting up the
        ``EventContext`` and ensuring sequential ordering *before* calling this
        method.

        Args:
            entry: The event queue entry to process.
            registered_handler: The registered handler for the event.

        Returns:
            The handler's return value, which resolves the event's future.
        """
        event = entry.event
        result = registered_handler.handler.fn(**event.payload)
        # An awaitable EventSpec or EventHandler the handler returns is a
        # description of an event, not work to do here.
        if inspect.isawaitable(result) and not isinstance(
            result, (EventSpec, EventHandler)
        ):
            result = await result
        return result

    async def _process_event_queue_entry(
        self, *, entry: EventQueueEntry, registered_handler: RegisteredEventHandler
    ) -> Any:
        """Process a single event queue entry.

        This function runs in a new task for each event.  It sets up the
        ``EventContext``, enforces sequential ordering for non-background
        events, and then delegates to ``_execute_event`` for the actual
        handler invocation.

        Subclasses should override ``_execute_event`` rather than this method
        so that the shared context setup and sequential-ordering logic is
        always applied.

        Args:
            entry: The event queue entry to process.
            registered_handler: The registered handler for the event.

        Returns:
            The handler's return value, which resolves the event's future.
        """
        # Set up the event context for this task.
        EventContext.set(entry.ctx)
        run = (
            self._execute_event
            if entry.ctx.request_id is None
            else self._execute_reporting_result
        )
        if not otel.enabled:
            return await run(entry=entry, registered_handler=registered_handler)
        with otel.event_span(entry.event, entry.ctx, registered_handler):
            return await run(entry=entry, registered_handler=registered_handler)

    async def _execute_reporting_result(
        self, *, entry: EventQueueEntry, registered_handler: RegisteredEventHandler
    ) -> Any:
        """Execute an event the frontend is awaiting, then complete its request.

        Completion, failure and cancellation of a running handler are all sent
        from its task, after its last state changes went out, so the frontend
        gets them before the stream ends and before the next event for the
        token starts. ``_report_unfinished_request`` covers what no task
        reports, such as an event cancelled before its task started.

        Args:
            entry: The event queue entry to process.
            registered_handler: The registered handler for the event.

        Returns:
            The handler's return value, which resolves the event's future.
        """
        ctx = entry.ctx
        request_id = cast("str", ctx.request_id)
        # The final delta may have carried the completion already.
        try:
            result = await self._execute_event(
                entry=entry, registered_handler=registered_handler
            )
            if not ctx.result_sent:
                await ctx.emit_result(_done_record(request_id, result))
                ctx.mark_result_sent()
        except asyncio.CancelledError:
            await self._report_request_end(ctx, _cancelled_record(request_id))
            raise
        except Exception as ex:
            # A completion that failed to send fails the request the same way
            # the handler would.
            await self._report_request_end(ctx, _error_record(request_id, ex))
            raise
        return result

    @staticmethod
    async def _report_request_end(ctx: EventContext, record: Mapping[str, Any]) -> None:
        """Send a request's failure or cancellation record, unless it already completed.

        A request counts as completed only once its record was sent, so a
        record that fails to go out is retried by ``_report_unfinished_request``
        (the frontend ignores a second record for a settled request).

        Args:
            ctx: The context of the request's event.
            record: The record to send.
        """
        if ctx.result_sent:
            return
        try:
            await ctx.emit_result(record)
        except Exception:
            logger.exception(f"Error reporting the end of request {ctx.request_id}:")
        else:
            ctx.mark_result_sent()

    def _report_unfinished_request(
        self, ctx: EventContext, future: EventFuture
    ) -> None:
        """Complete a frontend request whose event ended without its task reporting it.

        That is an event cancelled before its task started, one whose handler
        could not be found, and one whose task failed to send its own record.
        A cancelled event whose task is still running is left to that task,
        which reports once the handler's final state changes went out.

        Args:
            ctx: The context of the event.
            future: The event's future, done.
        """
        if ctx.result_sent:
            return
        request_id = cast("str", ctx.request_id)
        if future.cancelled():
            if ctx.txid in self._tasks:
                return
            record = _cancelled_record(request_id)
        elif (ex := future.exception()) is not None:
            record = _error_record(request_id, ex)
        else:
            return
        ctx.mark_result_sent()
        task = asyncio.create_task(
            ctx.emit_result(record),
            name=f"reflex_unfinished_request|{ctx.token}|{ctx.txid}",
        )
        self._result_tasks.add(task)
        task.add_done_callback(self._finish_result_task)

    def _finish_result_task(self, task: asyncio.Task) -> None:
        """Forget a task that reported an unfinished request, logging its failure.

        Args:
            task: The finished task.
        """
        self._result_tasks.discard(task)
        if not task.cancelled() and (ex := task.exception()) is not None:
            logger.error(f"Error in {task.get_name()}:", exc_info=ex)

    def _create_event_task(
        self,
        *,
        entry: EventQueueEntry,
        registered_handler: RegisteredEventHandler,
    ) -> asyncio.Task:
        """Create and register an asyncio task for processing a single event.

        Args:
            entry: The event queue entry to process.
            registered_handler: The registered handler for the event.

        Returns:
            The created asyncio.Task.
        """
        coro = self._process_event_queue_entry(
            entry=entry, registered_handler=registered_handler
        )
        name = (
            f"{EVENT_TASK_PREFIX}{entry.event.name}|{entry.ctx.token}|{entry.ctx.txid}"
        )
        loop = asyncio.get_running_loop()
        if (
            sys.version_info >= (3, 12)
            and not registered_handler.handler.is_background
            and loop.get_task_factory() is None
        ):
            # Start a foreground handler synchronously instead of after another
            # loop iteration: the common event runs its handler and emits its
            # delta before its first real suspension point. Background tasks
            # keep the deferred start so their interleaving with later events
            # is unchanged, and a loop with a custom task factory keeps going
            # through it.
            task = asyncio.Task(coro, loop=loop, name=name, eager_start=True)
        else:
            task = asyncio.create_task(coro, name=name)
        if sys.version_info < (3, 12):
            task._event_ctx = entry.ctx  # pyright: ignore[reportAttributeAccessIssue]
        self._tasks[entry.ctx.txid] = task
        task.add_done_callback(self._finish_task)
        if registered_handler.handler.cancel is Cancel.ON_DISCONNECT:
            self._watch_disconnect(task, entry.ctx.token)
        return task

    def _watch_disconnect(
        self, task: asyncio.Task, token: str
    ) -> tuple[asyncio.Task, Callable[[asyncio.Task], Any]] | None:
        """Cancel ``task`` if ``token`` disconnects before ``task`` finishes.

        If ``(task, token)`` is already being watched on this processor, no
        duplicate watcher is created.

        Args:
            task: The event handler task to cancel on disconnect.
            token: The originating client token.

        Returns:
            ``(watcher, done_callback)`` if a new watcher task was created, or
            ``None`` if no watcher is needed or one already exists.
        """
        if self._token_manager is None or not token or task.done():
            return None
        key = (task, token)
        if key in self._watched_disconnects:
            return None
        disconnect_event = self._token_manager.when_token_disconnects(token)
        if disconnect_event.is_set():
            task.cancel()
            return None

        async def _cancel_on_disconnect() -> None:
            """Cancel the event handler task when the client disconnects."""
            await disconnect_event.wait()
            if not task.done():
                task.cancel()

        watcher = asyncio.create_task(
            _cancel_on_disconnect(),
            name=f"reflex_disconnect_watcher|{token}|{task.get_name()}",
        )
        self._watched_disconnects[key] = watcher
        self._disconnect_watchers.add(watcher)

        def _cleanup_watcher(_: asyncio.Task) -> None:
            """Remove the finished watcher from processor tracking."""
            self._disconnect_watchers.discard(watcher)
            if self._watched_disconnects.get(key) is watcher:
                del self._watched_disconnects[key]

        def _cancel_watcher(_: asyncio.Task) -> None:
            """Cancel the disconnect watcher when the watched task completes."""
            watcher.cancel()

        watcher.add_done_callback(_cleanup_watcher)
        task.add_done_callback(_cancel_watcher)
        return watcher, _cancel_watcher

    @contextlib.contextmanager
    def _watch_disconnect_scope(self, task: asyncio.Task, token: str) -> Iterator[None]:
        """Scope a disconnect watcher to an inline handler execution.

        Args:
            task: The executing asyncio task to cancel on disconnect.
            token: The originating client token.

        Yields:
            None.
        """
        watched = self._watch_disconnect(task, token)
        try:
            yield
        finally:
            if watched is not None:
                watcher, cancel_cb = watched
                task.remove_done_callback(cancel_cb)
                key = (task, token)
                if self._watched_disconnects.get(key) is watcher:
                    del self._watched_disconnects[key]
                watcher.cancel()

    def _enqueue_for_token(
        self,
        *,
        entry: EventQueueEntry,
        registered_handler: RegisteredEventHandler,
    ) -> None:
        """Append an event to the per-token queue and dispatch if idle.

        If no queue exists for the token yet, one is created. If this is
        the first (and therefore only) entry, a task is dispatched
        immediately.

        Args:
            entry: The event queue entry to enqueue.
            registered_handler: The registered handler for the event.
        """
        token = entry.ctx.token
        token_queue = self._token_queues.get(token)
        if token_queue is None:
            token_queue = self._token_queues[token] = collections.deque()
        token_queue.append((entry, registered_handler))
        if len(token_queue) == 1:
            self._dispatch_next_for_token(token, token_queue)

    def _dispatch_next_for_token(
        self,
        token: str,
        token_queue: collections.deque[tuple[EventQueueEntry, RegisteredEventHandler]],
    ) -> None:
        """Create a task for the first live entry in the per-token queue.

        Cancelled entries at the front are dropped, and a queue left empty is
        removed. A loop rather than recursion: it runs in a task's done
        callback, where a RecursionError from a long cancelled backlog would
        leave the token's queue stuck for good.

        Args:
            token: The client token whose queue to dispatch from.
            token_queue: The token's queue, as registered in _token_queues.
        """
        while token_queue:
            entry, registered_handler = token_queue[0]
            # Skip cancelled futures. Before a task exists, the only way a future
            # can be done is cancellation, and its _try_clean_future done callback
            # removes it from _futures, so a missing future also means the entry
            # was cancelled.
            future = self._futures.get(entry.ctx.txid)
            if future is not None and not future.cancelled():
                self._create_event_task(
                    entry=entry, registered_handler=registered_handler
                )
                return
            token_queue.popleft()
        del self._token_queues[token]

    async def _process_queue(self):
        """Process events from the queue in a task."""
        if (queue := self._queue) is None:
            msg = "Event processor is not running, call .start(...) first."
            raise RuntimeError(msg)
        with contextlib.suppress(*_QUEUE_SHUTDOWN_ERRORS):
            while True:
                entry = await queue.get()
                # A missing future means the entry was cancelled and already
                # cleaned up (see _dispatch_next_for_token).
                future = self._futures.get(entry.ctx.txid)
                if future is None or future.cancelled():
                    queue.task_done()
                    continue
                try:
                    try:
                        registered_handler = RegistrationContext.get().event_handlers[
                            entry.event.name
                        ]
                    except KeyError as ke:
                        msg = (
                            f"No registered handler found for event: {entry.event.name}"
                        )
                        raise KeyError(msg) from ke
                    if registered_handler.handler.is_background:
                        # Background events run immediately, bypassing per-token ordering.
                        self._create_event_task(
                            entry=entry, registered_handler=registered_handler
                        )
                    else:
                        # Sequential events go through the per-token queue.
                        self._enqueue_for_token(
                            entry=entry, registered_handler=registered_handler
                        )
                except Exception as ex:
                    # Log the error and continue processing the next events.
                    logger.exception(
                        f"Error processing event queue entry for {entry.event} [txid={entry.ctx.txid}]:"
                    )
                    # Nothing will run this event: fail its future, so whatever
                    # awaits it (a frontend request too) learns why instead of
                    # waiting forever. The log above already reported it.
                    if not future.done():
                        future.set_exception(ex)
                        future.exception()
                queue.task_done()
        if self._queue_task is asyncio.current_task():
            self._queue_task = None

    async def _handle_backend_exception(
        self, ex: Exception, ev_ctx: EventContext | None = None
    ) -> None:
        """Handle an exception raised during event processing by calling the backend exception handler if it exists.

        Args:
            ex: The exception that was raised.
            ev_ctx: The event context for the exception, if available. This will be set in the context variable when calling the exception handler.
        """
        if self.backend_exception_handler is not None:
            if ev_ctx is not None:
                EventContext.set(ev_ctx)
            self.backend_exception_handler(ex)

    async def _handle_raised_exception(
        self, ex: Exception, tb: TracebackType | None, ev_ctx: EventContext
    ) -> None:
        """Handle an event's exception with the traceback it was raised with.

        A caller awaiting the event's future (e.g. an upload stream) re-raises
        the exception before this runs. CPython's C ``asyncio.Future`` raises it
        there with a fresh traceback of the awaiting frames only, dropping the
        handler's frames (the pure-Python future would prepend them instead).

        Args:
            ex: The exception the event raised.
            tb: The traceback captured when the event's task finished.
            ev_ctx: The event context of the failed event.
        """
        await self._handle_backend_exception(ex.with_traceback(tb), ev_ctx=ev_ctx)

    def _finish_task(self, task: asyncio.Task):
        """Callback for finishing a _process_event_queue_entry task.

        This function is responsible for calling the backend exception handler
        if the task raised an exception, and logging any errors that occur
        during the process.

        Args:
            task: The task that finished.
        """
        if sys.version_info < (3, 12):
            # py3.11 compat
            task_ctx = task._event_ctx  # type: ignore[attr-defined]
        else:
            task_ctx = task.get_context().run(EventContext.get)
        self._tasks.pop(task_ctx.txid, None)
        future = self._futures.get(task_ctx.txid)
        # Before the next event starts: a handler started eagerly below can
        # supersede this one, which must not cancel a future still unresolved.
        handling_exception = task.done() and self._resolve_future(
            task, task_ctx, future
        )
        # Chain the next sequential event for this token if applicable.
        token_queue = self._token_queues.get(task_ctx.token)
        if token_queue and token_queue[0][0].ctx.txid == task_ctx.txid:
            token_queue.popleft()
            self._dispatch_next_for_token(task_ctx.token, token_queue)
        if handling_exception:
            return
        if future is not None:
            # The task is gone; clean up now in case the future resolved
            # earlier (e.g. external cancellation) and cleanup was deferred.
            self._try_clean_future(future)

    def _resolve_future(
        self, task: asyncio.Task, task_ctx: EventContext, future: EventFuture | None
    ) -> bool:
        """Propagate a finished task's outcome to its tracked future.

        Args:
            task: The finished task.
            task_ctx: The event context the task ran in.
            future: The future tracking the task, if still registered.

        Returns:
            True if a backend exception handler task was spawned and now owns
            the future's lifecycle, False otherwise.
        """
        try:
            result = task.result()
        except asyncio.CancelledError:
            if future is not None and not future.done():
                future.cancel()
        except Exception as ex:
            from reflex.utils import telemetry

            tb = ex.__traceback__
            if future is not None and not future.done():
                future.set_exception(ex)
                with contextlib.suppress(BaseException):
                    # Trigger the future to avoid warnings if the caller didn't wait.
                    future.result()
                if future.awaited:
                    # The caller awaiting the event received the exception:
                    # reporting is its failure path's, if it does not catch it.
                    return False
            telemetry.send_error(ex, context="backend")
            if (
                not task.get_name().startswith("reflex_backend_exception_handler|")
                and self.backend_exception_handler is not None
            ):
                # Create a new task in the same context to invoke the exception handler.
                t = self._tasks[task_ctx.txid] = asyncio.create_task(
                    self._handle_raised_exception(ex, tb, task_ctx),
                    name=f"reflex_backend_exception_handler|task=[{task.get_name()}]|{time.time()}",
                )
                if sys.version_info < (3, 12):
                    t._event_ctx = task_ctx  # pyright: ignore[reportAttributeAccessIssue]
                t.add_done_callback(self._finish_task)
                return True
            logger.exception(f"Error in {task.get_name()} [txid={task_ctx.txid}]:")
        else:
            if future is not None and not future.done():
                future.set_result(result)
        return False


__all__ = [
    "EventFuture",
    "EventProcessor",
    "EventQueueEntry",
]
