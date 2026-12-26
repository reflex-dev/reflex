"""Tests for the friendly-route dispatcher (``AuthRouteState``).

The plugin's ``/callback`` and ``/logout`` routes chain through ``AuthRouteState``
so multi-provider apps resolve the *initiating* provider (callback, via the OAuth
``state`` parameter) and the *active* provider (logout, via token presence)
instead of hard-wiring the first configured provider.
"""

from __future__ import annotations

from collections.abc import Coroutine
from types import MethodType
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from reflex_auth import enforcement
from reflex_auth.routes import AuthRouteState
from reflex_auth.user_state import AuthUserState

import reflex as rx


class _ProviderStateStub:
    """A per-user provider state stub for route dispatch tests."""

    def __init__(
        self,
        *,
        app_state: str = "",
        has_any_token: bool = False,
        app_state_issued_at: float = 0.0,
    ) -> None:
        """Initialize provider state values.

        Args:
            app_state: Stored OAuth state value for callback demux.
            has_any_token: Whether this provider should report live tokens.
            app_state_issued_at: When this provider last started a login flow.
        """
        self.app_state = app_state
        self._has_any_token = has_any_token
        self._app_state_issued_at = app_state_issued_at

    @property
    def has_any_token(self) -> Coroutine[Any, Any, bool]:
        """A fresh awaitable token-status value.

        Returns:
            Coroutine resolving to whether the provider has tokens.
        """

        async def _token() -> bool:  # noqa: RUF029
            return self._has_any_token

        return _token()


@pytest.fixture
def providers(bind_plugin):
    """Two fake provider classes registered as the active providers."""
    primary = Mock(name="PrimaryProvider", __provider__="primary")
    secondary = Mock(name="SecondaryProvider", __provider__="secondary")
    bind_plugin(auth_providers=[primary, secondary])
    return [primary, secondary]


@pytest.fixture
def single_provider(bind_plugin):
    """A single fake provider class registered as the active provider."""
    provider = Mock(name="OnlyProvider", __provider__="only")
    bind_plugin(auth_providers=[provider])
    return provider


def _route_state(
    *,
    state_param: str | None = None,
    provider_states: dict[Any, Any] | None = None,
) -> Any:
    """Build a stub ``self`` for the dispatcher handlers.

    Args:
        state_param: The OAuth ``state`` query parameter on the current URL.
        provider_states: Map of provider class -> per-user instance returned by
            ``get_state``.

    Returns:
        A stub exposing ``router`` and ``get_state`` like a state instance.
    """
    stub = Mock()
    query = {} if state_param is None else {"state": state_param}
    stub.router.url.query_parameters = query
    states = provider_states or {}

    async def get_state(provider):  # noqa: RUF029
        try:
            return states[provider]
        except KeyError:
            msg = "no instance for provider"
            raise RuntimeError(msg) from None

    stub.get_state = AsyncMock(side_effect=get_state)
    # Bind the real fail-closed helpers so the dispatcher logic runs unmocked.
    stub._provider_app_state = MethodType(AuthRouteState._provider_app_state, stub)
    stub._provider_has_token = MethodType(AuthRouteState._provider_has_token, stub)
    stub._provider_flow_started_at = MethodType(
        AuthRouteState._provider_flow_started_at, stub
    )
    return stub


def _provider_instance(
    *,
    app_state: str = "",
    has_any_token: bool = False,
    app_state_issued_at: float = 0.0,
) -> Any:
    """A per-user provider state instance stub."""
    return _ProviderStateStub(
        app_state=app_state,
        has_any_token=has_any_token,
        app_state_issued_at=app_state_issued_at,
    )


def _auth_user(*, provider_name: str = "", userinfo: dict | None = None) -> Any:
    """A stub ``AuthUserState`` for the tokenless logout path.

    Args:
        provider_name: The recorded ``_provider_name`` (empty = never authed).
        userinfo: The recorded claims (empty = none persisted).

    Returns:
        A mock exposing ``_provider_name`` / ``_userinfo`` and a ``reset`` spy.
    """
    auth_user = Mock(name="AuthUserState")
    auth_user._provider_name = provider_name
    auth_user._userinfo = userinfo or {}
    return auth_user


