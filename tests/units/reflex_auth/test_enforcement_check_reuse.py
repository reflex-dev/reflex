"""How far a callable ``auth=`` decision on a field or computed var is reused.

One delta asks a check once for every var it guards, whichever state they are
on. Nothing is carried into the next delta, so a decision is never older than
the update it filters, however long the event that sends it runs.
"""

from __future__ import annotations

import asyncio
import dataclasses
import gc
import pickle
import warnings
import weakref
from typing import Any, cast, get_type_hints

import pytest
import reflex_auth
from reflex_auth import enforcement
from reflex_auth.enforcement import (
    default_protect_state,
    install_delta_filter,
    is_protected,
    redeliver_protected,
)
from reflex_auth.oidc.types import OIDCUserInfo
from reflex_auth.types import VarAuthContext
from reflex_auth.user_state import AuthUserState
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event.context import EventContext

import reflex as rx
from reflex.istate import proxy as istate_proxy
from reflex.istate.manager.token import BaseStateToken
from reflex.state import BaseState, _resolve_delta

ADA: OIDCUserInfo = cast("OIDCUserInfo", {"sub": "ada", "role": "admin"})
BOB: OIDCUserInfo = cast("OIDCUserInfo", {"sub": "bob", "role": "guest"})


def _protect(*state_classes: type[rx.State]) -> None:
    """Sweep and filter the given states, as ``AuthPlugin`` does at startup."""
    for state_cls in state_classes:
        default_protect_state(state_cls)
        install_delta_filter(state_cls)


def _two_states(check: Any) -> tuple[type[rx.State], type[rx.State]]:
    """Two sibling states, each with the fields ``a`` and ``b`` guarded by ``check``."""

    class LeftState(rx.State):
        a: rx.Field[str] = reflex_auth.field("init", auth=check)
        b: rx.Field[str] = reflex_auth.field("init", auth=check)

    class RightState(rx.State):
        a: rx.Field[str] = reflex_auth.field("init", auth=check)
        b: rx.Field[str] = reflex_auth.field("init", auth=check)

    _protect(LeftState, RightState)
    return LeftState, RightState


async def _set_all(root: BaseState, *state_classes: type[rx.State]) -> None:
    """Give ``a`` and ``b`` of every given state a value worth protecting."""
    for state_cls in state_classes:
        state = cast("Any", await root.get_state(state_cls))
        state.a = state.b = "secret"


async def _send(root: BaseState) -> dict[tuple[str, str], Any]:
    """Build, resolve and clean one delta, as every emit path does.

    Args:
        root: The root of the tree to send.

    Returns:
        The delivered ``a`` and ``b``, by state (``"left"``, ...) and var name.
    """
    try:
        delta = await root._get_resolved_delta()
    finally:
        root._clean()
    return {
        (
            state_name.rpartition("___")[2].lstrip("_").partition("_")[0],
            key.removesuffix(FIELD_MARKER),
        ): value
        for state_name, subdelta in delta.items()
        for key, value in subdelta.items()
        if key.removesuffix(FIELD_MARKER) in ("a", "b")
    }


def _var_name(ctx: VarAuthContext) -> str:
    """The name of the var ``ctx`` is about."""
    assert ctx.field_or_var is not None
    return ctx.field_or_var._js_expr.rpartition(".")[2].removesuffix(FIELD_MARKER)


def _var_state(ctx: VarAuthContext) -> str:
    """The full name of the state that owns the var ``ctx`` is about."""
    assert ctx.field_or_var is not None
    var_data = ctx.field_or_var._get_all_var_data()
    assert var_data is not None
    return var_data.state


