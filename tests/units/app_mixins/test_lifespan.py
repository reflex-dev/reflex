"""Unit tests for lifespan app mixin behavior."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

import pytest
from reflex_base.state.token import StateToken
from reflex_base.utils.exceptions import InvalidLifespanTaskTypeError
from reflex_base.utils.types import Receive, Scope, Send
from starlette.applications import Starlette

from reflex.app_mixins.lifespan import LifespanMixin, _transformer_lifespans
from reflex.istate.manager.disk import StateManagerDisk
from reflex.utils.token_manager import RedisTokenManager, SocketRecord


def test_register_lifespan_task_can_be_used_as_decorator():
    """Bare decorator registers the task and preserves the name binding."""
    mixin = LifespanMixin()

    @mixin.register_lifespan_task
    def polling_task() -> str:
        return "ok"

    assert polling_task() == "ok"
    assert polling_task in mixin.get_lifespan_tasks()


def test_register_lifespan_task_with_kwargs_can_be_used_as_decorator():
    """Decorator-with-kwargs registers a partial that applies the kwargs."""
    mixin = LifespanMixin()

    @mixin.register_lifespan_task(timeout=10)
    def check_for_updates(timeout: int) -> int:
        return timeout

    assert check_for_updates(timeout=4) == 4

    (registered_task,) = mixin.get_lifespan_tasks()
    assert not isinstance(registered_task, asyncio.Task)
    assert registered_task() == 10


@pytest.mark.asyncio
async def test_register_lifespan_task_rejects_kwargs_for_asyncio_task():
    """Registering kwargs against an asyncio.Task raises a clear error."""
    mixin = LifespanMixin()
    task = asyncio.create_task(asyncio.sleep(0), name="scheduled-lifespan-task")

    try:
        with pytest.raises(
            InvalidLifespanTaskTypeError,
            match=r"of type asyncio\.Task cannot be registered with kwargs",
        ):
            mixin.register_lifespan_task(task, timeout=10)
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


@pytest.mark.asyncio
async def test_lifespan_task_app_param_receives_reflex_app_instance():
    """Lifespan tasks should receive the Reflex app instance, not Starlette."""
    mixin = LifespanMixin()
    received: dict[str, object] = {}

    def lifespan_task(app):
        """Record the app argument injected by the lifespan runner."""
        received["app"] = app

    mixin.register_lifespan_task(lifespan_task)

    async with mixin._run_lifespan_tasks(Starlette()):
        await asyncio.sleep(0)

    assert received["app"] is mixin


@pytest.mark.asyncio
async def test_lifespan_task_starlette_app_param_receives_starlette_instance():
    """Lifespan tasks should receive the Starlette app when requested."""
    mixin = LifespanMixin()
    received: dict[str, object] = {}
    starlette_app = Starlette()

    def lifespan_task(starlette_app):
        """Record the Starlette app argument injected by the lifespan runner.

        Args:
            starlette_app: Starlette app object injected by the lifespan runner.
        """
        received["starlette_app"] = starlette_app

    mixin.register_lifespan_task(lifespan_task)

    async with mixin._run_lifespan_tasks(starlette_app):
        await asyncio.sleep(0)

    assert received["starlette_app"] is starlette_app


@pytest.mark.asyncio
async def test_lifespan_task_both_app_and_starlette_app_params_are_injected():
    """Lifespan tasks should receive both app and starlette_app when declared."""
    mixin = LifespanMixin()
    received: dict[str, object] = {}
    starlette_app = Starlette()

    def lifespan_task(app, starlette_app):
        """Record both injected app objects from the lifespan runner.

        Args:
            app: Reflex app object injected by the lifespan runner.
            starlette_app: Starlette app object injected by the lifespan runner.
        """
        received["app"] = app
        received["starlette_app"] = starlette_app

    mixin.register_lifespan_task(lifespan_task)

    async with mixin._run_lifespan_tasks(starlette_app):
        await asyncio.sleep(0)

    assert received["app"] is mixin
    assert received["starlette_app"] is starlette_app


@pytest.mark.asyncio
async def test_lifespan_shutdown_closes_health_redis(mocker):
    """Lifespan shutdown releases the cached health-check redis client."""
    close = mocker.patch(
        "reflex.utils.prerequisites.close_health_redis", new_callable=mocker.AsyncMock
    )
    mixin = LifespanMixin()

    async with mixin._run_lifespan_tasks(Starlette()):
        close.assert_not_awaited()

    close.assert_awaited_once()


@pytest.mark.asyncio
async def test_lifespan_shutdown_closes_health_redis_after_state_manager_error(mocker):
    """A state manager that fails to close still releases the health-check client."""
    close = mocker.patch(
        "reflex.utils.prerequisites.close_health_redis", new_callable=mocker.AsyncMock
    )
    mixin = LifespanMixin()
    mixin.state_manager = mocker.Mock(  # pyright: ignore[reportAttributeAccessIssue]
        close=mocker.AsyncMock(side_effect=OSError("disk full"))
    )

    with pytest.raises(OSError, match=r"^disk full$"):
        async with mixin._run_lifespan_tasks(Starlette()):
            pass

    close.assert_awaited_once()


@pytest.mark.asyncio
async def test_lifespan_shutdown_reports_state_manager_error_over_redis_error(
    mocker, caplog
):
    """A failed redis release is logged, and the state manager's error is raised."""
    redis_error = ConnectionError("redis gone")
    close = mocker.patch(
        "reflex.utils.prerequisites.close_health_redis",
        new_callable=mocker.AsyncMock,
        side_effect=redis_error,
    )
    mixin = LifespanMixin()
    mixin.state_manager = mocker.Mock(  # pyright: ignore[reportAttributeAccessIssue]
        close=mocker.AsyncMock(side_effect=OSError("disk full"))
    )

    with pytest.raises(OSError, match=r"^disk full$"):
        async with mixin._run_lifespan_tasks(Starlette()):
            pass

    close.assert_awaited_once()
    assert [
        (record.levelno, record.getMessage(), record.exc_info and record.exc_info[1])
        for record in caplog.records
    ] == [(logging.ERROR, "Error closing the health-check redis client", redis_error)]