async def test_do_callback_single_provider_chains_directly(single_provider) -> None:
    """With one provider, the callback chains it without any demux."""
    stub = _route_state()

    result = await AuthRouteState.event_handlers["do_callback"].fn(stub)

    assert result is single_provider.auth_callback
    stub.get_state.assert_not_called()


async def test_do_callback_demuxes_by_state_param(providers) -> None:
    """The provider whose ``app_state`` matches the OAuth ``state`` is chained."""
    primary, secondary = providers
    stub = _route_state(
        state_param="tok-2",
        provider_states={
            primary: _provider_instance(app_state="tok-1"),
            secondary: _provider_instance(app_state="tok-2"),
        },
    )

    result = await AuthRouteState.event_handlers["do_callback"].fn(stub)

    assert result is secondary.auth_callback


async def test_do_callback_falls_back_to_first_on_no_match(providers) -> None:
    """With no flow in progress, an unmatched ``state`` falls back to the first."""
    primary, secondary = providers
    stub = _route_state(
        state_param="unknown",
        provider_states={
            primary: _provider_instance(app_state=""),
            secondary: _provider_instance(app_state=""),
        },
    )

    result = await AuthRouteState.event_handlers["do_callback"].fn(stub)

    assert result is primary.auth_callback


async def test_do_callback_prefers_the_provider_with_a_flow_in_progress(
    providers,
) -> None:
    """An unmatched ``state`` goes to whoever actually started a login.

    An authorization *error* redirect echoes the provider's own ``state``
    (RFC 6749 §4.1.2.1), so it never matches a stored nonce. Chaining the first
    provider would report the failure against one that never started a flow.
    """
    primary, secondary = providers
    stub = _route_state(
        state_param="the-providers-own-state-id",
        provider_states={
            primary: _provider_instance(app_state="", app_state_issued_at=200.0),
            secondary: _provider_instance(app_state="tok-2", app_state_issued_at=100.0),
        },
    )

    result = await AuthRouteState.event_handlers["do_callback"].fn(stub)

    assert result is secondary.auth_callback


async def test_do_callback_prefers_the_most_recently_started_flow(providers) -> None:
    """Stored nonces are never cleared, so presence alone does not identify the flow.

    With several providers holding one, the callback belongs to whichever flow
    started last -- not to whichever provider happens to be registered first.
    """
    primary, secondary = providers
    stub = _route_state(
        state_param="the-providers-own-state-id",
        provider_states={
            primary: _provider_instance(app_state="tok-1", app_state_issued_at=100.0),
            secondary: _provider_instance(app_state="tok-2", app_state_issued_at=200.0),
        },
    )

    result = await AuthRouteState.event_handlers["do_callback"].fn(stub)

    assert result is secondary.auth_callback


async def test_do_callback_survives_provider_lookup_errors(providers) -> None:
    """A provider whose ``get_state`` fails is skipped, not fatal (fail-closed)."""
    secondary = providers[1]
    stub = _route_state(
        state_param="tok-2",
        provider_states={secondary: _provider_instance(app_state="tok-2")},
    )

    result = await AuthRouteState.event_handlers["do_callback"].fn(stub)

    assert result is secondary.auth_callback


async def test_do_logout_single_provider_with_token_chains_it(single_provider) -> None:
    """A single provider holding tokens is logged out via its redirect_to_logout."""
    stub = _route_state(
        provider_states={single_provider: _provider_instance(has_any_token=True)},
    )

    result = await AuthRouteState.event_handlers["do_logout"].fn(stub)

    assert result is single_provider.redirect_to_logout


