"""Unit tests for the user-defined audit hook (``reflex_auth/audit.py``).

Covers the ``emit_audit`` chokepoint (no-op / sync / async / fail-open), the
plugin's lazy import-path resolution, and the access-decision emission points
(event gate, page guard, stale-identity paths). Provider lifecycle emissions
(login/logout/refresh/expiry) are covered in ``test_oidc_state.py``, which has
the mock-IdP harness those flows need.
"""

from __future__ import annotations

import json
import logging
import sys
import types
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, Mock, patch

import pytest
import reflex_auth
from reflex_auth.audit import (
    AuditAction,
    AuditContext,
    AuditOutcome,
    emit_audit,
    snapshot_identity,
)
from reflex_auth.enforcement import AuthMiddleware, get_audit_hook

import reflex as rx
from reflex.event import Event

if TYPE_CHECKING:
    from reflex_auth.oidc.types import OIDCUserInfo


def _always_deny(ctx: Any) -> bool:
    """An authz check that denies everyone (forces DENY_TOAST)."""
    return False


class AuditGateState(rx.State):
    """A non-exempt app state with handlers at each auth level."""

    note: str = "n"

    @reflex_auth.event
    def protected(self):  # default auth=True
        """Handler behind the secure default."""
        self.note = "p"

    @reflex_auth.event(auth=False)
    def public(self):
        """Handler open to everyone."""
        self.note = "pub"

    @reflex_auth.event(auth=_always_deny)
    def denied(self):
        """Handler whose check denies everyone."""
        self.note = "d"


def test_enums_serialize_directly() -> None:
    """Actions/outcomes are str-valued so they serialize into JSON/log sinks."""
    payload = json.dumps({
        "action": AuditAction.LOGIN_COMPLETED,
        "outcome": AuditOutcome.SUCCESS,
    })
    assert payload == '{"action": "login_completed", "outcome": "success"}'
    assert AuditAction.EVENT_HANDLER.value == "event_handler"
    assert AuditOutcome.REDIRECTED_TO_FORBIDDEN.value == "redirected_to_forbidden"


async def test_emit_no_ops_without_plugin() -> None:
    """With no plugin bound, emission returns immediately without touching state."""
    state = Mock()
    await emit_audit(state, AuditAction.LOGOUT, AuditOutcome.SUCCESS)
    state.get_state.assert_not_called()


async def test_emit_no_ops_with_unset_hook(bind_plugin) -> None:
    """A bound plugin without ``audit=`` disables auditing (fast no-op)."""
    bind_plugin()
    state = Mock()
    await emit_audit(state, AuditAction.LOGOUT, AuditOutcome.SUCCESS)
    state.get_state.assert_not_called()


