"""Behavior tests for the secure-by-default enforcement layer.

These cover the decision tree (``evaluate_auth``), ``_auth`` resolution, the
framework-exemption whitelist (``is_exempt``), the compile-time protection sweep
(``default_protect_state`` / ``is_protected``, honouring explicit ``reflex_auth.var``
opt-outs), delta filtering, and the ``get_delta`` hook.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import sys
import threading
import types
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
import reflex_auth
from reflex_auth._fields import get_backend_var_names
from reflex_auth.enforcement import (
    AuthOutcome,
    default_protect_state,
    evaluate_auth,
    evaluate_auth_async,
    get_default_auth,
    install_delta_filter,
    is_exempt,
    is_protected,
    reset_app_state,
    resolve_auth,
    resolve_userinfo,
)
from reflex_auth.oidc.state import GenericOIDCAuthState, OIDCAuthState
from reflex_auth.oidc.types import OIDCUserInfo
from reflex_auth.types import AuthValue, VarAuthContext
from reflex_auth.user_state import AuthUserState
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event.context import EventContext

import reflex as rx
from reflex.istate.manager.token import BaseStateToken
from reflex.state import BaseState

#: Importing this module DEFINES framework states, so WHEN it loads matters.
_OIDC_STATE_MODULE = "reflex_auth.oidc.state"


# A plain app state with a plain field (NOT reflex_auth.field) and one plain computed
# var. Defined at module level: plain fields/vars record nothing until a test
# runs the sweep.
class ProtMe(rx.State):
    """A plain non-exempt app state used to drive the protection sweep."""

    secret: str = "s"

    @rx.var
    def derived(self) -> str:
        """A plain computed var over a protected field."""
        return self.secret


# Another plain app state, used only for ``is_exempt`` (must be False).
class _AppStateModule(rx.State):
    """A plain app state defined in a test module -> not framework-exempt."""

    x: int = 0


def _allow_check(*args: Any, **kwargs: Any) -> bool:
    """An auth check that always passes (returns True)."""
    return True


def _deny_check(*args: Any, **kwargs: Any) -> bool:
    """An auth check that always fails (returns False)."""
    return False


@pytest.mark.parametrize(
    ("auth", "has_user", "expected"),
    [
        # auth=False is public regardless of who is asking.
        (False, True, AuthOutcome.ALLOW),
        (False, False, AuthOutcome.ALLOW),
        # auth=True requires an authenticated user.
        (True, False, AuthOutcome.REDIRECT_TO_LOGIN),
        (True, True, AuthOutcome.ALLOW),
        # The SYNC evaluate_auth cannot run a check, so a callable denies for an
        # authenticated user (a check runs only via evaluate_auth_async).
        pytest.param(_allow_check, True, AuthOutcome.DENY_TOAST, id="func-user"),
        pytest.param(_deny_check, True, AuthOutcome.DENY_TOAST, id="func-user2"),
        # A check with no user is an AUTHN failure first -> redirect (func not run).
        pytest.param(
            _allow_check, False, AuthOutcome.REDIRECT_TO_LOGIN, id="func-anon"
        ),
        pytest.param(
            _deny_check, False, AuthOutcome.REDIRECT_TO_LOGIN, id="func-anon2"
        ),
    ],
)
def test_evaluate_auth_truth_table(
    auth: Any,
    has_user: bool,
    expected: AuthOutcome,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """evaluate_auth maps (auth, userinfo) to the allow/redirect/deny outcome.

    A callable check is never run on this sync path: an authenticated caller is
    denied (the async gate runs the check), an anonymous caller still redirects.
    """
    userinfo = sample_userinfo if has_user else None
    assert evaluate_auth(auth, userinfo) is expected


def test_evaluate_auth_malformed_auth_fails_closed(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A ``_auth`` value that is neither bool nor callable denies, never allows.

    A hand-set junk value (e.g. ``state._auth = "yes"``) must not open the
    surface to every authenticated user.
    """
    junk = cast(AuthValue, "yes")
    assert evaluate_auth(junk, sample_userinfo) is AuthOutcome.DENY_TOAST
    assert evaluate_auth(cast(AuthValue, 1), sample_userinfo) is AuthOutcome.DENY_TOAST
    # Anonymous callers still get the authn redirect first.
    assert evaluate_auth(junk, None) is AuthOutcome.REDIRECT_TO_LOGIN


