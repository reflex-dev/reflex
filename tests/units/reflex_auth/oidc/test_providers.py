"""Unit tests for providers, scopes, and the AuthProvider Protocol.

These pin the contract of ``GenericOIDCAuthState`` (the default provider), its
nested ``UserInfo`` TypedDict, its conformance to the runtime-checkable
``AuthProvider`` Protocol, and the scope-merge behavior of ``_set_extra_scopes``.
"""

from __future__ import annotations

import sys

import pytest
from reflex_auth.oidc.state import GenericOIDCAuthState, OIDCAuthState
from reflex_auth.oidc.types import OIDCUserInfo
from reflex_auth.types import AuthProvider

import reflex as rx

DEFAULT_SCOPES = {"openid", "email", "profile"}


def test_generic_oidc_auth_state_subclasses_oidc_auth_state() -> None:
    """The default provider must be an ``OIDCAuthState`` subclass."""
    assert issubclass(GenericOIDCAuthState, OIDCAuthState)


def test_generic_oidc_auth_state_provider_name_is_generic() -> None:
    """The default provider identifies itself with ``__provider__ == 'generic'``."""
    assert GenericOIDCAuthState.__provider__ == "generic"


def test_generic_userinfo_is_typeddict_subclass_of_oidc_userinfo() -> None:
    """``GenericOIDCAuthState.UserInfo`` is a TypedDict extending ``OIDCUserInfo``."""
    user_info = GenericOIDCAuthState.UserInfo
    # TypedDicts are not real classes (issubclass raises); the marker attrs
    # identify the form.
    assert hasattr(user_info, "__total__")
    assert hasattr(user_info, "__required_keys__")
    # The parent is only recorded in ``__orig_bases__`` on py3.12+; on all
    # versions the inherited keys prove UserInfo extends OIDCUserInfo.
    if sys.version_info >= (3, 12):
        assert OIDCUserInfo in user_info.__orig_bases__
    inherited = OIDCUserInfo.__required_keys__ | OIDCUserInfo.__optional_keys__
    assert inherited <= (user_info.__required_keys__ | user_info.__optional_keys__)


@pytest.mark.parametrize("claim", ["sub", "name", "email", "picture", "groups"])
def test_generic_userinfo_declares_expected_claims(claim: str) -> None:
    """The generic UserInfo must surface the standard OIDC claims (incl. inherited ``sub``)."""
    annotations = GenericOIDCAuthState.UserInfo.__annotations__
    # ``sub`` is inherited from OIDCUserInfo; combine both to be version-robust.
    keys = set(annotations) | set(OIDCUserInfo.__annotations__)
    assert claim in keys


def test_generic_userinfo_is_total_false() -> None:
    """All UserInfo claims are optional (``total=False``) so partial userinfo is valid."""
    assert GenericOIDCAuthState.UserInfo.__total__ is False


def test_oidc_userinfo_base_declares_only_sub() -> None:
    """The shared base declares only ``sub`` — the one claim OIDC always returns.

    Scope-dependent profile claims (``name``/``email``/``picture``) belong on
    provider ``UserInfo`` subclasses, not the base every userinfo flows through,
    so a minimal ``openid``-only login still produces a valid ``OIDCUserInfo``.
    """
    assert set(OIDCUserInfo.__annotations__) == {"sub"}


def test_auth_provider_is_runtime_checkable() -> None:
    """``AuthProvider`` must be a runtime-checkable Protocol so isinstance() works."""
    # runtime_checkable Protocols carry ``_is_runtime_protocol``.
    assert getattr(AuthProvider, "_is_runtime_protocol", False) is True


def test_generic_provider_instance_conforms_to_auth_provider(provider_state) -> None:
    """A live generic-provider instance must satisfy the AuthProvider Protocol."""
    assert isinstance(provider_state, AuthProvider)


@pytest.mark.parametrize(
    "member",
    [
        "redirect_to_login",
        "redirect_to_logout",
        "auth_callback",
        "userinfo",
        "get_login_button",
        "_set_extra_scopes",
    ],
)
def test_generic_provider_exposes_auth_provider_members(provider_state, member) -> None:
    """The provider must expose every attribute named in the AuthProvider Protocol."""
    assert hasattr(type(provider_state), member)


def test_requested_scopes_default_includes_standard_scopes(provider_state) -> None:
    """The provider starts with the standard ``openid email profile`` scopes."""
    assert isinstance(provider_state._requested_scopes, str)
    assert set(provider_state._requested_scopes.split()) >= DEFAULT_SCOPES


