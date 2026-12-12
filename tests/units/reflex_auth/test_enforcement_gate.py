"""Behavior tests for the per-event auth gate and userinfo resolution.

These cover the runtime enforcement gate: ``AuthMiddleware``
maps the resolved handler ``auth`` + userinfo to a blocking ``StateUpdate``
(redirect on authn-fail, "Action not allowed" toast on authz-fail, ``None`` on
allow), and ``resolve_userinfo`` resolves the active user once per event. They
exercise the real path end-to-end: ``reflex_auth.event`` handlers defined on a real
non-exempt State must register and carry their ``auth`` through to the gate.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, Mock, patch

import pytest
import reflex_auth
from reflex_auth.enforcement import (
    AuthMiddleware,
    AuthOutcome,
    resolve_auth,
    resolve_userinfo,
)
from reflex_auth.oidc.state import GenericOIDCAuthState
from reflex_auth.types import EventAuthContext

import reflex as rx
from reflex.event import Event
from reflex.state import StateUpdate

if TYPE_CHECKING:
    from reflex_auth.oidc.types import OIDCUserInfo


def _payload_allows(ctx: EventAuthContext) -> bool:
    """Event authz check invoked as ``check(ctx)`` (decides on ``ctx.payload``).

    Decides on the payload here (claims-based gating via ``ctx.auth_user_state``
    is covered end-to-end by the integration tests); this keeps the gate-plumbing
    unit tests free of a live state tree.
    """
    return bool(ctx.payload.get("allow"))


class GateState(rx.State):
    """A non-exempt app state with handlers at each auth level."""

    note: str = "n"

    @reflex_auth.event
    def protected(self):  # default auth=True
        """Handler behind the secure default."""
        self.note = "p"

    @rx.event
    def rx_default(self):  # upstream rx.event -> secure default auth=True
        """Plain ``rx.event`` handler, which inherits the secure default."""
        self.note = "rx"

    @reflex_auth.event(auth=False)
    def public(self):
        """Handler open to everyone."""
        self.note = "pub"

    @reflex_auth.event(auth=_payload_allows)
    def mod_action(self):
        """Handler guarded by a payload check."""
        self.note = "m"


def _event_for(
    state_cls: type, handler_name: str, payload: dict | None = None
) -> Event:
    """Build an Event targeting ``state_cls.handler_name`` with an optional payload."""
    return Event(
        name=f"{state_cls.get_full_name()}.{handler_name}", payload=payload or {}
    )


def test_state_update_allow_is_none():
    """ALLOW produces no blocking update (event proceeds)."""
    assert (
        AuthMiddleware()._state_update_for(AuthOutcome.ALLOW, "http://app.test/page")
        is None
    )


def test_state_update_redirect_to_configured_login(redirect_path, bind_plugin):
    """REDIRECT_TO_LOGIN blocks with a redirect to the registered endpoint."""
    bind_plugin(login_endpoint="/signin")
    update = AuthMiddleware()._state_update_for(
        AuthOutcome.REDIRECT_TO_LOGIN, "http://app.test/signin"
    )
    assert isinstance(update, StateUpdate)
    assert redirect_path(update) == "/signin"


def test_state_update_redirect_preserves_current_page(redirect_path, bind_plugin):
    """REDIRECT_TO_LOGIN carries the caller's page as ``redirect_to``."""
    bind_plugin(login_endpoint="/signin")
    update = AuthMiddleware()._state_update_for(
        AuthOutcome.REDIRECT_TO_LOGIN, "http://app.test/dash?tab=2"
    )
    assert isinstance(update, StateUpdate)
    assert redirect_path(update) == "/signin?redirect_to=%2Fdash%3Ftab%3D2"


def test_state_update_deny_toast_never_redirects(redirect_path):
    """DENY_TOAST blocks with a message but NEVER a login redirect (no loop)."""
    update = AuthMiddleware()._state_update_for(
        AuthOutcome.DENY_TOAST, "http://app.test/page"
    )
    assert isinstance(update, StateUpdate)
    assert redirect_path(update) is None
    assert "Action not allowed" in repr(update.events)


