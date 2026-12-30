"""Unit tests for lifespan app mixin behavior."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

import pytest
from reflex_base.utils.exceptions import InvalidLifespanTaskTypeError
from reflex_base.utils.types import Receive, Scope, Send
from starlette.applications import Starlette

from reflex.app_mixins.lifespan import LifespanMixin, _transformer_lifespans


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
async def test_lifespan_shutdown_closes_shared_redis_after_lifespan_tasks(mocker):
    """Lifespan shutdown closes the shared redis client once its tasks have stopped."""
    close = mocker.patch(
        "reflex.utils.prerequisites.close_shared_redis", new_callable=mocker.AsyncMock
    )
    closed_when_task_stopped: list[bool] = []

    @contextlib.asynccontextmanager
    async def lifespan_task():
        yield
        closed_when_task_stopped.append(close.await_count > 0)

    mixin = LifespanMixin()
    mixin.register_lifespan_task(lifespan_task)

    async with mixin._run_lifespan_tasks(Starlette()):
        close.assert_not_awaited()

    assert closed_when_task_stopped == [False]
    close.assert_awaited_once()


@pytest.mark.parametrize(
    "failing",
    [
        pytest.param(
            "reflex.app_mixins.lifespan.LifespanMixin.state_manager",
            id="state_manager_close",
        ),
        pytest.param(
            "reflex.utils.prerequisites.close_health_redis", id="health_redis_close"
        ),
    ],
)
async def test_lifespan_shutdown_closes_shared_redis_when_earlier_cleanup_fails(
    mocker, failing: str
):
    """A cleanup step that raises before it does not keep the shared client open."""
    close = mocker.patch(
        "reflex.utils.prerequisites.close_shared_redis", new_callable=mocker.AsyncMock
    )
    error = RuntimeError("cleanup failed")
    if failing.endswith(".state_manager"):
        mocker.patch(
            failing, mocker.Mock(close=mocker.AsyncMock(side_effect=error)), create=True
        )
    else:
        mocker.patch(failing, new_callable=mocker.AsyncMock, side_effect=error)

    with pytest.raises(RuntimeError, match=r"^cleanup failed$"):
        async with LifespanMixin()._run_lifespan_tasks(Starlette()):
            pass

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


@pytest.mark.asyncio
async def test_lifespan_shutdown_logs_both_redis_release_errors_after_state_manager_error(
    mocker, caplog
):
    """After a failed flush, both redis clients are released, in order, and their failures are only logged."""
    health_error = ConnectionError("health redis gone")
    shared_error = ConnectionError("shared redis gone")
    close_health = mocker.patch(
        "reflex.utils.prerequisites.close_health_redis",
        new_callable=mocker.AsyncMock,
        side_effect=health_error,
    )
    close_shared = mocker.patch(
        "reflex.utils.prerequisites.close_shared_redis",
        new_callable=mocker.AsyncMock,
        side_effect=shared_error,
    )
    mixin = LifespanMixin()
    mixin.state_manager = mocker.Mock(  # pyright: ignore[reportAttributeAccessIssue]
        close=mocker.AsyncMock(side_effect=OSError("disk full"))
    )

    with pytest.raises(OSError, match=r"^disk full$"):
        async with mixin._run_lifespan_tasks(Starlette()):
            pass

    close_health.assert_awaited_once()
    close_shared.assert_awaited_once()
    assert [
        (record.levelno, record.getMessage(), record.exc_info and record.exc_info[1])
        for record in caplog.records
    ] == [
        (logging.ERROR, "Error closing the health-check redis client", health_error),
        (logging.ERROR, "Error closing the shared redis client", shared_error),
    ]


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
async def test_run_lifespan_shutdown_failure_still_stops_the_rest():
    """An app failing to stop is reported after the other lifespans stop."""
    mixin = LifespanMixin()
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
    assert events == [
        "first startup",
        "failing startup",
        "failing shutdown",
        "first shutdown",
    ]


@pytest.mark.parametrize(
    "failing",
    [
        pytest.param("lifespan_task", id="lifespan_task_exit"),
        pytest.param("asgi_app", id="asgi_app_shutdown"),
    ],
)
@pytest.mark.asyncio
async def test_run_lifespan_shutdown_failure_still_cleans_up(mocker, failing: str):
    """A lifespan failing to stop still flushes the state and releases every client, then its error propagates."""
    close_health = mocker.patch(
        "reflex.utils.prerequisites.close_health_redis", new_callable=mocker.AsyncMock
    )
    close_shared = mocker.patch(
        "reflex.utils.prerequisites.close_shared_redis", new_callable=mocker.AsyncMock
    )
    state_manager = mocker.Mock(close=mocker.AsyncMock())
    token_manager = mocker.Mock(
        disconnect_all=mocker.AsyncMock(), close=mocker.AsyncMock()
    )
    mixin = LifespanMixin()
    mixin.state_manager = state_manager  # pyright: ignore[reportAttributeAccessIssue]
    mixin.event_namespace = mocker.Mock(_token_manager=token_manager)  # pyright: ignore[reportAttributeAccessIssue]
    apps = []
    if failing == "lifespan_task":
        expected = "lifespan task failed"

        @contextlib.asynccontextmanager
        async def lifespan_task():
            yield
            raise RuntimeError(expected)

        mixin.register_lifespan_task(lifespan_task)
    else:
        app = _raw_lifespan_app([], "failing", fail="shutdown")
        apps.append((app, None))
        expected = f"Lifespan shutdown of {app!r} failed: boom"

    with pytest.raises(RuntimeError) as exc_info:
        async with mixin._run_lifespan(Starlette(), apps, _lifespan_scope()):
            pass

    assert str(exc_info.value) == expected
    token_manager.disconnect_all.assert_awaited_once()
    token_manager.close.assert_awaited_once()
    state_manager.close.assert_awaited_once()
    close_health.assert_awaited_once()
    close_shared.assert_awaited_once()


@pytest.mark.asyncio
async def test_lifespan_failure_only_logs_cleanup_errors(mocker, caplog):
    """After an error ends the lifespan, every cleanup step runs, its failure is only logged, and the error is raised."""
    flush_error = OSError("disk full")
    health_error = ConnectionError("health redis gone")
    shared_error = ConnectionError("shared redis gone")
    mocker.patch(
        "reflex.utils.prerequisites.close_health_redis",
        new_callable=mocker.AsyncMock,
        side_effect=health_error,
    )
    mocker.patch(
        "reflex.utils.prerequisites.close_shared_redis",
        new_callable=mocker.AsyncMock,
        side_effect=shared_error,
    )
    token_manager = mocker.Mock(
        disconnect_all=mocker.AsyncMock(
            side_effect=ConnectionError("token redis gone")
        ),
        close=mocker.AsyncMock(),
    )
    mixin = LifespanMixin()
    mixin.state_manager = mocker.Mock(  # pyright: ignore[reportAttributeAccessIssue]
        close=mocker.AsyncMock(side_effect=flush_error)
    )
    mixin.event_namespace = mocker.Mock(_token_manager=token_manager)  # pyright: ignore[reportAttributeAccessIssue]
    error = RuntimeError("lifespan failed")

    with pytest.raises(RuntimeError) as exc_info:
        async with mixin._run_lifespan_tasks(Starlette()):
            raise error

    assert exc_info.value is error
    token_manager.close.assert_awaited_once()
    assert [
        (record.levelno, record.getMessage(), record.exc_info and record.exc_info[1])
        for record in caplog.records
    ] == [
        (logging.ERROR, "Error during lifespan cleanup: token redis gone", None),
        (logging.ERROR, "Error flushing the state manager", flush_error),
        (logging.ERROR, "Error closing the health-check redis client", health_error),
        (logging.ERROR, "Error closing the shared redis client", shared_error),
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
