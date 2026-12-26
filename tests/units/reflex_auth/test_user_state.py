"""Tests for ``AuthUserState`` — the normalized, read-only identity state.

The normalized claims (``name``/``email``/``sub``/``picture``/``provider_name``)
are **computed vars** over a single server-only backend var ``_userinfo`` (plus
``_provider_name``). Storing the resolved userinfo once and projecting read-only
views over it means no ``set_*`` handler is ever generated for a claim — so
downstream code can't overwrite identity, even with ``state_auto_setters`` on —
and a substate can expose custom claims over the same ``_userinfo`` without a
second copy.
"""

from __future__ import annotations

from typing import Any, cast

import pytest
from reflex_auth._fields import get_backend_var_names
from reflex_auth.oidc.types import OIDCUserInfo
from reflex_auth.user_state import AuthUserState
from reflex_base.event.context import EventContext
from reflex_base.registry import RegistrationContext

from reflex.state import all_base_state_classes
from reflex.vars import Var

CLAIMS = ["name", "email", "sub", "picture", "provider_name"]


@pytest.fixture
def auth_user() -> AuthUserState:
    """A fresh, unpopulated ``AuthUserState`` instance."""
    return AuthUserState()


@pytest.mark.parametrize("claim", CLAIMS)
def test_claims_are_computed_vars_not_settable_fields(claim: str) -> None:
    """Each claim is a computed var, never a plain (settable) base var.

    A plain ``str`` field is sent to the client *and* gets a ``set_<claim>``
    event handler when ``state_auto_setters`` is enabled. Computed vars are
    read-only by construction, which is the whole point of the refactor.
    """
    assert claim in AuthUserState.computed_vars
    assert claim not in AuthUserState.base_vars


@pytest.mark.parametrize("claim", CLAIMS)
def test_no_setter_handler_generated_for_claims(claim: str) -> None:
    """No ``set_<claim>`` event handler exists, so the client can't set claims.

    ``_create_setter`` skips computed vars, so even an app that turns
    ``state_auto_setters`` back on cannot dispatch ``AuthUserState.set_email(...)``
    to overwrite the authenticated identity.
    """
    assert f"set_{claim}" not in AuthUserState.event_handlers


def test_userinfo_is_a_server_only_backend_var() -> None:
    """``_userinfo``/``_provider_name`` are backend vars, never shipped to the client.

    The raw claims dict stays on the server; only the explicitly projected
    computed vars cross to the frontend, so extra/internal IdP claims are not
    leaked to the client by default.
    """
    backend_names = get_backend_var_names(AuthUserState)
    assert "_userinfo" in backend_names
    assert "_provider_name" in backend_names
    assert "_needs_protected_redeliver" in backend_names
    assert "_userinfo" not in AuthUserState.vars
    assert "_provider_name" not in AuthUserState.vars
    assert "_needs_protected_redeliver" not in AuthUserState.vars


@pytest.mark.parametrize("claim", ["name", "email", "sub", "picture"])
def test_claim_class_access_returns_frontend_var(claim: str) -> None:
    """Accessing a claim on the class returns an embeddable frontend ``Var``."""
    assert isinstance(getattr(AuthUserState, claim), Var)


def test_set_user_projects_claims_from_userinfo(auth_user: AuthUserState) -> None:
    """``_set_user`` stores the dict once; claims read back through it."""
    userinfo = cast(
        "OIDCUserInfo",
        {
            "sub": "user-1",
            "name": "Ada Lovelace",
            "email": "ada@example.com",
            "picture": "https://example.com/ada.png",
        },
    )

    auth_user._set_user(userinfo, "generic")

    assert auth_user.name == "Ada Lovelace"
    assert auth_user.email == "ada@example.com"
    assert auth_user.sub == "user-1"
    assert auth_user.picture == "https://example.com/ada.png"
    assert auth_user.provider_name == "generic"