async def _background_self(event: EventContext, state_cls: type[BaseState]) -> Any:
    """A background handler's ``self``: usable in ``async with``, which sends updates.

    Newer reflex locks the state itself, once the event has loaded its tree;
    older reflex wraps the state in a ``StateProxy``.

    Args:
        event: The running event.
        state_cls: The handler's state.

    Returns:
        The state, or the proxy standing for it.
    """
    token = BaseStateToken(ident=event.token, cls=rx.State)
    state_proxy = getattr(istate_proxy, "StateProxy", None)
    if state_proxy is None:
        async with cast("Any", event).modify_state(token) as root:
            return await root.get_state(state_cls)
    root = await cast("Any", event.state_manager).get_state(token)
    return state_proxy(await root.get_state(state_cls))


async def _event_tree(event: EventContext, userinfo: OIDCUserInfo) -> BaseState:
    """The running event's own tree, rebuilt to hold the test's states.

    Args:
        event: The running event, from ``mock_event_context``.
        userinfo: Who is signed in.

    Returns:
        The root of the tree.
    """
    manager = cast("Any", event.state_manager)
    manager.states.clear()
    root = await manager.get_state(BaseStateToken(ident=event.token, cls=rx.State))
    (await root.get_state(AuthUserState))._userinfo = userinfo
    root._clean()
    return root


@pytest.fixture(params=["sync", "async"])
def as_check(request: pytest.FixtureRequest) -> Any:
    """Turns a sync decision function into a sync or an async check."""

    def _wrap(decide: Any) -> Any:
        if request.param == "sync":
            return decide

        async def check(ctx: VarAuthContext) -> bool:
            await asyncio.sleep(0)
            return decide(ctx)

        return check

    return _wrap


# --- reused within one delta -------------------------------------------------


async def test_one_delta_asks_a_check_once_across_states(
    mock_event_context: Any, auth_tree: Any, as_check: Any
) -> None:
    """Four vars on two states share one run of a check that reads only the user."""
    calls: list[str] = []

    def is_admin(ctx: VarAuthContext) -> bool:
        calls.append(ctx.auth_user_state.sub)
        return ctx.auth_user_state.userinfo.get("role") == "admin"

    left, right = _two_states(as_check(is_admin))
    root, _ = await auth_tree(ADA)
    await _set_all(root, left, right)

    sent = await _send(root)
    assert len(sent) == 4
    assert set(sent.values()) == {"secret"}
    assert calls == ["ada"]


async def test_page_load_redelivery_asks_a_check_once(
    mock_event_context: Any, auth_tree: Any, as_check: Any
) -> None:
    """Re-sending every protected var on a page load runs a shared check once."""
    calls: list[int] = []

    def allow(ctx: VarAuthContext) -> bool:
        calls.append(1)
        return True

    left, right = _two_states(as_check(allow))
    root, _ = await auth_tree(ADA)
    await _set_all(root, left, right)
    root._clean()

    await redeliver_protected(root)
    assert len(await _send(root)) == 4
    assert calls == [1]


async def test_hydrate_asks_a_sync_check_once(
    mock_event_context: Any, auth_tree: Any
) -> None:
    """The full ``dict`` a hydrate sends runs a shared sync check once."""
    calls: list[int] = []

    def allow(ctx: VarAuthContext) -> bool:
        calls.append(1)
        return True

    left, right = _two_states(allow)
    root, _ = await auth_tree(ADA)
    await _set_all(root, left, right)

    full = await _resolve_delta(root.dict())
    assert full[left.get_full_name()]["a" + FIELD_MARKER] == "secret"
    assert full[right.get_full_name()]["b" + FIELD_MARKER] == "secret"
    assert calls == [1]


async def test_the_agent_apis_full_state_asks_an_async_check_once(
    mock_event_context: Any, auth_tree: Any
) -> None:
    """The awaited full ``dict`` that MCP and REST serve shares an async check."""
    calls: list[int] = []

    async def allow(ctx: VarAuthContext) -> bool:  # noqa: RUF029
        calls.append(1)
        return True

    left, right = _two_states(allow)
    root, _ = await auth_tree(ADA)
    await _set_all(root, left, right)

    full = await _resolve_delta(root.dict(defer_to_guard=True))
    assert full[left.get_full_name()]["a" + FIELD_MARKER] == "secret"
    assert full[right.get_full_name()]["b" + FIELD_MARKER] == "secret"
    assert calls == [1]