@pytest.mark.asyncio
async def test_lifespan_shutdown_raises_health_redis_error(mocker):
    """A failed redis release is raised when the state manager closed cleanly."""
    close = mocker.patch(
        "reflex.utils.prerequisites.close_health_redis",
        new_callable=mocker.AsyncMock,
        side_effect=ConnectionError("redis gone"),
    )
    mixin = LifespanMixin()
    mixin.state_manager = mocker.Mock(close=mocker.AsyncMock())  # pyright: ignore[reportAttributeAccessIssue]

    with pytest.raises(ConnectionError, match=r"^redis gone$"):
        async with mixin._run_lifespan_tasks(Starlette()):
            pass

    close.assert_awaited_once()


async def _run_coroutine_lifespan_task(task) -> list[dict]:
    """Run a coroutine lifespan task through startup and shutdown.

    Args:
        task: The coroutine function to register as a lifespan task.

    Returns:
        The contexts passed to the event loop exception handler.
    """
    loop = asyncio.get_running_loop()
    reported: list[dict] = []
    previous_handler = loop.get_exception_handler()
    loop.set_exception_handler(lambda _, context: reported.append(context))
    try:
        mixin = LifespanMixin()
        mixin.register_lifespan_task(task)
        async with mixin._run_lifespan_tasks(Starlette()):
            lifespan_tasks = [
                t
                for t in asyncio.all_tasks()
                if t.get_name().startswith("reflex_lifespan_task|")
            ]
            # Shutdown starts before done callbacks of tasks that already ended run.
            await asyncio.sleep(0)
        await asyncio.gather(*lifespan_tasks, return_exceptions=True)
        await asyncio.sleep(0)
    finally:
        loop.set_exception_handler(previous_handler)
    return reported


@pytest.mark.asyncio
async def test_lifespan_shutdown_cancellation_is_not_reported_as_error():
    """Cancelling a running coroutine lifespan task at shutdown is not an error."""

    async def run_forever():
        await asyncio.Event().wait()

    assert await _run_coroutine_lifespan_task(run_forever) == []