async def test_resolve_userinfo_none_when_no_provider_user(auth_tree):
    """With no resolvable provider user, resolution is None (fail-closed)."""
    root, auth_user = await auth_tree()

    assert await resolve_userinfo(root) is None
    assert auth_user._userinfo == {}


async def test_resolve_userinfo_iterates_providers(
    resolving_state, sample_userinfo: OIDCUserInfo
):
    """Resolution iterates providers via get_state and returns the first user."""
    assert await resolve_userinfo(resolving_state) == sample_userinfo


async def test_resolve_userinfo_refreshes_stale_auth_user(
    sample_userinfo: OIDCUserInfo,
):
    """Regression: a resolved user is written into a stale (post-eviction) tree.

    After eviction/restart the persisted ``AuthUserState._userinfo`` is wiped while
    the provider tokens stay valid. ``resolve_userinfo`` must refresh it THIS event
    (via ``_sync_auth_user``) so the same-event delta filter / ``AuthUserState.current`` see
    the user instead of treating them as anonymous until the enqueued
    ``sync_auth_user_state`` re-populates it. It must also not rewrite a tree that
    is already fresh (no per-event backend-var churn).
    """
    from reflex_auth.enforcement import _sync_auth_user
    from reflex_auth.user_state import AuthUserState

    import reflex as rx
    from reflex.istate.manager.memory import StateManagerMemory
    from reflex.istate.manager.token import BaseStateToken

    state_manager = StateManagerMemory()
    root = await state_manager.get_state(BaseStateToken(ident="t", cls=rx.State))
    auth_user = await root.get_state(AuthUserState)
    assert auth_user._userinfo == {}  # wiped by the eviction

    await _sync_auth_user(root, sample_userinfo, GenericOIDCAuthState)
    assert auth_user._userinfo == sample_userinfo
    assert auth_user._provider_name == GenericOIDCAuthState.__provider__

    # Already-fresh: identical claims are not written again (no backend-var churn).
    with patch.object(AuthUserState, "_set_user") as spy:
        await _sync_auth_user(root, sample_userinfo, GenericOIDCAuthState)
    spy.assert_not_called()
    await state_manager.close()


async def test_gate_redirects_anonymous_from_protected_handler(redirect_path):
    """A protected handler hit by an anonymous caller redirects to login."""
    update = await AuthMiddleware().preprocess(
        Mock(), Mock(), _event_for(GateState, "protected")
    )
    assert redirect_path(update) == "/login"


async def test_gate_protects_plain_rx_event_handler_by_default(redirect_path):
    """A handler decorated with upstream ``rx.event`` (no ``reflex_auth`` wrapper) inherits
    the secure default: it resolves to ``auth=True`` and gates anonymous callers.
    """
    assert resolve_auth(GateState.event_handlers["rx_default"]) is True
    update = await AuthMiddleware().preprocess(
        Mock(), Mock(), _event_for(GateState, "rx_default")
    )
    assert redirect_path(update) == "/login"


def test_callable_default_resolves_for_untagged_handler(bind_plugin):
    """A callable ``auth`` default is what an untagged handler resolves to.

    An upstream ``rx.event`` handler (no ``reflex_auth`` wrapper, so no explicit
    ``_auth``) inherits the configured default — here a check callable.
    """
    bind_plugin(auth=_payload_allows)
    assert resolve_auth(GateState.event_handlers["rx_default"]) is _payload_allows


async def test_gate_denies_untagged_handler_failing_callable_default(
    redirect_path, resolving_state, bind_plugin
):
    """The gate runs the callable default for an untagged handler and denies on fail."""
    bind_plugin(auth=_payload_allows)
    update = await AuthMiddleware().preprocess(
        Mock(), resolving_state, _event_for(GateState, "rx_default", {"allow": False})
    )
    assert update is not None
    assert redirect_path(update) is None
    assert "Action not allowed" in repr(update.events)