# ``_set_extra_scopes`` is the registration-time hook the plugin calls on the
# provider *class*; it updates the default requested scopes so every per-user
# instance created afterward requests them. We therefore call it on the class and
# read the effect from a freshly-created instance (``make_provider``).


def test_set_extra_scopes_adds_new_scope_and_keeps_openid(make_provider) -> None:
    """Adding ``groups`` must include it while preserving ``openid``."""
    GenericOIDCAuthState._set_extra_scopes(["groups"])

    scopes = make_provider()._requested_scopes.split()
    assert "groups" in scopes
    assert "openid" in scopes


def test_set_extra_scopes_adds_offline_access_and_keeps_openid(make_provider) -> None:
    """Adding ``offline_access`` keeps both ``offline_access`` and ``openid``."""
    GenericOIDCAuthState._set_extra_scopes(["offline_access"])

    scopes = make_provider()._requested_scopes.split()
    assert "offline_access" in scopes
    assert "openid" in scopes


def test_set_extra_scopes_does_not_duplicate_existing_scope(make_provider) -> None:
    """Re-adding an already-present scope (``openid``) must not duplicate it."""
    GenericOIDCAuthState._set_extra_scopes(["openid"])

    scopes = make_provider()._requested_scopes.split()
    assert scopes.count("openid") == 1


def test_set_extra_scopes_keeps_requested_scopes_a_space_joined_string(
    make_provider,
) -> None:
    """``_requested_scopes`` stays a single space-separated string after merging."""
    GenericOIDCAuthState._set_extra_scopes(["groups", "offline_access"])

    requested = make_provider()._requested_scopes
    assert isinstance(requested, str)
    scopes = requested.split()
    # No empty tokens, and every original standard scope survives the merge.
    assert all(scopes)
    assert set(scopes) >= DEFAULT_SCOPES
    assert "groups" in scopes
    assert "offline_access" in scopes


def test_set_extra_scopes_preserves_existing_offline_access(make_provider) -> None:
    """If ``offline_access`` is already requested, merging other scopes keeps it."""
    GenericOIDCAuthState._set_extra_scopes(["offline_access"])
    GenericOIDCAuthState._set_extra_scopes(["groups"])

    scopes = make_provider()._requested_scopes.split()
    assert scopes.count("offline_access") == 1
    assert "groups" in scopes


def test_set_extra_scopes_keeps_provider_defaults_independent() -> None:
    """Scope registration must retain descriptors and isolate provider defaults."""

    class FirstScopeProvider(OIDCAuthState, rx.State):
        __provider__ = "first-scopes"
        _requested_scopes: str = "openid email"

    class SecondScopeProvider(OIDCAuthState, rx.State):
        __provider__ = "second-scopes"
        _requested_scopes: rx.Field[str] = rx.field(  # pyright: ignore[reportIncompatibleVariableOverride]
            default_factory=lambda: "openid profile"
        )

    FirstScopeProvider._set_extra_scopes(["groups"])
    FirstScopeProvider._set_extra_scopes(["offline_access", "groups"])
    first = FirstScopeProvider()
    second = SecondScopeProvider()
    assert first._requested_scopes == "openid email groups offline_access"
    assert second._requested_scopes == "openid profile"

    first._requested_scopes = "session-only"
    assert (
        FirstScopeProvider()._requested_scopes == "openid email groups offline_access"
    )
    first.reset()
    assert first._requested_scopes == "openid email groups offline_access"
    SecondScopeProvider._set_extra_scopes(["groups"])
    assert SecondScopeProvider()._requested_scopes == "openid profile groups"


def test_authorization_code_endpoint_honors_friendly_route() -> None:
    """A set ``_auth_callback_route`` replaces the provider-prefixed callback path.

    The ``_auth_callback_route`` mutation is reset by the autouse
    ``_reset_provider_routing`` fixture in ``conftest.py`` (the single owner of
    this class-level cleanup, shared with the plugin tests that set it via
    ``register_route``); a local ``monkeypatch`` would double-free it.
    """
    assert GenericOIDCAuthState._authorization_code_endpoint() == (
        "/_reflex_oidc_generic/authorization-code/callback"
    )

    GenericOIDCAuthState._auth_callback_route = "/callback"
    assert GenericOIDCAuthState._authorization_code_endpoint() == "/callback"