@pytest.mark.asyncio
async def test_lifespan_coroutine_task_exception_is_reported():
    """An exception raised by a coroutine lifespan task reaches the loop handler."""

    async def fail():  # noqa: RUF029
        msg = "lifespan task failed"
        raise ValueError(msg)

    reported = await _run_coroutine_lifespan_task(fail)

    assert [type(context["exception"]) for context in reported] == [ValueError]


@pytest.mark.asyncio
async def test_lifespan_task_self_cancellation_is_reported():
    """A coroutine lifespan task cancelled before shutdown still reaches the loop handler."""

    async def cancel_itself():  # noqa: RUF029
        raise asyncio.CancelledError

    reported = await _run_coroutine_lifespan_task(cancel_itself)

    assert [type(context["exception"]) for context in reported] == [
        asyncio.CancelledError
    ]


@pytest.mark.asyncio
async def test_lifespan_shutdown_waits_for_cancelled_tasks():
    """Shutdown waits until cancelled coroutine lifespan tasks finish their cleanup."""
    cleaned_up = []

    async def run_forever():
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)
            cleaned_up.append(True)

    mixin = LifespanMixin()
    mixin.register_lifespan_task(run_forever)
    async with mixin._run_lifespan_tasks(Starlette()):
        await asyncio.sleep(0)

    assert cleaned_up == [True]


@pytest.mark.asyncio
async def test_lifespan_shutdown_cancels_all_tasks_before_waiting():
    """A task whose cleanup waits on a later task does not deadlock shutdown."""
    second_stopped = asyncio.Event()
    second_stopped_first = []

    async def first():
        try:
            await asyncio.Event().wait()
        finally:
            try:
                await asyncio.wait_for(second_stopped.wait(), timeout=1)
            except TimeoutError:
                second_stopped_first.append(False)
            else:
                second_stopped_first.append(True)

    async def second():
        try:
            await asyncio.Event().wait()
        finally:
            second_stopped.set()

    mixin = LifespanMixin()
    mixin.register_lifespan_task(first)
    mixin.register_lifespan_task(second)
    async with mixin._run_lifespan_tasks(Starlette()):
        await asyncio.sleep(0)

    assert second_stopped_first == [True]


@pytest.mark.asyncio
async def test_lifespan_shutdown_does_not_wait_forever_for_a_stuck_task(mocker, caplog):
    """A task that ignores cancellation is logged and shutdown continues after the timeout."""
    mocker.patch("reflex.app_mixins.lifespan._LIFESPAN_TASK_CANCEL_TIMEOUT", 0.05)
    close = mocker.patch(
        "reflex.utils.prerequisites.close_health_redis", new_callable=mocker.AsyncMock
    )
    release = asyncio.Event()

    async def ignore_cancel():
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await release.wait()

    mixin = LifespanMixin()
    mixin.register_lifespan_task(ignore_cancel)

    async def run():
        async with mixin._run_lifespan_tasks(Starlette()):
            await asyncio.sleep(0)

    try:
        await asyncio.wait_for(run(), timeout=1)
    finally:
        release.set()
        await asyncio.sleep(0)

    close.assert_awaited_once()
    assert any("ignore_cancel" in record.getMessage() for record in caplog.records)


@pytest.mark.asyncio
async def test_lifespan_task_cleanup_error_is_logged_and_shutdown_continues(
    mocker, caplog
):
    """An error raised while a lifespan task handles cancellation does not stop shutdown."""
    close = mocker.patch(
        "reflex.utils.prerequisites.close_health_redis", new_callable=mocker.AsyncMock
    )

    async def fail_on_cancel():
        try:
            await asyncio.Event().wait()
        finally:
            msg = "cleanup failed"
            raise RuntimeError(msg)

    mixin = LifespanMixin()
    mixin.register_lifespan_task(fail_on_cancel)
    async with mixin._run_lifespan_tasks(Starlette()):
        await asyncio.sleep(0)

    close.assert_awaited_once()
    assert any(
        isinstance(record.exc_info and record.exc_info[1], RuntimeError)
        for record in caplog.records
    )