async def test_gate_allows_untagged_handler_passing_callable_default(
    resolving_state, bind_plugin
):
    """The gate runs the callable default for an untagged handler and allows on pass."""
    bind_plugin(auth=_payload_allows)
    update = await AuthMiddleware().preprocess(
        Mock(), resolving_state, _event_for(GateState, "rx_default", {"allow": True})
    )
    assert update is None


async def test_gate_allows_authenticated_protected_handler(resolving_state):
    """A protected handler is allowed for an authenticated user."""
    update = await AuthMiddleware().preprocess(
        Mock(), resolving_state, _event_for(GateState, "protected")
    )
    assert update is None


async def test_gate_allows_public_handler_when_anonymous():
    """An ``auth=False`` handler is allowed even without a user."""
    update = await AuthMiddleware().preprocess(
        Mock(), Mock(), _event_for(GateState, "public")
    )
    assert update is None


async def test_gate_denies_authz_failure_with_toast(redirect_path, resolving_state):
    """An authenticated caller failing the check is denied with a toast."""
    update = await AuthMiddleware().preprocess(
        Mock(), resolving_state, _event_for(GateState, "mod_action", {"allow": False})
    )
    assert update is not None
    assert redirect_path(update) is None
    assert "Action not allowed" in repr(update.events)


async def test_gate_allows_authz_pass(resolving_state):
    """An authenticated caller passing the check is allowed through."""
    update = await AuthMiddleware().preprocess(
        Mock(), resolving_state, _event_for(GateState, "mod_action", {"allow": True})
    )
    assert update is None


async def test_gate_does_not_gate_provider_handlers():
    """Handlers on exempt provider states are never gated."""
    update = await AuthMiddleware().preprocess(
        Mock(), Mock(), _event_for(GenericOIDCAuthState, "redirect_to_login")
    )
    assert update is None


@pytest.mark.parametrize("handler_name", ["hydrate", "hydrate_and_load"])
async def test_hydrate_flags_auth_user_for_redeliver(handler_name):
    """Hydrate marks protected client values stale for the next page-load guard."""
    from reflex_auth.user_state import AuthUserState

    from reflex.istate.manager.memory import StateManagerMemory
    from reflex.istate.manager.token import BaseStateToken

    if handler_name not in rx.State.event_handlers:
        pytest.skip("Hydration handler is not available in this Reflex version")
    state_manager = StateManagerMemory()
    root = await state_manager.get_state(BaseStateToken(ident="t", cls=rx.State))
    auth_user = await root.get_state(AuthUserState)
    assert auth_user._needs_protected_redeliver is False

    event = Event(name=f"{rx.State.get_full_name()}.{handler_name}", payload={})
    update = await AuthMiddleware().preprocess(Mock(), root, event)

    assert update is None  # hydrate is exempt, never blocked
    assert auth_user._needs_protected_redeliver is True
    await state_manager.close()


