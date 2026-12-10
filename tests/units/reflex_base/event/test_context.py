"""Tests for EventContext."""

import asyncio
import dataclasses
import json
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest
from reflex_base.event.context import EventContext, StateLocks
from reflex_base.session import SessionToken, SessionTokenManager, authorize
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.exceptions import SessionAuthorizationError

from reflex.istate.manager import StateManager
from reflex.state import BaseState


def test_fork_creates_child(mock_root_event_context: EventContext):
    """fork() creates a child context with a new txid and shared impls.

    Args:
        mock_root_event_context: The root event context fixture.
    """
    child = mock_root_event_context.fork(token="child-tok")
    assert child.token == "child-tok"
    assert child.parent_txid == mock_root_event_context.txid
    assert child.txid != mock_root_event_context.txid
    assert child.state_manager is mock_root_event_context.state_manager
    assert child.enqueue_impl is mock_root_event_context.enqueue_impl


def test_fork_without_txid_has_no_parent(mock_root_event_context: EventContext):
    """A context without a txid (an event processor's root) belongs to no event.

    Its forks are top-level events, so they name no parent event.

    Args:
        mock_root_event_context: The root event context fixture.
    """
    root = dataclasses.replace(mock_root_event_context, txid="")
    child = root.fork(token="child-tok")
    assert child.parent_txid is None
    assert child.txid
    assert child.fork().parent_txid == child.txid


def test_fork_inherits_token(mock_root_event_context: EventContext):
    """fork() without token= inherits the parent's token.

    Args:
        mock_root_event_context: The root event context fixture.
    """
    child = mock_root_event_context.fork()
    assert child.token == mock_root_event_context.token


def test_fork_does_not_inherit_request_id(mock_root_event_context: EventContext):
    """A request id belongs to the forked event only; events it chains report nothing.

    Args:
        mock_root_event_context: The root event context fixture.
    """
    child = mock_root_event_context.fork(request_id="ab:1")
    assert child.request_id == "ab:1"
    assert child.fork().request_id is None
    assert not child.result_sent
    child.mark_result_sent()
    assert child.result_sent
    assert not child.fork().result_sent


async def test_emit_result_sends_records_after_the_delta(
    mock_root_event_context: EventContext, emitted_deltas: list
):
    """emit_result hands records and the preceding delta to emit_result_impl.

    Without a result channel the records are dropped and the delta still goes out.

    Args:
        mock_root_event_context: The root event context fixture.
        emitted_deltas: List to capture emitted deltas.
    """
    emit_result_impl = mock.AsyncMock()
    ctx = dataclasses.replace(
        mock_root_event_context, emit_result_impl=emit_result_impl
    ).fork(token="tok")
    delta = {"state": {"x": 1}}
    await ctx.emit_result({"id": "a", "value": 1}, delta=delta)
    emit_result_impl.assert_awaited_once_with("tok", ({"id": "a", "value": 1},), delta)
    assert not emitted_deltas

    bare = mock_root_event_context.fork(token="tok")
    assert bare.emit_result_impl is None
    await bare.emit_result({"id": "a", "value": 1}, delta=delta)
    await bare.emit_result({"id": "a", "done": True})
    assert emitted_deltas == [("tok", delta)]


async def test_emit_delta(mock_root_event_context: EventContext, emitted_deltas: list):
    """emit_delta records the delta via emit_delta_impl.

    Args:
        mock_root_event_context: The root event context fixture.
        emitted_deltas: List to capture emitted deltas.
    """
    ctx = mock_root_event_context.fork(token="tok")
    delta = {"state": {"x": 1}}
    await ctx.emit_delta(delta)
    assert emitted_deltas == [("tok", delta)]


async def test_emit_event(mock_root_event_context: EventContext, emitted_events: list):
    """emit_event records the event via emit_event_impl.

    Args:
        mock_root_event_context: The root event context fixture.
        emitted_events: List to capture emitted events.
    """
    from reflex.event import Event

    ctx = mock_root_event_context.fork(token="tok")
    ev = Event(name="test", payload={})
    await ctx.emit_event(ev)
    assert len(emitted_events) == 1
    assert emitted_events[0][0] == "tok"


