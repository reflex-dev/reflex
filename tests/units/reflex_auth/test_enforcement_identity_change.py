"""A user never inherits the app state another one left on the same client token."""

from __future__ import annotations

import time
from typing import Any, cast

import pytest
import pytest_asyncio
from reflex_auth.enforcement import _PROTECTION, reset_app_state, resolve_userinfo
from reflex_auth.mock import MockIdentity
from reflex_auth.oidc.state import (
    AccessTokenMetadata,
    OIDCAuthState,
    UserinfoCacheEntry,
)
from reflex_auth.user_state import AuthUserState

import reflex as rx
from reflex.istate.manager.token import BaseStateToken


class FirstProviderState(OIDCAuthState, rx.State):
    """The provider that is resolved first."""

    __provider__ = "identity_change_first"


class SecondProviderState(OIDCAuthState, rx.State):
    """A second configured provider."""

    __provider__ = "identity_change_second"


class OwnedState(rx.State):
    """App state that belongs to whoever is signed in."""

    items: list[str] = []
    _notes: str = ""


class OtherOwnedState(rx.State):
    """A second such state, swept after the first."""

    items: list[str] = []


@pytest_asyncio.fixture
async def root(mock_event_context, bind_plugin, monkeypatch) -> Any:
    """The token's state tree, holding values that alice left in the app state."""
    bind_plugin(auth_providers=[FirstProviderState, SecondProviderState])
    root = await mock_event_context.state_manager.get_state(
        BaseStateToken(ident=mock_event_context.token, cls=rx.State)
    )
    monkeypatch.setitem(_PROTECTION, OwnedState, {"items": True})
    monkeypatch.setitem(_PROTECTION, OtherOwnedState, {"items": True})
    owned = await root.get_state(OwnedState)
    owned.items, owned._notes = ["alice"], "alice"
    (await root.get_state(OtherOwnedState)).items = ["alice"]
    return root


async def _hold_session(
    root: Any,
    sub: str,
    provider: type[OIDCAuthState] = FirstProviderState,
    claim: str = "sub",
) -> Any:
    """Give ``provider`` a live session for ``sub``, as a cookie sync does."""
    token = AccessTokenMetadata.from_exchange({
        "access_token": f"{sub}-at",
        "expires_in": 3600,
    })
    state = await root.get_state(provider)
    state._access_token_data = token.to_cookie_value()
    state._id_token = f"{sub}-id"
    state._cached_userinfo = UserinfoCacheEntry(
        userinfo=cast("Any", {claim: sub}),
        updated_at=time.time(),
        access_token_hash=token.sha256_hash(),
    )
    return state


async def _owned(root: Any) -> tuple[list[str], str, list[str]]:
    owned = await root.get_state(OwnedState)
    return (
        list(owned.items),
        owned._notes,
        list((await root.get_state(OtherOwnedState)).items),
    )


ALICES = (["alice"], "alice", ["alice"])
CLEAN = ([], "", [])


def _break_loading(monkeypatch, root: Any, broken: type[rx.State]) -> None:
    """Make every load of ``broken`` fail, as a lost redis connection does."""
    load = type(root).get_state

    async def get_state(self, state_cls):
        if state_cls is broken:
            msg = "redis went away"
            raise ConnectionError(msg)
        return await load(self, state_cls)

    monkeypatch.setattr(rx.State, "get_state", get_state)


async def test_reset_reports_a_state_that_does_not_load(root, monkeypatch, caplog):
    """A state that does not load is a failed reset, and the others still reset."""
    with monkeypatch.context() as broken:
        _break_loading(broken, root, OwnedState)
        with pytest.raises(ConnectionError) as excinfo:
            await reset_app_state(root)

    assert str(excinfo.value) == "redis went away"
    assert caplog.messages == [
        f"Failed to load protected state {OwnedState.get_full_name()} for reset"
    ]
    assert await _owned(root) == (["alice"], "alice", [])


async def test_another_tabs_sign_in_resets_the_previous_users_state(root):
    """Another tab's cookies can replace the user with no logout in this tab."""
    await _hold_session(root, "alice")
    assert await resolve_userinfo(root) == {"sub": "alice"}
    assert await resolve_userinfo(root) == {"sub": "alice"}
    assert await _owned(root) == ALICES

    await _hold_session(root, "bob")

    assert await resolve_userinfo(root) == {"sub": "bob"}
    assert await _owned(root) == CLEAN


