"""Mixin that allow tasks to run during the whole app lifespan."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import functools
import inspect
import logging
import time
from collections.abc import Callable, Coroutine, Sequence
from types import FunctionType
from typing import TYPE_CHECKING, Any, TypeVar, overload

from reflex_base.utils import console
from reflex_base.utils.exceptions import InvalidLifespanTaskTypeError
from reflex_base.utils.types import ASGIApp, Message, Scope
from starlette.applications import Starlette
from starlette.routing import _DefaultLifespan

from reflex.utils import prerequisites

from .mixin import AppMixin

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from typing_extensions import deprecated

_LifespanTaskT = TypeVar("_LifespanTaskT", bound="Callable | asyncio.Task")

# Seconds shutdown waits for cancelled lifespan tasks to finish their cleanup.
_LIFESPAN_TASK_CANCEL_TIMEOUT = 5

# Time shared by interruptible cleanup steps after cancellation, in seconds.
_FORCED_CLEANUP_TIMEOUT = 1.0

# FastAPI's lifespan that runs one lifespan inside another, and its closure
# cells holding them, inner first.
_FASTAPI_MERGED_LIFESPAN = "_merge_lifespan_context.<locals>.merged_lifespan"
_FASTAPI_MERGED_CONTEXTS = ("nested_context", "original_context")
# The runner FastAPI 0.166+ merges into every app's lifespan for lifespan-scoped
# dependencies.
_FASTAPI_LIFESPAN_DEPENDENCIES = "APIRouter._lifespan_dependencies"


def _get_task_name(task: asyncio.Task | Callable) -> str:
    """Get a display name for a lifespan task.

    Args:
        task: The task to get the name for.

    Returns:
        The name of the task.
    """
    if isinstance(task, asyncio.Task):
        return task.get_name()
    return task.__name__  # pyright: ignore[reportAttributeAccessIssue]


def _report_task_result(task: asyncio.Task) -> None:
    """Re-raise the outcome of a finished lifespan task so the event loop reports it.

    Args:
        task: The finished lifespan task.
    """
    task.result()


def _log_cleanup_error(task: asyncio.Task) -> None:
    """Log an error a lifespan task raised while handling its cleanup cancellation.

    Args:
        task: The finished lifespan task.
    """
    if not task.cancelled() and (exc := task.exception()) is not None:
        logger.error(
            f"Lifespan task {task.get_name()} failed during cleanup.", exc_info=exc
        )


async def _receive_message(
    app_task: asyncio.Task, sent: asyncio.Queue
) -> Message | None:
    """Wait for the next message an app sends on its lifespan scope.

    Args:
        app_task: The task running the app on the lifespan scope.
        sent: The queue of messages the app sent.

    Returns:
        The message, or None if the app returned without sending one.
    """
    getter = asyncio.ensure_future(sent.get())
    try:
        await asyncio.wait((getter, app_task), return_when=asyncio.FIRST_COMPLETED)
    finally:
        if not getter.done():
            getter.cancel()
    if getter.done() and not getter.cancelled():
        return getter.result()
    # Re-raise the error that ended the app.
    app_task.result()
    return None


def _is_fastapi_function(obj: object, qualname: str) -> bool:
    """Check whether an object is a given function of FastAPI's routing module.

    Args:
        obj: The object to check.
        qualname: The qualified name of the FastAPI function.

    Returns:
        Whether the object is that function, or a method bound from it.
    """
    return (
        getattr(obj, "__module__", None) == "fastapi.routing"
        and getattr(obj, "__qualname__", None) == qualname
    )


def _transformer_lifespans(transformer: Starlette) -> list[Callable]:
    """Get the lifespans a Starlette transformer runs, looking through FastAPI's merges.

    FastAPI merges an app's lifespan with those of the routers it includes and,
    since 0.166, with a runner for lifespan-scoped dependencies, so the lifespan
    passed to the app is only reachable through the merged one's closure. The
    dependency runner is FastAPI's own and is left out.

    Args:
        transformer: The Starlette transformer.

    Returns:
        The lifespans, outermost first.
    """
    lifespans = []
    pending = [transformer.router.lifespan_context]
    while pending:
        context = pending.pop()
        merged = getattr(context, "__wrapped__", None)
        if isinstance(merged, FunctionType) and _is_fastapi_function(
            merged, _FASTAPI_MERGED_LIFESPAN
        ):
            cells = dict(
                zip(merged.__code__.co_freevars, merged.__closure__ or (), strict=True)
            )
            if all(name in cells for name in _FASTAPI_MERGED_CONTEXTS):
                # Pushed inner first, so the outer lifespan is popped first.
                pending.extend(
                    cells[name].cell_contents for name in _FASTAPI_MERGED_CONTEXTS
                )
                continue
        if not _is_fastapi_function(context, _FASTAPI_LIFESPAN_DEPENDENCIES):
            lifespans.append(context)
    return lifespans


def _skipped_lifespan_hint(transformer: Starlette | None) -> str:
    """Describe the lifespan of a transformer that a failing wrapper skipped.

    Args:
        transformer: The Starlette transformer under the wrapper, if any.

    Returns:
        A sentence to append to the warning, or an empty string when the
        transformer has no lifespan to skip.
    """
    if transformer is None:
        return ""
    lifespans = [
        lifespan
        for lifespan in _transformer_lifespans(transformer)
        if not isinstance(lifespan, _DefaultLifespan)
    ]
    if not lifespans:
        return ""
    if len(lifespans) == 1 and (
        getattr(lifespans[0], "__module__", None) != "fastapi.routing"
    ):
        return (
            f" The lifespan of api_transformer {transformer!r} "
            f"({lifespans[0]!r}) may have been skipped."
        )
    # Several lifespans, or FastAPI's own, which can wrap zero or more user hooks.
    return (
        f" Wrapped api_transformer: {transformer!r}. "
        "Any startup or shutdown hooks configured on this app "
        "or its routers may have been skipped."
    )


@contextlib.asynccontextmanager
async def _run_asgi_lifespan(
    app: ASGIApp, server_scope: Scope, wrapped_transformer: Starlette | None
):
    """Send ASGI lifespan events to an app around the body of the context.

    Continue without lifespan when an app does not acknowledge startup. Log a
    warning with the traceback if the app raises before acknowledging startup.

    Args:
        app: The ASGI app.
        server_scope: The server's lifespan scope, whose ``state`` the app shares.
        wrapped_transformer: The Starlette transformer the app wraps, if any.

    Yields:
        None once the app has started.

    Raises:
        RuntimeError: If the app reports that its startup or shutdown failed.
    """
    received: asyncio.Queue[Message] = asyncio.Queue()
    sent: asyncio.Queue[Message] = asyncio.Queue()
    app_task = asyncio.ensure_future(app({**server_scope}, received.get, sent.put))
    # A failure is reported through the messages or re-raised from _receive_message.
    app_task.add_done_callback(lambda task: task.cancelled() or task.exception())
    try:
        await received.put({"type": "lifespan.startup"})
        try:
            message = await _receive_message(app_task, sent) or {"type": "no answer"}
        except Exception:
            logger.warning(
                "ASGI app %r raised during lifespan startup. "
                "Continuing without its lifespan. If this is HTTP middleware, "
                "pass non-HTTP scopes through "
                "(check scope['type'] before reading scope['path']).%s",
                app,
                _skipped_lifespan_hint(wrapped_transformer),
                exc_info=True,
            )
            yield
            return
        if message["type"] == "lifespan.startup.failed":
            msg = f"Lifespan startup of {app!r} failed: {message.get('message', '')}"
            raise RuntimeError(msg)
        if message["type"] != "lifespan.startup.complete":
            logger.info(
                f"ASGI lifespan appears unsupported by {app!r}: {message['type']}"
            )
            yield
            return
        try:
            yield
        finally:
            await received.put({"type": "lifespan.shutdown"})
            message = await _receive_message(app_task, sent)
            if message is not None and message["type"] == "lifespan.shutdown.failed":
                msg = (
                    f"Lifespan shutdown of {app!r} failed: {message.get('message', '')}"
                )
                raise RuntimeError(msg)
    finally:
        app_task.cancel()


class _Shutdown:
    """Unwind resources in order, sharing one deadline only on cancellation."""

    def __init__(self):
        self._time_left = _FORCED_CLEANUP_TIMEOUT
        self._remaining = 0

    @contextlib.asynccontextmanager
    async def step(
        self,
        cleanup: Callable[[], Coroutine[Any, Any, None]],
        action: str,
        *,
        best_effort: bool = False,
        durable: bool = False,
    ):
        """Run one cleanup without masking an earlier failure.

        Args:
            cleanup: Operation to run on exit.
            action: Description for logging a secondary failure.
            best_effort: Log ordinary errors even on a clean shutdown.
            durable: Let pending local writes finish even on forced shutdown.

        Yields:
            None until shutdown.
        """
        if not durable:
            self._remaining += 1
        try:
            yield
        except BaseException as exc:
            # Preserve the active exception and chain any new exit signal.
            try:
                if isinstance(exc, asyncio.CancelledError) and not durable:
                    await self._run_forced(cleanup, action)
                else:
                    await cleanup()
            except Exception:
                logger.exception("Error %s", action)
            raise
        else:
            try:
                await cleanup()
            except Exception:
                if not best_effort:
                    raise
                logger.exception("Error %s", action)
        finally:
            if not durable:
                self._remaining -= 1

    async def _run_forced(
        self, cleanup: Callable[[], Coroutine[Any, Any, None]], action: str
    ) -> None:
        """Reserve a share of the remaining time for each later resource.

        Args:
            cleanup: Operation to run on exit.
            action: Description of the cleanup step.
        """
        # Only interruptible work spends this budget. Disk writes must not
        # consume the time reserved for the final health client release.
        loop = asyncio.get_running_loop()
        start = loop.time()
        timeout = self._time_left / self._remaining
        cancelled_by_us = False

        # A Redis close may itself await work in a finally block after
        # cancellation. Bound the caller's wait independently of that work.
        async def run_cleanup():
            """Keep a child's exit signal from replacing the lifespan cancellation."""
            try:
                await cleanup()
            except BaseException as exc:
                if not (cancelled_by_us and isinstance(exc, asyncio.CancelledError)):
                    logger.exception("Error %s", action)

        task = asyncio.create_task(run_cleanup(), name=action)
        try:
            done, _ = await asyncio.wait([task], timeout=timeout)
        finally:
            self._time_left = max(0, self._time_left - (loop.time() - start))
            if not task.done():
                cancelled_by_us = task.cancel()
        if not done:
            logger.warning("Timed out %s during forced shutdown.", action)


