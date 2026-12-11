"""Tests for the async-capable authz check contract (event handlers + fields/vars).

A check receives a single context object and may be ``async`` —
``check(ctx: EventAuthContext)`` for an event, ``check(ctx: VarAuthContext)`` for
a field/var, or ``check(ctx: AuthContext)`` for one function usable on both. A
SYNC check reads claims straight off ``ctx.auth_user_state``
(``ctx.auth_user_state.userinfo``); an ASYNC check ``await``s
``ctx.auth_user_state.get_state(...)``. Whether a check ran sync or async is
decided by its RESULT, never by inspecting the function (so an ``async def
__call__`` callable object works). These cover:

- ``evaluate_auth_async`` runs sync and async event checks (allow / deny / raise /
  anonymous), passing an ``EventAuthContext``.
- the sync ``evaluate_auth`` fails CLOSED for any callable check (it cannot run
  one) — including a callable object with ``async def __call__``.
- a SYNC field/var check runs INLINE in ``get_delta`` (delivered/withheld with no
  guard coroutine); an ASYNC one is deferred into the delta as a guard coroutine
  reflex's ``_resolve_delta`` awaits, then pruned via ``_DROP_FROM_DELTA``.
- the async ``is_protected`` runs both sync and async checks against the event's
  ``AuthUserState`` (resolved via the ``EventContext``), failing closed when called
  outside an event (no resolvable user).
- the check receives a ``VarAuthContext`` / ``EventAuthContext`` carrying the
  surface object and the live ``AuthUserState``.
- a single ``AuthContext``-typed check guards both an event and a field.
- the ``dict()`` path drops async-checked vars and never embeds a coroutine.
"""

from __future__ import annotations

import inspect
from typing import Any, cast

import reflex_auth
from reflex_auth.enforcement import (
    AuthOutcome,
    default_protect_state,
    evaluate_auth,
    evaluate_auth_async,
    install_delta_filter,
    is_protected,
)
from reflex_auth.oidc.types import OIDCUserInfo
from reflex_auth.types import (
    AuthContext,
    EventAuthCheck,
    EventAuthContext,
    FieldVarAuthCheck,
    VarAuthContext,
)
from reflex_auth.user_state import AuthUserState
from reflex_base.constants.state import FIELD_MARKER

import reflex as rx
import reflex.state as rx_state


async def _async_allow(*args: Any) -> bool:  # noqa: RUF029
    """An async check (any arity) that always passes."""
    return True


async def _async_deny(*args: Any) -> bool:  # noqa: RUF029
    """An async check (any arity) that always fails."""
    return False


async def _async_raise(*args: Any) -> bool:  # noqa: RUF029
    """An async check that raises (must fail closed)."""
    msg = "boom"
    raise RuntimeError(msg)


def _sync_allow(*args: Any) -> bool:
    """A SYNC check (any arity) that always passes."""
    return True


def _sync_deny(*args: Any) -> bool:
    """A SYNC check (any arity) that always fails."""
    return False


def _with_groups(base: OIDCUserInfo, groups: list[str]) -> OIDCUserInfo:
    """Return a copy of ``base`` with its ``groups`` claim replaced."""
    return cast(OIDCUserInfo, {**base, "groups": groups})


def _is_mod_claim(auth_user: AuthUserState) -> bool:
    """Whether the user is in the ``moderators`` group (shared by the demo checks)."""
    return "moderators" in (auth_user.userinfo.get("groups") or [])


def _field_is_mod(ctx: VarAuthContext) -> bool:
    """A SYNC field/var check (var-only context) reading the user's claims."""
    return _is_mod_claim(ctx.auth_user_state)


def _event_is_mod(ctx: EventAuthContext) -> bool:
    """A SYNC event check (event-only context) reading the user's claims."""
    return _is_mod_claim(ctx.auth_user_state)


def _is_mod(ctx: AuthContext) -> bool:
    """A SYNC check usable on EITHER surface (reads only the user state)."""
    return _is_mod_claim(ctx.auth_user_state)


