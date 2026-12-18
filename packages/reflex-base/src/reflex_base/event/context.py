"""The context and associated metadata for handling an event."""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import dataclasses
import functools
import logging
import os
import sys
import threading
import weakref
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Protocol

from reflex_base import otel
from reflex_base.context.base import BaseContext
from reflex_base.session import SessionToken, authorize
from reflex_base.state.proxy import _tree_lock_of
from reflex_base.utils.compat import MISSING_TYPE
from reflex_base.utils.exceptions import SessionAuthorizationError
from reflex_base.utils.format import to_snake_case

if TYPE_CHECKING:
    from opentelemetry.context import Context

    from reflex.app_mixins.middleware import MiddlewareMixin
    from reflex.istate.manager import StateManager
    from reflex.state import BaseState
    from reflex_base.event import Event
    from reflex_base.event.processor.browser_calls import ClientToken
    from reflex_base.event.processor.future import EventFuture
    from reflex_base.state.token import StateToken


logger = logging.getLogger(__name__)

# How many rounds in a row the release may find blocks sharing the lock before
# it warns that a task keeps the event open.
SHARER_ROUNDS_WARNING = 10

# The task taking or releasing a state lock through `modify_state`. A task it
# starts meanwhile, like one resolving a computed var of the delta, inherits it.
_locking_task: contextvars.ContextVar[asyncio.Task | None] = contextvars.ContextVar(
    "_locking_task", default=None
)


@functools.lru_cache
def get_name(cls: type | Callable) -> str:
    """Get the name of the state/func.

    Returns:
        The name of the state/func.
    """
    module = cls.__module__.replace(".", "___")
    qualname = getattr(cls, "__qualname__", cls.__name__).replace(".", "___")
    return to_snake_case(f"{module}___{qualname}")


def _new_txid() -> str:
    """Generate a transaction id.

    Returns:
        12 random hex digits, the same 48 random bits as ``uuid4().hex[:12]``.
    """
    return os.urandom(6).hex()


class EnqueueProtocol(Protocol):
    """Protocol for the enqueue function in the event context."""

    async def __call__(self, token: str, *events: Event) -> Sequence[EventFuture]:
        """Enqueue an event handler to be executed.

        Args:
            token: The client token associated with the event.
            events: The events to enqueue.

        Returns:
            One future per event, each resolving to its handler's return value.
        """
        ...


class EmitEventProtocol(Protocol):
    """Protocol for the emit_event function in the event context."""

    async def __call__(self, token: str, *events: Event) -> Any:
        """Emit an event to be processed immediately.

        Args:
            token: The client token associated with the event.
            events: The events to emit.
        """
        ...


class CallFrontendProtocol(Protocol):
    """Protocol for the call_frontend function in the event context."""

    async def __call__(
        self, token: ClientToken, event: Event, timeout: float | None
    ) -> Any:
        """Run a frontend event in the browser and wait for its result.

        Args:
            token: The client token whose browser runs the event.
            event: The frontend event to run.
            timeout: Seconds to wait for the result, or None to wait until it arrives.
        """
        ...


class EmitDeltaProtocol(Protocol):
    """Protocol for the emit_delta function in the event context."""

    async def __call__(
        self,
        token: str,
        delta: Mapping[str, Mapping[str, Any]],
    ) -> Any:
        """Emit a delta to the frontend.

        Args:
            token: The client token to emit the delta to.
            delta: The deltas to emit, mapping client tokens to variable updates.
        """
        ...