async def test_sync_hook_receives_context(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """A sync hook gets the action/outcome and a fully built context."""
    events = audit_recorder()
    root, auth_user = await auth_tree(sample_userinfo, "generic")

    await emit_audit(
        root,
        AuditAction.LOGIN_COMPLETED,
        AuditOutcome.SUCCESS,
        error_txid="txid-1",
    )

    (action, outcome, context) = events[0]
    assert action is AuditAction.LOGIN_COMPLETED
    assert outcome is AuditOutcome.SUCCESS
    assert isinstance(context, AuditContext)
    assert context.state is root
    assert context.auth_user_state is auth_user
    assert context.userinfo == sample_userinfo
    # The snapshot is a copy: wiping the live claims must not mutate it.
    auth_user._userinfo = {}
    assert context.userinfo == sample_userinfo
    # Provider defaults from the identity recorded on AuthUserState.
    assert context.provider == "generic"
    assert context.handler_name is None
    assert context.event_handler is None
    assert context.payload is None
    assert context.reason is None
    assert context.error_txid == "txid-1"
    assert isinstance(context.timestamp, float)


async def test_async_hook_is_awaited(auth_tree, bind_plugin) -> None:
    """An ``async def`` hook is awaited inline."""
    seen: list = []

    async def hook(action, outcome, context) -> None:  # noqa: RUF029
        seen.append(action)

    bind_plugin(audit=hook)
    root, _ = await auth_tree()

    await emit_audit(root, AuditAction.LOGOUT, AuditOutcome.SUCCESS)

    assert seen == [AuditAction.LOGOUT]


async def test_raising_hook_fails_open_and_logs(auth_tree, bind_plugin, caplog) -> None:
    """A raising hook is logged at ERROR and never breaks the caller."""

    def hook(action, outcome, context) -> None:
        msg = "sink down"
        raise RuntimeError(msg)

    bind_plugin(audit=hook)
    root, _ = await auth_tree()

    with caplog.at_level(logging.ERROR, logger="reflex_auth.audit"):
        await emit_audit(root, AuditAction.LOGOUT, AuditOutcome.SUCCESS)

    assert any(
        "Audit hook" in record.message and record.levelno == logging.ERROR
        for record in caplog.records
    )


async def test_anonymous_context_has_no_identity(auth_tree, audit_recorder) -> None:
    """Without a logged-in user the context carries no claims/provider."""
    events = audit_recorder()
    root, auth_user = await auth_tree()

    await emit_audit(root, AuditAction.PAGE_LOAD, AuditOutcome.REDIRECTED_TO_LOGIN)

    (_, _, context) = events[0]
    assert context.auth_user_state is auth_user
    assert context.userinfo is None
    assert context.provider is None


async def test_snapshot_identity_no_ops_without_hook() -> None:
    """The pre-reset snapshot helper is a fast no-op when auditing is off."""
    state = Mock()
    assert await snapshot_identity(state) is None
    state.get_state.assert_not_called()


async def test_snapshot_identity_copies_claims(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """The snapshot survives the reset that wipes the live handle."""
    audit_recorder()
    root, auth_user = await auth_tree(sample_userinfo, "generic")

    snapshot = await snapshot_identity(root)
    auth_user.reset()

    assert snapshot == sample_userinfo
    assert auth_user._userinfo == {}


def test_plugin_resolves_import_path_lazily() -> None:
    """``audit="module.function"`` resolves on first ``audit_hook`` access."""
    module = types.ModuleType("_audit_sink_mod")
    calls: list = []
    module.hook = lambda action, outcome, context: calls.append(action)  # type: ignore[attr-defined]
    sys.modules["_audit_sink_mod"] = module
    try:
        plugin = reflex_auth.AuthPlugin(audit="_audit_sink_mod.hook")
        assert plugin._audit == "_audit_sink_mod.hook"  # unresolved until accessed
        assert plugin.audit_hook is module.hook
        # Cached: subsequent access does not re-import.
        assert plugin.audit_hook is module.hook
    finally:
        del sys.modules["_audit_sink_mod"]


def test_bad_audit_import_path_fails_at_wiring() -> None:
    """A typo'd ``audit=`` import path fails startup, not the first auth flow."""
    plugin = reflex_auth.AuthPlugin(audit="definitely_not_a_module.hook")
    with pytest.raises(ValueError, match="could not be resolved"):
        plugin._validate_audit_config()


def test_non_callable_audit_fails_at_wiring() -> None:
    """A resolvable but non-callable ``audit=`` fails startup with a clear error."""
    plugin = reflex_auth.AuthPlugin(audit="json.__version__")
    with pytest.raises(TypeError, match="must be a callable"):
        plugin._validate_audit_config()


async def test_emit_fails_open_when_hook_lookup_raises(auth_tree, caplog) -> None:
    """A raising hook lookup (hot-reloaded misconfig) never breaks the caller."""
    root, _ = await auth_tree()

    with (
        patch(
            "reflex_auth.enforcement.get_audit_hook",
            Mock(side_effect=RuntimeError("bad hook config")),
        ),
        caplog.at_level(logging.ERROR, logger="reflex_auth.audit"),
    ):
        await emit_audit(root, AuditAction.LOGOUT, AuditOutcome.SUCCESS)
        assert await snapshot_identity(root) is None

    assert sum(r.levelno == logging.ERROR for r in caplog.records) == 2


async def test_emit_skips_load_with_provided_auth_user(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """Passing ``auth_user=`` skips the redundant per-event ``get_state``."""
    events = audit_recorder()
    _, auth_user = await auth_tree(sample_userinfo, "generic")
    state = Mock(router=Mock())

    await emit_audit(
        state, AuditAction.LOGOUT, AuditOutcome.SUCCESS, auth_user=auth_user
    )

    state.get_state.assert_not_called()
    (_, _, context) = events[0]
    assert context.auth_user_state is auth_user
    assert context.userinfo == sample_userinfo


async def test_snapshot_identity_skips_load_with_provided_auth_user(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """Passing ``auth_user=`` snapshots the held handle without a ``get_state``."""
    audit_recorder()
    _, auth_user = await auth_tree(sample_userinfo, "generic")
    state = Mock()

    assert await snapshot_identity(state, auth_user=auth_user) == sample_userinfo
    state.get_state.assert_not_called()


def test_get_audit_hook_reads_bound_plugin(bind_plugin) -> None:
    """The enforcement accessor resolves the hook through the bound plugin."""
    assert get_audit_hook() is None

    def hook(action, outcome, context) -> None:
        pass

    bind_plugin(audit=hook)
    assert get_audit_hook() is hook


async def test_gate_audits_anonymous_redirect(
    auth_tree, event_for, audit_recorder
) -> None:
    """A blocked anonymous event emits ``event_handler``/``redirected_to_login``."""
    events = audit_recorder()
    root, _ = await auth_tree()
    event = event_for(AuditGateState, "protected", {"k": "v"})

    update = await AuthMiddleware().preprocess(Mock(), root, event)

    assert update is not None  # blocked
    (action, outcome, context) = events[-1]
    assert action is AuditAction.EVENT_HANDLER
    assert outcome is AuditOutcome.REDIRECTED_TO_LOGIN
    assert context.event_handler is AuditGateState.event_handlers["protected"]
    assert context.handler_name == "protected"
    assert context.payload == {"k": "v"}


async def test_gate_audits_allowed(
    auth_tree, event_for, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """An allowed protected event emits ``event_handler``/``allowed``."""
    events = audit_recorder()
    root, _ = await auth_tree(sample_userinfo, "generic")

    with patch(
        "reflex_auth.enforcement.resolve_userinfo",
        AsyncMock(return_value=sample_userinfo),
    ):
        update = await AuthMiddleware().preprocess(
            Mock(), root, event_for(AuditGateState, "protected")
        )

    assert update is None  # allowed
    (action, outcome, context) = events[-1]
    assert action is AuditAction.EVENT_HANDLER
    assert outcome is AuditOutcome.ALLOWED
    assert context.userinfo == sample_userinfo
    assert context.provider == "generic"


async def test_gate_audits_denied_toast(
    auth_tree, event_for, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """An authz denial emits ``event_handler``/``denied_toast``."""
    events = audit_recorder()
    root, _ = await auth_tree(sample_userinfo, "generic")

    with patch(
        "reflex_auth.enforcement.resolve_userinfo",
        AsyncMock(return_value=sample_userinfo),
    ):
        update = await AuthMiddleware().preprocess(
            Mock(), root, event_for(AuditGateState, "denied")
        )

    assert update is not None  # blocked with the toast
    (action, outcome, _) = events[-1]
    assert action is AuditAction.EVENT_HANDLER
    assert outcome is AuditOutcome.DENIED_TOAST


async def test_gate_unmapped_outcome_fails_open(
    auth_tree, event_for, audit_recorder, sample_userinfo: OIDCUserInfo, caplog
) -> None:
    """An ``AuthOutcome`` missing from the audit mapping never breaks the gate."""
    from reflex_auth import enforcement

    events = audit_recorder()
    root, _ = await auth_tree(sample_userinfo, "generic")

    with (
        patch.dict(enforcement._AUDIT_OUTCOME, clear=True),
        patch(
            "reflex_auth.enforcement.resolve_userinfo",
            AsyncMock(return_value=sample_userinfo),
        ),
        caplog.at_level(logging.ERROR, logger="reflex_auth.enforcement"),
    ):
        update = await AuthMiddleware().preprocess(
            Mock(), root, event_for(AuditGateState, "protected")
        )

    assert update is None  # the allow still went through
    assert events == []
    assert any("not audited" in r.getMessage() for r in caplog.records)


async def test_page_guard_unmapped_outcome_fails_open(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo, caplog
) -> None:
    """An unmapped outcome loses the page-load audit event, never the guard."""
    from reflex_auth import page_guard as pg

    events = audit_recorder()
    root, _ = await auth_tree(sample_userinfo, "generic")

    with (
        patch.dict(pg._PAGE_AUDIT_OUTCOME, clear=True),
        patch.object(pg, "resolve_userinfo", AsyncMock(return_value=sample_userinfo)),
        caplog.at_level(logging.ERROR, logger="reflex_auth.page_guard"),
    ):
        result = await pg.page_guard(root)

    assert result is None  # allowed through
    assert events == []
    assert any("not audited" in r.getMessage() for r in caplog.records)


async def test_gate_does_not_audit_public_handler(
    auth_tree, event_for, audit_recorder
) -> None:
    """An explicit ``auth=False`` handler is not audited (volume control)."""
    events = audit_recorder()
    root, _ = await auth_tree()

    update = await AuthMiddleware().preprocess(
        Mock(), root, event_for(AuditGateState, "public")
    )

    assert update is None
    assert events == []


async def test_gate_does_not_audit_exempt_hydrate(auth_tree, audit_recorder) -> None:
    """Framework noise (hydrate, exempt states) stays un-audited."""
    events = audit_recorder()
    root, _ = await auth_tree()

    update = await AuthMiddleware().preprocess(
        Mock(), root, Event(name=f"{rx.State.get_full_name()}.hydrate", payload={})
    )

    assert update is None
    assert events == []


async def test_page_guard_audits_anonymous_redirect(auth_tree, audit_recorder) -> None:
    """An anonymous protected page load emits ``page_load``/``redirected_to_login``."""
    from reflex_auth.page_guard import page_guard

    events = audit_recorder()
    root, _ = await auth_tree()

    result = await page_guard(root)

    assert result is not None  # the login redirect
    (action, outcome, _) = events[-1]
    assert action is AuditAction.PAGE_LOAD
    assert outcome is AuditOutcome.REDIRECTED_TO_LOGIN


async def test_page_guard_audits_allowed(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """An authenticated allowed page load emits ``page_load``/``allowed``."""
    from reflex_auth import page_guard as pg

    events = audit_recorder()
    root, _ = await auth_tree(sample_userinfo, "generic")

    with patch.object(pg, "resolve_userinfo", AsyncMock(return_value=sample_userinfo)):
        await pg.page_guard(root)

    (action, outcome, context) = events[-1]
    assert action is AuditAction.PAGE_LOAD
    assert outcome is AuditOutcome.ALLOWED
    assert context.userinfo == sample_userinfo


async def test_page_guard_audits_forbidden_redirect(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo, redirect_path
) -> None:
    """A failing callable default emits ``page_load``/``redirected_to_forbidden``."""
    from reflex_auth import page_guard as pg

    events = audit_recorder(auth=_always_deny)
    root, _ = await auth_tree(sample_userinfo, "generic")

    with patch.object(pg, "resolve_userinfo", AsyncMock(return_value=sample_userinfo)):
        result = await pg.page_guard(root)

    assert redirect_path(result) == "/forbidden"
    (action, outcome, _) = events[-1]
    assert action is AuditAction.PAGE_LOAD
    assert outcome is AuditOutcome.REDIRECTED_TO_FORBIDDEN


async def test_page_guard_does_not_audit_public_default(
    auth_tree, audit_recorder
) -> None:
    """With ``auth=False`` configured the page is public and never audited."""
    from reflex_auth.page_guard import page_guard

    events = audit_recorder(auth=False)
    root, _ = await auth_tree()

    result = await page_guard(root)

    assert result is None  # allowed through
    assert events == []


async def test_login_guard_audits_both_outcomes(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """``require_login`` pages audit ``allowed`` / ``redirected_to_login``."""
    from reflex_auth import page_guard as pg

    events = audit_recorder()
    root, _ = await auth_tree(sample_userinfo, "generic")

    with patch.object(pg, "resolve_userinfo", AsyncMock(return_value=sample_userinfo)):
        await pg.login_guard(root)
    assert (events[-1][0], events[-1][1]) == (
        AuditAction.PAGE_LOAD,
        AuditOutcome.ALLOWED,
    )

    with patch.object(pg, "resolve_userinfo", AsyncMock(return_value=None)):
        await pg.login_guard(root)
    assert (events[-1][0], events[-1][1]) == (
        AuditAction.PAGE_LOAD,
        AuditOutcome.REDIRECTED_TO_LOGIN,
    )


async def test_stale_cookie_expiry_audited_with_snapshot(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """Cookies dying out-of-band emit ``session_expired`` with the dead identity."""
    from reflex_auth.enforcement import resolve_userinfo

    events = audit_recorder()
    root, auth_user = await auth_tree(sample_userinfo, "generic")

    assert await resolve_userinfo(root) is None

    (action, outcome, context) = events[-1]
    assert action is AuditAction.SESSION_EXPIRED
    assert outcome is AuditOutcome.SUCCESS
    assert context.reason == "stale_cookies"
    # The pre-clear snapshot records who expired, though the live claims are gone.
    assert context.userinfo == sample_userinfo
    assert auth_user._userinfo == {}
    # Repeat resolutions must not re-emit (nothing left to clear).
    events.clear()
    assert await resolve_userinfo(root) is None
    assert events == []


async def test_do_logout_stale_identity_audited(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """The tokenless stale-identity cleanup emits ``logout``/``success``."""
    from reflex_auth.routes import AuthRouteState

    events = audit_recorder()
    root, auth_user = await auth_tree(sample_userinfo, "generic")
    route_state = await root.get_state(AuthRouteState)

    result = await AuthRouteState.event_handlers["do_logout"].fn(route_state)

    assert isinstance(result, rx.event.EventSpec)
    (action, outcome, context) = events[-1]
    assert action is AuditAction.LOGOUT
    assert outcome is AuditOutcome.SUCCESS
    assert context.provider == "generic"
    assert context.reason == "stale_identity_cleanup"
    # Snapshot captured before ``auth_user.reset()`` wiped the identity.
    assert context.userinfo == sample_userinfo
    assert auth_user._userinfo == {}


async def test_identity_load_failure_logged(auth_tree, audit_recorder, caplog) -> None:
    """A failed ``AuthUserState`` read is logged, never silently anonymized."""
    events = audit_recorder()
    root, _ = await auth_tree()

    with (
        patch(
            "reflex_auth.enforcement._auth_user_for_state",
            Mock(side_effect=RuntimeError("backend down")),
        ),
        caplog.at_level(logging.ERROR, logger="reflex_auth.audit"),
    ):
        await emit_audit(root, AuditAction.LOGOUT, AuditOutcome.SUCCESS)

    (_, _, context) = events[0]
    assert context.userinfo is None
    assert any(
        "AuthUserState" in record.message and record.levelno == logging.ERROR
        for record in caplog.records
    )


async def test_emit_does_not_load_identity_state(
    auth_tree, audit_recorder, monkeypatch
) -> None:
    """The audit path reads identity from the tree cache only, never loads it.

    Loading as a side effect would resurrect stale claims the negative-
    resolution sweep deliberately left unloaded — and the delta filter would
    then authorize with them.
    """
    events = audit_recorder()
    root, _ = await auth_tree()
    spy = AsyncMock()
    monkeypatch.setattr(type(root), "get_state", spy)

    await emit_audit(root, AuditAction.PAGE_LOAD, AuditOutcome.REDIRECTED_TO_LOGIN)

    spy.assert_not_awaited()
    assert len(events) == 1


async def test_route_query_redacted(auth_tree, audit_recorder) -> None:
    """The audited route carries no query/fragment (OAuth codes, app tokens)."""
    from reflex.istate.data import RouterData

    events = audit_recorder()
    root, _ = await auth_tree()
    root.router = RouterData.from_router_data({
        "pathname": "/oauth/callback",
        "query": {},
        "token": "tok",
        "sid": "sid",
        "headers": {
            "origin": "https://app.example.com/oauth/callback?code=SECRET&state=CSRF",
            "host": "app.example.com",
        },
    })

    await emit_audit(root, AuditAction.PAGE_LOAD, AuditOutcome.ALLOWED)

    (_, _, context) = events[0]
    assert context.route is not None
    assert "SECRET" not in context.route
    assert "?" not in context.route
    assert "/oauth/callback" in context.route


async def test_hook_payload_mutation_does_not_alter_source(
    auth_tree, bind_plugin
) -> None:
    """A hook mutating ``context.payload`` cannot alter the real event args."""

    def hook(action, outcome, context) -> None:
        context.payload["secret"] = "redacted"
        context.payload["nested"]["inner"] = "redacted"

    bind_plugin(audit=hook)
    root, _ = await auth_tree()
    payload = {"secret": "value", "nested": {"inner": "value"}}

    await emit_audit(
        root, AuditAction.EVENT_HANDLER, AuditOutcome.ALLOWED, payload=payload
    )

    assert payload == {"secret": "value", "nested": {"inner": "value"}}


async def test_stale_sweep_skips_expiry_on_indeterminate_lookup(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """A raising provider lookup must not fabricate a ``session_expired``.

    A transient state-backend/IdP failure is indeterminate — the session may
    recover on the next request — so the sweep still clears (fail-closed) but
    does not record an expiry it has no evidence for.
    """
    from reflex_auth.enforcement import resolve_userinfo

    events = audit_recorder()
    root, auth_user = await auth_tree(sample_userinfo, "generic")

    class RaisingRecordedProvider:
        __provider__ = "generic"

    with patch(
        "reflex_auth.enforcement.get_auth_providers",
        Mock(return_value=[RaisingRecordedProvider]),
    ):
        assert await resolve_userinfo(root) is None

    assert [e for e in events if e[0] is AuditAction.SESSION_EXPIRED] == []
    # Still fail-closed: the unresolvable claims were cleared regardless.
    assert auth_user._userinfo == {}


async def test_stale_sweep_emits_expiry_despite_unrelated_provider_failure(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """Only the recorded provider's lookup can make the sweep indeterminate.

    An unrelated provider raising must not suppress (and thus permanently
    lose, since the claims are cleared) the recorded session's expiry record
    when the recorded provider's absence is definitive.
    """
    from reflex_auth.enforcement import resolve_userinfo

    events = audit_recorder()
    root, auth_user = await auth_tree(sample_userinfo, "generic")

    class RaisingUnrelatedProvider:
        __provider__ = "other"

    with patch(
        "reflex_auth.enforcement.get_auth_providers",
        Mock(return_value=[RaisingUnrelatedProvider]),
    ):
        assert await resolve_userinfo(root) is None

    (action, _outcome, context) = events[-1]
    assert action is AuditAction.SESSION_EXPIRED
    assert context.reason == "stale_cookies"
    assert context.userinfo == sample_userinfo
    assert auth_user._userinfo == {}


async def test_hook_userinfo_mutation_does_not_alter_source(
    auth_tree, bind_plugin
) -> None:
    """A hook mutating ``context.userinfo`` cannot alter the provider's cache."""

    def hook(action, outcome, context) -> None:
        context.userinfo.pop("email")
        context.userinfo["nested"]["inner"] = "redacted"

    bind_plugin(audit=hook)
    root, _ = await auth_tree()
    userinfo: Any = {"email": "a@b.c", "nested": {"inner": "value"}}

    await emit_audit(
        root, AuditAction.PAGE_LOAD, AuditOutcome.ALLOWED, userinfo=userinfo
    )

    assert userinfo == {"email": "a@b.c", "nested": {"inner": "value"}}


async def test_do_logout_stale_cleanup_failure_audited(
    auth_tree, audit_recorder, sample_userinfo: OIDCUserInfo
) -> None:
    """A failing stale-identity cleanup emits ``logout``/``failure``.

    The destructive cleanup can raise (remote state backend down); the
    already-snapshotted identity must still produce a failure record before
    the error propagates.
    """
    from reflex_auth.routes import AuthRouteState

    events = audit_recorder()
    root, _ = await auth_tree(sample_userinfo, "generic")
    route_state = await root.get_state(AuthRouteState)

    with (
        patch(
            "reflex_auth.routes.reset_app_state",
            AsyncMock(side_effect=RuntimeError("backend down")),
        ),
        pytest.raises(RuntimeError, match="backend down"),
    ):
        await AuthRouteState.event_handlers["do_logout"].fn(route_state)

    (action, outcome, context) = events[-1]
    assert action is AuditAction.LOGOUT
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "stale_identity_cleanup_failed"
    assert context.provider == "generic"
    assert context.userinfo == sample_userinfo