async def test_emit_delta_noop_when_no_impl():
    """emit_delta is a no-op when emit_delta_impl is None."""
    from reflex.istate.manager.memory import StateManagerMemory

    ctx = EventContext(
        token="t",
        state_manager=StateManagerMemory(),
        enqueue_impl=mock.AsyncMock(),
        emit_delta_impl=None,
    )
    await ctx.emit_delta({"s": {"k": "v"}})


async def test_emit_event_noop_when_no_impl():
    """emit_event is a no-op when emit_event_impl is None."""
    from reflex.istate.manager.memory import StateManagerMemory

    ctx = EventContext(
        token="t",
        state_manager=StateManagerMemory(),
        enqueue_impl=mock.AsyncMock(),
        emit_event_impl=None,
    )
    await ctx.emit_event()


def test_state_locks_index_held_roots():
    """The held roots are indexed by identity through nested holds, releases and replacements."""
    locks = StateLocks()
    outer, inner, replacement = object(), object(), object()

    previous = locks.hold("token", outer, None)
    assert previous is None
    assert locks.holds(outer)

    # A nested hold of the token covers its new root until released.
    nested = locks.hold("token", inner, None)
    assert nested == (outer, None)
    assert locks.holds(inner)
    assert not locks.holds(outer)

    locks.replace_root(inner, replacement)
    assert locks.holds(replacement)
    assert not locks.holds(inner)
    assert locks.held["token"] == (replacement, None)

    locks.release("token", nested)
    assert locks.holds(outer)
    assert not locks.holds(replacement)

    locks.release("token", previous)
    assert not locks.held
    assert not locks.held_roots


def test_state_locks_nested_hold_of_the_same_root():
    """Releasing a nested hold of the same root keeps the outer hold."""
    locks = StateLocks()
    root = object()
    previous = locks.hold("token", root, None)
    nested = locks.hold("token", root, None)
    locks.release("token", nested)
    assert locks.holds(root)
    locks.release("token", previous)
    assert not locks.holds(root)


class LockingTaskState(BaseState):
    """A state whose lock a task holds."""

    value: int = 0


@pytest.mark.asyncio
async def test_task_started_while_the_lock_is_held_does_not_take_part(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
):
    """A task the body of `modify_state` starts does not take part in its lock.

    Only a task started while the lock is taken or released, like one
    resolving a computed var of the delta, passes for the task taking it. A
    task user code starts in the body runs on its own, even while the task
    that started it waits for its next lock.

    Args:
        token: The client token.
        state_manager: The state manager holding the state.
        attached_mock_event_context: The attached event context.
    """
    locks = attached_mock_event_context.state_locks

    async def taking_part() -> bool:
        await asyncio.sleep(0)
        return locks.taking_part()

    async with attached_mock_event_context.modify_state(
        BaseStateToken(ident=token, cls=LockingTaskState)
    ):
        assert (locks.taking_part(), await asyncio.create_task(taking_part())) == (
            True,
            False,
        )


@pytest.mark.parametrize("operation", ["constructor", "fork", "replace"])
@pytest.mark.parametrize("authorized", [True, False])
def test_context_session_authorization(
    mock_root_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    authorized: bool,
):
    """Every context creation path checks ownership.

    Args:
        mock_root_event_context: The root context fixture.
        monkeypatch: The environment patch fixture.
        operation: The creation path under test.
        authorized: Whether the client token belongs to the session.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    manager = SessionTokenManager("test", secrets=(b"a" * 32,))
    session = manager.create()
    token = manager.create_client_token(session if authorized else manager.create())
    parent = dataclasses.replace(mock_root_event_context, session_token=session)

    def create_context() -> EventContext:
        """Exercise the selected context construction path.

        Returns:
            The constructed context.
        """
        if operation == "fork":
            return parent.fork(token=token)
        if operation == "replace":
            return dataclasses.replace(parent, token=token)
        return EventContext(
            token=token,
            session_token=session,
            state_manager=parent.state_manager,
            enqueue_impl=parent.enqueue_impl,
        )

    if authorized:
        assert create_context().session_token is session
    else:
        with pytest.raises(SessionAuthorizationError):
            create_context()


@pytest.mark.parametrize("mode", ["off", "warn", "enforce"])
def test_missing_session_modes(
    mock_root_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
):
    """Missing sessions warn, pass, or fail according to the rollout mode.

    Args:
        mock_root_event_context: The root context fixture.
        monkeypatch: The environment patch fixture.
        mode: The rollout mode.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    with mock.patch("reflex_base.session.console.deprecate") as warning:
        if mode == "enforce":
            with pytest.raises(SessionAuthorizationError):
                dataclasses.replace(
                    mock_root_event_context, token="legacy", session_token=None
                )
        else:
            dataclasses.replace(
                mock_root_event_context, token="legacy", session_token=None
            )
        assert warning.call_count == (mode == "warn")