@pytest.mark.asyncio
async def test_lifespan_cleanup_error_is_logged_while_another_task_is_stuck(caplog):
    """A cleanup error is logged when that task ends, not when shutdown's wait ends."""
    release = asyncio.Event()
    cleanup_reported = asyncio.Event()

    async def ignore_cancel():
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await release.wait()

    async def fail_on_cancel():
        try:
            await asyncio.Event().wait()
        finally:
            task = asyncio.current_task()
            assert task is not None
            # Shutdown has already registered its cleanup error callback.
            task.add_done_callback(lambda _: cleanup_reported.set())
            msg = "cleanup failed"
            raise RuntimeError(msg)

    mixin = LifespanMixin()
    mixin.register_lifespan_task(ignore_cancel)
    mixin.register_lifespan_task(fail_on_cancel)

    async def run():
        async with mixin._run_lifespan_tasks(Starlette()):
            await asyncio.sleep(0)

    shutdown = asyncio.create_task(run())
    try:
        await asyncio.wait_for(cleanup_reported.wait(), timeout=1)
        assert not shutdown.done()
        assert any(
            isinstance(record.exc_info and record.exc_info[1], RuntimeError)
            for record in caplog.records
        )
    finally:
        release.set()
        await shutdown


def _lifespan_scope() -> dict[str, Any]:
    """Create a server's lifespan scope.

    Returns:
        The lifespan scope, with an empty state.
    """
    return {"type": "lifespan", "asgi": {"version": "3.0"}, "state": {}}


def _raw_lifespan_app(events: list[str], name: str, fail: str | None = None):
    """Create a plain ASGI app that answers lifespan events itself.

    Args:
        events: The list to record lifespan events in.
        name: The name of the app in the recorded events.
        fail: "startup" or "shutdown" to report that phase as failed.

    Returns:
        The ASGI app.
    """

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        assert scope["type"] == "lifespan"
        for phase in ("startup", "shutdown"):
            await receive()
            events.append(f"{name} {phase}")
            outcome = "failed" if fail == phase else "complete"
            await send({"type": f"lifespan.{phase}.{outcome}", "message": "boom"})
            if fail == phase:
                return
            scope["state"][name] = phase

    return app


@pytest.mark.asyncio
async def test_run_lifespan_sends_lifespan_events_after_the_tasks():
    """Apps start after the tasks, in order, stop in reverse, and share the state."""
    mixin = LifespanMixin()
    events: list[str] = []

    @contextlib.asynccontextmanager
    async def task():
        events.append("task start")
        yield
        events.append("task stop")

    @contextlib.asynccontextmanager
    async def starlette_lifespan(app: Starlette):
        events.append("starlette startup")
        yield {"db": "conn"}
        events.append("starlette shutdown")

    mixin.register_lifespan_task(task)
    scope = _lifespan_scope()
    apps = [_raw_lifespan_app(events, "raw"), Starlette(lifespan=starlette_lifespan)]

    async with mixin._run_lifespan(Starlette(), [(app, None) for app in apps], scope):
        assert scope["state"] == {"raw": "startup", "db": "conn"}
    assert events == [
        "task start",
        "raw startup",
        "starlette startup",
        "starlette shutdown",
        "raw shutdown",
        "task stop",
    ]


@pytest.mark.asyncio
async def test_run_lifespan_skips_apps_without_lifespan_support(caplog):
    """An app that does not answer the startup event is skipped."""
    mixin = LifespanMixin()
    events: list[str] = []

    async def http_only_app(scope: Scope, receive: Receive, send: Send) -> None:  # noqa: RUF029
        assert scope["type"] == "http"

    async def silent_app(scope: Scope, receive: Receive, send: Send) -> None:
        pass

    async def http_response_app(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})

    apps = [
        http_only_app,
        silent_app,
        http_response_app,
        _raw_lifespan_app(events, "raw"),
    ]
    with caplog.at_level(logging.INFO):
        async with mixin._run_lifespan(
            Starlette(), [(app, None) for app in apps], _lifespan_scope()
        ):
            assert events == ["raw startup"]
    assert events == ["raw startup", "raw shutdown"]
    records = [
        record
        for record in caplog.records
        if record.name == "reflex.app_mixins.lifespan"
    ]
    assert [(record.levelno, record.getMessage()) for record in records] == [
        (
            logging.WARNING,
            (
                f"ASGI app {http_only_app!r} raised during lifespan startup. "
                "Continuing without its lifespan. If this is HTTP middleware, "
                "pass non-HTTP scopes through "
                "(check scope['type'] before reading scope['path'])."
            ),
        ),
        (
            logging.INFO,
            f"ASGI lifespan appears unsupported by {silent_app!r}: no answer",
        ),
        (
            logging.INFO,
            f"ASGI lifespan appears unsupported by {http_response_app!r}: http.response.start",
        ),
    ]
    exc_info = records[0].exc_info
    assert exc_info is not None
    assert type(exc_info[1]) is AssertionError