# Compile-time contract check (validated by ``uv run pyright``): an
# ``AuthContext``-typed check satisfies BOTH surface aliases via parameter
# contravariance, so one function can guard either surface. The per-surface
# checks (``_event_is_mod`` / ``_field_is_mod``) are exercised directly by the
# tests below.
_dual_on_event: EventAuthCheck = _is_mod
_dual_on_field: FieldVarAuthCheck = _is_mod


class _AsyncObjCheck:
    """A callable object whose ``__call__`` is async (the remote-authz idiom)."""

    def __init__(self, allow: bool) -> None:
        self.allow = allow

    async def __call__(self, *args: Any) -> bool:
        return self.allow


# --- event-handler checks via evaluate_auth_async ---


async def test_async_event_check_allows(sample_userinfo: OIDCUserInfo) -> None:
    """A truthy async event check allows the handler."""
    outcome = await evaluate_auth_async(
        _async_allow,
        sample_userinfo,
        handler=None,
        auth_user=AuthUserState(),
        payload={},
    )
    assert outcome is AuthOutcome.ALLOW


async def test_async_event_check_denies(sample_userinfo: OIDCUserInfo) -> None:
    """A falsey async event check denies with a toast (never a login redirect)."""
    outcome = await evaluate_auth_async(
        _async_deny,
        sample_userinfo,
        handler=None,
        auth_user=AuthUserState(),
        payload={},
    )
    assert outcome is AuthOutcome.DENY_TOAST


async def test_async_event_check_raise_denies(sample_userinfo: OIDCUserInfo) -> None:
    """An async event check that raises fails closed (deny toast)."""
    outcome = await evaluate_auth_async(
        _async_raise,
        sample_userinfo,
        handler=None,
        auth_user=AuthUserState(),
        payload={},
    )
    assert outcome is AuthOutcome.DENY_TOAST


async def test_async_event_check_anon_redirects() -> None:
    """An anonymous caller is redirected to login BEFORE the check runs."""
    outcome = await evaluate_auth_async(
        _async_allow, None, handler=None, auth_user=None, payload={}
    )
    assert outcome is AuthOutcome.REDIRECT_TO_LOGIN