@pytest.mark.parametrize("handler_name", ["hydrate", "hydrate_and_load"])
@pytest.mark.parametrize("allowed", [True, False])
async def test_hydration_restores_async_checked_var(
    auth_states_only, auth_tree, sample_userinfo, monkeypatch, handler_name, allowed
):
    """Every full snapshot needs redelivery, even when the identity is unchanged."""
    from reflex_auth import enforcement, page_guard
    from reflex_auth.types import VarAuthContext
    from reflex_base.constants.state import FIELD_MARKER

    import reflex.state as rx_state

    if handler_name not in rx.State.event_handlers:
        pytest.skip("Hydration handler is not available in this Reflex version")

    class HydrationOrgState(rx.State):
        required_group: str = "moderators"

    async def check(ctx: VarAuthContext) -> bool:
        org = await ctx.auth_user_state.get_state(HydrationOrgState)
        return org.required_group in ctx.auth_user_state.userinfo.get("groups", [])

    class HydrationProbeState(rx.State):
        @reflex_auth.var(auth=check, initial_value="placeholder")
        async def async_view(self) -> str:
            return "authorized-data"

    enforcement.default_protect_state(HydrationProbeState)
    enforcement.install_delta_filter(HydrationProbeState)
    root, auth_user = await auth_tree(sample_userinfo)
    inst = await root.get_state(HydrationProbeState)
    if not allowed:
        org = await root.get_state(HydrationOrgState)
        org.required_group = "other-group"
    monkeypatch.setattr(
        enforcement, "resolve_userinfo", AsyncMock(return_value=sample_userinfo)
    )
    key = "async_view" + FIELD_MARKER
    name = inst.get_full_name()
    expected = "authorized-data" if allowed else "placeholder"

    # Establish the value delivered after login, with no identity change later.
    auth_user._needs_protected_redeliver = True
    await page_guard._redeliver_if_stale(inst)
    assert (await inst._get_resolved_delta())[name][key] == expected
    root._clean()
    event = Event(name=f"{rx.State.get_full_name()}.{handler_name}", payload={})

    # Full navigation and another reload each withhold the async check in dict().
    for _ in range(2):
        assert await AuthMiddleware().preprocess(Mock(), root, event) is None
        snapshot = await rx_state._resolve_delta(root.dict())
        assert snapshot[name][key] == "placeholder"
        root._clean()
        await page_guard._redeliver_if_stale(inst)
        assert (await inst._get_resolved_delta())[name][key] == expected
        assert auth_user._needs_protected_redeliver is False
        root._clean()


async def _stale_identity_tree(auth_tree, userinfo: OIDCUserInfo):
    """Build a per-token tree whose ``AuthUserState`` carries dead claims.

    Models the stale-identity case ``do_logout`` documents: the provider token
    cookies expired or were cleared without any event running ``_reset_session``,
    so no provider resolves a user while the persisted claims survived.

    Args:
        auth_tree: The shared per-token tree factory (conftest fixture).
        userinfo: The stale claims to persist on the tree's ``AuthUserState``.

    Returns:
        A ``(root, auth_user)`` pair.
    """
    return await auth_tree(userinfo, GenericOIDCAuthState.__provider__)


async def test_resolve_userinfo_clears_stale_claims_on_failed_resolve(
    auth_tree, sample_userinfo: OIDCUserInfo
):
    """Regression: a failed resolution drops persisted claims (fail closed).

    When no provider resolves a user, claims left behind by a dead session must
    not keep authorizing protected values (the synchronous delta filter reads
    them from the tree). Only the claims are cleared: ``_provider_name`` stays so
    ``do_logout``'s stale-identity cleanup still runs a full app-state reset.
    """
    root, auth_user = await _stale_identity_tree(auth_tree, sample_userinfo)

    assert await resolve_userinfo(root) is None
    assert auth_user._userinfo == {}
    assert auth_user._provider_name == GenericOIDCAuthState.__provider__


@pytest.mark.parametrize("handler_name", ["hydrate", "hydrate_and_load"])
async def test_hydrate_withholds_stale_identity(
    auth_tree, sample_userinfo: OIDCUserInfo, handler_name
):
    """Regression: hydrate must not authorize the full dict with dead claims.

    The hydrate branch loads ``AuthUserState`` (for the redeliver flag) before
    the full-dict emission; with dead tokens that load must not hand the delta
    filter a stale identity — the claims are cleared before the dict is
    filtered, so an anonymous browser gets protected values withheld.
    """
    if handler_name not in rx.State.event_handlers:
        pytest.skip("Hydration handler is not available in this Reflex version")
    root, auth_user = await _stale_identity_tree(auth_tree, sample_userinfo)

    event = Event(name=f"{rx.State.get_full_name()}.{handler_name}", payload={})
    update = await AuthMiddleware().preprocess(Mock(), root, event)

    assert update is None  # hydrate is exempt, never blocked
    assert auth_user._userinfo == {}
    assert auth_user._needs_protected_redeliver is True