async def test_do_logout_single_provider_anonymous_redirects_home(
    single_provider, redirect_path, monkeypatch
) -> None:
    """Regression: an anonymous user (no token) is sent home, not bounced to the IdP.

    do_logout used to special-case a single provider and return its
    redirect_to_logout unconditionally, so an anonymous click drove the OIDC
    end-session flow and landed the visitor on the provider's end-session page.
    It now resolves the active provider by token presence like the
    multi-provider path, so with no token there is nobody to log out. With no
    recorded identity either, the visitor is simply redirected home and nothing
    is cleared — their non-authenticated app state survives the click.
    """
    reset_app_state = AsyncMock()
    monkeypatch.setattr("reflex_auth.routes.reset_app_state", reset_app_state)
    auth_user = _auth_user(provider_name="")
    stub = _route_state(
        provider_states={
            single_provider: _provider_instance(has_any_token=False),
            AuthUserState: auth_user,
        },
    )

    result = await AuthRouteState.event_handlers["do_logout"].fn(stub)

    assert isinstance(result, rx.event.EventSpec)
    assert redirect_path(result) == "/"
    reset_app_state.assert_not_called()
    auth_user.reset.assert_not_called()


async def test_do_logout_picks_provider_with_tokens(providers) -> None:
    """Logout chains the first provider that actually holds tokens."""
    primary, secondary = providers
    stub = _route_state(
        provider_states={
            primary: _provider_instance(has_any_token=False),
            secondary: _provider_instance(has_any_token=True),
        },
    )

    result = await AuthRouteState.event_handlers["do_logout"].fn(stub)

    assert result is secondary.redirect_to_logout


async def test_do_logout_prefers_the_current_users_provider(providers) -> None:
    """With two live sessions, logout ends the one the user is signed in with."""
    primary, secondary = providers
    stub = _route_state(
        provider_states={
            primary: _provider_instance(has_any_token=True),
            secondary: _provider_instance(has_any_token=True),
            AuthUserState: _auth_user(provider_name=secondary.__provider__),
        },
    )

    result = await AuthRouteState.event_handlers["do_logout"].fn(stub)

    assert result is secondary.redirect_to_logout


async def test_do_logout_redirects_home_when_no_active_provider(
    providers, redirect_path, monkeypatch
) -> None:
    """With no provider holding tokens and no recorded identity, logout redirects home.

    Nothing is cleared: an anonymous visitor's in-progress app state must
    survive a stray logout click.
    """
    reset_app_state = AsyncMock()
    monkeypatch.setattr("reflex_auth.routes.reset_app_state", reset_app_state)
    auth_user = _auth_user(provider_name="")
    stub = _route_state(
        provider_states={
            **{p: _provider_instance(has_any_token=False) for p in providers},
            AuthUserState: auth_user,
        },
    )

    result = await AuthRouteState.event_handlers["do_logout"].fn(stub)

    assert isinstance(result, rx.event.EventSpec)
    assert redirect_path(result) == "/"
    reset_app_state.assert_not_called()
    auth_user.reset.assert_not_called()


async def test_do_logout_clears_stale_state_when_identity_recorded(
    single_provider, redirect_path, monkeypatch
) -> None:
    """Tokenless logout clears stale session state when an identity is recorded.

    Regression: when the auth cookies expired or were cleared but the cached
    ``AuthUserState`` (and protected app state) survived for the client token,
    ``do_logout`` found no token and redirected home without clearing anything,
    leaking the prior user's claims. It now resets the app state and the
    recorded ``AuthUserState`` before the home redirect.
    """
    reset_app_state = AsyncMock()
    monkeypatch.setattr("reflex_auth.routes.reset_app_state", reset_app_state)
    auth_user = _auth_user(provider_name="generic")
    stub = _route_state(
        provider_states={
            single_provider: _provider_instance(has_any_token=False),
            AuthUserState: auth_user,
        },
    )

    result = await AuthRouteState.event_handlers["do_logout"].fn(stub)

    assert isinstance(result, rx.event.EventSpec)
    assert redirect_path(result) == "/"
    reset_app_state.assert_awaited_once_with(stub)
    auth_user.reset.assert_called_once_with()


def test_auth_route_state_is_exempt() -> None:
    """The dispatcher state is framework-exempt (never gated or swept)."""
    assert enforcement.is_exempt(AuthRouteState)