def test_set_user_flags_protected_redeliver(auth_user: AuthUserState) -> None:
    """An identity change flags protected client values for redelivery."""
    assert auth_user._needs_protected_redeliver is False
    auth_user._set_user(cast("OIDCUserInfo", {"sub": "user-1"}), "generic")
    assert auth_user._needs_protected_redeliver is True


def test_missing_claims_default_to_empty_string(auth_user: AuthUserState) -> None:
    """Claims absent from the userinfo project as ``""`` (never ``None``/``KeyError``)."""
    userinfo: OIDCUserInfo = {"sub": "user-1"}
    auth_user._set_user(userinfo, "generic")

    assert auth_user.sub == "user-1"
    assert auth_user.name == ""
    assert auth_user.email == ""
    assert auth_user.picture == ""


def test_set_user_stores_a_copy_not_the_caller_dict(auth_user: AuthUserState) -> None:
    """Mutating the caller's dict after ``_set_user`` doesn't change the state."""
    source = {"sub": "user-1", "name": "Ada Lovelace"}
    auth_user._set_user(cast("OIDCUserInfo", source), "generic")

    source["name"] = "Mallory"

    assert auth_user.name == "Ada Lovelace"


def test_provider_resolves_name_to_configured_class(
    auth_user: AuthUserState, bind_plugin
) -> None:
    """``provider`` maps the stored ``provider_name`` back to the provider class.

    The class is what callers need for ``await auth_user.get_state(provider)`` to
    reach provider-specific state (tokens, ``has_any_token``, ...).
    """

    class OktaState:
        __provider__ = "okta"

    class GoogleState:
        __provider__ = "google"

    bind_plugin(auth_providers=[OktaState, GoogleState])

    auth_user._set_user({"sub": "user-1"}, "google")

    assert auth_user.provider is GoogleState


def test_provider_is_a_server_only_property_not_a_var() -> None:
    """``provider`` is a plain property — a state class never crosses to the client."""
    assert "provider" not in AuthUserState.vars
    assert "provider" not in AuthUserState.computed_vars
    assert isinstance(AuthUserState.provider, property)


def test_provider_is_none_when_unauthenticated(auth_user: AuthUserState) -> None:
    """An empty ``provider_name`` resolves to ``None`` (no provider authenticated)."""
    assert auth_user.provider_name == ""
    assert auth_user.provider is None


def test_provider_is_none_when_name_matches_no_configured_provider(
    auth_user: AuthUserState, bind_plugin
) -> None:
    """A stored name with no matching configured provider resolves to ``None``."""

    class OktaState:
        __provider__ = "okta"

    bind_plugin(auth_providers=[OktaState])

    auth_user._set_user({"sub": "user-1"}, "google")

    assert auth_user.provider is None


def test_reset_clears_userinfo_and_claims(auth_user: AuthUserState) -> None:
    """``reset()`` (the logout chokepoint) empties the backing dict and claims."""
    userinfo = cast(
        "OIDCUserInfo",
        {
            "sub": "user-1",
            "name": "Ada Lovelace",
            "email": "ada@x.com",
        },
    )
    auth_user._set_user(userinfo, "generic")

    auth_user.reset()

    assert auth_user.name == ""
    assert auth_user.email == ""
    assert auth_user.sub == ""
    assert auth_user.provider_name == ""