def test_system_session_and_explicit_fanout(
    mock_root_event_context: EventContext, monkeypatch: pytest.MonkeyPatch
):
    """Trusted fan-out explicitly overrides the ambient session.

    Args:
        mock_root_event_context: The root context fixture.
        monkeypatch: The environment patch fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    parent = dataclasses.replace(mock_root_event_context, session_token=None)
    child = parent.fork(token="other-client", session_token=SessionToken.SYSTEM)
    assert child.session_token is SessionToken.SYSTEM
    assert child.fork().session_token is SessionToken.SYSTEM


def test_context_without_session_says_how_to_pass_one(
    mock_root_event_context: EventContext, monkeypatch: pytest.MonkeyPatch
):
    """A context that ends with no session tells the caller how to name one.

    Code outside any request or event forks the event processor's root
    context, which has no session. A session that does not own the client
    token keeps the plain rejection, and so does ``authorize`` itself, which
    an upload's response shows the browser.

    Args:
        mock_root_event_context: The root context fixture.
        monkeypatch: The environment patch fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    manager = SessionTokenManager("test", secrets=(b"a" * 32,))
    token = manager.create_client_token(manager.create())
    parent = dataclasses.replace(mock_root_event_context, session_token=None)
    no_session = (
        "No session authorizes this client token: the code runs outside any "
        "request or event, such as in a plain thread or an executor, or its "
        "request has no valid session cookie. Pass the session that owns the "
        "client token as session_token, or SessionToken.SYSTEM for trusted "
        "server-side work."
    )
    plain = "The session does not authorize this client token."
    for create_context, message in (
        (lambda: parent.fork(token=token), no_session),
        (lambda: parent.fork(token=token, session_token=None), no_session),
        (lambda: dataclasses.replace(parent, token=token), no_session),
        (lambda: parent.fork(token=token, session_token=manager.create()), plain),
        (lambda: authorize(None, token), plain),
    ):
        with pytest.raises(SessionAuthorizationError) as error:
            create_context()
        assert str(error.value) == message
        assert error.value.__cause__ is None
        # The explanation replaces the plain rejection, which is not chained to it.
        assert error.value.__suppress_context__ is (message is no_session)