async def test_event_check_denied_when_user_unresolved(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A callable-gated event with userinfo but no resolvable user fails closed.

    Mirrors the field/var path: when the ``AuthUserState`` cannot be loaded the
    check is skipped entirely and the event is denied — a permissive check that
    ignores the user can never open the gate.
    """
    calls: list[Any] = []

    def permissive(ctx: EventAuthContext) -> bool:
        calls.append(ctx)
        return True

    outcome = await evaluate_auth_async(
        permissive, sample_userinfo, handler=None, auth_user=None, payload={}
    )
    assert outcome is AuthOutcome.DENY_TOAST
    assert calls == []


async def test_async_evaluate_bool_passthrough(sample_userinfo: OIDCUserInfo) -> None:
    """The non-callable branches match the sync decision tree."""
    assert await evaluate_auth_async(False, None) is AuthOutcome.ALLOW
    assert await evaluate_auth_async(True, sample_userinfo) is AuthOutcome.ALLOW
    assert await evaluate_auth_async(True, None) is AuthOutcome.REDIRECT_TO_LOGIN


async def test_event_check_receives_handler_payload_auth_user(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """An event check is invoked as ``check(ctx)`` with an ``EventAuthContext``."""
    seen: dict[str, Any] = {}
    sentinel_handler: Any = object()
    sentinel_user: Any = object()

    async def check(ctx: EventAuthContext) -> bool:  # noqa: RUF029
        seen["handler"] = ctx.event_handler
        seen["payload"] = ctx.payload
        seen["auth_user"] = ctx.auth_user_state
        return True

    outcome = await evaluate_auth_async(
        check,
        sample_userinfo,
        handler=sentinel_handler,
        auth_user=sentinel_user,
        payload={"id": 7},
    )
    assert outcome is AuthOutcome.ALLOW
    assert seen["handler"] is sentinel_handler
    assert seen["payload"] == {"id": 7}
    assert seen["auth_user"] is sentinel_user


async def test_sync_event_check_reads_auth_user_claims(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A plain (sync) event check reading ``auth_user.userinfo`` runs via the gate."""
    user = AuthUserState()
    user._userinfo = sample_userinfo  # member of the ``moderators`` group
    assert (
        await evaluate_auth_async(
            _event_is_mod, sample_userinfo, handler=None, auth_user=user, payload={}
        )
        is AuthOutcome.ALLOW
    )
    user._userinfo = _with_groups(sample_userinfo, ["users"])
    assert (
        await evaluate_auth_async(
            _event_is_mod, sample_userinfo, handler=None, auth_user=user, payload={}
        )
        is AuthOutcome.DENY_TOAST
    )


def test_sync_evaluate_auth_denies_any_callable(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """The sync ``evaluate_auth`` cannot run a check, so it denies any callable."""
    assert evaluate_auth(_async_allow, sample_userinfo) is AuthOutcome.DENY_TOAST
    assert evaluate_auth(_sync_allow, sample_userinfo) is AuthOutcome.DENY_TOAST
    assert (
        evaluate_auth(_AsyncObjCheck(allow=True), sample_userinfo)
        is AuthOutcome.DENY_TOAST
    )


def test_sync_evaluate_auth_bool_branches(sample_userinfo: OIDCUserInfo) -> None:
    """The sync ``evaluate_auth`` still decides the bool/anon branches."""
    assert evaluate_auth(False, None) is AuthOutcome.ALLOW
    assert evaluate_auth(True, sample_userinfo) is AuthOutcome.ALLOW
    assert evaluate_auth(True, None) is AuthOutcome.REDIRECT_TO_LOGIN


# --- field/var checks via the delta (get_delta) path ---


async def _resolved_secret(inst: rx.State) -> Any:
    """Dirty + filter + resolve ``inst``'s ``secret`` delta; return its subdelta.

    ``inst`` must come from a tree whose ``AuthUserState`` carries the identity to
    authorize against -- the delta filter reads it from there.
    """
    inst.secret = "changed"  # type: ignore[attr-defined]
    return (await rx_state._resolve_delta(inst.get_delta())).get(
        inst.get_full_name(), {}
    )


async def test_async_field_delivered_when_allowed(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """An allowed async field check delivers the value in the resolved delta."""

    class AllowFieldState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=_async_allow)

    default_protect_state(AllowFieldState)
    install_delta_filter(AllowFieldState)
    inst = await authed_state(AllowFieldState, userinfo=sample_userinfo)
    sub = await _resolved_secret(inst)
    assert sub["secret" + FIELD_MARKER] == "changed"


async def test_async_field_withheld_when_denied(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A denied async field check is withheld as the placeholder in the delta.

    The authed value is never delivered; instead the field's default placeholder
    reaches the client so a stale prior value is blanked out.
    """

    class DenyFieldState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=_async_deny)

    default_protect_state(DenyFieldState)
    install_delta_filter(DenyFieldState)
    inst = await authed_state(DenyFieldState, userinfo=sample_userinfo)
    sub = await _resolved_secret(inst)
    assert sub["secret" + FIELD_MARKER] == "init"


async def test_async_field_withheld_when_check_raises(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """An async field check that raises fails closed (placeholder delivered)."""

    class RaiseFieldState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=_async_raise)

    default_protect_state(RaiseFieldState)
    install_delta_filter(RaiseFieldState)
    inst = await authed_state(RaiseFieldState, userinfo=sample_userinfo)
    sub = await _resolved_secret(inst)
    assert sub["secret" + FIELD_MARKER] == "init"


async def test_sync_field_check_runs_inline_delivered(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A SYNC field check resolves inline in get_delta — delivered, no coroutine."""

    class SyncAllowState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=_sync_allow)

    default_protect_state(SyncAllowState)
    install_delta_filter(SyncAllowState)
    inst = await authed_state(SyncAllowState, userinfo=sample_userinfo)
    inst.secret = "changed"
    subdelta = inst.get_delta().get(inst.get_full_name(), {})
    # Resolved inline by get_delta itself (no guard coroutine left to await).
    assert subdelta["secret" + FIELD_MARKER] == "changed"
    assert not any(inspect.iscoroutine(v) for v in subdelta.values())


async def test_sync_field_check_runs_inline_withheld(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A failing SYNC check withholds inline in get_delta as the placeholder."""

    class SyncDenyState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=_sync_deny)

    default_protect_state(SyncDenyState)
    install_delta_filter(SyncDenyState)
    inst = await authed_state(SyncDenyState, userinfo=sample_userinfo)
    inst.secret = "changed"
    subdelta = inst.get_delta().get(inst.get_full_name(), {})
    assert subdelta["secret" + FIELD_MARKER] == "init"


async def test_sync_field_check_reads_auth_user_claims(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A sync field check decides from ``auth_user.userinfo`` (claims-based gating)."""

    class ModFieldState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=_field_is_mod)

    default_protect_state(ModFieldState)
    install_delta_filter(ModFieldState)
    # sample_userinfo is a moderator -> delivered.
    inst_mod = await authed_state(ModFieldState, userinfo=sample_userinfo)
    inst_mod.secret = "changed"
    sub_mod = inst_mod.get_delta().get(inst_mod.get_full_name(), {})
    assert sub_mod["secret" + FIELD_MARKER] == "changed"
    # A non-moderator with the same machinery -> withheld as the placeholder.
    inst_user = await authed_state(
        ModFieldState, userinfo=_with_groups(sample_userinfo, ["users"])
    )
    inst_user.secret = "changed-again"
    sub_user = inst_user.get_delta().get(inst_user.get_full_name(), {})
    assert sub_user["secret" + FIELD_MARKER] == "init"


async def test_async_field_anon_withheld_without_running_check(
    authed_state: Any,
) -> None:
    """An anonymous caller never gets a guard coroutine; the placeholder is sent."""

    class AnonFieldState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=_async_allow)

    default_protect_state(AnonFieldState)
    install_delta_filter(AnonFieldState)
    inst = await authed_state(AnonFieldState)
    inst.secret = "changed"
    subdelta = inst.get_delta().get(inst.get_full_name(), {})
    assert subdelta["secret" + FIELD_MARKER] == "init"
    assert not any(inspect.iscoroutine(v) for v in subdelta.values())


async def test_async_callable_object_field_withheld_when_denied(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A denying callable-object async field check withholds as the placeholder."""

    class ObjDenyState(rx.State):
        secret: rx.Field[str] = reflex_auth.field(
            "init", auth=_AsyncObjCheck(allow=False)
        )

    default_protect_state(ObjDenyState)
    install_delta_filter(ObjDenyState)
    inst = await authed_state(ObjDenyState, userinfo=sample_userinfo)
    sub = await _resolved_secret(inst)
    assert sub["secret" + FIELD_MARKER] == "init"


async def test_async_callable_object_field_delivered_when_allowed(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """An allowing callable-object async field check delivers the value."""

    class ObjAllowState(rx.State):
        secret: rx.Field[str] = reflex_auth.field(
            "init", auth=_AsyncObjCheck(allow=True)
        )

    default_protect_state(ObjAllowState)
    install_delta_filter(ObjAllowState)
    inst = await authed_state(ObjAllowState, userinfo=sample_userinfo)
    sub = await _resolved_secret(inst)
    assert sub["secret" + FIELD_MARKER] == "changed"


async def test_field_check_receives_field_and_auth_user(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """The field/var check is invoked as ``check(ctx)`` with a ``VarAuthContext``."""
    seen: dict[str, Any] = {}

    def check(ctx: VarAuthContext) -> bool:
        seen["field_or_var"] = ctx.field_or_var
        seen["auth_user"] = ctx.auth_user_state
        return True

    class RootState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=check)

    default_protect_state(RootState)
    install_delta_filter(RootState)
    inst = await authed_state(RootState, userinfo=sample_userinfo)
    inst.secret = "changed"
    inst.get_delta()
    assert seen["auth_user"] is inst._get_state_from_cache(AuthUserState)
    assert seen["field_or_var"] is RootState.base_vars["secret"]


async def test_union_typed_check_guards_both_event_and_field(
    authed_state: Any,
    mock_event_context: Any,
    set_event_auth_user: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """One ``AuthContext``-typed check (``_is_mod``) guards an event AND a field."""
    # Event surface: runs via the async gate.
    user = AuthUserState()
    user._userinfo = sample_userinfo  # a moderator
    assert (
        await evaluate_auth_async(
            _is_mod, sample_userinfo, handler=None, auth_user=user, payload={}
        )
        is AuthOutcome.ALLOW
    )

    # Field surface: the same function runs via ``is_protected``.
    class DualState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=_is_mod)

    default_protect_state(DualState)
    await set_event_auth_user(mock_event_context, userinfo=sample_userinfo)
    assert await is_protected(DualState, "secret", userinfo=sample_userinfo) is False


async def test_is_protected_runs_sync_and_async_checks(
    mock_event_context: Any,
    set_event_auth_user: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """``is_protected`` evaluates both sync and async checks against the event user."""

    class ProtectedState(rx.State):
        a: rx.Field[str] = reflex_auth.field(
            "x", auth=_async_allow
        )  # async pass -> open
        b: rx.Field[str] = reflex_auth.field(
            "y", auth=_field_is_mod
        )  # sync pass -> open
        c: rx.Field[str] = reflex_auth.field(
            "z", auth=_sync_deny
        )  # sync fail -> protected
        d: rx.Field[str] = reflex_auth.field(
            "w", auth=_AsyncObjCheck(allow=True)
        )  # async open
        e: rx.Field[str] = reflex_auth.field(
            "v", auth=_async_deny
        )  # async fail -> protected

    default_protect_state(ProtectedState)
    await set_event_auth_user(mock_event_context, userinfo=sample_userinfo)  # moderator
    assert await is_protected(ProtectedState, "a", userinfo=sample_userinfo) is False
    assert await is_protected(ProtectedState, "b", userinfo=sample_userinfo) is False
    assert await is_protected(ProtectedState, "c", userinfo=sample_userinfo) is True
    assert await is_protected(ProtectedState, "d", userinfo=sample_userinfo) is False
    assert await is_protected(ProtectedState, "e", userinfo=sample_userinfo) is True


async def test_is_protected_callable_fails_closed_outside_event(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """Outside an event (no ``EventContext``) a callable-checked var fails closed."""

    class NoUserState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("y", auth=_sync_allow)

    default_protect_state(NoUserState)
    # No EventContext -> the user cannot be loaded -> the check cannot run.
    assert await is_protected(NoUserState, "secret", userinfo=sample_userinfo) is True


async def test_dict_path_withholds_async_checked_var_no_coroutine(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """The full-dict path withholds async-checked vars as the placeholder, no coroutine."""

    class DictFieldState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=_async_allow)

    default_protect_state(DictFieldState)
    install_delta_filter(DictFieldState)
    inst = await authed_state(DictFieldState, userinfo=sample_userinfo)
    d = inst.dict()
    subdelta = d.get(inst.get_full_name(), {})
    assert subdelta["secret" + FIELD_MARKER] == "init"
    assert not any(inspect.iscoroutine(v) for v in subdelta.values())


async def test_dict_defer_to_guard_resolves_async_field_inline(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """``dict(defer_to_guard=True)`` resolves an allowed async-checked var inline.

    The headless MCP / REST ``resolve_state_dict`` read awaits the dict through
    ``_resolve_delta`` and has no page guard to redeliver a withheld var later,
    so it opts into guard coroutines: the allowed var's real value is delivered
    (not the placeholder), with no coroutine left in the dict.
    """

    class DeferAllowState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=_async_allow)

    default_protect_state(DeferAllowState)
    install_delta_filter(DeferAllowState)
    inst = await authed_state(DeferAllowState, userinfo=sample_userinfo)
    inst.secret = "changed"  # type: ignore[attr-defined]

    resolved = await rx_state._resolve_delta(inst.dict(defer_to_guard=True))
    subdelta = resolved.get(inst.get_full_name(), {})
    # Resolved inline to the real value (vs. the "init" placeholder above).
    assert subdelta["secret" + FIELD_MARKER] == "changed"
    assert not any(inspect.iscoroutine(v) for v in subdelta.values())


async def test_dict_defer_to_guard_still_withholds_denied_async_field(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A denied async check is withheld even with ``defer_to_guard=True``: the
    guard coroutine drops the value, so the real value never reaches the caller.
    """

    class DeferDenyState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=_async_deny)

    default_protect_state(DeferDenyState)
    install_delta_filter(DeferDenyState)
    inst = await authed_state(DeferDenyState, userinfo=sample_userinfo)
    inst.secret = "changed"  # type: ignore[attr-defined]

    resolved = await rx_state._resolve_delta(inst.dict(defer_to_guard=True))
    subdelta = resolved.get(inst.get_full_name(), {})
    assert subdelta.get("secret" + FIELD_MARKER) != "changed"
    assert not any(inspect.iscoroutine(v) for v in subdelta.values())


async def test_async_computed_var_with_sync_check_delivers(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """An ASYNC computed var guarded by a SYNC check: check inline, getter resolved.

    The sync check passes inline (keeping the var's value), and the value is itself
    an async-getter coroutine that ``_resolve_delta`` awaits — so the resolved
    string is delivered with no un-awaited coroutine left behind.
    """

    class MixAllowState(rx.State):
        @reflex_auth.var(auth=_field_is_mod, initial_value="")
        async def acv(self) -> str:
            return "async-val"

    default_protect_state(MixAllowState)
    install_delta_filter(MixAllowState)
    inst = await authed_state(MixAllowState, userinfo=sample_userinfo)  # a moderator
    inst.dirty_vars.add("acv")
    inst._mark_dirty()
    sub = (await rx_state._resolve_delta(inst.get_delta())).get(
        inst.get_full_name(), {}
    )
    assert sub["acv" + FIELD_MARKER] == "async-val"


async def test_async_computed_var_with_sync_check_withheld(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A failing SYNC check on an ASYNC computed var withholds its placeholder.

    The getter coroutine is closed (never awaited) and the var's
    ``initial_value`` placeholder is delivered instead.
    """

    class MixDenyState(rx.State):
        @reflex_auth.var(auth=_field_is_mod, initial_value="")
        async def acv(self) -> str:
            return "async-val"

    default_protect_state(MixDenyState)
    install_delta_filter(MixDenyState)
    inst = await authed_state(
        MixDenyState, userinfo=_with_groups(sample_userinfo, ["users"])
    )  # not a moderator
    inst.dirty_vars.add("acv")
    inst._mark_dirty()
    subdelta = inst.get_delta().get(inst.get_full_name(), {})
    assert subdelta["acv" + FIELD_MARKER] == ""
    assert not any(inspect.iscoroutine(v) for v in subdelta.values())


async def test_dict_path_runs_sync_check_inline(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A SYNC check resolves inline on the full-dict path too (delivered when allowed)."""

    class DictSyncState(rx.State):
        secret: rx.Field[str] = reflex_auth.field("init", auth=_field_is_mod)

    default_protect_state(DictSyncState)
    install_delta_filter(DictSyncState)
    inst = await authed_state(DictSyncState, userinfo=sample_userinfo)  # a moderator
    d = inst.dict()
    subdelta = d.get(inst.get_full_name(), {})
    assert subdelta["secret" + FIELD_MARKER] == "init"
    assert not any(inspect.iscoroutine(v) for v in subdelta.values())