@pytest.mark.asyncio
async def test_run_lifespan_startup_failure_stops_started_lifespans():
    """An app failing to start stops the lifespans already started."""
    mixin = LifespanMixin()
    events: list[str] = []
    apps = [
        _raw_lifespan_app(events, "first"),
        _raw_lifespan_app(events, "failing", fail="startup"),
        _raw_lifespan_app(events, "never"),
    ]

    with pytest.raises(RuntimeError, match=r"startup of .* failed: boom"):
        async with mixin._run_lifespan(
            Starlette(), [(app, None) for app in apps], _lifespan_scope()
        ):
            pass
    assert events == ["first startup", "failing startup", "first shutdown"]


@pytest.mark.asyncio
async def test_run_lifespan_shutdown_failure_still_stops_the_rest(mocker):
    """An app failing to stop is reported after the other lifespans stop."""
    mixin = LifespanMixin()
    release = mocker.patch("reflex.utils.prerequisites.close_health_redis")
    flush = mocker.AsyncMock()
    mixin.state_manager = mocker.Mock(close=flush)  # pyright: ignore[reportAttributeAccessIssue]
    events: list[str] = []
    apps = [
        _raw_lifespan_app(events, "first"),
        _raw_lifespan_app(events, "failing", fail="shutdown"),
    ]

    with pytest.raises(RuntimeError, match=r"shutdown of .* failed: boom"):
        async with mixin._run_lifespan(
            Starlette(), [(app, None) for app in apps], _lifespan_scope()
        ):
            pass
    flush.assert_awaited_once()
    release.assert_awaited_once()
    assert events == [
        "first startup",
        "failing startup",
        "failing shutdown",
        "first shutdown",
    ]


def test_transformer_lifespans_look_through_fastapi_merges():
    """List the lifespans FastAPI merged into an app's, outermost first."""
    fastapi = pytest.importorskip("fastapi")

    @contextlib.asynccontextmanager
    async def app_lifespan(app):
        """Stand in for the app's own lifespan."""
        yield

    @contextlib.asynccontextmanager
    async def first_lifespan(app):
        """Stand in for the first included router's lifespan."""
        yield

    @contextlib.asynccontextmanager
    async def second_lifespan(app):
        """Stand in for the second included router's lifespan."""
        yield

    app = fastapi.FastAPI(lifespan=app_lifespan)
    app.include_router(fastapi.APIRouter(lifespan=first_lifespan))
    app.include_router(fastapi.APIRouter(lifespan=second_lifespan))

    assert _transformer_lifespans(app) == [
        app_lifespan,
        first_lifespan,
        second_lifespan,
    ]
    assert _transformer_lifespans(Starlette(lifespan=app_lifespan)) == [app_lifespan]