async def test_a_raising_check_is_asked_and_logged_once(
    mock_event_context: Any,
    auth_tree: Any,
    as_check: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A check that raises withholds every var it guards and logs once."""

    def broken(ctx: VarAuthContext) -> bool:
        msg = "database is down"
        raise ConnectionError(msg)

    left, right = _two_states(as_check(broken))
    root, _ = await auth_tree(ADA)
    await _set_all(root, left, right)

    assert set((await _send(root)).values()) == {"init"}
    assert caplog.text.count("raised; withholding") == 1


# --- a check that reads the var ----------------------------------------------


async def test_same_named_vars_on_two_states_are_decided_apart(
    mock_event_context: Any, auth_tree: Any, as_check: Any
) -> None:
    """A check that reads the var decides ``a`` of each state on its own."""
    allowed_state = ""
    left, right = _two_states(as_check(lambda ctx: _var_state(ctx) == allowed_state))
    for allowed, names in ((left, ("left", "right")), (right, ("right", "left"))):
        allowed_state = allowed.get_full_name()
        root, _ = await auth_tree(ADA)
        await _set_all(root, left, right)
        sent = await _send(root)
        for var_name in ("a", "b"):
            assert sent[names[0], var_name] == "secret"
            assert sent[names[1], var_name] == "init"


async def test_a_check_that_reads_the_var_only_for_some_users(
    mock_event_context: Any, auth_tree: Any, as_check: Any
) -> None:
    """Shared while the decision never looks at the var, per var once it does."""
    calls: list[str] = []

    def admin_or_public_var(ctx: VarAuthContext) -> bool:
        calls.append(ctx.auth_user_state.sub)
        return (
            ctx.auth_user_state.userinfo.get("role") == "admin" or _var_name(ctx) == "a"
        )

    left, right = _two_states(as_check(admin_or_public_var))
    for userinfo, expected_calls, b_value in ((ADA, 1, "secret"), (BOB, 4, "init")):
        calls.clear()
        root, _ = await auth_tree(userinfo)
        await _set_all(root, left, right)
        sent = await _send(root)
        assert len(calls) == expected_calls
        assert {v for (_, name), v in sent.items() if name == "a"} == {"secret"}
        assert {v for (_, name), v in sent.items() if name == "b"} == {b_value}


async def test_async_checks_that_read_the_var_still_run_side_by_side(
    mock_event_context: Any, auth_tree: Any
) -> None:
    """No var waits for another's check to finish once the check read the var."""
    running = 0
    all_running = asyncio.Event()

    async def per_var(ctx: VarAuthContext) -> bool:
        nonlocal running
        _var_name(ctx)
        running += 1
        if running == 4:
            all_running.set()
        await all_running.wait()
        return True

    left, right = _two_states(per_var)
    root, _ = await auth_tree(ADA)
    await _set_all(root, left, right)
    sent = await asyncio.wait_for(_send(root), timeout=5)
    assert set(sent.values()) == {"secret"}
    assert running == 4


async def test_an_async_check_that_reads_the_var_and_raises_is_named_in_the_log(
    mock_event_context: Any, auth_tree: Any, caplog: pytest.LogCaptureFixture
) -> None:
    """Every var's own run logs the check that raised, not the guard awaiting it."""

    async def broken_per_var(ctx: VarAuthContext) -> bool:
        await asyncio.sleep(0)
        msg = f"database is down for {_var_name(ctx)}"
        raise ConnectionError(msg)

    left, right = _two_states(broken_per_var)
    root, _ = await auth_tree(ADA)
    await _set_all(root, left, right)

    assert set((await _send(root)).values()) == {"init"}
    logged = [r.getMessage() for r in caplog.records if "raised" in r.getMessage()]
    assert len(logged) == 4
    assert all("broken_per_var" in message for message in logged)
    assert "_SharedCheck.decide" not in caplog.text


async def test_a_worker_thread_reading_the_var_counts(
    mock_event_context: Any, auth_tree: Any
) -> None:
    """A check that hands its context to a thread is still decided per var."""

    async def threaded(ctx: VarAuthContext) -> bool:
        return await asyncio.to_thread(_var_name, ctx) == "a"

    left, right = _two_states(threaded)
    root, _ = await auth_tree(ADA)
    await _set_all(root, left, right)
    sent = await _send(root)
    assert {v for (_, name), v in sent.items() if name == "a"} == {"secret"}
    assert {v for (_, name), v in sent.items() if name == "b"} == {"init"}


async def test_the_context_is_still_a_frozen_dataclass(
    mock_event_context: Any, auth_tree: Any
) -> None:
    """A check may copy its context, and a copy does not hide that it read the var."""

    def copies(ctx: VarAuthContext) -> bool:
        with pytest.raises(dataclasses.FrozenInstanceError):
            ctx.surface = "mcp"  # type: ignore[misc]
        return _var_name(dataclasses.replace(ctx, surface="mcp")) == "a"

    left, right = _two_states(copies)
    root, _ = await auth_tree(ADA)
    await _set_all(root, left, right)
    sent = await _send(root)
    assert {v for (_, name), v in sent.items() if name == "a"} == {"secret"}
    assert {v for (_, name), v in sent.items() if name == "b"} == {"init"}


# --- never reused past the delta ---------------------------------------------


async def test_revoked_access_stops_a_running_background_event(
    mock_event_context: EventContext, as_check: Any
) -> None:
    """Each ``async with self`` of a background event asks the check again."""
    admins = {"ada"}
    left, _ = _two_states(
        as_check(lambda ctx: ctx.auth_user_state.userinfo["sub"] in admins)
    )
    await _event_tree(mock_event_context, ADA)
    proxy = await _background_self(mock_event_context, left)
    emit = cast("Any", mock_event_context.emit_delta_impl)
    key = "a" + FIELD_MARKER

    async with proxy:
        proxy.a = "first"
    assert emit.await_args.args[1][left.get_full_name()][key] == "first"

    admins.clear()
    async with proxy:
        proxy.a = "second"
    assert emit.await_args.args[1][left.get_full_name()][key] == "init"


async def test_access_changed_between_two_yields(
    mock_event_context: Any, auth_tree: Any, as_check: Any
) -> None:
    """A role a handler changes in another state decides its very next update."""

    class RoleState(rx.State):
        _role: str = ""

    def has_role(ctx: VarAuthContext) -> bool:
        return (
            ctx.auth_user_state._get_state_from_cache(RoleState)._role == "admin"  # type: ignore[attr-defined]
        )

    left, right = _two_states(as_check(has_role))
    root, _ = await auth_tree(ADA)
    role = await root.get_state(RoleState)
    await _set_all(root, left, right)
    for value, expected in (("", "init"), ("admin", "secret"), ("", "init")):
        role._role = value
        await redeliver_protected(root)
        sent = await _send(root)
        assert sent["left", "a"] == expected


async def test_another_user_signing_in_mid_event_is_asked_about_anew(
    mock_event_context: Any, auth_tree: Any, as_check: Any
) -> None:
    """A decision made about one user never answers for the next."""
    left, right = _two_states(
        as_check(lambda ctx: ctx.auth_user_state.userinfo.get("role") == "admin")
    )
    root, auth_user = await auth_tree(ADA)
    await _set_all(root, left, right)
    assert set((await _send(root)).values()) == {"secret"}

    auth_user._set_user(BOB, "generic")
    await redeliver_protected(root)
    assert set((await _send(root)).values()) == {"init"}


async def test_a_check_that_failed_once_is_asked_again(
    mock_event_context: Any, auth_tree: Any, as_check: Any
) -> None:
    """A passing database error does not withhold for the rest of the event."""
    failures = [ConnectionError("database is down")]

    def flaky(ctx: VarAuthContext) -> bool:
        if failures:
            raise failures.pop()
        return True

    left, right = _two_states(as_check(flaky))
    root, _ = await auth_tree(ADA)
    await _set_all(root, left, right)
    assert "init" in (await _send(root)).values()
    await redeliver_protected(root)
    assert set((await _send(root)).values()) == {"secret"}


async def test_is_protected_asks_every_time(
    mock_event_context: EventContext, as_check: Any
) -> None:
    """The predicate answers for now, not for the start of the event."""
    allowed = True
    left, _ = _two_states(as_check(lambda ctx: allowed))
    assert await is_protected(left, "a", ADA) is False
    allowed = False
    assert await is_protected(left, "a", ADA) is True


async def test_a_cancelled_question_does_not_break_the_next_delta(
    mock_event_context: EventContext,
) -> None:
    """Giving up on ``is_protected`` leaves the event's updates working."""
    slow = True

    async def check(ctx: VarAuthContext) -> bool:
        if slow:
            await asyncio.Event().wait()
        return True

    left, right = _two_states(check)
    root = await _event_tree(mock_event_context, ADA)
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(is_protected(left, "a", ADA), timeout=0.01)
    slow = False
    await _set_all(root, left, right)
    assert set((await _send(root)).values()) == {"secret"}


async def test_a_delta_cancelled_mid_check_stops_the_check(
    mock_event_context: Any, auth_tree: Any
) -> None:
    """A cancelled delta ends its shared check; the next delta starts its own."""
    started = asyncio.Event()
    ended: list[str] = []
    slow = True

    async def check(ctx: VarAuthContext) -> bool:
        if not slow:
            return True
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            ended.append("cancelled")
            raise
        return True

    class AsyncValueState(rx.State):
        @reflex_auth.var(auth=check, initial_value="init")
        async def a(self) -> str:
            return "secret"

        @reflex_auth.var(auth=check, initial_value="init")
        async def b(self) -> str:
            return "secret"

    _protect(AsyncValueState)
    root, _ = await auth_tree(ADA)

    async def send() -> Any:
        state = await root.get_state(AsyncValueState)
        state.dirty_vars.update(("a", "b"))
        state._mark_dirty()
        return await _send(root)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        sending = asyncio.ensure_future(send())
        await started.wait()
        sending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await sending
        for _ in range(5):
            await asyncio.sleep(0)
        gc.collect()
    assert ended == ["cancelled"]
    assert [str(w.message) for w in caught if "never awaited" in str(w.message)] == []

    slow = False
    assert set((await send()).values()) == {"secret"}


async def test_a_task_started_while_a_delta_is_built_reuses_nothing(
    mock_event_context: Any, auth_tree: Any
) -> None:
    """A task copies the context of the delta it was started in, not its decisions."""
    allowed = True
    left, right = _two_states(lambda ctx: allowed)
    later: list[asyncio.Task[Any]] = []
    go = asyncio.Event()

    async def send_later() -> Any:
        await go.wait()
        await _set_all(root, left, right)
        await redeliver_protected(root)
        return await _send(root)

    class SpawningState(rx.State):
        @reflex_auth.var(auth=False)
        def spawning(self) -> str:
            if not later:
                later.append(asyncio.ensure_future(send_later()))
            return ""

    _protect(SpawningState)
    root, _ = await auth_tree(ADA)
    await _set_all(root, left, right)
    spawning = await root.get_state(SpawningState)
    spawning.dirty_vars.add("spawning")
    spawning._mark_dirty()
    # The task starts after a decision was recorded for this delta.
    await _send(root)
    assert later
    allowed = False
    go.set()
    assert set((await later[0]).values()) == {"init"}


# --- users and storage -------------------------------------------------------


async def test_two_users_in_one_event_are_decided_apart(
    mock_event_context: Any, auth_tree: Any, as_check: Any
) -> None:
    """The shared-state fan-out builds other clients' deltas in one event."""

    async def slow_is_admin(ctx: VarAuthContext) -> bool:
        await asyncio.sleep(0.01)
        return ctx.auth_user_state.userinfo.get("role") == "admin"

    for check in (
        slow_is_admin,
        as_check(lambda ctx: ctx.auth_user_state.userinfo.get("role") == "admin"),
    ):
        left, right = _two_states(check)
        ada_root, _ = await auth_tree(ADA)
        bob_root, _ = await auth_tree(BOB)
        await _set_all(ada_root, left, right)
        await _set_all(bob_root, left, right)
        ada, bob = await asyncio.gather(_send(ada_root), _send(bob_root))
        assert set(ada.values()) == {"secret"}
        assert set(bob.values()) == {"init"}


async def test_nothing_about_a_check_is_stored(
    mock_event_context: Any, auth_tree: Any
) -> None:
    """The user state pickles while its check runs, with nothing of the check in it."""
    started = asyncio.Event()
    finish = asyncio.Event()

    async def check(ctx: VarAuthContext) -> bool:
        started.set()
        await finish.wait()
        return True

    left, right = _two_states(check)
    root, auth_user = await auth_tree(ADA)
    await _set_all(root, left, right)
    before = set(auth_user.__getstate__())
    sending = asyncio.ensure_future(_send(root))
    await started.wait()
    pickle.dumps(auth_user)
    added = set(auth_user.__getstate__()) - before
    assert all(k.startswith(("__cached_", "__last_updated_")) for k in added)
    finish.set()
    assert set((await sending).values()) == {"secret"}


# --- the wiring --------------------------------------------------------------


def test_the_root_states_annotations_still_evaluate() -> None:
    """Sharing decisions puts no ``dict`` method in the way of ``dict[...]``."""
    _two_states(lambda ctx: True)
    assert "router_data" in get_type_hints(rx.State)
    assert "dict" not in vars(rx.State)


# --- never shared between users ----------------------------------------------


async def test_trees_built_inside_one_delta_are_decided_apart(
    mock_event_context: Any, auth_tree: Any
) -> None:
    """A var that renders other sessions in turn gets each session's own decision.

    Decisions are looked up by the id of the user's state, so each state decided
    for has to live until the delta is built: freed sooner, its id could pass to
    the next user's. None is held after that.
    """

    def is_admin(ctx: VarAuthContext) -> bool:
        return ctx.auth_user_state.userinfo.get("role") == "admin"

    left, _ = _two_states(is_admin)
    sent: list[Any] = []
    users: list[weakref.ref[Any]] = []
    alive: list[bool] = []

    def render(userinfo: OIDCUserInfo) -> None:
        tree = rx.State(_reflex_internal_init=True)  # type: ignore[call-arg]
        user = tree._get_state_from_cache(AuthUserState)
        user._userinfo = userinfo
        users.append(weakref.ref(user))
        state = cast("Any", tree._get_state_from_cache(left))
        state.a = "secret"
        sent.append(state.get_delta()[left.get_full_name()]["a" + FIELD_MARKER])

    class OverviewState(rx.State):
        @reflex_auth.var(auth=False)
        def overview(self) -> str:
            if not users:
                render(ADA)
                render(BOB)
                gc.collect()
                alive.extend(user() is not None for user in users)
            return ""

    _protect(OverviewState)
    root, _ = await auth_tree(ADA)
    state = await root.get_state(OverviewState)
    state.dirty_vars.add("overview")
    state._mark_dirty()
    await _send(root)
    assert sent == ["secret", "init"]
    assert alive == [True, True]
    gc.collect()
    assert [user() for user in users] == [None, None]


async def test_a_state_without_a_key_index_is_still_filtered(
    mock_event_context: Any, auth_tree: Any
) -> None:
    """A protection entry the sweep did not finish indexing withholds, not raises."""
    left, _ = _two_states(True)
    enforcement._DELTA_KEYS.pop(left)
    root, _ = await auth_tree(None)
    state = cast("Any", await root.get_state(left))
    state.a = "secret"
    delta = await root._get_resolved_delta()
    assert delta[left.get_full_name()]["a" + FIELD_MARKER] == "init"