@dataclasses.dataclass
class LifespanMixin(AppMixin):
    """A Mixin that allow tasks to run during the whole app lifespan.

    Attributes:
        lifespan_tasks: Set of lifespan tasks that are planned to run (deprecated).
    """

    _lifespan_tasks: dict[asyncio.Task | Callable, None] = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    _lifespan_tasks_started: bool = dataclasses.field(
        default=False, init=False, repr=False
    )

    if TYPE_CHECKING:
        # Static deprecation warning for IDE/type checkers.
        @property
        @deprecated("Use get_lifespan_tasks method instead.")
        def lifespan_tasks(self) -> frozenset[asyncio.Task | Callable]:
            """A copy of registered lifespan tasks (deprecated)."""
            ...

    else:

        @property
        def lifespan_tasks(self) -> frozenset[asyncio.Task | Callable]:
            """A copy of registered lifespan tasks.

            Returns:
                A frozenset of registered lifespan tasks.
            """
            # Runtime deprecation warning prints to the console when accessed.
            console.deprecate(
                feature_name="LifespanMixin.lifespan_tasks",
                reason="Use get_lifespan_tasks method instead to get a copy of registered lifespan tasks.",
                deprecation_version="0.9.0",
                removal_version="1.0",
            )
            return frozenset(self._lifespan_tasks)

    def get_lifespan_tasks(self) -> tuple[asyncio.Task | Callable, ...]:
        """Get a copy of currently registered lifespan tasks.

        Returns:
            A tuple of registered lifespan tasks.
        """
        return tuple(self._lifespan_tasks)

    def _is_lifespan_task_registered(self, lifespan: Callable) -> bool:
        """Check whether a transformer hook is registered as a Reflex task.

        Args:
            lifespan: The transformer hook to check.

        Returns:
            Whether the hook is registered.
        """
        try:
            return lifespan in self._lifespan_tasks
        except TypeError:
            # FastAPI accepts unhashable hooks, which cannot be task keys.
            return False

    @contextlib.asynccontextmanager
    async def _run_lifespan_tasks(self, starlette_app: Starlette):
        from reflex.istate.manager.disk import StateManagerDisk

        shutdown = _Shutdown()
        try:
            manager = self.state_manager  # pyright: ignore[reportAttributeAccessIssue]
        except (AttributeError, ValueError):
            manager = None
        health = shutdown.step(
            prerequisites.close_health_redis, "closing the health-check redis client"
        )
        disk = isinstance(manager, StateManagerDisk)
        state = (
            shutdown.step(manager.close, "flushing state", durable=disk)
            if manager is not None
            else contextlib.nullcontext()
        )
        # Exit in reverse order. Release the independent health client before
        # waiting for a disk drain, which intentionally has no deadline.
        outer, inner = (state, health) if disk else (health, state)
        async with (
            outer,
            inner,
            shutdown.step(
                self._close_tokens, "closing the token manager", best_effort=True
            ),
            shutdown.step(
                self._disconnect_tokens, "disconnecting tokens", best_effort=True
            ),
            self._run_registered_tasks(starlette_app),
        ):
            yield

    @contextlib.asynccontextmanager
    async def _run_registered_tasks(self, starlette_app: Starlette):
        """Run registered tasks and cancel remaining tasks on shutdown.

        Args:
            starlette_app: The application supplied to registered tasks.

        Yields:
            None while the application is running.
        """
        self._lifespan_tasks_started = True
        running_tasks = []
        try:
            async with contextlib.AsyncExitStack() as stack:
                for task in self._lifespan_tasks:
                    task_name = _get_task_name(task)
                    run_msg = f"Started lifespan task: {task_name} as {{type}}"
                    if isinstance(task, asyncio.Task):
                        running_tasks.append(task)
                    else:
                        signature = inspect.signature(task)
                        if "app" in signature.parameters:
                            task = functools.partial(task, app=self)
                        if "starlette_app" in signature.parameters:
                            task = functools.partial(task, starlette_app=starlette_app)
                        t_ = task()
                        if isinstance(t_, contextlib._AsyncGeneratorContextManager):
                            await stack.enter_async_context(t_)
                            logger.debug(run_msg.format(type="asynccontextmanager"))
                        elif isinstance(t_, Coroutine):
                            task_ = asyncio.create_task(
                                t_,
                                name=f"reflex_lifespan_task|{task_name}|{time.time()}",
                            )
                            task_.add_done_callback(_report_task_result)
                            running_tasks.append(task_)
                            logger.debug(run_msg.format(type="coroutine"))
                        else:
                            logger.debug(run_msg.format(type="function"))
                yield
        finally:
            for task in running_tasks:
                # A task that ended before cleanup was reported by its callback.
                if task.done():
                    continue
                logger.debug(f"Canceling lifespan task: {task}")
                # Cancellation by cleanup is expected, so it is not reported.
                task.remove_done_callback(_report_task_result)
                task.add_done_callback(_log_cleanup_error)
                task.cancel(msg="lifespan_cleanup")
            if cancelled := [task for task in running_tasks if not task.done()]:
                _, pending = await asyncio.wait(
                    cancelled, timeout=_LIFESPAN_TASK_CANCEL_TIMEOUT
                )
                for task in pending:
                    logger.warning(
                        f"Lifespan task {task.get_name()} did not stop within "
                        f"{_LIFESPAN_TASK_CANCEL_TIMEOUT} seconds of cancellation."
                    )

    async def _disconnect_tokens(self) -> None:
        """Disassociate socket IDs and tokens so clients can reconnect."""
        if namespace := getattr(self, "event_namespace", None):
            await namespace._token_manager.disconnect_all()

    async def _close_tokens(self) -> None:
        """Release token subscriptions even if disconnecting was interrupted."""
        if namespace := getattr(self, "event_namespace", None):
            await namespace._token_manager.close()

    @contextlib.asynccontextmanager
    async def _run_lifespan(
        self,
        starlette_app: Starlette,
        asgi_apps: Sequence[tuple[ASGIApp, Starlette | None]],
        scope: Scope,
    ):
        """Run the lifespan tasks, then the ASGI lifespan protocol of each app.

        Shutdown runs in reverse order, so the apps stop before the tasks.

        Args:
            starlette_app: The Starlette app passed to tasks accepting ``starlette_app``.
            asgi_apps: The apps to send lifespan events to, in startup order, each
                with the Starlette transformer it wraps, if any.
            scope: The server's lifespan scope, whose ``state`` the apps share.

        Yields:
            None once every lifespan has started.
        """
        async with contextlib.AsyncExitStack() as stack:
            await stack.enter_async_context(self._run_lifespan_tasks(starlette_app))
            for asgi_app, wrapped_transformer in asgi_apps:
                await stack.enter_async_context(
                    _run_asgi_lifespan(asgi_app, scope, wrapped_transformer)
                )
            yield

    @overload
    def register_lifespan_task(
        self, task: _LifespanTaskT, **task_kwargs
    ) -> _LifespanTaskT: ...

    @overload
    def register_lifespan_task(
        self, task: None = None, **task_kwargs
    ) -> Callable[[_LifespanTaskT], _LifespanTaskT]: ...

    def register_lifespan_task(
        self,
        task: Callable | asyncio.Task | None = None,
        **task_kwargs,
    ):
        """Register a task to run during the lifespan of the app.

        Supports three call shapes:
            - `app.register_lifespan_task(fn, **kwargs)` — direct call.
            - `@app.register_lifespan_task` — bare decorator.
            - `@app.register_lifespan_task(**kwargs)` — parameterized decorator.

        Args:
            task: The task to register, or None to return a decorator.
            **task_kwargs: The kwargs of the task.

        Returns:
            The original task when called with a task, or a decorator when
            called without one.

        Raises:
            InvalidLifespanTaskTypeError: If the task is a generator function.
            RuntimeError: If lifespan tasks are already running.
        """
        if task is None:
            return functools.partial(self.register_lifespan_task, **task_kwargs)

        if self._lifespan_tasks_started:
            msg = (
                f"Cannot register lifespan task {_get_task_name(task)!r} after "
                "lifespan has started. Register all tasks before the app starts."
            )
            raise RuntimeError(msg)
        if inspect.isgeneratorfunction(task) or inspect.isasyncgenfunction(task):
            msg = f"Task {task.__name__} of type generator must be decorated with contextlib.asynccontextmanager."
            raise InvalidLifespanTaskTypeError(msg)

        task_name = _get_task_name(task)
        registered_task = task
        if task_kwargs:
            if isinstance(task, asyncio.Task):
                msg = f"Task {task_name!r} of type asyncio.Task cannot be registered with kwargs."
                raise InvalidLifespanTaskTypeError(msg)
            registered_task = functools.partial(task, **task_kwargs)
            functools.update_wrapper(registered_task, task)
        self._lifespan_tasks[registered_task] = None
        logger.debug(f"Registered lifespan task: {task_name}")
        return task