@pytest.mark.parametrize(
    "kind", ["empty", "empty_router", "startup_handler", "router_lifespan"]
)
@pytest.mark.asyncio
async def test_fastapi_framework_lifespan_warning(kind, caplog):
    """Identify the wrapped app without presenting FastAPI internals as user hooks.

    Args:
        kind: FastAPI lifespan configuration to exercise.
        caplog: Captured log records.
    """
    fastapi = pytest.importorskip("fastapi")
    app = fastapi.FastAPI()
    events = []

    @contextlib.asynccontextmanager
    async def lifespan(app):
        """Record startup of the included router."""
        events.append("router startup")
        yield

    if kind == "empty_router":
        app.include_router(fastapi.APIRouter())
    elif kind == "router_lifespan":
        app.include_router(fastapi.APIRouter(lifespan=lifespan))
    elif kind == "startup_handler":
        app.router.add_event_handler("startup", lambda: events.append("startup"))

    async def middleware(scope, receive, send):
        """Reproduce an HTTP-only wrapper failing before it reaches the app."""
        _ = scope["path"]
        await app(scope, receive, send)

    async with LifespanMixin()._run_lifespan(
        Starlette(), [(middleware, app)], _lifespan_scope()
    ):
        assert events == []

    assert [
        (record.levelno, record.getMessage())
        for record in caplog.records
        if record.name == "reflex.app_mixins.lifespan"
    ] == [
        (
            logging.WARNING,
            (
                f"ASGI app {middleware!r} raised during lifespan startup. "
                "Continuing without its lifespan. If this is HTTP middleware, "
                "pass non-HTTP scopes through "
                "(check scope['type'] before reading scope['path']). "
                f"Wrapped api_transformer: {app!r}. Any startup or shutdown hooks "
                "configured on this app or its routers may have been skipped."
            ),
        )
    ]


@pytest.mark.asyncio
async def test_token_cleanup_cancellation_still_flushes_and_releases(mocker):
    """Cancellation propagates after both remaining resources close."""
    mixin = LifespanMixin()
    tokens = mocker.AsyncMock()
    tokens.disconnect_all.side_effect = asyncio.CancelledError()
    mixin.event_namespace = mocker.Mock(_token_manager=tokens)  # pyright: ignore[reportAttributeAccessIssue]
    flush = mocker.AsyncMock()
    mixin.state_manager = mocker.Mock(close=flush)  # pyright: ignore[reportAttributeAccessIssue]
    release = mocker.patch("reflex.utils.prerequisites.close_health_redis")
    with pytest.raises(asyncio.CancelledError):
        async with mixin._run_lifespan_tasks(Starlette()):
            pass
    tokens.close.assert_awaited_once()
    flush.assert_awaited_once()
    release.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "signal", [asyncio.CancelledError(), SystemExit(), KeyboardInterrupt()]
)
async def test_redis_shutdown_signal_preserves_flush_error(mocker, signal):
    """A shutdown signal propagates with the previous flush error attached."""
    mixin = LifespanMixin()
    failure = OSError("disk full")
    mixin.state_manager = mocker.Mock(close=mocker.AsyncMock(side_effect=failure))  # pyright: ignore[reportAttributeAccessIssue]
    mocker.patch("reflex.utils.prerequisites.close_health_redis", side_effect=signal)
    with pytest.raises(type(signal)) as raised:
        async with mixin._run_lifespan_tasks(Starlette()):
            pass
    assert raised.value.__context__ is failure


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "first", [RuntimeError("task failed"), asyncio.CancelledError()]
)
async def test_flush_failure_preserves_shutdown_error(mocker, caplog, first):
    """A failed flush is logged without replacing a task error or cancellation."""
    mixin = LifespanMixin()
    failure = OSError("disk full")
    mixin.state_manager = mocker.Mock(close=mocker.AsyncMock(side_effect=failure))  # pyright: ignore[reportAttributeAccessIssue]
    release = mocker.patch("reflex.utils.prerequisites.close_health_redis")

    @contextlib.asynccontextmanager
    async def task():
        yield
        raise first

    mixin.register_lifespan_task(task)
    with pytest.raises(type(first)) as raised:
        async with mixin._run_lifespan_tasks(Starlette()):
            pass
    assert raised.value is first
    assert any(r.exc_info and r.exc_info[1] is failure for r in caplog.records)
    release.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("forced", [True, False])