class EmitResultProtocol(Protocol):
    """Protocol for the emit_result function in the event context."""

    async def __call__(
        self,
        token: str,
        results: Sequence[Mapping[str, Any]],
        delta: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> Any:
        """Emit result records to the frontend, with the delta that precedes them.

        Args:
            token: The client token to emit the records to.
            results: The result records, each keyed by the request id it answers.
            delta: A delta to apply before the records, in the same message.
        """
        ...


class WatchDisconnectProtocol(Protocol):
    """Protocol for scoping a disconnect watcher to an executing task."""

    def __call__(
        self,
        task: asyncio.Task,
        token: str,
    ) -> contextlib.AbstractContextManager[None]:
        """Watch ``token`` for disconnect while ``task`` executes inside the block.

        Args:
            task: The executing asyncio task to cancel on disconnect.
            token: The originating client token.
        """
        ...


@dataclasses.dataclass(eq=False, slots=True)
class StateLocks:
    """The state locks an event context holds, making those states writable in it."""

    # The root state of each locked tree, and the task that took the lock, by token.
    held: dict[str, tuple[Any, asyncio.Task | None]] = dataclasses.field(
        default_factory=dict
    )

    # The token of each locked tree, by the id of its root state.
    held_roots: dict[int, str] = dataclasses.field(default_factory=dict)

    # Whether a state lock was taken by entering a state (`async with state`).
    entered: bool = False

    # While the lock on the context's token is shared, like a regular
    # handler's with the tasks it starts, a future for each `async with` block
    # of another task sharing it, done when the block exits, and that task. The
    # lock is released once none is left. None while it is not shared.
    sharers: dict[asyncio.Future[None], asyncio.Task | None] | None = None

    # The states entered in this context, by id and entering task: how many
    # times, the exit stack releasing the lock taken entering it (None if held
    # already) and each state put into the locked tree with the instance it
    # replaced there, the entered state first.
    entered_states: dict[tuple[int, Any], list[Any]] = dataclasses.field(
        default_factory=dict
    )

    # The latest state of each class that `get_state` returned while its tree
    # was not locked, for as long as something refers to it. Entering a state
    # of its tree puts it into the locked tree as well. One instance per
    # class: two would both take the place of the same state in that tree.
    fetched: weakref.WeakValueDictionary[type, Any] = dataclasses.field(
        default_factory=weakref.WeakValueDictionary
    )

    # How many locks each task is taking, holding or releasing through this
    # context. A state the framework gets meanwhile is not one a handler
    # fetched, even before the lock is recorded as held and after its release.
    locking: dict[asyncio.Task | None, int] = dataclasses.field(default_factory=dict)

    def taking_part(self) -> bool:
        """Whether the running task takes, holds or releases a lock through this context.

        A task started by one while it takes or releases the lock, like one
        resolving a computed var of the delta, takes part in it too. A task
        started while the lock is held does not.

        Returns:
            True if the running task or the task that started it is locking.
        """
        locking = self.locking
        return bool(locking) and (
            asyncio.current_task() in locking or _locking_task.get() in locking
        )

    def holds(self, root: Any) -> bool:
        """Whether a state tree is locked.

        Args:
            root: The root state of the tree.

        Returns:
            True if the lock on the tree is held.
        """
        return id(root) in self.held_roots

    def hold(
        self, token: str, root: Any, task: asyncio.Task | None
    ) -> tuple[Any, asyncio.Task | None] | None:
        """Record the lock on a token's tree as held.

        Args:
            token: The locked token.
            root: The root state of the tree.
            task: The task that took the lock.

        Returns:
            What was held for the token before, to restore on release.
        """
        previous = self.held.get(token)
        if previous is not None:
            del self.held_roots[id(previous[0])]
        self.held[token] = (root, task)
        self.held_roots[id(root)] = token
        return previous

    def release(
        self, token: str, previous: tuple[Any, asyncio.Task | None] | None
    ) -> None:
        """Record the lock on a token's tree as released.

        Args:
            token: The released token.
            previous: What was held for the token before, returned by hold().
        """
        root, _ = self.held.pop(token)
        self.held_roots.pop(id(root), None)
        if previous is not None:
            self.held[token] = previous
            self.held_roots[id(previous[0])] = token

    def replace_root(self, old: Any, new: Any) -> None:
        """Make the lock held on a tree cover a new root state taking its place.

        Args:
            old: The root state being replaced.
            new: The root state replacing it.
        """
        if (token := self.held_roots.pop(id(old), None)) is not None:
            self.held[token] = (new, self.held[token][1])
            self.held_roots[id(new)] = token


def _authorize_server_access(session: SessionToken | None, client_token: str) -> None:
    """Check that server code may access the state of a client token.

    Like ``authorize``, but when no session is in scope the error says how to
    pass one. An upload checks with ``authorize`` itself, so the rejection it
    shows the browser stays plain.

    Args:
        session: The session in scope, or None if there is none.
        client_token: The client token whose state is requested.

    Raises:
        SessionAuthorizationError: If enforcement rejects the client token.
    """
    try:
        authorize(session, client_token)
    except SessionAuthorizationError:
        if session is not None:
            raise
        msg = (
            "No session authorizes this client token: the code runs outside any "
            "request or event, such as in a plain thread or an executor, or its "
            "request has no valid session cookie. Pass the session that owns the "
            "client token as session_token, or SessionToken.SYSTEM for trusted "
            "server-side work."
        )
        raise SessionAuthorizationError(msg) from None


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True, eq=False)
class EventContext(BaseContext):
    """The context for an event."""

    # Identifies the client session.
    token: str

    # Validated browser session, or SYSTEM for trusted server-side work.
    session_token: SessionToken | None = dataclasses.field(default=None, repr=False)

    # Manages persistence of state across events.
    state_manager: StateManager = dataclasses.field(repr=False)

    # Function responsible for enqueuing an event handler to be executed.
    enqueue_impl: EnqueueProtocol = dataclasses.field(repr=False)

    # Each event is associated with a top-level transaction id. Empty for a
    # context that belongs to no event, like an event processor's root context.
    txid: str = dataclasses.field(default_factory=_new_txid)
    # The txid of another EventContext that enqueued this context's event, or
    # None for a top-level event.
    parent_txid: str | None = None

    emit_delta_impl: EmitDeltaProtocol | None = dataclasses.field(
        default=None, repr=False
    )
    emit_event_impl: EmitEventProtocol | None = dataclasses.field(
        default=None, repr=False
    )
    emit_result_impl: EmitResultProtocol | None = dataclasses.field(
        default=None, repr=False
    )
    # The id the frontend gave the event it dispatched, so the values its
    # handler yields or returns can be routed back to the caller. Kept apart
    # from txid, which keys processor bookkeeping and must not be chosen by a
    # client. Never inherited by fork(): chained events report nothing.
    request_id: str | None = None
    # Whether the request's completion record was already sent with the
    # handler's final delta, so the event processor does not send another.
    result_sent: bool = dataclasses.field(default=False, init=False, repr=False)
    # None when no frontend is attached.
    call_frontend_impl: CallFrontendProtocol | None = dataclasses.field(
        default=None, repr=False
    )
    # Scopes a disconnect watcher to an executing task for inline handlers.
    watch_disconnect_impl: WatchDisconnectProtocol | None = dataclasses.field(
        default=None, repr=False
    )
    # The app middleware an event passes through before its handler runs,
    # whether it is queued or awaited inline.
    middleware: MiddlewareMixin | None = dataclasses.field(default=None, repr=False)
    # The tasks running an awaited handler inline on the locked tree. The
    # lock is released only once they are done, so a task spawned from a
    # handler cannot keep writing to the tree after the lock is gone.
    inline_tasks: set[asyncio.Task] = dataclasses.field(
        default_factory=set, init=False, repr=False
    )
    # OpenTelemetry context active when this event was enqueued (None when tracing is off).
    otel_context: Context | None = dataclasses.field(default=None, repr=False)

    # Routing data of the event being processed. Inherited by fork(), so an
    # event a handler yields resolves against the view that produced it.
    router_data: dict[str, Any] = dataclasses.field(default_factory=dict, repr=False)

    # The state locks held in this context. Not inherited by fork().
    state_locks: StateLocks = dataclasses.field(
        default_factory=StateLocks, init=False, repr=False
    )

    @contextlib.asynccontextmanager
    async def modify_state(
        self,
        token: StateToken,
        *,
        with_links: bool = True,
        shared: bool = False,
        **context: Any,
    ) -> AsyncIterator[Any]:
        """Hold the lock on a state tree; its states are writable in this context meanwhile.

        Binds the tree to this context, so its states are read-only once the lock
        is released, and entering one of them takes the lock again here. This
        context is the active one while the lock is held.

        Args:
            token: The token of the state to modify.
            with_links: Whether to patch in the linked states of the tree.
            shared: Whether the tasks this one starts share the lock, entering
                a state without waiting for it, for a lock held throughout an
                event they may be awaited in. It is released once they exit.
            **context: The state modification context.

        Yields:
            The root state of the locked tree.
        """
        manager = self.state_manager
        modify = manager.modify_state_with_links if with_links else manager.modify_state
        reset = (
            self._context_var.set(self)
            if self._context_var.get(None) is not self
            else None
        )
        locks = self.state_locks
        task = asyncio.current_task()
        locks.locking[task] = locks.locking.get(task, 0) + 1
        previous_locking_task = _locking_task.get()
        _locking_task.set(task)
        try:
            async with modify(token, **context) as root:
                # The states of the tree are writable in this context while
                # it owns their lock.
                tree_lock = _tree_lock_of(root)
                tree_lock.bound = self
                tree_lock.token = token.ident
                previous_owner = tree_lock.owner
                tree_lock.owner = self
                previous = locks.hold(token.ident, root, task)
                if shared:
                    locks.sharers = {}
                # Only while the lock is taken and released: a task started
                # by the body does not take part in it.
                _locking_task.set(previous_locking_task)
                try:
                    yield root
                finally:
                    _locking_task.set(task)
                    try:
                        if token.ident == self.token:
                            await self._finish_inline_tasks()
                    finally:
                        if shared:
                            locks.sharers = None
                        locks.release(token.ident, previous)
                        tree_lock.owner = previous_owner
        finally:
            # Not reset with a token: a lock taken by a task resolving the
            # delta is released by the task that started it, in its context.
            _locking_task.set(previous_locking_task)
            if locks.locking[task] == 1:
                del locks.locking[task]
            else:
                locks.locking[task] -= 1
            if reset is not None:
                self._context_var.reset(reset)

    @property
    def locked_root(self) -> BaseState | None:
        """The root of the state tree this context holds its token's lock on.

        An awaited handler runs inline on it; with no lock held, the handler is
        enqueued instead.

        Returns:
            The locked root state, or None while the lock is not held.
        """
        held = self.state_locks.held.get(self.token)
        return None if held is None else held[0]

    def __post_init__(self) -> None:
        """Validate the requested client state against the session.

        Raises:
            SessionAuthorizationError: If enforcement rejects the client token.
        """
        _authorize_server_access(self.session_token, self.token)

    def fork(
        self,
        token: str | None = None,
        router_data: dict[str, Any] | None = None,
        *,
        request_id: str | None = None,
        session_token: SessionToken | MISSING_TYPE | None = dataclasses.MISSING,
    ) -> EventContext:
        """Return a new EventContext with the specified fields replaced.

        Args:
            token: The client token for the new context.
            router_data: The routing data for the new context, inherited from this context if empty.
            request_id: The frontend's id for the new context's event, if it has one.
            session_token: The session to use, or omitted to inherit this context's session.

        Returns:
            A new EventContext with the specified fields replaced.

        Raises:
            SessionAuthorizationError: If the new context's session does not
                authorize its client token, under ``REFLEX_SESSION_TOKEN_MODE=enforce``.
        """
        return type(self)(
            token=self.token if token is None else token,
            session_token=self.session_token
            if session_token is dataclasses.MISSING
            else session_token,
            # Forks of a context without a txid are top-level events.
            parent_txid=self.txid or None,
            state_manager=self.state_manager,
            enqueue_impl=self.enqueue_impl,
            emit_delta_impl=self.emit_delta_impl,
            emit_event_impl=self.emit_event_impl,
            emit_result_impl=self.emit_result_impl,
            request_id=request_id,
            call_frontend_impl=self.call_frontend_impl,
            watch_disconnect_impl=self.watch_disconnect_impl,
            middleware=self.middleware,
            router_data=router_data or self.router_data,
            otel_context=otel.capture_context(),
        )

    def mark_result_sent(self) -> None:
        """Record that the request's completion record went out with the final delta."""
        object.__setattr__(self, "result_sent", True)

    async def _finish_inline_tasks(self) -> None:
        """Wait for the inline handler runs started under the lock and the blocks sharing it.

        A handler run that another task started inline (``asyncio.ensure_future``
        on a handler) still holds references to the locked tree, so the lock
        stays held until it finishes, like until a block sharing the lock
        exits. When the releasing task is being cancelled, those runs and the
        tasks of those blocks are cancelled too.

        Raises:
            CancelledError: If the waiting task was cancelled meanwhile, once
                nothing is left using the tree.
        """
        current = asyncio.current_task()
        # A task already being cancelled (the cancellation arrived inside
        # the locked block) is not interrupted again while it waits, so the
        # runs it waits for are cancelled up front.
        cancelling = current is not None and current.cancelling()
        cancelled = None
        # The tasks the latest cancellation was passed on to: one entering the
        # state again to clean up is cancelled again only by another.
        notified: set[asyncio.Task | None] = set()
        # Drain until nothing is left: a run or a block may start another
        # of either while the earlier ones are awaited.
        sharer_rounds = 0
        while pending := {
            **{t: t for t in self.inline_tasks if t is not current and not t.done()},
            **(self.state_locks.sharers or {}),
        }:
            if self.state_locks.sharers:
                sharer_rounds += 1
                if sharer_rounds == SHARER_ROUNDS_WARNING:
                    names = ", ".join(
                        sorted(
                            task.get_name()
                            for task in self.state_locks.sharers.values()
                            if task is not None
                        )
                    )
                    logger.warning(
                        f"An event is still waiting after {SHARER_ROUNDS_WARNING} "
                        f"`async with self` blocks of task(s) {names}, and the "
                        "client's next event waits for it. A task that enters "
                        "the state again right after leaving it keeps the event "
                        "open: wait between the blocks, for example with "
                        "`await asyncio.sleep(0.01)` (a single "
                        "`await asyncio.sleep(0)` is not enough), or run "
                        "long-running work in a background event."
                    )
            else:
                sharer_rounds = 0
            if cancelling or cancelled:
                for task in {*pending.values()} - notified:
                    notified.add(task)
                    if task is not None:
                        task.cancel()
            try:
                await asyncio.wait(pending)
            except asyncio.CancelledError as err:
                cancelled = err
                notified.clear()
                continue
            for done in pending:
                if not done.cancelled() and (error := done.exception()) is not None:
                    # Retrieving the exception keeps asyncio from reporting
                    # it as unretrieved; keep it visible.
                    logger.error(
                        f"Inline event handler task {pending[done].get_name()} failed:",
                        exc_info=error,
                    )
        if cancelled is not None:
            raise cancelled

    async def emit_delta(self, delta: Mapping[str, Mapping[str, Any]]) -> None:
        """Emit a delta to the frontend.

        Args:
            delta: The deltas to emit, mapping client tokens to variable updates.
        """
        if self.emit_delta_impl is not None:
            await self.emit_delta_impl(self.token, delta)

    async def emit_event(self, *events: Event) -> None:
        """Emit an event to be processed on the frontend.

        If no such handler exists, the event will not be processed.

        Args:
            events: The events to emit.
        """
        if self.emit_event_impl is not None:
            await self.emit_event_impl(self.token, *events)

    async def emit_result(
        self,
        *records: Mapping[str, Any],
        delta: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Emit result records to the frontend, after the delta that precedes them.

        Without a result channel (a context not connected to a frontend), the
        records are dropped and the delta is emitted on its own.

        Args:
            records: The result records, each keyed by the request id it answers.
            delta: A delta to apply before the records, in the same message.
        """
        if self.emit_result_impl is not None:
            await self.emit_result_impl(self.token, records, delta)
        elif delta:
            await self.emit_delta(delta)

    async def enqueue(self, *event: Event) -> Sequence[EventFuture]:
        """Enqueue an event handler to be executed.

        Args:
            event: The event to enqueue.

        Returns:
            One future per event, each resolving to its handler's return value.
        """
        return await self.enqueue_impl(self.token, *event)


_start_thread = threading.Thread.start


def _start_thread_without_event_context(self: threading.Thread) -> None:
    """Start a thread that inherits every contextvar of its starter but the EventContext.

    Where a new thread starts with a copy of the contextvars of the code that
    starts it (``sys.flags.thread_inherit_context``, the default on
    free-threaded builds), a thread or an executor's worker started during a
    request or a lifespan task would keep that session for its whole life, and
    authorize it for all the work it runs later. Without the EventContext, the
    code in such a thread has no session, as on every other build. A thread
    given a context runs in that context.

    Args:
        self: The thread to start.
    """
    if EventContext._context_var.get(None) is None:
        _start_thread(self)
    else:
        contextvars.Context().run(_start_thread_in, self, contextvars.copy_context())


def _start_thread_in(thread: threading.Thread, inherited: contextvars.Context) -> None:
    """Set the inherited contextvars but the EventContext here, then start a thread.

    Args:
        thread: The thread to start.
        inherited: The context of the code that starts the thread.
    """
    event_context = EventContext._context_var
    for var, value in inherited.items():
        if var is not event_context:
            var.set(value)
    _start_thread(thread)


# The flag exists from Python 3.14; before it, threads start with an empty context.
if getattr(sys.flags, "thread_inherit_context", False):
    threading.Thread.start = _start_thread_without_event_context