async def test_evaluate_auth_async_raising_check_fails_closed(
    sample_userinfo: OIDCUserInfo,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An async-gate check that raises denies with a toast and logs the traceback.

    The check can be made to raise by a crafted request; the gate must stay
    fail-closed, while the ERROR log keeps the broken check debuggable.
    """

    def raising_check(*args: Any, **kwargs: Any) -> bool:
        msg = "boom"
        raise ValueError(msg)

    with caplog.at_level(logging.ERROR, logger="reflex_auth.enforcement"):
        assert (
            await evaluate_auth_async(
                raising_check,
                sample_userinfo,
                handler=None,
                auth_user=AuthUserState(),
                payload={},
            )
            is AuthOutcome.DENY_TOAST
        )
    assert "raising_check" in caplog.text
    assert "ValueError: boom" in caplog.text


async def test_evaluate_auth_async_unboolable_result_fails_closed(
    sample_userinfo: OIDCUserInfo,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A check whose result raises on ``bool()`` denies instead of escaping.

    Coercing the result to bool happens inside the fail-closed guard, so a check
    returning an object with a raising ``__bool__`` (e.g. a Reflex ``Var``) is
    denied like a raising check rather than propagating out of the gate.
    """

    class Unboolable:
        def __bool__(self) -> bool:
            msg = "ambiguous"
            raise ValueError(msg)

    def unboolable_check(*args: Any, **kwargs: Any) -> Any:
        return Unboolable()

    with caplog.at_level(logging.ERROR, logger="reflex_auth.enforcement"):
        assert (
            await evaluate_auth_async(
                unboolable_check,
                sample_userinfo,
                handler=None,
                auth_user=AuthUserState(),
                payload={},
            )
            is AuthOutcome.DENY_TOAST
        )
    assert "unboolable_check" in caplog.text


async def test_evaluate_auth_async_false_check_never_redirects(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A failed authz check toasts instead of redirecting (avoids the login loop)."""
    outcome = await evaluate_auth_async(
        _deny_check,
        sample_userinfo,
        handler=None,
        auth_user=AuthUserState(),
        payload={},
    )
    assert outcome is AuthOutcome.DENY_TOAST
    assert outcome is not AuthOutcome.REDIRECT_TO_LOGIN


async def test_evaluate_auth_async_func_not_run_without_user() -> None:
    """With no user the check is skipped entirely and the caller is redirected."""
    calls: list[Any] = []

    def tracking_check(*args: Any, **kwargs: Any) -> bool:
        calls.append(args)
        return True

    outcome = await evaluate_auth_async(
        tracking_check, None, handler=None, auth_user=None, payload={}
    )
    assert outcome is AuthOutcome.REDIRECT_TO_LOGIN
    assert calls == []


def test_resolve_auth_reads_explicit_false() -> None:
    """An object whose _auth was set to False resolves to False."""
    obj = types.SimpleNamespace(_auth=False)
    assert resolve_auth(obj) is False


def test_resolve_auth_defaults_true_when_unset() -> None:
    """An object with no _auth resolves to the secure default of True."""
    assert resolve_auth(object()) is True


def test_resolve_auth_returns_check_callable() -> None:
    """A callable stored in _auth is returned as-is."""
    obj = types.SimpleNamespace(_auth=_allow_check)
    assert resolve_auth(obj) is _allow_check


def test_bind_auth_plugin_configures_defaults(bind_plugin) -> None:
    """bind_auth_plugin / get_default_auth store and read the configured value."""
    assert get_default_auth() is True  # secure default when no plugin is bound
    bind_plugin(auth=False)
    assert get_default_auth() is False
    bind_plugin(auth=_allow_check)
    assert get_default_auth() is _allow_check


def test_bind_auth_plugin_rejects_different_plugin_after_sweep(bind_plugin) -> None:
    """Rebinding a different plugin after the sweep raises RuntimeError.

    ``default_protect_state`` snapshots ``get_default_auth()`` into ``_PROTECTION``;
    replacing the plugin afterwards would leave field/var protection inconsistent
    with what ``get_default_auth()`` then returns.  Rebinding the *same* plugin
    instance (idempotent ``_wire_runtime`` calls) must remain allowed.
    """
    from reflex_auth import enforcement
    from reflex_auth.enforcement import bind_auth_plugin

    plugin = bind_plugin(auth=False)

    class _GuardState(rx.State):
        x: str = ""

    default_protect_state(_GuardState)  # populates _PROTECTION

    # Same instance: always allowed (idempotent wiring).
    bind_auth_plugin(plugin)  # must not raise

    # Different instance: rejected while _PROTECTION is populated.
    with pytest.raises(
        RuntimeError,
        match=(
            "Cannot replace the active AuthPlugin after the protection sweep: "
            "default_protect_state\\(\\) has already snapshotted get_default_auth\\(\\) "
            "into _PROTECTION\\. Replacing the plugin would leave field/var "
            "protection inconsistent with the new plugin default\\. "
            "Only one AuthPlugin may be active per process\\."
        ),
    ):
        bind_plugin(auth=True)

    # After _PROTECTION is cleared (test teardown resets it), rebinding is allowed.
    enforcement._PROTECTION.clear()
    bind_plugin(auth=True)  # must not raise now


@pytest.mark.parametrize("default", [False, _allow_check], ids=["false", "callable"])
def test_resolve_auth_honours_configured_default(default: Any, bind_plugin) -> None:
    """An untagged object resolves to the configured default, not a hardcoded True."""
    bind_plugin(auth=default)
    assert resolve_auth(object()) is default


async def test_default_protect_state_uses_configured_default(
    sample_userinfo: OIDCUserInfo, bind_plugin
) -> None:
    """With default=False the sweep records every plain field/var as public."""
    bind_plugin(auth=False)

    class _PublicByDefault(rx.State):
        secret: str = "s"

        @rx.var
        def derived(self) -> str:
            return self.secret

    default_protect_state(_PublicByDefault)
    # Recorded False -> public for everyone, even anonymous callers.
    assert await is_protected(_PublicByDefault, "secret", userinfo=None) is False
    assert await is_protected(_PublicByDefault, "derived", userinfo=None) is False


def test_default_protect_state_callable_default_preserves_explicit_override(
    bind_plugin,
) -> None:
    """A callable default applies to plain vars; an reflex_auth.var(auth=False) stays public."""
    from reflex_auth.enforcement import _PROTECTION

    bind_plugin(auth=_allow_check)

    class _MixedDefault(rx.State):
        plain: str = "s"

        @reflex_auth.var(auth=False, initial_value="")
        def public_label(self) -> str:
            return "x"

    default_protect_state(_MixedDefault)
    overrides = _PROTECTION[_MixedDefault]
    # The plain base field inherits the callable default; the explicit opt-out wins.
    assert overrides["plain"] is _allow_check
    assert overrides["public_label"] is False


class _ResolveVarState(rx.State):
    """A state whose computed vars carry reflex_auth.var auth overrides."""

    @reflex_auth.var(auth=False, initial_value="")
    def public(self) -> str:
        """An explicitly public computed var."""
        return "x"

    @reflex_auth.var(auth=_allow_check, initial_value="")
    def checked(self) -> str:
        """A computed var guarded by a check."""
        return "x"


@pytest.mark.parametrize(
    ("name", "expected"),
    [("public", False), ("checked", _allow_check)],
)
def test_resolve_auth_reads_computed_var_fget(name: str, expected: Any) -> None:
    """resolve_auth recovers a computed var's _auth from its _fget after rebuild.

    The metaclass rebuilds the ``ComputedVar`` and drops the direct ``_auth`` tag
    reflex_auth.var sets, leaving it only on ``_fget``. Without the ``_fget`` fallback
    resolve_auth would return the over-protective ``True`` default for a var the
    author marked public (or guarded by a check).
    """
    var = _ResolveVarState.computed_vars[name]
    # Precondition: the rebuilt live-state var lost its direct tag.
    assert not hasattr(var, "_auth")
    assert resolve_auth(var) is expected


def test_is_exempt_generic_provider() -> None:
    """The default generic provider is framework-controlled -> exempt."""
    assert is_exempt(GenericOIDCAuthState) is True


def test_is_exempt_any_oidc_subclass() -> None:
    """Any OIDCAuthState subclass (even user-defined) is exempt."""

    class _CustomProvider(OIDCAuthState, rx.State):
        __provider__ = "custom"

    assert is_exempt(_CustomProvider) is True


def test_is_exempt_reflex_builtin_state() -> None:
    """A state defined in reflex itself (rx.State) is exempt."""
    assert is_exempt(rx.State) is True


def test_is_exempt_plain_app_state_false() -> None:
    """A plain app state is NOT exempt and must be protected."""
    assert is_exempt(_AppStateModule) is False


def test_is_exempt_plain_app_state_defined_in_test_false() -> None:
    """A plain app state defined inside a test is not exempt either."""

    class _AppState(rx.State):
        x: int = 0

    assert is_exempt(_AppState) is False


def test_is_exempt_does_not_import_the_provider_module(monkeypatch) -> None:
    """``is_exempt`` must never IMPORT ``auth.oidc.state`` to run its check.

    Importing that module defines ``IsIframedState`` / ``GenericOIDCAuthState``.
    ``is_exempt`` is reached from ``post_compile`` (the agent-API plugins
    snapshot the handler registry there), which runs AFTER the frontend's state
    list was compiled -- so an import there leaves the backend with two
    substates the frontend cannot dispatch. When the module is not loaded no
    ``OIDCAuthState`` subclass can exist, so the check is vacuous and is skipped.
    """
    from reflex_auth import enforcement

    class _LateAppState(rx.State):
        x: int = 0

    # Hide the provider module (monkeypatch restores it) and fail loudly on any
    # attempt to (re)import it.
    monkeypatch.delitem(sys.modules, _OIDC_STATE_MODULE)

    class _Tripwire:
        def find_spec(self, fullname, path=None, target=None):
            if fullname == _OIDC_STATE_MODULE:
                pytest.fail(f"is_exempt imported {fullname}")
            return

    monkeypatch.setattr(sys, "meta_path", [_Tripwire(), *sys.meta_path])
    monkeypatch.delitem(enforcement._EXEMPT, _LateAppState, raising=False)

    assert is_exempt(_LateAppState) is False
    assert _OIDC_STATE_MODULE not in sys.modules


async def test_default_protect_state_protects_base_var(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A protected base field is withheld anonymously, allowed for a user."""
    default_protect_state(ProtMe)
    assert await is_protected(ProtMe, "secret", userinfo=None) is True
    assert await is_protected(ProtMe, "secret", userinfo=sample_userinfo) is False


async def test_default_protect_state_protects_computed_var(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A plain computed var is protected: withheld anonymously, allowed for a user."""
    default_protect_state(ProtMe)
    assert await is_protected(ProtMe, "derived", userinfo=None) is True
    assert await is_protected(ProtMe, "derived", userinfo=sample_userinfo) is False


class VarState(rx.State):
    """A non-exempt state with a plain protected var and an explicit public one."""

    secret: str = "s"

    @reflex_auth.var(auth=False, initial_value="")
    def public_label(self) -> str:
        """Explicitly public computed var (opted out)."""
        return self.secret

    @rx.var
    def private_label(self) -> str:
        """Plain computed var (protected by default)."""
        return self.secret


async def test_sweep_protects_plain_var_but_honours_public_override(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """After the sweep, a plain var is protected while an reflex_auth.var(auth=False) is public."""
    default_protect_state(VarState)
    assert await is_protected(VarState, "private_label", userinfo=None) is True
    assert await is_protected(VarState, "public_label", userinfo=None) is False
    assert (
        await is_protected(VarState, "public_label", userinfo=sample_userinfo) is False
    )


async def test_var_sync_check_runs_inline_in_is_protected(
    mock_event_context: Any,
    set_event_auth_user: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A sync ``reflex_auth.var(auth=<func>)`` check runs in is_protected against the event user.

    The predicate runs the check against the ``AuthUserState`` resolved for the
    event token, so is_protected reflects the check's boolean (delivered when it
    passes, withheld when it fails). The fail-closed-outside-an-event path is
    covered in ``test_async_authz``.
    """

    def allow_check(ctx: VarAuthContext) -> bool:
        return True

    def deny_check(ctx: VarAuthContext) -> bool:
        return False

    class VarArgState(rx.State):
        @reflex_auth.var(auth=allow_check, initial_value="")
        def allowed(self) -> str:
            return "x"

        @reflex_auth.var(auth=deny_check, initial_value="")
        def denied(self) -> str:
            return "y"

    default_protect_state(VarArgState)
    await set_event_auth_user(mock_event_context, userinfo=sample_userinfo)
    assert await is_protected(VarArgState, "allowed", userinfo=sample_userinfo) is False
    assert await is_protected(VarArgState, "denied", userinfo=sample_userinfo) is True


class _AuthMixin(rx.State, mixin=True):
    """A mixin contributing auth-tagged surfaces to its host state.

    The State metaclass copies mixin getters/handlers (``BaseState._copy_fn``),
    which drops the ``_auth`` tag the wrappers set on the function; the host
    state must still see the opt-outs.
    """

    @reflex_auth.var(auth=False, initial_value="")
    def mixin_public_var(self) -> str:
        """Explicitly public computed var contributed by the mixin."""
        return "x"

    @rx.var
    def mixin_private_var(self) -> str:
        """Plain computed var (protected by default) contributed by the mixin."""
        return "y"

    @reflex_auth.event(auth=False)
    def mixin_public_evt(self) -> None:
        """Explicitly public event handler contributed by the mixin."""

    @reflex_auth.event
    def mixin_protected_evt(self) -> None:
        """Default-protected event handler contributed by the mixin."""


class MixedState(_AuthMixin, rx.State):
    """A host state pulling the auth-tagged surfaces in from ``_AuthMixin``."""


async def test_mixin_var_auth_survives_metaclass_copy(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A mixin's ``reflex_auth.var(auth=False)`` stays public on the host state.

    Regression: reflex < 0.9.12 copies the mixin getter via ``_copy_fn``,
    dropping the function's ``_auth`` tag, and enforcement recovers it through
    the code-keyed fallback (newer reflex keeps the tag on the copy). Without
    the fallback the public var would be withheld from everyone.
    """
    default_protect_state(MixedState)
    assert await is_protected(MixedState, "mixin_public_var", userinfo=None) is False
    assert await is_protected(MixedState, "mixin_private_var", userinfo=None) is True


def test_mixin_event_auth_survives_metaclass_copy() -> None:
    """A mixin's ``reflex_auth.event(auth=False)`` stays public on the host state.

    As above: reflex < 0.9.12 copies the handler function without its ``_auth``
    tag, newer reflex keeps it, and the auth must resolve either way.
    """
    public = MixedState.event_handlers["mixin_public_evt"]
    protected = MixedState.event_handlers["mixin_protected_evt"]
    assert resolve_auth(public) is False
    assert resolve_auth(protected) is True


class FieldState(rx.State):
    """A non-exempt state with a plain protected field and explicit overrides."""

    secret: rx.Field[str] = rx.field("s")
    public_count: rx.Field[int] = reflex_auth.field(0, auth=False)
    checked: rx.Field[str] = reflex_auth.field("c", auth=lambda ctx: True)


async def test_sweep_protects_plain_field_but_honours_public_override(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """A plain field is protected while an reflex_auth.field(auth=False) stays public.

    Regression: the ``_auth`` tag must survive the metaclass converting the
    tagged ``Field`` into a fresh one — without it, a public field's delta is
    withheld from anonymous clients.
    """
    default_protect_state(FieldState)
    assert await is_protected(FieldState, "secret", userinfo=None) is True
    assert await is_protected(FieldState, "public_count", userinfo=None) is False
    assert (
        await is_protected(FieldState, "public_count", userinfo=sample_userinfo)
        is False
    )


class RxeDefaultState(rx.State):
    """A state using the reflex_auth wrappers with no explicit auth=, relying on the sweep default.

    With AuthPlugin's default of True (secure-by-default), every surface here
    should be protected exactly like a plain ``rx.field`` / ``@rx.var``.
    """

    data: rx.Field[str] = reflex_auth.field("s")

    @reflex_auth.var(initial_value="")
    def derived(self) -> str:
        """Computed var via reflex_auth.var with no auth= — inherits the configured default."""
        return self.data


async def test_rxe_wrappers_without_explicit_auth_are_protected_by_sweep(
    sample_userinfo: OIDCUserInfo,
) -> None:
    """reflex_auth.field() and reflex_auth.var() with no auth= are protected after the sweep.

    The decorators no longer pre-tag AUTH_ATTR; the sweep must pick them up and
    assign get_default_auth() (True by default) so they behave identically to
    plain rx.field / @rx.var.
    """
    default_protect_state(RxeDefaultState)
    # Neither wrapper sets AUTH_ATTR directly — the sweep is the sole source.
    assert not hasattr(RxeDefaultState.base_vars["data"], "_auth")
    # Both surfaces are withheld from anonymous callers.
    assert await is_protected(RxeDefaultState, "data", userinfo=None) is True
    assert await is_protected(RxeDefaultState, "derived", userinfo=None) is True
    # And opened for an authenticated user (auth=True, not a callable check).
    assert (
        await is_protected(RxeDefaultState, "data", userinfo=sample_userinfo) is False
    )
    assert (
        await is_protected(RxeDefaultState, "derived", userinfo=sample_userinfo)
        is False
    )


async def test_sweep_runs_sync_field_check_inline(
    mock_event_context: Any,
    set_event_auth_user: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """An reflex_auth.field(auth=<sync func>) check runs in the predicate against the event user.

    A ``True``-protected field opens up for any authenticated user; a sync
    callable-checked field opens up only when its check passes against the event
    token's ``AuthUserState`` (here a passing check). For an anonymous caller no
    check runs and the field stays protected.
    """
    default_protect_state(FieldState)
    await set_event_auth_user(mock_event_context, userinfo=sample_userinfo)
    assert await is_protected(FieldState, "secret", userinfo=sample_userinfo) is False
    assert await is_protected(FieldState, "checked", userinfo=sample_userinfo) is False
    assert await is_protected(FieldState, "checked", userinfo=None) is True


class FieldChildState(FieldState):
    """Subclass inheriting the overridden fields."""


async def test_sweep_field_override_is_inherited() -> None:
    """A subclass inherits the parent's explicit field overrides."""
    default_protect_state(FieldChildState)
    assert await is_protected(FieldChildState, "public_count", userinfo=None) is False
    assert await is_protected(FieldChildState, "secret", userinfo=None) is True


async def test_get_delta_hook_withholds_protected_field_for_anonymous(
    authed_state: Any,
) -> None:
    """After install, a dirtied protected field reaches an anon as its placeholder.

    The authed value is never leaked (it is withheld), but the key is not
    stripped outright: the client receives the field's default (the same value
    baked into the frontend bundle) so a stale authed value is blanked out.
    """

    class DeltaAnonState(rx.State):
        secret: str = "init"

    default_protect_state(DeltaAnonState)
    install_delta_filter(DeltaAnonState)
    inst = await authed_state(DeltaAnonState)  # anonymous (no claims)
    inst.secret = "changed"  # mark dirty
    delta = inst.get_delta()
    assert delta[inst.get_full_name()]["secret" + FIELD_MARKER] == "init"


async def test_get_delta_hook_keeps_field_for_user(
    authed_state: Any, sample_userinfo: OIDCUserInfo
) -> None:
    """After install, a dirtied protected field is present for an authenticated user."""

    class DeltaUserState(rx.State):
        secret: str = "init"

    default_protect_state(DeltaUserState)
    install_delta_filter(DeltaUserState)
    inst = await authed_state(DeltaUserState, userinfo=sample_userinfo)
    inst.secret = "changed"
    delta = inst.get_delta()
    assert delta[inst.get_full_name()]["secret" + FIELD_MARKER] == "changed"


async def test_delta_filter_keys_on_own_token_not_another_live_tree(
    authed_state: Any, sample_userinfo: OIDCUserInfo
) -> None:
    """Regression: a protected delta is authorized by its OWN token's identity.

    The shared-state fan-out (``reflex/istate/shared.py``) recomputes one client's
    delta while another client's event is in flight, so two clients' trees are live
    in the same process at once. The filter resolves identity from the tree of the
    state it is filtering (``_auth_user_for_state``), never an ambient/global, so an
    authenticated client A cannot unlock the protected field in anonymous client
    B's delta -- the same field + filter resolve per token (B gets the placeholder).
    """

    class FanoutState(rx.State):
        secret: str = "init"

    default_protect_state(FanoutState)
    install_delta_filter(FanoutState)
    inst_a = await authed_state(FanoutState, userinfo=sample_userinfo)  # authenticated
    inst_a.secret = "changed"
    inst_b = await authed_state(FanoutState)  # a different token, anonymous
    inst_b.secret = "changed"
    assert (
        inst_a.get_delta()[inst_a.get_full_name()]["secret" + FIELD_MARKER] == "changed"
    )
    # B is anonymous -> the authed value is withheld and replaced with the
    # field's default placeholder (never the "changed" value A unlocked).
    assert inst_b.get_delta()[inst_b.get_full_name()]["secret" + FIELD_MARKER] == "init"


def _detach_auth_user(inst: BaseState) -> AuthUserState:
    """Leave ``inst``'s tree as redis loads one for a background event.

    That tree holds only the states its handler needs, so the ``AuthUserState``
    is stored for the token but not in the tree.

    Args:
        inst: A state off a tree built by ``authed_state``.

    Returns:
        The detached ``AuthUserState``, carrying the identity the token stored.
    """
    root = inst._get_root_state()
    root._clean()  # a tree read back from redis carries no changes
    auth_user = root._get_state_from_cache(AuthUserState)
    parent = auth_user.parent_state
    assert parent is not None
    parent.substates.pop(auth_user.get_name())
    return auth_user


#: The client whose event is running while another client's delta is built.
_SOMEONE_ELSE: OIDCUserInfo = {"sub": "someone-else"}


@dataclasses.dataclass
class _StoredReads:
    """The reads of stored identities the state manager answered, as redis would."""

    fails: bool
    stalls: bool
    tokens: list[str] = dataclasses.field(default_factory=list)
    started: asyncio.Event = dataclasses.field(default_factory=asyncio.Event)


async def _store_identity_apart(
    inst: BaseState,
    event: EventContext,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fails: bool = False,
    stalls: bool = False,
) -> _StoredReads:
    """Keep ``inst``'s identity only in the event's state manager, as redis does.

    Detaches the ``AuthUserState`` from ``inst``'s tree and stores its claims
    for ``inst``'s token in ``event``'s state manager, the read the delta
    filter falls back to. ``event`` belongs to another client, as in the
    shared-state fan-out, and that client is signed in, so reading its identity
    instead of the recipient's would show.

    Args:
        inst: A state off a tree built by ``authed_state``.
        event: The running event, from ``mock_event_context``.
        monkeypatch: The test's monkeypatch fixture.
        fails: Whether reading a stored identity raises.
        stalls: Whether reading a stored identity never answers.

    Returns:
        The record of the reads the state manager answers from here on.
    """
    detached = _detach_auth_user(inst)
    state_manager = event.state_manager
    for token, userinfo in (
        (inst.router.session.client_token, detached._userinfo),
        (event.token, _SOMEONE_ELSE),
    ):
        stored_root = await state_manager.get_state(
            BaseStateToken(ident=token, cls=rx.State)
        )
        stored = await stored_root.get_state(AuthUserState)
        stored._userinfo = userinfo
    reads = _StoredReads(fails=fails, stalls=stalls)
    read_stored = state_manager.get_state

    async def get_state(token: BaseStateToken, **kwargs: Any) -> BaseState:
        reads.tokens.append(token.ident)
        reads.started.set()
        if reads.fails:
            msg = "redis is down"
            raise ConnectionError(msg)
        if reads.stalls:
            await asyncio.Event().wait()
        return await read_stored(token, **kwargs)

    monkeypatch.setattr(state_manager, "get_state", get_state)
    return reads


async def test_a_tree_without_its_identity_delivers_to_the_signed_in_user(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
    mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: a background event's protected values reach the signed-in user.

    Under redis, ``async with self`` in a background event reloads a tree that
    does not hold the ``AuthUserState``, and the filter read that as anonymous:
    every protected value the event set reached the signed-in user as its
    placeholder. The values now wait on one read of the token's stored identity,
    which leaves the tree as it was.
    """
    import reflex.state as rx_state

    class BackgroundState(rx.State):
        first: str = "init"
        second: str = "init"

    default_protect_state(BackgroundState)
    install_delta_filter(BackgroundState)
    inst = await authed_state(BackgroundState, userinfo=sample_userinfo)
    stored = await _store_identity_apart(inst, mock_event_context, monkeypatch)
    inst.first = inst.second = "changed"
    delta = await rx_state._resolve_delta(inst.get_delta())

    assert delta[inst.get_full_name()] == {
        "first" + FIELD_MARKER: "changed",
        "second" + FIELD_MARKER: "changed",
    }
    assert stored.tokens == [inst.router.session.client_token]
    with pytest.raises(ValueError, match="Invalid path"):
        inst._get_state_from_cache(AuthUserState)


async def test_a_tree_without_its_identity_still_withholds_from_an_anonymous_client(
    authed_state: Any,
    mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The recipient's stored identity decides, not the triggering client's.

    The event belongs to a signed-in client; the anonymous recipient still gets
    the placeholder.
    """
    import reflex.state as rx_state

    class BackgroundAnonState(rx.State):
        secret: str = "init"

    default_protect_state(BackgroundAnonState)
    install_delta_filter(BackgroundAnonState)
    inst = await authed_state(BackgroundAnonState)
    await _store_identity_apart(inst, mock_event_context, monkeypatch)
    inst.secret = "changed"
    delta = await rx_state._resolve_delta(inst.get_delta())

    assert delta[inst.get_full_name()]["secret" + FIELD_MARKER] == "init"


async def test_a_stored_identity_that_cannot_be_read_withholds(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
    caplog: pytest.LogCaptureFixture,
    mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed read fails closed, and says so."""
    import reflex.state as rx_state

    class BackgroundFailState(rx.State):
        secret: str = "init"

    default_protect_state(BackgroundFailState)
    install_delta_filter(BackgroundFailState)
    inst = await authed_state(BackgroundFailState, userinfo=sample_userinfo)
    await _store_identity_apart(inst, mock_event_context, monkeypatch, fails=True)
    inst.secret = "changed"
    with caplog.at_level(logging.ERROR, logger="reflex_auth.enforcement"):
        delta = await rx_state._resolve_delta(inst.get_delta())

    assert delta[inst.get_full_name()]["secret" + FIELD_MARKER] == "init"
    assert "Could not read the stored AuthUserState" in caplog.text
    assert "redis is down" in caplog.text


async def test_a_field_with_a_check_still_withholds_without_its_identity(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
    mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A callable check is not run against the stored identity: it withholds.

    A check may read other states through ``ctx.auth_user_state``, and the
    stored copy's tree holds what was last persisted, not the values in the
    update being delivered.
    """
    import reflex.state as rx_state

    class BackgroundCheckState(rx.State):
        checked: str = reflex_auth.field("init", auth=_allow_check)

    default_protect_state(BackgroundCheckState)
    install_delta_filter(BackgroundCheckState)
    inst = await authed_state(BackgroundCheckState, userinfo=sample_userinfo)
    stored = await _store_identity_apart(inst, mock_event_context, monkeypatch)
    inst.checked = "changed"
    delta = await rx_state._resolve_delta(inst.get_delta())

    assert delta[inst.get_full_name()]["checked" + FIELD_MARKER] == "init"
    assert stored.tokens == []


async def test_a_guard_cancelled_while_waiting_closes_the_value_it_held(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
    mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An async computed var's coroutine is not left unawaited by a cancelled delta."""
    import inspect

    from reflex_auth.enforcement import _guarded_by_stored_identity, _StoredIdentity

    class CancelledState(rx.State):
        secret: str = "init"

    async def computed() -> str:  # noqa: RUF029
        return "value"

    inst = await authed_state(CancelledState, userinfo=sample_userinfo)
    stored = await _store_identity_apart(
        inst, mock_event_context, monkeypatch, stalls=True
    )
    value = computed()
    guard = asyncio.ensure_future(
        _guarded_by_stored_identity(_StoredIdentity(inst), value, "init")
    )
    await stored.started.wait()
    guard.cancel()
    with pytest.raises(asyncio.CancelledError):
        await guard

    assert inspect.getcoroutinestate(value) == inspect.CORO_CLOSED


async def test_a_public_field_waits_for_no_identity(
    authed_state: Any,
    mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A field anyone may read is delivered as is, without reading anything."""

    class BackgroundPublicState(rx.State):
        shown: str = reflex_auth.field("init", auth=False)

    default_protect_state(BackgroundPublicState)
    install_delta_filter(BackgroundPublicState)
    inst = await authed_state(BackgroundPublicState)
    stored = await _store_identity_apart(inst, mock_event_context, monkeypatch)
    inst.shown = "changed"
    delta = inst.get_delta()

    assert delta[inst.get_full_name()]["shown" + FIELD_MARKER] == "changed"
    assert stored.tokens == []


async def test_a_tree_without_its_identity_still_withholds_on_the_dict_path(
    authed_state: Any,
    sample_userinfo: OIDCUserInfo,
    mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The full ``dict`` is not awaited, so it cannot read the identity: it withholds."""

    class BackgroundDictState(rx.State):
        secret: str = "init"

    default_protect_state(BackgroundDictState)
    install_delta_filter(BackgroundDictState)
    inst = await authed_state(BackgroundDictState, userinfo=sample_userinfo)
    stored = await _store_identity_apart(inst, mock_event_context, monkeypatch)
    inst.secret = "changed"
    full = inst.dict()

    assert full[inst.get_full_name()]["secret" + FIELD_MARKER] == "init"
    assert stored.tokens == []


def _fetch_detached_auth_user(
    inst: BaseState, monkeypatch: pytest.MonkeyPatch, *, fails: bool = False
) -> None:
    """Detach ``inst``'s identity and stand in for the redis fetch that reattaches it.

    Args:
        inst: A state off a tree built by ``authed_state``.
        monkeypatch: The test's monkeypatch fixture.
        fails: Whether the stand-in fetch raises instead.
    """
    root = inst._get_root_state()
    detached = _detach_auth_user(inst)
    parent = detached.parent_state
    assert parent is not None

    async def fetch(self: BaseState, state_cls: type) -> BaseState:  # noqa: RUF029
        if fails:
            msg = "redis is down"
            raise ConnectionError(msg)
        parent.substates[detached.get_name()] = detached
        return detached

    monkeypatch.setattr(type(root), "_get_state_from_redis", fetch)


async def test_a_failed_resolution_clears_the_claims_the_token_has_stored(
    authed_state: Any, sample_userinfo: OIDCUserInfo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression: an expired session's stored claims do not unlock a later delta.

    With redis a public handler's tree need not hold the ``AuthUserState``.
    When the session's cookies have gone, no provider resolves a user, and the
    stale claims were cleared only from a tree that held them, so they stayed
    stored for a later delta to read and authorize with.
    """
    import reflex.state as rx_state

    class ExpiredSessionState(rx.State):
        secret: str = "init"

    default_protect_state(ExpiredSessionState)
    install_delta_filter(ExpiredSessionState)
    inst = await authed_state(ExpiredSessionState, userinfo=sample_userinfo)
    root = inst._get_root_state()
    _fetch_detached_auth_user(inst, monkeypatch)

    assert await resolve_userinfo(root) is None  # no provider holds a session
    inst.secret = "changed"
    delta = await rx_state._resolve_delta(root.get_delta())

    assert root._get_state_from_cache(AuthUserState).userinfo == {}
    assert delta[inst.get_full_name()]["secret" + FIELD_MARKER] == "init"


async def test_a_resolution_that_cannot_load_the_identity_raises(
    authed_state: Any, sample_userinfo: OIDCUserInfo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A resolution that could not clear the stored claims does not answer ``None``.

    Answered as no user, the event would go on with the expired claims still
    stored, for a later read of them to authorize.
    """

    class UnloadableIdentityState(rx.State):
        secret: str = "init"

    inst = await authed_state(UnloadableIdentityState, userinfo=sample_userinfo)
    _fetch_detached_auth_user(inst, monkeypatch, fails=True)

    with pytest.raises(ConnectionError, match="redis is down"):
        await resolve_userinfo(inst._get_root_state())


# Per-test counters proving cached computed vars recompute (cache dropped) vs.
# keep their cached value (cache preserved) after a logout reset.
_reset_counters = {"protected": 0, "public": 0}


class ResetMe(rx.State):
    """A non-exempt state mixing protected vars, a public override, and a backend var."""

    secret: str = "init"  # protected base var (default)
    public_count: rx.Field[int] = reflex_auth.field(0, auth=False)  # explicitly public
    _session: list[str] = []  # backend var (server-only)

    @rx.var(cache=True)
    def protected_counter(self) -> int:
        """Protected cached computed var with no tracked dependency."""
        _reset_counters["protected"] += 1
        return _reset_counters["protected"]

    @reflex_auth.var(auth=False, cache=True, initial_value=0)
    def public_counter(self) -> int:
        """Explicitly public cached computed var with no tracked dependency."""
        _reset_counters["public"] += 1
        return _reset_counters["public"]


async def test_reset_app_state_resets_only_authed_state() -> None:
    """Logout resets protected vars + backend vars but preserves public ones.

    Regression: ``reset_app_state`` previously full-reset every non-exempt state,
    wiping fields/vars the developer opted public via ``auth=False``. Only the
    authed surface (protected base vars, server-only backend vars, protected
    computed caches) must be reset; explicitly-public vars survive the logout.
    """
    default_protect_state(ResetMe)
    inst = ResetMe()
    inst.secret = "leaked"
    inst.public_count = 7
    inst._session = ["prev-user"]
    _reset_counters["protected"] = 0
    _reset_counters["public"] = 0
    # Prime both caches (first access computes and caches).
    assert inst.protected_counter == 1
    assert inst.public_counter == 1

    fake_root = SimpleNamespace(get_state=AsyncMock(return_value=inst))
    await reset_app_state(cast(Any, fake_root))

    # Protected base var and backend var revert to their declared defaults.
    assert inst.secret == "init"
    assert inst._session == []
    # The explicitly-public field is untouched by the logout.
    assert inst.public_count == 7
    # Protected computed cache was dropped (recomputes -> counter advances);
    # the public computed cache survives (returns its primed value).
    assert inst.protected_counter == 2
    assert inst.public_counter == 1


def test_reset_backend_vars_preserves_parent_ownership() -> None:
    """Reset each state's backend defaults without resetting its parent's vars."""
    from reflex_auth.enforcement import _reset_protected

    class BackendParent(rx.State):
        _parent_data: list[dict[str, str]] = [{"value": "parent-default"}]

    class BackendChild(BackendParent):
        _child_data: list[dict[str, str]] = [{"value": "child-default"}]
        _untracked_data: list[str] = rx.field(["untracked-default"], is_var=False)
        _without_default: str

    parent = BackendParent()
    child = cast(BackendChild, parent.substates[BackendChild.get_name()])
    parent._parent_data = [{"value": "parent-session"}]
    child._child_data = [{"value": "child-session"}]
    child._untracked_data = ["child-session"]
    child._without_default = "child-session"

    _reset_protected(child, {})
    assert parent._parent_data == [{"value": "parent-session"}]
    assert child._child_data == [{"value": "child-default"}]
    assert child._untracked_data == ["untracked-default"]
    assert child._without_default == ""
    # Framework fields must survive the reset and keep the tree connected.
    assert child.parent_state is parent
    assert parent.substates[BackendChild.get_name()] is child

    child._child_data[0]["value"] = "changed"
    _reset_protected(child, {})
    assert child._child_data == [{"value": "child-default"}]
    _reset_protected(parent, {})
    assert parent._parent_data == [{"value": "parent-default"}]


def test_reset_non_underscore_backend_fields_and_noncopyable_factory_defaults():
    from reflex_auth.enforcement import _reset_protected

    class BackendFieldState(BaseState):
        cache: dict[str, str] = rx.field(default_factory=dict, is_var=False)
        _lock: Any = rx.field(default_factory=threading.Lock, is_var=False)

    state = BackendFieldState()
    state.cache["token"] = "previous-user"
    original_lock = state._lock
    assert "cache" in get_backend_var_names(BackendFieldState, own_only=True)
    _reset_protected(state, {})
    assert state.cache == {}
    assert isinstance(state._lock, type(threading.Lock()))
    assert state._lock is not original_lock


async def test_reset_continues_after_factory_failure_and_reports_error(caplog):
    fail = False

    def factory():
        if fail:
            msg = "default factory unavailable"
            raise RuntimeError(msg)
        return {}

    class FailingResetState(rx.State):
        _cache: rx.Field[dict] = rx.field(default_factory=factory)

    class LaterResetState(rx.State):
        secret: str = "init"
        _cache: dict = {}

    default_protect_state(FailingResetState)
    default_protect_state(LaterResetState)
    first, later = FailingResetState(), LaterResetState()
    first._cache["token"] = "previous-user"
    later.secret = "previous-user"
    later._cache = {"token": "previous-user"}
    states = {FailingResetState: first, LaterResetState: later}
    root = SimpleNamespace(get_state=AsyncMock(side_effect=states.__getitem__))
    fail = True

    with pytest.raises(RuntimeError, match="default factory unavailable"):
        await reset_app_state(cast(Any, root))
    assert later.secret == "init"
    assert later._cache == {}
    assert FailingResetState.get_full_name() in caplog.text


async def test_logout_delta_resets_client_to_placeholders(
    authed_state: Any, sample_userinfo: OIDCUserInfo
) -> None:
    """Withheld protected vars reach the client as their anonymous placeholders.

    Regression: on logout the delta filter dropped the just-reset/ recomputed
    protected values entirely (the user was no longer authenticated), so the
    client never received the reset and kept rendering the prior user's authed
    value until a rehydrate. The filter now emits each withheld var's declared
    ``initial_value`` (computed vars) / default (base fields) -- the same
    placeholder baked into the frontend bundle -- so the stale authed value is
    blanked out. A computed var with no ``initial_value`` has no placeholder and
    is still dropped, and -- since the filter would drop it regardless -- is NOT
    forced into the logout delta (its getter is never recomputed only to be
    discarded).
    """
    from reflex_auth.user_state import AuthUserState

    import reflex.state as rx_state

    no_placeholder_calls = 0

    class LogoutLeakState(rx.State):
        secret: str = "DEFAULT"

        @reflex_auth.var(initial_value="GUEST")
        def greeting(self) -> str:
            return "AUTHED-GREETING"

        @rx.var
        def no_placeholder(self) -> str:
            nonlocal no_placeholder_calls
            no_placeholder_calls += 1
            return "AUTHED-NO-INIT"

    default_protect_state(LogoutLeakState)
    install_delta_filter(LogoutLeakState)
    inst = await authed_state(LogoutLeakState, userinfo=sample_userinfo)

    # Authed: the delta delivers the real values to the client.
    inst.secret = "AUTHED"
    _ = inst.greeting  # prime the cached computed var
    _ = inst.no_placeholder
    inst.dirty_vars.update({"secret", "greeting", "no_placeholder"})
    authed = (await rx_state._resolve_delta(inst.get_delta()))[inst.get_full_name()]
    assert authed["secret" + FIELD_MARKER] == "AUTHED"
    assert authed["greeting" + FIELD_MARKER] == "AUTHED-GREETING"
    assert authed["no_placeholder" + FIELD_MARKER] == "AUTHED-NO-INIT"
    inst._clean()
    calls_before_logout = no_placeholder_calls

    # Logout: reset_app_state reverts fields + drops caches, identity cleared.
    await reset_app_state(inst)
    auth_user = await inst.get_state(AuthUserState)
    auth_user._userinfo = {}

    logout = (await rx_state._resolve_delta(inst.get_delta())).get(
        inst.get_full_name(), {}
    )
    # Placeholders reach the client so the stale authed values are blanked out.
    assert logout["secret" + FIELD_MARKER] == "DEFAULT"
    assert logout["greeting" + FIELD_MARKER] == "GUEST"
    # No initial_value -> no cheap placeholder -> still dropped (prior behavior).
    assert "no_placeholder" + FIELD_MARKER not in logout
    # ...and not eagerly recomputed during the logout delta just to be discarded.
    assert no_placeholder_calls == calls_before_logout


def _five_field_state(check: Any) -> type[rx.State]:
    """A state with five fields all guarded by ``check``, swept and filtered."""

    class FiveFieldState(rx.State):
        f1: rx.Field[str] = reflex_auth.field("a", auth=check)
        f2: rx.Field[str] = reflex_auth.field("a", auth=check)
        f3: rx.Field[str] = reflex_auth.field("a", auth=check)
        f4: rx.Field[str] = reflex_auth.field("a", auth=check)
        f5: rx.Field[str] = reflex_auth.field("a", auth=check)

    default_protect_state(FiveFieldState)
    install_delta_filter(FiveFieldState)
    return FiveFieldState


def _dirty_all(inst: Any) -> None:
    for name in ("f1", "f2", "f3", "f4", "f5"):
        setattr(inst, name, "changed")


async def test_user_level_check_runs_once_per_delta(
    mock_event_context: Any, authed_state: Any, sample_userinfo: OIDCUserInfo
) -> None:
    """A check that only reads the user runs once per delta, not per var."""
    calls: list[str] = []

    def is_admin(ctx: VarAuthContext) -> bool:
        calls.append(ctx.auth_user_state.userinfo.get("sub", ""))
        return True

    inst = await authed_state(_five_field_state(is_admin), userinfo=sample_userinfo)
    _dirty_all(inst)
    sub = inst.get_delta()[inst.get_full_name()]
    assert len(sub) == 5
    assert calls == ["user-1"]
    # The next delta asks again, in the same event too.
    _dirty_all(inst)
    inst.get_delta()
    assert calls == ["user-1", "user-1"]


async def test_var_level_check_runs_per_var(
    mock_event_context: Any, authed_state: Any, sample_userinfo: OIDCUserInfo
) -> None:
    """A check that reads ``ctx.field_or_var`` is evaluated for every var."""
    seen: list[str] = []

    def per_var(ctx: VarAuthContext) -> bool:
        seen.append(ctx.field_or_var._js_expr.rpartition(".")[2])  # type: ignore[union-attr]
        return ctx.field_or_var._js_expr.rpartition(".")[2] != "f3" + FIELD_MARKER  # type: ignore[union-attr]

    inst = await authed_state(_five_field_state(per_var), userinfo=sample_userinfo)
    _dirty_all(inst)
    sub = inst.get_delta()[inst.get_full_name()]
    assert len(seen) == 5
    assert sub["f3" + FIELD_MARKER] == "a"  # withheld: placeholder
    assert sub["f1" + FIELD_MARKER] == "changed"


async def test_async_user_level_check_runs_once_per_delta(
    mock_event_context: Any, authed_state: Any, sample_userinfo: OIDCUserInfo
) -> None:
    """An async user-level check is awaited once and shared by every var."""
    calls: list[int] = []

    async def is_admin(ctx: VarAuthContext) -> bool:  # noqa: RUF029
        calls.append(1)
        return False

    inst = await authed_state(_five_field_state(is_admin), userinfo=sample_userinfo)
    _dirty_all(inst)
    resolved = await rx.state._resolve_delta(inst.get_delta())
    sub = resolved[inst.get_full_name()]
    assert len(calls) == 1
    assert all(sub[f"f{i}" + FIELD_MARKER] == "a" for i in range(1, 6))


async def test_async_var_level_check_runs_per_var(
    mock_event_context: Any, authed_state: Any, sample_userinfo: OIDCUserInfo
) -> None:
    """An async check that reads ``ctx.field_or_var`` decides every var itself."""
    seen: list[str] = []

    async def per_var(ctx: VarAuthContext) -> bool:  # noqa: RUF029
        seen.append(ctx.field_or_var._js_expr.rpartition(".")[2])  # type: ignore[union-attr]
        return ctx.field_or_var._js_expr.rpartition(".")[2] != "f3" + FIELD_MARKER  # type: ignore[union-attr]

    inst = await authed_state(_five_field_state(per_var), userinfo=sample_userinfo)
    _dirty_all(inst)
    resolved = await rx.state._resolve_delta(inst.get_delta())
    sub = resolved[inst.get_full_name()]
    assert sorted(seen) == sorted(f"f{i}" + FIELD_MARKER for i in range(1, 6))
    assert sub["f3" + FIELD_MARKER] == "a"
    assert sub["f1" + FIELD_MARKER] == "changed"