@pytest.mark.parametrize(
    ("sub", "provider", "expected"),
    [
        ("alice", FirstProviderState, ALICES),
        ("bob", FirstProviderState, CLEAN),
        ("alice", SecondProviderState, CLEAN),
    ],
)
async def test_sign_in_after_an_expired_session(root, sub, provider, expected):
    """Only the user whose session expired gets the app state back."""
    alice = await _hold_session(root, "alice")
    await resolve_userinfo(root)
    alice._reset_auth()
    assert await resolve_userinfo(root) is None
    assert await _owned(root) == ALICES

    state = await _hold_session(root, sub, provider)
    await state._populate_auth_user_state(clear_previous_provider=True)

    assert (await root.get_state(AuthUserState)).userinfo == {"sub": sub}
    assert await _owned(root) == expected


async def test_a_new_user_is_signed_out_until_the_reset_succeeds(
    root, monkeypatch, caplog
):
    """A failed logout reset is retried before the next user is accepted."""
    alice = await _hold_session(root, "alice")
    await resolve_userinfo(root)
    auth_user = await root.get_state(AuthUserState)

    with monkeypatch.context() as broken:
        _break_loading(broken, root, OwnedState)
        with pytest.raises(ConnectionError):
            await alice._reset_session()
        assert auth_user.userinfo == {}

        bob = await _hold_session(root, "bob")
        await bob._populate_auth_user_state(clear_previous_provider=True)
        assert auth_user.userinfo == {}
        assert await resolve_userinfo(root) is None
        assert auth_user.userinfo == {}
        assert caplog.messages[-1] == (
            "Could not reset the previous user's state; treating the new user as "
            "signed out."
        )

    assert await resolve_userinfo(root) == {"sub": "bob"}
    assert await _owned(root) == CLEAN


async def test_refreshed_claims_do_not_take_over_from_another_provider(root):
    """Refetching a second live session's claims is not a sign-in."""
    await _hold_session(root, "alice")
    await resolve_userinfo(root)
    second = await _hold_session(root, "bob", SecondProviderState)

    await second.sync_auth_user_state()

    assert (await root.get_state(AuthUserState)).userinfo == {"sub": "alice"}
    assert await _owned(root) == ALICES


async def test_users_without_a_sub_are_told_apart(root):
    """A custom provider may send no ``sub``; its users are still different ones."""
    alice = await _hold_session(root, "alice@example.com", claim="email")
    await resolve_userinfo(root)
    alice._reset_auth()
    assert await resolve_userinfo(root) is None

    await _hold_session(root, "alice@example.com", claim="email")
    assert await resolve_userinfo(root) == {"email": "alice@example.com"}
    assert await _owned(root) == ALICES

    await _hold_session(root, "bob@example.com", claim="email")
    assert await resolve_userinfo(root) == {"email": "bob@example.com"}
    assert await _owned(root) == CLEAN


@pytest.mark.parametrize(
    ("own", "other"),
    [
        (FirstProviderState, SecondProviderState),
        (SecondProviderState, FirstProviderState),
    ],
)
async def test_another_live_session_does_not_take_over(root, monkeypatch, own, other):
    """The user stays, wherever their provider is listed and even if it raises."""
    await _hold_session(root, "alice", own)
    await resolve_userinfo(root)
    others = await _hold_session(root, "bob", other)
    assert await resolve_userinfo(root) == {"sub": "alice"}

    with monkeypatch.context() as broken:
        _break_loading(broken, root, own)
        assert await resolve_userinfo(root) is None
        await others.sync_auth_user_state()
        assert (await root.get_state(AuthUserState)).userinfo == {}

    assert await resolve_userinfo(root) == {"sub": "alice"}
    assert await _owned(root) == ALICES


async def test_a_mock_identity_uses_the_first_configured_provider(root, monkeypatch):
    """The recorded provider does not become a mock cookie's default one."""
    await _hold_session(root, "alice", SecondProviderState)
    await resolve_userinfo(root)
    claims = cast("Any", {"sub": "alice"})
    monkeypatch.setattr("reflex_auth.mock.mock_auth_enabled", lambda: True)
    monkeypatch.setattr(
        "reflex_auth.mock.read_mock_identity",
        lambda _: MockIdentity(claims=claims, provider=None),
    )

    assert await resolve_userinfo(root) == claims
    auth_user = await root.get_state(AuthUserState)
    assert auth_user.provider_name == FirstProviderState.__provider__
    assert await _owned(root) == CLEAN