async def test_current_returns_resolved_userinfo(
    mock_event_context: EventContext,
    set_event_auth_user: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """``await AuthUserState.current()`` returns the event token's recorded claims."""
    await set_event_auth_user(mock_event_context, userinfo=sample_userinfo)
    assert await AuthUserState.current() == sample_userinfo


async def test_current_returns_none_when_anonymous(
    mock_event_context: EventContext,
    set_event_auth_user: Any,
) -> None:
    """``await AuthUserState.current()`` is ``None`` when the event's user is anonymous."""
    await set_event_auth_user(mock_event_context)
    assert await AuthUserState.current() is None


async def test_current_provider_returns_authenticating_provider(
    mock_event_context: EventContext,
    set_event_auth_user: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """``current_provider()`` returns the provider that authenticated this event's user.

    Resolved from the event token's recorded ``_provider_name`` — the provider
    that actually completed the login, not a fixed entry in the configured list.
    """
    from reflex_auth.oidc.state import GenericOIDCAuthState

    await set_event_auth_user(
        mock_event_context,
        userinfo=sample_userinfo,
        provider_name=GenericOIDCAuthState.__provider__,
    )
    assert await AuthUserState.current_provider() is GenericOIDCAuthState


async def test_current_provider_returns_none_when_unresolved(
    mock_event_context: EventContext,
    set_event_auth_user: Any,
    sample_userinfo: OIDCUserInfo,
) -> None:
    """``current_provider()`` is ``None`` when no provider authenticated the user.

    Both an authenticated user with no recorded provider and the anonymous case
    report no active provider.
    """
    await set_event_auth_user(mock_event_context, userinfo=sample_userinfo)
    assert await AuthUserState.current_provider() is None
    await set_event_auth_user(mock_event_context)
    assert await AuthUserState.current_provider() is None


def test_logout_uses_recorded_provider(auth_user: AuthUserState) -> None:
    """``logout`` chains the provider recorded on this ``AuthUserState``."""
    from reflex_auth.oidc.state import GenericOIDCAuthState

    auth_user._set_user({"sub": "user-1"}, "generic")

    assert auth_user.logout() is GenericOIDCAuthState.redirect_to_logout


def test_logout_falls_back_when_provider_name_missing(
    auth_user: AuthUserState,
) -> None:
    """Regression: ``logout`` falls back when ``_provider_name`` is missing.

    The old ``logout`` resolved the provider from ``_provider_name`` and silently
    no-oped (returned ``None``) when it was empty. After state eviction or a
    server restart that field can be empty while the browser's token cookies are
    still valid, so the route dispatcher must rediscover the provider from
    cookies.
    """
    from reflex_auth.routes import AuthRouteState

    assert auth_user._provider_name == ""

    assert auth_user.logout() is AuthRouteState.do_logout


def test_auth_package_exports_resolve_to_deep_imports() -> None:
    """``reflex_auth``'s lazy re-exports resolve to the real deep imports."""
    import reflex_auth as auth_pkg
    from reflex_auth.oidc.state import GenericOIDCAuthState, OIDCAuthState
    from reflex_auth.types import AuthProvider

    assert auth_pkg.GenericOIDCAuthState is GenericOIDCAuthState
    assert auth_pkg.OIDCAuthState is OIDCAuthState
    assert auth_pkg.OIDCUserInfo is OIDCUserInfo
    assert auth_pkg.AuthProvider is AuthProvider
    assert auth_pkg.AuthUserState is AuthUserState
    # ``User`` is the friendly public alias for the same class.
    assert auth_pkg.User is AuthUserState


async def test_userinfo_on_a_substate_reads_the_parents_claims(auth_tree: Any) -> None:
    """A state that adds claims to ``AuthUserState`` reads the same ``userinfo``."""

    class GroupsState(AuthUserState):
        pass

    claims = cast("OIDCUserInfo", {"sub": "abc", "groups": ["admin"]})
    try:
        root, _ = await auth_tree(claims)
        assert (await root.get_state(GroupsState)).userinfo == claims
    finally:
        # Other tests' trees hold every registered substate of a real state.
        registry = RegistrationContext.ensure_context()
        registry.base_states.pop(GroupsState.get_full_name())
        registry.base_state_substates[AuthUserState.get_full_name()].discard(
            GroupsState
        )
        all_base_state_classes.pop(GroupsState.get_full_name(), None)


async def test_a_claim_set_through_userinfo_is_stored(auth_tree: Any) -> None:
    """Writing into ``userinfo`` marks the state changed, so redis keeps the write."""
    root, auth_user = await auth_tree(cast("OIDCUserInfo", {"sub": "abc"}))
    root._clean()
    auth_user.userinfo["groups"] = ["admin"]
    assert "_userinfo" in auth_user.dirty_vars