_THREAD_SESSIONS_SCRIPT = """
import asyncio
import contextvars
import dataclasses
import json
import sys
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from unittest import mock

from reflex_base.event.context import EventContext
from reflex_base.session import SessionToken, SessionTokenManager

manager = SessionTokenManager("threads", secrets=(b"t" * 32,))
session_a, session_b = manager.create(), manager.create()
names = {id(SessionToken.SYSTEM): "system", id(session_a): "A", id(session_b): "B"}
other = contextvars.ContextVar("other")


async def session_on_loop():
    context = EventContext._context_var.get(None)
    if context is None:
        return None
    if context.session_token is None:
        return "anonymous"
    return names[id(context.session_token)]


async def main():
    loop = asyncio.get_running_loop()
    # One worker, so each executor call reuses the worker of the first.
    loop.set_default_executor(ThreadPoolExecutor(1))
    pool = ThreadPoolExecutor(1)
    root = EventContext(
        token="", state_manager=mock.Mock(), enqueue_impl=mock.AsyncMock()
    )

    def probe():
        # A coroutine that a thread schedules on the loop runs in the
        # thread's context, as app.modify_state would.
        return asyncio.run_coroutine_threadsafe(session_on_loop(), loop).result(10)

    async def in_thread(target, **kwargs):
        future = Future()

        def run():
            try:
                future.set_result(target())
            except BaseException as error:
                future.set_exception(error)

        threading.Thread(target=run, **kwargs).start()
        return await asyncio.wrap_future(future)

    async def in_thread_with_copy():
        context = contextvars.copy_context()
        return await in_thread(lambda: context.run(probe))

    async def request(session, call):
        async def run():
            with dataclasses.replace(root, session_token=session):
                return await call()

        return await asyncio.create_task(run(), context=contextvars.Context())

    seen = {}
    other.set("kept")
    # The event processor runs the lifespan tasks as SYSTEM.
    with dataclasses.replace(root, session_token=SessionToken.SYSTEM):
        seen["lifespan to_thread"] = await asyncio.to_thread(probe)
        seen["lifespan thread"] = await in_thread(probe)
        seen["other var in lifespan thread"] = await in_thread(
            lambda: other.get("missing")
        )
    seen["anonymous request, executor"] = await request(
        None, lambda: loop.run_in_executor(None, probe)
    )
    seen["request A, pool"] = await request(
        session_a, lambda: loop.run_in_executor(pool, probe)
    )
    seen["request B, pool"] = await request(
        session_b, lambda: loop.run_in_executor(pool, probe)
    )
    seen["request A, thread"] = await request(session_a, lambda: in_thread(probe))
    seen["request A, to_thread"] = await request(
        session_a, lambda: asyncio.to_thread(probe)
    )
    if sys.version_info >= (3, 14):
        seen["request A, thread with its context"] = await request(
            session_a,
            lambda: in_thread(probe, context=contextvars.copy_context()),
        )
    seen["request A, thread running a copy of its context"] = await request(
        session_a, in_thread_with_copy
    )
    print(json.dumps(seen))


asyncio.run(main())
"""


@pytest.mark.parametrize("inherit_context", [0, 1])
def test_threads_do_not_inherit_the_session(tmp_path: Path, inherit_context: int):
    """A thread or executor worker never keeps the session of the code that started it.

    Where threads start with a copy of their starter's contextvars
    (``sys.flags.thread_inherit_context``, the default on free-threaded
    builds), a worker started by a lifespan task kept ``SessionToken.SYSTEM``,
    and a pool worker started during one session's request authorized that
    session for every later request. A thread or executor reaches no session
    on any build, while ``asyncio.to_thread`` and an explicit copy of the
    context keep it, and the other contextvars a thread inherits stay.

    Args:
        tmp_path: A directory for the script.
        inherit_context: The value of ``-X thread_inherit_context``.
    """
    script = tmp_path / "thread_sessions.py"
    script.write_text(_THREAD_SESSIONS_SCRIPT)
    result = subprocess.run(
        [sys.executable, "-X", f"thread_inherit_context={inherit_context}", script],
        capture_output=True,
        text=True,
        check=True,
        cwd=tmp_path,
        timeout=60,
    )
    # From Python 3.14, where the flag exists, a thread takes a context.
    takes_context = sys.version_info >= (3, 14)
    inherits = bool(inherit_context) and takes_context
    assert json.loads(result.stdout) == {
        "lifespan to_thread": "system",
        "lifespan thread": None,
        "other var in lifespan thread": "kept" if inherits else "missing",
        "anonymous request, executor": None,
        "request A, pool": None,
        "request B, pool": None,
        "request A, thread": None,
        "request A, to_thread": "A",
        **({"request A, thread with its context": "A"} if takes_context else {}),
        "request A, thread running a copy of its context": "A",
    }


async def test_enqueue_returns_futures(mock_root_event_context: EventContext):
    """Enqueue returns whatever enqueue_impl returns, so callers can await the futures.

    Args:
        mock_root_event_context: The root event context fixture.
    """
    futures = [mock.sentinel.future]

    async def enqueue_impl(token: str, *events: object) -> list:  # noqa: RUF029
        assert token == "tok"
        return futures

    ctx = dataclasses.replace(
        mock_root_event_context.fork(token="tok"), enqueue_impl=enqueue_impl
    )
    assert await ctx.enqueue(mock.sentinel.event) is futures