async def test_shutdown_token_deletes_share_cancellation_budget(mocker, forced):
    """Only forced shutdown bounds the entire batch of Redis token deletes."""
    mixin = LifespanMixin()
    redis = mocker.AsyncMock()
    tokens = RedisTokenManager(redis)
    for sid in ("a", "b"):
        tokens.token_to_socket[sid] = SocketRecord(
            instance_id=tokens.instance_id, sid=sid
        )
        tokens.sid_to_token[sid] = sid
    mixin.event_namespace = mocker.Mock(_token_manager=tokens)  # pyright: ignore[reportAttributeAccessIssue]
    flush = mocker.AsyncMock()
    mixin.state_manager = mocker.Mock(close=flush)  # pyright: ignore[reportAttributeAccessIssue]
    release = mocker.patch("reflex.utils.prerequisites.close_health_redis")
    started = asyncio.Event()
    unblock = asyncio.Event()

    async def delete(_key):
        await unblock.wait()

    redis.delete.side_effect = delete

    async def run():
        async with mixin._run_lifespan_tasks(Starlette()):
            started.set()
            if forced:
                await asyncio.Event().wait()

    task = asyncio.create_task(run())
    await started.wait()
    try:
        if forced:
            task.cancel()
            done, _ = await asyncio.wait([task], timeout=3)
            assert task in done
            with pytest.raises(asyncio.CancelledError):
                await task
            redis.delete.assert_awaited_once()
        else:
            unblock.set()
            await task
            assert redis.delete.await_count == 2
    finally:
        unblock.set()
        await asyncio.gather(task, return_exceptions=True)
    redis.aclose.assert_awaited_once()
    flush.assert_awaited_once()
    release.assert_awaited_once()


@pytest.mark.asyncio
async def test_cancel_during_disconnect_survives_close_failure(mocker, caplog):
    """A failing token close cannot replace cancellation during disconnect."""
    mixin = LifespanMixin()
    tokens = mocker.AsyncMock()
    mixin.event_namespace = mocker.Mock(_token_manager=tokens)  # pyright: ignore[reportAttributeAccessIssue]
    flush = mocker.AsyncMock()
    mixin.state_manager = mocker.Mock(close=flush)  # pyright: ignore[reportAttributeAccessIssue]
    release = mocker.patch("reflex.utils.prerequisites.close_health_redis")
    started = asyncio.Event()
    failure = ConnectionError("token close failed")

    async def disconnect():
        started.set()
        await asyncio.Event().wait()

    tokens.disconnect_all.side_effect = disconnect
    tokens.close.side_effect = failure

    async def run():
        async with mixin._run_lifespan_tasks(Starlette()):
            pass

    task = asyncio.create_task(run())
    await started.wait()
    task.cancel("stop now")
    with pytest.raises(asyncio.CancelledError, match="stop now"):
        await task
    tokens.close.assert_awaited_once()
    assert any(r.exc_info and r.exc_info[1] is failure for r in caplog.records)
    flush.assert_awaited_once()
    release.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("blocked", ["all", "close", "flush", "release", "slow_cancel"])
async def test_forced_cleanup_deadline(mocker, blocked):
    """Each resource gets a turn even when every preceding close stalls."""
    mixin = LifespanMixin()
    tokens = mocker.AsyncMock()
    mixin.event_namespace = mocker.Mock(_token_manager=tokens)  # pyright: ignore[reportAttributeAccessIssue]
    flush = mocker.AsyncMock()
    mixin.state_manager = mocker.Mock(close=flush)  # pyright: ignore[reportAttributeAccessIssue]
    release = mocker.patch("reflex.utils.prerequisites.close_health_redis")
    unblock = asyncio.Event()
    mocker.patch("reflex.app_mixins.lifespan._FORCED_CLEANUP_TIMEOUT", 0.1)
    actions = {
        "disconnect": tokens.disconnect_all,
        "close": tokens.close,
        "flush": flush,
        "release": release,
    }
    for name, action in actions.items():
        if blocked in ("all", name):
            action.side_effect = unblock.wait

    if blocked == "slow_cancel":
        # Some drivers await additional work after receiving cancellation.
        async def slow_close():
            try:
                await unblock.wait()
            finally:
                await unblock.wait()

        tokens.close.side_effect = slow_close

    async def run():
        async with mixin._run_lifespan_tasks(Starlette()):
            msg = "force"
            raise asyncio.CancelledError(msg)

    task = asyncio.create_task(run())
    try:
        done, _ = await asyncio.wait([task], timeout=0.35)
        assert task in done
        with pytest.raises(asyncio.CancelledError, match="force"):
            await task
        for action in actions.values():
            action.assert_awaited_once()
    finally:
        unblock.set()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("already_flushing", [True, False])
async def test_forced_disk_shutdown_drains_queue(mocker, tmp_path, already_flushing):
    """A slow writer must persist every token even if already cancelled.

    Args:
        mocker: Mock fixture.
        tmp_path: Isolated state directory.
        already_flushing: Whether the loop cancelled the writer before lifespan exit.
    """
    mocker.patch("reflex.utils.prerequisites.get_states_dir", return_value=tmp_path)
    mocker.patch("reflex.app_mixins.lifespan._FORCED_CLEANUP_TIMEOUT", 0.04)
    release = mocker.patch("reflex.utils.prerequisites.close_health_redis")
    released = asyncio.Event()

    async def close_redis():
        """A slow disk flush must leave time for a real asynchronous close."""
        await asyncio.sleep(0.001)
        released.set()

    release.side_effect = close_redis
    manager = StateManagerDisk(_write_debounce_seconds=60)
    mixin = LifespanMixin()
    mixin.state_manager = manager  # pyright: ignore[reportAttributeAccessIssue]
    tokens = [StateToken(ident=str(i), cls=int) for i in range(1, 5)]
    started = asyncio.Event()
    write = manager.set_state_for_substate

    async def slow_write(token, state):
        started.set()
        await asyncio.sleep(0.02)
        await write(token, state)

    mocker.patch.object(manager, "set_state_for_substate", side_effect=slow_write)
    with pytest.raises(asyncio.CancelledError, match="shutdown"):
        async with mixin._run_lifespan_tasks(Starlette()):
            for i, token in enumerate(tokens, 1):
                await manager.set_state(token, i)
            if already_flushing:
                assert manager._write_queue_task is not None
                manager._write_queue_task.cancel()
                await started.wait()
            msg = "shutdown"
            raise asyncio.CancelledError(msg)
    release.assert_awaited_once()
    assert released.is_set()
    fresh = StateManagerDisk(_write_debounce_seconds=0)
    try:
        assert [await fresh.get_state(token) for token in tokens] == [1, 2, 3, 4]
    finally:
        await fresh.close()


@pytest.mark.asyncio
async def test_forced_child_cancellation_preserves_original(mocker, caplog):
    """A cleanup task cancelling itself cannot replace the lifespan signal.

    Args:
        mocker: Mock fixture.
        caplog: Captured cleanup failures.
    """
    mixin = LifespanMixin()
    child_error = asyncio.CancelledError("child")
    mocker.patch(
        "reflex.utils.prerequisites.close_health_redis", side_effect=child_error
    )
    with pytest.raises(asyncio.CancelledError, match="shutdown"):
        async with mixin._run_lifespan_tasks(Starlette()):
            msg = "shutdown"
            raise asyncio.CancelledError(msg)
    assert any(r.exc_info and r.exc_info[1] is child_error for r in caplog.records)


@pytest.mark.asyncio
async def test_forced_shutdown_releases_health_redis_before_disk_drain(
    mocker, tmp_path
):
    """A stalled disk flush must not keep the health client open.

    Args:
        mocker: Mock fixture.
        tmp_path: Isolated state directory.
    """
    mocker.patch("reflex.utils.prerequisites.get_states_dir", return_value=tmp_path)
    mixin = LifespanMixin()
    manager = StateManagerDisk()
    mixin.state_manager = manager  # pyright: ignore[reportAttributeAccessIssue]
    blocked = asyncio.Event()
    draining = asyncio.Event()

    async def drain():
        """Hold disk cleanup until the test releases it."""
        draining.set()
        await blocked.wait()

    mocker.patch.object(manager, "close", side_effect=drain)
    release = mocker.patch("reflex.utils.prerequisites.close_health_redis")

    async def run():
        """Request forced cleanup."""
        async with mixin._run_lifespan_tasks(Starlette()):
            raise asyncio.CancelledError

    task = asyncio.create_task(run())
    try:
        await asyncio.wait_for(draining.wait(), timeout=2)
        assert not task.done()
        release.assert_awaited_once()
    finally:
        blocked.set()
        with pytest.raises(asyncio.CancelledError):
            await task
