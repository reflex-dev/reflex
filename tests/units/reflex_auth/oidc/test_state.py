"""Unit tests for OIDCAuthState._get_userinfo functionality."""

import base64
import datetime
import json
import logging
import secrets
import time
from collections.abc import Iterator, Mapping
from types import MethodType, TracebackType
from typing import Any, cast
from unittest.mock import AsyncMock, Mock
from urllib.parse import urlparse

import pytest
import pytest_asyncio
import reflex_auth as auth
import wrapt
from joserfc import jwk, jwt
from reflex_auth import _guards as guards
from reflex_auth._fields import get_backend_var_names
from reflex_auth.audit import AuditAction, AuditOutcome
from reflex_auth.consts import ACCESS_TOKEN_CACHE_INTERVAL, USERINFO_CACHE_INTERVAL
from reflex_auth.enforcement import _field_default
from reflex_auth.oidc import utils as oidc_utils
from reflex_auth.oidc.state import (
    _PENDING_LOGIN_REUSE_SECONDS,
    LOGGED_OUT_IN_ANOTHER_TAB,
    REFRESH_FAILED,
    SESSION_ENDED_AT_PROVIDER,
    TOKENS_INVALID,
    AccessTokenMetadata,
    OIDCAuthState,
    SessionEndReason,
    TokenRefreshRejectedError,
    UserinfoCacheEntry,
    holds_any_token,
)
from reflex_auth.oidc.types import AsyncHTTPClientProtocol, OIDCUserInfo
from reflex_auth.oidc.utils import compute_at_hash

import reflex as rx
from reflex.event import EventSpec

ISSUER = "https://test-issuer.example.com"
AUDIENCE = "test-client-id"
USERINFO_URL = "https://test-issuer.example.com/userinfo"
TOKEN_URL = "https://test-issuer.example.com/token"
JWKS_URL = "https://test-issuer.example.com/jwks"
AUTHORIZATION_URL = "https://test-issuer.example.com/authorize"


class _RebindingStateProxy(wrapt.ObjectProxy):
    """Minimal stand-in for reflex's ``StateProxy`` used to reproduce ENG-9663.

    Like ``reflex.istate.proxy.StateProxy``, this is a ``wrapt.ObjectProxy`` --
    so ``self.__class__`` resolves to the wrapped state's real class while
    ``type(self)`` is the proxy type -- and it rebinds bound methods so that
    ``self`` inside a handler is the proxy rather than the wrapped instance.
    That combination is exactly what turns a stray
    ``type(self).<event_handler>`` lookup into
    ``AttributeError: type object 'StateProxy' has no attribute ...``.
    """

    def __getattr__(self, name: str) -> Any:
        value = super().__getattr__(name)  # pyright: ignore[reportAttributeAccessIssue]
        if isinstance(value, MethodType) and value.__self__ is self.__wrapped__:
            value = type(value)(value.__func__, self)
        return value


class FakeResponse:
    """Fake HTTP response for OIDC tests."""

    def __init__(self, status: int = 200, json_data: Any = None, text: str = ""):
        """Store the canned status and body."""
        self.status = status
        self._json_data = json_data if json_data is not None else {}
        self._text = text

    async def json(self) -> Any:
        """Return the canned JSON body."""
        return self._json_data

    async def text(self) -> str:
        """Return the canned text body."""
        return self._text


class FakeResponseContext:
    """Async context manager wrapping a FakeResponse."""

    def __init__(self, response: FakeResponse):
        """Wrap the response to hand out on entry."""
        self._response = response

    async def __aenter__(self) -> FakeResponse:
        """Return the wrapped response."""
        return self._response

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Leave the context without suppressing exceptions."""
        return


class FakeHTTPClient:
    """Configurable mock HTTP client for OIDC tests.

    OIDC discovery and JWKS URLs are served from ``metadata`` and ``jwks``.
    Other endpoints can be configured via ``get_responses`` / ``post_responses``.
    """

    def __init__(self, metadata: dict | None = None, jwks: dict | None = None):
        """Start with no canned endpoint responses and no recorded calls."""
        self.metadata = metadata or {}
        self.jwks = jwks
        self.get_responses: dict[str, FakeResponse] = {}
        self.post_responses: dict[str, FakeResponse] = {}
        self.get_calls: list[dict[str, Any]] = []
        self.post_calls: list[dict[str, Any]] = []

    def get(
        self, url: str, *, headers: Mapping[str, str] | None = None
    ) -> FakeResponseContext:
        """Record the GET and return the canned response for its URL."""
        self.get_calls.append({
            "url": url,
            "headers": dict(headers) if headers else None,
        })
        if url.endswith("/.well-known/openid-configuration"):
            return FakeResponseContext(FakeResponse(json_data=self.metadata))
        if self.jwks is not None and url == self.metadata.get("jwks_uri"):
            return FakeResponseContext(FakeResponse(json_data=self.jwks))
        if url in self.get_responses:
            return FakeResponseContext(self.get_responses[url])
        return FakeResponseContext(
            FakeResponse(status=404, text=f"unexpected GET {url}")
        )

    def post(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        data: Any = None,
    ) -> FakeResponseContext:
        """Record the POST and return the canned response for its URL."""
        self.post_calls.append({
            "url": url,
            "headers": dict(headers) if headers else None,
            "data": data,
        })
        if url in self.post_responses:
            return FakeResponseContext(self.post_responses[url])
        return FakeResponseContext(
            FakeResponse(status=404, text=f"unexpected POST {url}")
        )


_active_client: FakeHTTPClient | None = None


#: Every reason ``UserinfoAuthState``'s app was told a session ended for.
SESSION_END_REASONS: list[str] = []


class UserinfoAuthState(OIDCAuthState, rx.State):
    """OIDCAuthState subclass that delegates to a per-test fake HTTP client."""

    __provider__ = "test_userinfo"

    @classmethod
    def _http_client(cls) -> AsyncHTTPClientProtocol:
        if _active_client is None:
            msg = "FakeHTTPClient not active for this test."
            raise RuntimeError(msg)
        return _active_client

    async def _on_session_ended(self, reason: SessionEndReason):
        SESSION_END_REASONS.append(reason)


class ToastingAuthState(OIDCAuthState, rx.State):
    """A provider whose app tells the user when another session signed them out."""

    __provider__ = "test_toasting"

    async def _on_session_ended(self, reason: SessionEndReason):
        if reason == SESSION_ENDED_AT_PROVIDER:
            return rx.toast.info("You were signed out in another window.")
        return None


class OlderSwitchAuthState(OIDCAuthState, rx.State):
    """Older provider used by multi-provider switch regression tests."""

    __provider__ = "older_switch"

    @classmethod
    def _http_client(cls) -> AsyncHTTPClientProtocol:
        if _active_client is None:
            msg = "FakeHTTPClient not active for this test."
            raise RuntimeError(msg)
        return _active_client


class LaterSwitchAuthState(OIDCAuthState, rx.State):
    """Later provider used by multi-provider switch regression tests."""

    __provider__ = "later_switch"

    @classmethod
    def _http_client(cls) -> AsyncHTTPClientProtocol:
        if _active_client is None:
            msg = "FakeHTTPClient not active for this test."
            raise RuntimeError(msg)
        return _active_client


@pytest.fixture
def signing_key() -> jwk.RSAKey:
    return jwk.RSAKey.generate_key(2048, parameters={"kid": "test-kid"})


@pytest.fixture
def jwks(signing_key: jwk.RSAKey) -> dict:
    return {"keys": [signing_key.as_dict(private=False)]}


@pytest.fixture
def metadata() -> dict:
    return {
        "issuer": ISSUER,
        "jwks_uri": JWKS_URL,
        "userinfo_endpoint": USERINFO_URL,
        "token_endpoint": TOKEN_URL,
        "authorization_endpoint": AUTHORIZATION_URL,
    }


@pytest.fixture
def fake_client(metadata, jwks) -> Iterator[FakeHTTPClient]:
    global _active_client
    _active_client = FakeHTTPClient(metadata=metadata, jwks=jwks)
    yield _active_client
    _active_client = None


@pytest.fixture(autouse=True)
def _clear_oidc_cache():
    oidc_utils._OIDC_CACHE.clear()
    yield
    oidc_utils._OIDC_CACHE.clear()


# Env vars (OIDC_CLIENT_ID == AUDIENCE, OIDC_ISSUER_URI == ISSUER) and the event
# chaining stubs come from the shared conftest for this directory.
@pytest.fixture(autouse=True)
def stub_event_chaining(
    stub_call_event_from_computed_var: AsyncMock,
    stub_chain_event_out_of_band: AsyncMock,
) -> None:
    """Autouse super-fixture to install both event chaining stubs."""
    return


@pytest.fixture(autouse=True)
def stub_cookie_sync(monkeypatch):
    """Stub out HTTPCookie.ensure_handlers_registered so we don't need a running app."""
    from reflex_auth.cookie import HTTPCookie

    monkeypatch.setattr(
        HTTPCookie, "ensure_handlers_registered", classmethod(lambda cls: None)
    )


def make_id_token(
    signing_key: jwk.RSAKey,
    *,
    iss: str = ISSUER,
    aud: str = AUDIENCE,
    sub: str = "user-1",
    exp_offset: int = 600,
    **extra: Any,
) -> str:
    """Create a signed ID token JWT for tests."""
    now = int(time.time())
    claims = {
        "iss": iss,
        "aud": aud,
        "sub": sub,
        "iat": now,
        "exp": now + exp_offset,
        **extra,
    }
    return jwt.encode({"alg": "RS256", "kid": signing_key.kid}, claims, signing_key)


def access_token_data(access_token: str = "at-1", expires_in: int = 3600) -> str:
    """Create the urlencoded ``_access_token_data`` cookie value."""
    return AccessTokenMetadata.from_exchange({
        "access_token": access_token,
        "expires_in": expires_in,
    }).to_cookie_value()


def event_args(spec: EventSpec) -> dict[str, Any]:
    """An event spec's arguments as plain values."""
    return {key._js_expr: json.loads(str(value)) for key, value in spec.args}


def reset_auth_reason(target: Any, state_cls: type) -> str | None:
    """The reason a queued ``reset_auth`` carries, or ``None`` for another event."""
    if not isinstance(target, EventSpec) or target.handler is not state_cls.reset_auth:
        return None
    return event_args(target).get("reason")


@pytest.fixture
def session_end_reasons() -> Iterator[list[str]]:
    """The session ends the test provider's app is told about, during one test."""
    SESSION_END_REASONS.clear()
    yield SESSION_END_REASONS
    SESSION_END_REASONS.clear()


@pytest.fixture
def revocation_ends_session(monkeypatch):
    """Make the test provider one that revokes the whole session with a token."""
    monkeypatch.setattr(UserinfoAuthState, "_revoked_access_token_ends_session", True)


# Inside the margin the scheduled refresh uses, so a provider rejecting the
# token may be rejecting it for its age and a refresh can cure it.
STALE_EXPIRES_IN = ACCESS_TOKEN_CACHE_INTERVAL // 2


@pytest_asyncio.fixture
async def state(mock_event_context):
    """Load ``UserinfoAuthState`` from the in-memory state manager.

    ``_reset_session`` calls ``get_state(AuthUserState)``, which requires a live
    ``EventContext`` and a state manager with the tree pre-loaded.
    ``mock_event_context`` provides both, so ``get_state`` resolves without patching.
    """
    from reflex.istate.manager.token import BaseStateToken

    root = await mock_event_context.state_manager.get_state(
        BaseStateToken(ident=mock_event_context.token, cls=UserinfoAuthState)
    )
    return root.get_substate([UserinfoAuthState.get_name()])


async def test_get_userinfo_returns_endpoint_response_when_tokens_valid(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """Valid tokens with a userinfo endpoint should return the endpoint response."""
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        json_data={"sub": "user-1", "email": "user@example.com"}
    )

    result = await state._get_userinfo()

    assert result == {"sub": "user-1", "email": "user@example.com"}
    userinfo_call = next(
        call for call in fake_client.get_calls if call["url"] == USERINFO_URL
    )
    assert userinfo_call["headers"] == {"Authorization": "Bearer at-1"}
    stub_call_event_from_computed_var.assert_not_called()


async def test_get_userinfo_refuses_another_users_access_token(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """An access token cookie swapped for another user's must not sign them in."""
    state._access_token_data = access_token_data("victim-at")
    state._id_token = make_id_token(signing_key, sub="attacker")
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        json_data={"sub": "victim", "email": "victim@example.com"}
    )

    assert await state._get_userinfo() is None
    stub_call_event_from_computed_var.assert_awaited_once()


@pytest.mark.parametrize(
    ("aud", "accepted"),
    [
        (AUDIENCE, True),
        ([AUDIENCE, "other-app"], True),
        ("other-app", False),
        (["other-app"], False),
    ],
)
async def test_get_userinfo_checks_an_audience_it_is_given(
    state, fake_client, signing_key, stub_call_event_from_computed_var, aud, accepted
):
    """Userinfo naming an audience is used only when it names this client."""
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        json_data={"sub": "user-1", "aud": aud}
    )

    result = await state._get_userinfo()

    assert (result is not None) is accepted
    assert stub_call_event_from_computed_var.await_count == (0 if accepted else 1)


async def test_get_userinfo_falls_back_to_id_token_claims_without_userinfo_endpoint(
    state, fake_client, signing_key, metadata
):
    """Without a userinfo endpoint, the ID token claims should be used."""
    metadata.pop("userinfo_endpoint")
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(
        signing_key, sub="claims-user", email="c@example.com"
    )

    result = await state._get_userinfo()

    assert result is not None
    assert result["sub"] == "claims-user"
    assert result["email"] == "c@example.com"
    assert all(call["url"] != USERINFO_URL for call in fake_client.get_calls)


async def test_get_userinfo_returns_none_when_userinfo_endpoint_fails(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """A non-2xx userinfo response is swallowed by the error context and yields None."""
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    fake_client.get_responses[USERINFO_URL] = FakeResponse(status=500, text="boom")

    result = await state._get_userinfo()

    assert result is None
    # The tokens were valid; reset_auth should not have been triggered.
    stub_call_event_from_computed_var.assert_not_called()
    assert state._last_error_message
    assert "Userinfo request failed" in state._last_error_message


async def test_get_userinfo_resets_auth_when_no_tokens_and_no_refresh_token(
    state, fake_client, stub_call_event_from_computed_var
):
    """With no tokens at all, reset_auth should be called and no refresh attempted."""
    result = await state._get_userinfo()

    assert result is None
    stub_call_event_from_computed_var.assert_awaited_once()
    assert fake_client.post_calls == []


@pytest.mark.usefixtures("stub_has_auth_plugin")
async def test_reset_auth_clears_tokens_and_resets_app_state(state, monkeypatch):
    """reset_auth clears provider tokens, resets app state, and clears AuthUserState.

    Every deauth path (logout, popup logout, token expiry, refresh/validation
    failure) funnels through ``reset_auth`` -> ``_reset_session``. Resetting only
    the tokens — the old behavior — left the per-client app state (and cached
    computed vars) to leak to the next user logging in on the same client token.
    AuthUserState must also be cleared so a logged-out user's name/email never
    persist into the next user's session.
    """
    from reflex_auth.user_state import AuthUserState

    reset_targets = []

    async def fake_reset_app_state(s):  # noqa: RUF029
        reset_targets.append(s)

    monkeypatch.setattr("reflex_auth.enforcement.reset_app_state", fake_reset_app_state)
    state.latest_access_token_hash_ls = "stale-hash"
    auth_user = await state.get_state(AuthUserState)
    userinfo = cast("OIDCUserInfo", {"name": "Alice", "email": "alice@example.com"})
    auth_user._set_user(userinfo, "generic")

    await state.reset_auth()

    assert state.latest_access_token_hash_ls == ""  # provider tokens cleared
    assert reset_targets == [state]  # app state reset off this state's tree
    auth_user_after = await state.get_state(AuthUserState)
    assert auth_user_after.name == ""  # AuthUserState cleared on logout
    assert auth_user_after.email == ""


async def test_reset_auth_tells_the_app_why_the_session_ended(
    state, signing_key, session_end_reasons
):
    """The app hook runs after the reset and is told why the session ended."""
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)

    await state.reset_auth(SESSION_ENDED_AT_PROVIDER)

    assert session_end_reasons == ["session_ended_at_provider"]
    assert state._access_token_metadata is None


async def test_reset_auth_tells_the_app_once_per_session_end(
    state, signing_key, session_end_reasons
):
    """Two resets queued for one end (a failed refresh and its caller) notify once."""
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"

    await state.reset_auth(REFRESH_FAILED)
    await state.reset_auth(TOKENS_INVALID)

    assert session_end_reasons == ["refresh_failed"]


@pytest.mark.parametrize("caller_first", [True, False])
async def test_a_rejected_userinfo_reports_its_end_whichever_reset_runs_first(
    state,
    fake_client,
    signing_key,
    stub_call_event_from_computed_var,
    stub_chain_event_out_of_band,
    session_end_reasons,
    caller_first,
):
    """The refresh's reset goes out of band and the caller's does not.

    Either can reach the server first, and the first clears the session, so
    both carry the reason: whichever runs first reports the end, once.
    """
    state._access_token_data = access_token_data(
        "stale-at", expires_in=STALE_EXPIRES_IN
    )
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400, text="invalid_grant"
    )

    assert await state._get_userinfo() is None

    def queued_resets(stub):
        return [
            reset_auth_reason(call.args[1], type(state))
            for call in stub.await_args_list
            if isinstance(call.args[1], EventSpec)
            and call.args[1].handler is type(state).reset_auth
        ]

    assert queued_resets(stub_chain_event_out_of_band) == ["refresh_failed"]
    assert queued_resets(stub_call_event_from_computed_var) == ["refresh_failed"]
    # Run the two queued resets in either order, as the server would.
    for _ in range(2):
        await state.reset_auth(REFRESH_FAILED)

    assert session_end_reasons == ["refresh_failed"]


async def test_reset_auth_still_syncs_cookies_when_the_hook_raises(
    state, signing_key, monkeypatch, caplog
):
    """An app hook that raises is logged, and the browser still drops the cookies."""
    from reflex_auth.cookie import HTTPCookie

    async def _broken_hook(self, reason):  # noqa: RUF029
        msg = "the app's toast broke"
        raise RuntimeError(msg)

    monkeypatch.setattr(UserinfoAuthState, "_on_session_ended", _broken_hook)
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)

    with caplog.at_level(logging.ERROR):
        events = await state.reset_auth(SESSION_ENDED_AT_PROVIDER)

    assert isinstance(events, EventSpec)
    # A fresh script function per call, so compare what it is, not which.
    assert events.handler.fn.__qualname__ == HTTPCookie.sync().handler.fn.__qualname__
    assert state._access_token_metadata is None
    assert any("_on_session_ended" in r.getMessage() for r in caplog.records)


async def test_reset_auth_does_not_tell_a_visitor_who_never_signed_in(
    state, session_end_reasons
):
    """An anonymous page load resets too, and must not report a sign-out."""
    await state.reset_auth(TOKENS_INVALID)

    assert session_end_reasons == []


async def test_reset_auth_without_a_known_reason_does_not_notify(
    state, signing_key, session_end_reasons
):
    """A reset nobody attributes, or one the browser queued with a made-up reason, stays quiet."""
    for reason in (None, cast("Any", "made_up_by_the_browser")):
        state._access_token_data = access_token_data("at-1")
        state._id_token = make_id_token(signing_key)
        await state.reset_auth(reason)

    assert session_end_reasons == []


async def test_session_ended_hook_returns_its_events_and_is_not_browser_callable(
    mock_event_context, signing_key
):
    """An app's override can toast or redirect, and the browser cannot invoke it."""
    from reflex.istate.manager.token import BaseStateToken

    root = await mock_event_context.state_manager.get_state(
        BaseStateToken(ident=mock_event_context.token, cls=ToastingAuthState)
    )
    state = root.get_substate([ToastingAuthState.get_name()])
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)

    events = await state.reset_auth(SESSION_ENDED_AT_PROVIDER)

    # One event, the cookie sync, with the hook's toast as its callback: a
    # redirect must not run until the browser has dropped the old cookies.
    assert isinstance(events, EventSpec)
    sync_args = {key._js_expr: str(value) for key, value in events.args}
    assert "signed out in another window" in sync_args["callback"]
    assert "signed out in another window" not in sync_args["javascript_code"]
    assert "_on_session_ended" not in ToastingAuthState.event_handlers
    assert "on_session_ended" not in ToastingAuthState.event_handlers
    # The default hook has nothing to say.
    assert await OIDCAuthState._on_session_ended(state, REFRESH_FAILED) is None


async def test_another_tabs_logout_tells_a_tab_whose_session_the_provider_confirmed(
    state, fake_client, signing_key, session_end_reasons
):
    """After the cookie sync empties the jar, a confirmed session still counts.

    The app resolves its user through ``_get_userinfo``, which is what confirms
    the session; nothing else in this tab has to have recorded a token.
    """
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    fake_client.get_responses[USERINFO_URL] = FakeResponse(json_data={"sub": "user-1"})
    assert await state._get_userinfo() == {"sub": "user-1"}
    assert state._last_access_token_hash is None
    # Another tab logged out, and the sync brought in its empty cookie jar.
    del state._access_token_data
    del state._id_token

    verdict = await state.reconcile_tokens_after_sync()
    assert reset_auth_reason(verdict, type(state)) == "logged_out_in_another_tab"
    await state.reset_auth(LOGGED_OUT_IN_ANOTHER_TAB)

    assert session_end_reasons == ["logged_out_in_another_tab"]


@pytest.mark.usefixtures("stub_has_auth_plugin")
async def test_provider_switch_clears_previous_provider_cookies(
    mock_event_context, bind_plugin
) -> None:
    """Switching providers clears cookies from the provider logged in earlier.

    A user can sign in through provider A, then sign in through provider B. The
    normalized ``AuthUserState`` records B, but A's provider-prefixed cookies can
    still be valid. The successful B login clears A's local cookies immediately,
    so a later logout does not need to scan every configured provider and the next
    protected event cannot resolve A from stale cookies.
    """
    from reflex_auth.user_state import AuthUserState

    from reflex.istate.manager.token import BaseStateToken

    bind_plugin(auth_providers=[OlderSwitchAuthState, LaterSwitchAuthState])
    root = await mock_event_context.state_manager.get_state(
        BaseStateToken(ident=mock_event_context.token, cls=rx.State)
    )
    older_state = await root.get_state(OlderSwitchAuthState)
    later_state = await root.get_state(LaterSwitchAuthState)
    auth_user = await root.get_state(AuthUserState)
    auth_user._set_user({"sub": "older-user"}, OlderSwitchAuthState.__provider__)

    older_state._access_token_data = access_token_data("older-at")
    older_state._id_token = "older-id"
    older_state._refresh_token = "older-rt"
    later_token = AccessTokenMetadata.from_exchange({
        "access_token": "later-at",
        "expires_in": 3600,
    })
    later_userinfo = cast("OIDCUserInfo", {"sub": "later-user"})
    later_state._access_token_data = later_token.to_cookie_value()
    later_state._id_token = "later-id"
    later_state._cached_userinfo = UserinfoCacheEntry(
        userinfo=later_userinfo,
        updated_at=time.time(),
        access_token_hash=later_token.sha256_hash(),
    )

    await later_state._populate_auth_user_state(clear_previous_provider=True)

    assert cast("Any", older_state._access_token_data).max_age == 0
    assert cast("Any", older_state._id_token).max_age == 0
    assert cast("Any", older_state._refresh_token).max_age == 0
    assert cast("Any", later_state._access_token_data).max_age == 604800
    assert auth_user.provider_name == LaterSwitchAuthState.__provider__


async def test_has_any_token_true_for_never_expiring_token(state):
    """A token the provider issued without ``expires_in`` still reads as present.

    Regression: ``from_exchange`` stores ``expires_at = inf`` when the provider
    omits ``expires_in``, but ``has_any_token`` -> ``_update_access_token_cache_expiry``
    fed that straight into ``datetime.fromtimestamp``, which raises OverflowError
    on infinity. Callers that swallow errors (``AuthRouteState._provider_has_token``)
    then saw the token as absent, so ``/logout`` skipped the provider and left its
    cookies intact — the next protected event logged the user right back in.
    """
    state._access_token_data = AccessTokenMetadata.from_exchange({
        "access_token": "never-expires"
    }).to_cookie_value()

    assert await state.has_any_token is True


async def test_get_userinfo_resets_auth_when_invalid_tokens_and_no_refresh_token(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """Invalid tokens without a refresh token should reset immediately."""
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key, iss="https://wrong-issuer.example.com")

    result = await state._get_userinfo()

    assert result is None
    stub_call_event_from_computed_var.assert_awaited_once()
    # No refresh attempt because there is no refresh token.
    assert fake_client.post_calls == []


async def test_get_userinfo_refreshes_then_returns_userinfo(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """Invalid tokens with a refresh token should refresh and then return userinfo."""
    state._access_token_data = access_token_data("expired-at", expires_in=-10)
    state._id_token = make_id_token(signing_key, exp_offset=-10)
    state._refresh_token = "refresh-1"
    new_id_token = make_id_token(signing_key, sub="refreshed-user")
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": new_id_token,
            "refresh_token": "refresh-2",
            "token_type": "Bearer",
            "expires_in": 3600,
            "scope": "openid email profile",
        }
    )
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        json_data={"sub": "refreshed-user"}
    )

    result = await state._get_userinfo()

    assert result == {"sub": "refreshed-user"}
    # Refresh happened.
    assert any(call["url"] == TOKEN_URL for call in fake_client.post_calls)
    refresh_call = next(
        call for call in fake_client.post_calls if call["url"] == TOKEN_URL
    )
    assert refresh_call["data"]["grant_type"] == "refresh_token"
    assert refresh_call["data"]["refresh_token"] == "refresh-1"
    # New tokens were stored.
    assert state._refresh_token == "refresh-2"
    # reset_auth should not have been called because refresh succeeded.
    stub_call_event_from_computed_var.assert_not_called()
    # Userinfo call used the new access token.
    userinfo_call = next(
        call for call in fake_client.get_calls if call["url"] == USERINFO_URL
    )
    assert userinfo_call["headers"] == {"Authorization": "Bearer new-at"}


async def test_get_userinfo_resets_auth_when_refresh_http_request_fails(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """If the refresh endpoint returns an HTTP error, reset_auth should be called."""
    state._access_token_data = access_token_data("expired-at", expires_in=-10)
    state._id_token = make_id_token(signing_key, exp_offset=-10)
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400, text='{"error":"invalid_grant"}'
    )

    result = await state._get_userinfo()

    assert result is None
    assert any(call["url"] == TOKEN_URL for call in fake_client.post_calls)
    stub_call_event_from_computed_var.assert_awaited()
    # No userinfo call should have been issued.
    assert all(call["url"] != USERINFO_URL for call in fake_client.get_calls)


async def test_get_userinfo_refreshes_without_existing_access_token(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """A refresh token alone (no access token cookie) should still trigger refresh."""
    state._refresh_token = "refresh-1"
    new_id_token = make_id_token(signing_key, sub="no-at-user")
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "fresh-at",
            "id_token": new_id_token,
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        json_data={"sub": "no-at-user"}
    )

    result = await state._get_userinfo()

    assert result == {"sub": "no-at-user"}
    assert any(call["url"] == TOKEN_URL for call in fake_client.post_calls)
    stub_call_event_from_computed_var.assert_not_called()


async def test_get_userinfo_resets_auth_when_refresh_succeeds_but_tokens_still_invalid(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """Refresh succeeds but returns tokens that still fail validation."""
    state._access_token_data = access_token_data("expired-at", expires_in=-10)
    state._id_token = make_id_token(signing_key, exp_offset=-10)
    state._refresh_token = "refresh-1"
    # New id_token has wrong issuer so re-validation will fail.
    bad_id_token = make_id_token(signing_key, iss="https://other-issuer.example.com")
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": bad_id_token,
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )

    result = await state._get_userinfo()

    assert result is None
    stub_call_event_from_computed_var.assert_awaited()
    assert all(call["url"] != USERINFO_URL for call in fake_client.get_calls)


async def test_get_userinfo_retries_after_userinfo_fetch_fails_with_refresh_token(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """If the userinfo endpoint rejects the access token, refresh and retry."""
    state._access_token_data = access_token_data(
        "stale-at", expires_in=STALE_EXPIRES_IN
    )
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    new_id_token = make_id_token(signing_key, sub="retried-user")
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "fresh-at",
            "id_token": new_id_token,
            "refresh_token": "refresh-2",
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )
    # First call returns 401, second call succeeds. Track call count to
    # return a different response each time.
    call_count = {"n": 0}

    def userinfo_response_for_call():
        call_count["n"] += 1
        if call_count["n"] == 1:
            return FakeResponse(status=401, text="invalid_token")
        return FakeResponse(json_data={"sub": "retried-user"})

    original_get = fake_client.get

    def dynamic_get(url, *, headers=None):
        if url == USERINFO_URL:
            return FakeResponseContext(userinfo_response_for_call())
        return original_get(url, headers=headers)

    fake_client.get = dynamic_get

    result = await state._get_userinfo()

    assert result == {"sub": "retried-user"}
    assert call_count["n"] == 2
    # Refresh was performed exactly once.
    assert sum(1 for c in fake_client.post_calls if c["url"] == TOKEN_URL) == 1
    # New tokens are persisted.
    assert state._refresh_token == "refresh-2"
    stub_call_event_from_computed_var.assert_not_called()


async def test_get_userinfo_does_not_retry_userinfo_fetch_without_refresh_token(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """A userinfo fetch failure without a refresh token should not be retried."""
    state._access_token_data = access_token_data(
        "stale-at", expires_in=STALE_EXPIRES_IN
    )
    state._id_token = make_id_token(signing_key)
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )

    result = await state._get_userinfo()

    assert result is None
    # Exactly one userinfo call, no refresh attempt.
    assert sum(1 for c in fake_client.get_calls if c["url"] == USERINFO_URL) == 1
    assert fake_client.post_calls == []
    # A refused token with nothing to renew it is the session's end, not an error.
    _, queued = stub_call_event_from_computed_var.call_args.args
    assert reset_auth_reason(queued, type(state)) == REFRESH_FAILED
    assert not state._last_error_message


async def test_get_userinfo_returns_none_when_userinfo_retry_also_fails(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """If the retried userinfo fetch also fails, the error context returns None."""
    state._access_token_data = access_token_data(
        "stale-at", expires_in=STALE_EXPIRES_IN
    )
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    new_id_token = make_id_token(signing_key, sub="user-1")
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "fresh-at",
            "id_token": new_id_token,
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )
    # Userinfo keeps returning 401 even after refresh.
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )

    result = await state._get_userinfo()

    assert result is None
    # Two userinfo attempts, one refresh.
    assert sum(1 for c in fake_client.get_calls if c["url"] == USERINFO_URL) == 2
    assert sum(1 for c in fake_client.post_calls if c["url"] == TOKEN_URL) == 1
    # The refreshed tokens are refused too, so the session ends.
    _, queued = stub_call_event_from_computed_var.call_args.args
    assert reset_auth_reason(queued, type(state)) == REFRESH_FAILED


async def test_get_userinfo_returns_none_when_userinfo_fails_and_refresh_invalidates_tokens(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """Userinfo fetch fails; refresh succeeds but new tokens fail validation."""
    state._access_token_data = access_token_data(
        "stale-at", expires_in=STALE_EXPIRES_IN
    )
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    bad_id_token = make_id_token(signing_key, iss="https://other-issuer.example.com")
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": bad_id_token,
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )

    result = await state._get_userinfo()

    assert result is None
    # Only the initial userinfo attempt is made; retry is skipped because
    # validation fails after refresh.
    assert sum(1 for c in fake_client.get_calls if c["url"] == USERINFO_URL) == 1
    assert sum(1 for c in fake_client.post_calls if c["url"] == TOKEN_URL) == 1
    # reset_auth is triggered now that tokens are no longer valid.
    stub_call_event_from_computed_var.assert_awaited()


async def test_get_userinfo_resets_auth_when_userinfo_rejected_and_refresh_rejected(
    state,
    fake_client,
    signing_key,
    stub_call_event_from_computed_var,
    stub_chain_event_out_of_band,
):
    """A userinfo rejection the refresh endpoint also rejects still logs the user out.

    The access token is near its expiry, so the refresh is attempted, and the
    ID token is signed and unexpired, so the local validity check passes on
    the tokens the provider has just refused.

    Both halves of the reset used to be skipped. The refresh's error context
    re-raises rather than swallows when it runs nested inside the "Fetching
    userinfo" context, which carried past its own reset, and the caller then
    re-asked ``_validate_tokens``. Nothing reset, so the dead cookies survived
    and the whole failure repeated on every userinfo interval instead of
    ending in a logout.
    """
    state._access_token_data = access_token_data(
        "stale-at", expires_in=STALE_EXPIRES_IN
    )
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400, text="invalid_grant"
    )

    result = await state._get_userinfo()

    assert result is None
    # One refresh attempt, and no retried userinfo fetch behind it: a refresh
    # the provider rejected cannot heal a rejection the provider issued.
    assert sum(1 for c in fake_client.post_calls if c["url"] == TOKEN_URL) == 1
    assert sum(1 for c in fake_client.get_calls if c["url"] == USERINFO_URL) == 1
    # Both resets fire: the refresh's own, and the expiry the caller detects.
    stub_chain_event_out_of_band.assert_awaited()
    stub_call_event_from_computed_var.assert_awaited()


@pytest.mark.usefixtures("revocation_ends_session")
@pytest.mark.parametrize("refresh_token", ["refresh-1", ""])
async def test_get_userinfo_ends_a_session_ended_at_the_provider_without_refreshing(
    state,
    fake_client,
    signing_key,
    stub_call_event_from_computed_var,
    caplog,
    refresh_token,
):
    """A logout in another tab or device ends this session cleanly, with no refresh.

    Descope ends the whole session on logout, so another live session's tokens
    are still signed and unexpired: the local check passes and the userinfo
    call is refused with 401 ``JWT Expired due to logout``. The refresh token
    went with the session, so a refresh can only be refused too (Descope
    answers it 400). The session is reset without making that call, and
    nothing is reported as an error: the provider ending a session is not a
    failure of this one.
    """
    state._access_token_data = access_token_data("revoked-at")
    state._id_token = make_id_token(signing_key)
    state._refresh_token = refresh_token
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401,
        text='{"errorCode":"E064001","errorDescription":"JWT Expired due to logout"}',
    )
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400,
        text='{"errorCode":"E064001","errorDescription":"JWT Expired due to logout"}',
    )

    with caplog.at_level(logging.DEBUG):
        result = await state._get_userinfo()

    assert result is None
    assert fake_client.post_calls == []
    assert sum(1 for c in fake_client.get_calls if c["url"] == USERINFO_URL) == 1
    stub_call_event_from_computed_var.assert_awaited_once()
    _, queued = stub_call_event_from_computed_var.call_args.args
    assert reset_auth_reason(queued, type(state)) == "session_ended_at_provider"
    assert not state._last_error_message
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []


@pytest.mark.usefixtures("revocation_ends_session")
async def test_get_userinfo_does_not_ask_again_about_a_token_the_provider_refused(
    state, fake_client, signing_key, stub_call_event_from_computed_var, audit_recorder
):
    """Until the queued reset runs, the refused token is not sent again."""
    events = audit_recorder()
    state._access_token_data = access_token_data("revoked-at")
    state._id_token = make_id_token(signing_key)
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )

    assert await state._get_userinfo() is None
    assert await state._get_userinfo() is None

    assert sum(1 for c in fake_client.get_calls if c["url"] == USERINFO_URL) == 1
    stub_call_event_from_computed_var.assert_awaited_once()
    assert len(_events_for(events, AuditAction.SESSION_EXPIRED)) == 1


@pytest.mark.usefixtures("revocation_ends_session")
async def test_get_userinfo_does_not_blame_a_logout_elsewhere_for_a_new_login(
    state, fake_client, signing_key, stub_call_event_from_computed_var, caplog
):
    """A login refused on its first lookup ends as an error, not as a session ended elsewhere."""
    state._login_unconfirmed = True
    state._access_token_data = access_token_data("fresh-at")
    state._id_token = make_id_token(signing_key)
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="insufficient_scope"
    )

    with caplog.at_level(logging.INFO, logger="reflex_auth.oidc"):
        assert await state._get_userinfo() is None

    _, queued = stub_call_event_from_computed_var.call_args.args
    assert reset_auth_reason(queued, type(state)) is None
    assert state.has_error
    assert any("Fetching userinfo failed" in r.message for r in _errors(caplog))
    assert not [r for r in caplog.records if "ended at the provider" in r.message]


async def test_get_userinfo_refreshes_a_rejected_unexpired_token_by_default(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """A provider may revoke an access token and keep its refresh token alive.

    Unless the provider says revoking a token ends its session, a 401 on an
    unexpired access token is still answered with a refresh, which is what
    keeps the user signed in after an RFC 7009 access-token revocation.
    """
    state._access_token_data = access_token_data("revoked-at")
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "fresh-at",
            "id_token": make_id_token(signing_key),
            "refresh_token": "refresh-2",
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )
    responses = iter([
        FakeResponse(status=401, text="invalid_token"),
        FakeResponse(json_data={"sub": "user-1"}),
    ])
    original_get = fake_client.get

    def get(url, *, headers=None):
        if url == USERINFO_URL:
            return FakeResponseContext(next(responses))
        return original_get(url, headers=headers)

    fake_client.get = get

    assert await state._get_userinfo() == {"sub": "user-1"}
    assert state._refresh_token == "refresh-2"
    stub_call_event_from_computed_var.assert_not_called()


@pytest.mark.usefixtures("revocation_ends_session")
async def test_get_userinfo_refreshes_a_token_issued_without_an_expiry(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """With no ``expires_in`` the token's age is unknown, so a 401 may be its age."""
    state._access_token_data = AccessTokenMetadata.from_exchange({
        "access_token": "ageless-at"
    }).to_cookie_value()
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400, text="invalid_grant"
    )

    assert await state._get_userinfo() is None

    assert sum(1 for c in fake_client.post_calls if c["url"] == TOKEN_URL) == 1


@pytest.mark.usefixtures("revocation_ends_session")
async def test_get_userinfo_refreshes_when_userinfo_fails_for_another_reason(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """Only a 401 reads as a revoked session: a provider outage keeps it alive."""
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "fresh-at",
            "id_token": make_id_token(signing_key),
            "refresh_token": "refresh-2",
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=503, text="unavailable"
    )

    result = await state._get_userinfo()

    assert result is None
    assert sum(1 for c in fake_client.post_calls if c["url"] == TOKEN_URL) == 1
    assert state._refresh_token == "refresh-2"
    stub_call_event_from_computed_var.assert_not_called()


async def test_get_userinfo_invalid_when_only_id_token_present(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """An ID token without an access token should fail validation immediately."""
    state._id_token = make_id_token(signing_key)

    result = await state._get_userinfo()

    assert result is None
    stub_call_event_from_computed_var.assert_awaited_once()
    # No userinfo call, no refresh attempt.
    assert all(call["url"] != USERINFO_URL for call in fake_client.get_calls)
    assert fake_client.post_calls == []


async def test_get_userinfo_invalid_when_only_access_token_present(
    state, fake_client, stub_call_event_from_computed_var
):
    """An access token without an ID token should fail validation immediately."""
    state._access_token_data = access_token_data("at-1")

    result = await state._get_userinfo()

    assert result is None
    stub_call_event_from_computed_var.assert_awaited_once()
    assert all(call["url"] != USERINFO_URL for call in fake_client.get_calls)
    assert fake_client.post_calls == []


async def test_get_userinfo_invalid_when_access_token_data_is_malformed(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    """A malformed access_token_data cookie should be treated as no access token."""
    state._access_token_data = "this is not a valid query string=&&&"
    state._id_token = make_id_token(signing_key)

    result = await state._get_userinfo()

    assert result is None
    stub_call_event_from_computed_var.assert_awaited_once()
    assert all(call["url"] != USERINFO_URL for call in fake_client.get_calls)


async def test_get_userinfo_id_token_signed_by_wrong_key_is_rejected(
    state, fake_client, stub_call_event_from_computed_var
):
    """An ID token signed by a key not present in the JWKS should be rejected."""
    other_key = jwk.RSAKey.generate_key(2048, parameters={"kid": "other-kid"})
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(other_key)

    result = await state._get_userinfo()

    assert result is None
    stub_call_event_from_computed_var.assert_awaited_once()
    assert all(call["url"] != USERINFO_URL for call in fake_client.get_calls)


async def test_get_userinfo_uses_id_token_claims_after_refresh_when_no_userinfo_endpoint(
    state, fake_client, signing_key, metadata, stub_call_event_from_computed_var
):
    """Without a userinfo endpoint, refresh-then-claims should still work."""
    metadata.pop("userinfo_endpoint")
    state._access_token_data = access_token_data("expired-at", expires_in=-10)
    state._id_token = make_id_token(signing_key, exp_offset=-10)
    state._refresh_token = "refresh-1"
    new_id_token = make_id_token(signing_key, sub="claims-after-refresh")
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": new_id_token,
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )

    result = await state._get_userinfo()

    assert result is not None
    assert result["sub"] == "claims-after-refresh"
    stub_call_event_from_computed_var.assert_not_called()


async def test_redirect_to_login_does_not_toast_when_userinfo_fetch_fails(
    state, fake_client, signing_key, stub_call_event_from_computed_var, monkeypatch
):
    """When userinfo cannot be fetched, redirect_to_login should not toast "logged in"."""
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )

    async def _no_popup(self):  # noqa: RUF029
        return False

    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _no_popup)

    result = await state.redirect_to_login()

    # No "You are logged in" toast should appear in the result.
    assert "You are logged in" not in repr(result)
    # The authorization-request branch should still build a redirect to the
    # provider's authorize endpoint — otherwise a silent failure there would
    # let this test pass with result=None.
    assert result is not None
    assert AUTHORIZATION_URL in repr(result)
    # Tokens were present but userinfo failed, so reset_auth must be queued.
    stub_call_event_from_computed_var.assert_awaited()
    reset_targets = [
        call.args[1]
        for call in stub_call_event_from_computed_var.await_args_list
        if len(call.args) >= 2
    ]
    assert [
        reset_auth_reason(target, UserinfoAuthState) for target in reset_targets
    ] == [None], reset_targets


async def test_get_userinfo_refresh_sends_expected_token_request(
    state, fake_client, signing_key
):
    """Verify the refresh token POST contains the expected payload."""
    state._access_token_data = access_token_data("expired-at", expires_in=-10)
    state._id_token = make_id_token(signing_key, exp_offset=-10)
    state._refresh_token = "refresh-original"
    new_id_token = make_id_token(signing_key)
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": new_id_token,
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )
    fake_client.get_responses[USERINFO_URL] = FakeResponse(json_data={"sub": "user-1"})

    await state._get_userinfo()

    refresh_calls = [c for c in fake_client.post_calls if c["url"] == TOKEN_URL]
    assert len(refresh_calls) == 1
    payload = refresh_calls[0]["data"]
    assert payload["grant_type"] == "refresh_token"
    assert payload["refresh_token"] == "refresh-original"
    assert payload["client_id"] == AUDIENCE
    headers = refresh_calls[0]["headers"]
    assert headers["Content-Type"] == "application/x-www-form-urlencoded"


async def test_auth_failure_is_logged_at_error_level(
    state, fake_client, signing_key, stub_call_event_from_computed_var, caplog
):
    """Auth failures reach the backend console even with logging unconfigured.

    Python only auto-emits WARNING+ records when the app never sets up
    logging. Failures that toast the user and can reset the session (rejected
    refresh, userinfo fetch errors) were logged at INFO and left no trace in
    the console.
    """
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    fake_client.get_responses[USERINFO_URL] = FakeResponse(status=500, text="boom")

    with caplog.at_level(logging.ERROR, logger="reflex_auth.oidc"):
        await state._get_userinfo()

    assert any(
        record.levelno == logging.ERROR and "Userinfo request failed" in record.message
        for record in caplog.records
    )


async def test_failed_refresh_logs_idp_error_response(
    state, fake_client, signing_key, caplog
):
    """A rejected refresh logs the IdP's status and body to the backend console.

    A non-OK token response used to fall through ``if is_ok(resp)`` without
    raising, so the error context recorded nothing — the session was reset
    with no trace of why.
    """
    state._access_token_data = access_token_data("expired-at", expires_in=-10)
    state._id_token = make_id_token(signing_key, exp_offset=-10)
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400, text='{"error": "invalid_scope"}'
    )

    with caplog.at_level(logging.ERROR, logger="reflex_auth.oidc"):
        result = await state._refresh_access_token(None)

    assert result == ""
    assert "invalid_scope" in state._last_error_message
    assert any(
        record.levelno == logging.ERROR and "invalid_scope" in record.message
        for record in caplog.records
    )


async def test_refresh_payload_uses_granted_scopes_not_requested(state):
    """The refresh request asks for the *granted* scopes, not the requested ones.

    RFC 6749 §6 forbids a refresh request from asking for scopes beyond those
    originally granted. IdPs consume ``offline_access`` to mint the refresh
    token without echoing it in the granted ``scope``, so re-sending the
    requested scopes (which include ``offline_access``) gets the refresh
    rejected with ``invalid_scope`` — and the failed refresh then resets the
    whole session.
    """
    state._refresh_token = "refresh-1"
    state._requested_scopes = "openid email profile offline_access"
    state._granted_scopes = "openid email profile"

    payload = await state._refresh_access_token_payload()

    assert payload["scope"] == "openid email profile"


async def test_refresh_payload_omits_scope_when_none_granted(state):
    """Without recorded granted scopes, the refresh request sends no ``scope``.

    Omitting the parameter makes the IdP default to the originally granted
    scopes (RFC 6749 §6), which is always valid; sending the requested scopes
    instead risks ``invalid_scope``.
    """
    state._refresh_token = "refresh-1"
    state._granted_scopes = ""

    payload = await state._refresh_access_token_payload()

    assert "scope" not in payload


async def test_get_userinfo_resets_auth_through_state_proxy(
    state, fake_client, stub_call_event_from_computed_var
):
    """Regression test for ENG-9663.

    When the state is reached through a ``StateProxy`` (e.g. from a background
    task), ``type(self)`` is the proxy class, which has no event handlers, so
    ``type(self).reset_auth`` raised ``AttributeError``. The handlers must use
    ``self.__class__`` so the lookup resolves through the proxy to the wrapped
    state's real class. This exercises ``_get_userinfo`` (the path in the
    original traceback) with ``self`` wrapped in such a proxy.
    """
    proxy = _RebindingStateProxy(state)
    # Sanity check that the proxy actually reproduces the failure condition:
    # the bare proxy type has no event handler, but self.__class__ does.
    assert type(proxy) is _RebindingStateProxy
    assert proxy.__class__ is type(state)
    assert not hasattr(type(proxy), "reset_auth")
    assert hasattr(proxy.__class__, "reset_auth")

    # No tokens -> reset_auth must be resolved and chained without raising
    # AttributeError on the proxy type.
    result = await proxy._get_userinfo()

    assert result is None
    stub_call_event_from_computed_var.assert_awaited_once()
    # reset_auth was resolved via self.__class__ to the real state class.
    passed_self, passed_handler = stub_call_event_from_computed_var.call_args.args
    assert passed_self is proxy
    assert reset_auth_reason(passed_handler, type(state)) == "tokens_invalid"


APP_PAGE_URL = "https://app.example.com/dash?tab=1"
APP_INDEX_URL = "https://app.example.com/"
CALLBACK_NONCE = "the-app-state-nonce"


def _set_router_url(state, url: str) -> None:
    """Point the state's router at ``url``.

    ``RouterData`` derives ``router.url`` (and therefore
    ``query_parameters``) from the ``origin`` header, so the callback query
    string has to be part of the URL rather than the ``query`` dict.

    ``router`` is an inherited var; assignment proxies up the (real) parent
    chain to the tree root, which holds it with real dirty tracking. Never
    sever ``parent_state`` with a Mock here: ``get_state`` walks the parent
    chain, and a Mock's ``parent_state`` is a fresh Mock every hop — an
    infinite, allocation-per-step walk.
    """
    from reflex.istate.data import RouterData

    state.router = RouterData.from_router_data({
        "pathname": urlparse(url).path,
        "query": {},
        "token": "tok",
        "sid": "sid",
        "headers": {"origin": url, "host": "app.example.com"},
    })


@pytest.fixture
def routed_state(state):
    """The test state with router data for an authenticated app page."""
    _set_router_url(state, APP_PAGE_URL)
    return state


@pytest.fixture
def callback_state(state):
    """The test state on the callback URL with a matching ``state`` nonce.

    This is the shape ``auth_callback`` requires to do anything at all: a
    ``code``, a ``state``, and a stored nonce that matches it.
    """
    _set_router_url(
        state,
        f"https://app.example.com/callback?code=auth-code-1&state={CALLBACK_NONCE}",
    )
    state.app_state = CALLBACK_NONCE
    return state


@pytest.mark.parametrize(
    "target",
    [
        "https://app.example.com/projects?tab=2",
        "/projects",
        "/projects?tab=2#frag",
    ],
)
def test_safe_redirect_url_keeps_same_origin_targets(routed_state, target):
    """Same-origin absolute URLs and absolute paths are honored verbatim."""
    assert routed_state._safe_redirect_url(target) == target


@pytest.mark.parametrize(
    "target",
    [
        "https://evil.example.net/phish",
        "http://app.example.com/projects",  # scheme downgrade
        "//evil.example.net/phish",
        "/\\evil.example.net/phish",
        "\\/evil.example.net/phish",
        "javascript:alert(1)",
        "relative-no-slash",
        "",
    ],
)
def test_safe_redirect_url_rejects_unsafe_targets(routed_state, target):
    """Cross-origin, scheme-relative, backslash, and scheme tricks fall back to index.

    ``redirect_to_url`` round-trips through client-writable SessionStorage, so a
    tampered value must never produce an off-origin redirect after login.
    """
    assert routed_state._safe_redirect_url(target) == APP_INDEX_URL


@pytest.fixture
def stubbed_callback_exchange(callback_state, fake_client, monkeypatch) -> dict:
    """Stub ``auth_callback``'s validation/token plumbing for redirect tests.

    The token exchange goes through ``fake_client``; the dict returned captures
    the ``redirect_url`` and ``callback`` handed to the cookie sync. Depends on
    ``callback_state`` so the handler sees an actionable callback request.
    """
    captured: dict = {}

    def capture_sync(self, callback=None, redirect_url=None, **kwargs):
        captured["redirect_url"] = redirect_url
        captured["callback"] = callback
        return

    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={"token_type": "Bearer", "access_token": "at-1"}
    )
    monkeypatch.setattr(
        UserinfoAuthState,
        "_validate_auth_callback_request_params",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        UserinfoAuthState,
        "_auth_callback_payload_from_request_params",
        AsyncMock(return_value={}),
    )
    monkeypatch.setattr(
        UserinfoAuthState,
        "_auth_callback_authorization_headers",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(UserinfoAuthState, "_set_tokens", AsyncMock(return_value=None))
    monkeypatch.setattr(UserinfoAuthState, "_cookie_sync_token_update", capture_sync)
    return captured


async def test_auth_callback_validates_redirect_target(
    callback_state, stubbed_callback_exchange
):
    """``auth_callback`` must not honor a tampered (off-origin) ``redirect_to_url``."""
    callback_state.redirect_to_url = "https://evil.example.net/phish"
    await callback_state.auth_callback()

    assert stubbed_callback_exchange["redirect_url"] == APP_INDEX_URL


async def test_auth_callback_signs_the_token_it_obtained(
    callback_state, stubbed_callback_exchange, monkeypatch
):
    """The exchanged access token is signed as the server's own.

    Providers without an ID token accept nothing else, and
    ``current_access_token`` reads nothing else.
    """
    set_tokens = AsyncMock(return_value=None)
    monkeypatch.setattr(UserinfoAuthState, "_set_tokens", set_tokens)

    await callback_state.auth_callback()

    assert set_tokens.await_args is not None
    at_metadata = AccessTokenMetadata.from_cookie_value(
        set_tokens.await_args.kwargs["access_token"]
    )
    assert at_metadata is not None
    assert at_metadata.access_token == "at-1"
    assert at_metadata.signature_verifies(UserinfoAuthState.__provider__)


async def test_auth_callback_in_a_popup_hands_off_instead_of_navigating(
    callback_state, stubbed_callback_exchange, monkeypatch
):
    """A popup posts its tokens to the opener and closes; it never navigates.

    Following ``redirect_to_url`` here renders the app inside the popup, which
    then stays open because nothing else closes it.
    """
    monkeypatch.setattr(
        UserinfoAuthState, "_validate_tokens", AsyncMock(return_value=True)
    )
    callback_state.from_popup = True
    callback_state.redirect_to_url = APP_PAGE_URL

    await callback_state.auth_callback()

    assert stubbed_callback_exchange["redirect_url"] is None
    assert "post_auth_message" in repr(stubbed_callback_exchange["callback"])


async def test_auth_callback_in_a_popup_carries_the_navigation_fallback(
    callback_state, stubbed_callback_exchange, monkeypatch
):
    """The hand-off carries where to go when there is no opener to hand to.

    ``from_popup`` is never cleared, so withholding the redirect on that flag
    alone parks a window that is not a popup: nothing posts, nothing closes.
    """
    monkeypatch.setattr(
        UserinfoAuthState, "_validate_tokens", AsyncMock(return_value=True)
    )
    callback_state.from_popup = True
    callback_state.redirect_to_url = APP_PAGE_URL

    await callback_state.auth_callback()

    assert APP_PAGE_URL in repr(stubbed_callback_exchange["callback"])


async def test_auth_callback_in_a_popup_closes_when_the_tokens_are_rejected(
    callback_state, stubbed_callback_exchange, monkeypatch
):
    """A rejected exchange closes the popup instead of announcing or navigating.

    ``_set_tokens`` has reset the session by then, so posting that to the
    opener logs *it* out over a failure that happened in the popup.
    """
    monkeypatch.setattr(
        UserinfoAuthState, "_validate_tokens", AsyncMock(return_value=False)
    )
    callback_state.from_popup = True
    callback_state.redirect_to_url = APP_PAGE_URL

    await callback_state.auth_callback()

    callback = repr(stubbed_callback_exchange["callback"])
    assert stubbed_callback_exchange["redirect_url"] is None
    assert "post_auth_message" not in callback
    assert "window.close" in callback
    assert APP_PAGE_URL in callback


async def test_auth_callback_outside_a_popup_still_redirects(
    callback_state, stubbed_callback_exchange, monkeypatch
):
    """The ordinary top-level flow is unchanged: no hand-off, follow the target."""
    monkeypatch.setattr(
        UserinfoAuthState, "_validate_tokens", AsyncMock(return_value=True)
    )
    callback_state.redirect_to_url = APP_PAGE_URL

    await callback_state.auth_callback()

    assert stubbed_callback_exchange["redirect_url"] == APP_PAGE_URL
    assert stubbed_callback_exchange["callback"] is None


# Callback outcomes. Production collapsed several unrelated situations into
# "App state mismatch. Possible CSRF attack.": provider error redirects (which
# carry the provider's own ``state``), sessions whose per-tab nonce was gone by
# the time the user came back, and websocket reconnects replaying ``on_load``
# against an already-spent code. Each has to be told apart from a real CSRF.


def _token_posts(fake_client) -> list[dict]:
    """The token-endpoint POSTs recorded by the fake client."""
    return [call for call in fake_client.post_calls if call["url"] == TOKEN_URL]


async def test_auth_callback_reports_idp_error_response(
    callback_state, fake_client, audit_recorder
):
    """An RFC 6749 §4.1.2.1 error redirect surfaces ``error_description``."""
    events = audit_recorder()
    _set_router_url(
        callback_state,
        "https://app.example.com/callback?error=session+expired"
        f"&error_description=stateId+is+not+valid+or+expired&state={CALLBACK_NONCE}",
    )

    await callback_state.auth_callback()

    assert callback_state.user_error_message == "stateId is not valid or expired"
    assert not _token_posts(fake_client)
    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "idp_error"


async def test_auth_callback_idp_error_with_mismatched_state_is_not_csrf(
    callback_state, fake_client, audit_recorder, caplog
):
    """An error redirect echoing the provider's own ``state`` is not a CSRF attack.

    Descope answers an expired authorization session with
    ``?error=…&state=<its own 66-char id>``, which can never match the 86-char
    nonce we issued. There is no code to exchange, so the mismatch is a detail
    about the error -- not a reason to accuse the request.
    """
    events = audit_recorder()
    callback_state.app_state = secrets.token_urlsafe(64)  # 86 chars, as in production
    _set_router_url(
        callback_state,
        "https://app.example.com/callback?error=session+expired"
        "&error_description=stateId+is+not+valid+or+expired"
        f"&state={secrets.token_urlsafe(48)[:66]}",
    )

    with caplog.at_level(logging.DEBUG, logger="reflex_auth.oidc"):
        await callback_state.auth_callback()

    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "idp_error"
    assert not _token_posts(fake_client)
    assert "Possible CSRF" not in caplog.text
    assert any(
        record.levelno == logging.DEBUG and "not treated as CSRF" in record.message
        for record in caplog.records
    )


async def test_auth_callback_without_state_is_not_an_auth_callback(
    callback_state, fake_client, audit_recorder
):
    """A request carrying no ``state`` is ignored rather than reported."""
    events = audit_recorder()
    _set_router_url(callback_state, APP_PAGE_URL)

    await callback_state.auth_callback()

    assert not events
    assert not callback_state.user_error_message
    assert not _token_posts(fake_client)


async def test_auth_callback_reports_lost_session_and_restarts(
    callback_state, fake_client, audit_recorder
):
    """An empty stored nonce is a lost session, not a suspected CSRF attack."""
    events = audit_recorder()
    callback_state.app_state = ""  # never stored, or dropped by the browser

    result = await callback_state.auth_callback()

    assert "session was lost" in callback_state.user_error_message
    assert not _token_posts(fake_client)
    # The flow restarts itself rather than dead-ending on the toast.
    assert "redirect_to_login" in repr(result)
    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "auth_session_lost"


async def test_auth_callback_restarts_lost_session_only_once(callback_state):
    """A second lost session in a row stops retrying and just tells the user.

    The nonce lives in per-tab session storage; if it did not survive the first
    round trip it probably will not survive the second either, and bouncing the
    user back to the provider forever is worse than an error message.
    """
    callback_state.app_state = ""

    first = await callback_state.auth_callback()
    second = await callback_state.auth_callback()

    assert "redirect_to_login" in repr(first)
    assert "redirect_to_login" not in repr(second)
    assert "session was lost" in callback_state.user_error_message


async def test_new_login_flow_gets_its_own_restart(callback_state, fake_client):
    """A login the user asks for gets its own retry, however recent the last one.

    The guard is per-flow, not per-session: one flow losing its nonce must not
    spend the automatic recovery for every flow after it.
    """
    # Flow 1: lost, auto-restarted, lost again -> its retry is spent.
    callback_state.app_state = ""
    assert "redirect_to_login" in repr(await callback_state.auth_callback())
    await callback_state._redirect_to_login_payload()  # the auto-restart
    callback_state.app_state = ""
    assert "redirect_to_login" not in repr(await callback_state.auth_callback())

    # Flow 2: the user clicks sign in again.
    await callback_state._redirect_to_login_payload()
    callback_state.app_state = ""

    assert "redirect_to_login" in repr(await callback_state.auth_callback())


async def test_auto_restart_does_not_re_arm_the_guard(callback_state, fake_client):
    """The restart's own flow must not clear the guard, or the loop returns."""
    callback_state.app_state = ""
    assert "redirect_to_login" in repr(await callback_state.auth_callback())

    # Stand in for the redirect the callback just returned actually running.
    await callback_state._redirect_to_login_payload()
    callback_state.app_state = ""

    assert "redirect_to_login" not in repr(await callback_state.auth_callback())


def _route_callback(state, nonce: str) -> None:
    """Put ``state`` on the provider's real callback route, carrying ``nonce``."""
    path = urlparse(state._redirect_uri()).path
    _set_router_url(
        state, f"https://app.example.com{path}?code=auth-code-1&state={nonce}"
    )


async def test_a_second_login_start_reuses_the_pending_pair(
    callback_state, fake_client
):
    """A double click on sign in must not strand the flow the browser follows.

    Each start used to mint a fresh pair over the last, so the browser left with
    the first while the tab kept the second, and the callback failed the
    ``state`` check. Sharing the pair, either flow's callback matches.
    """
    first = await callback_state._redirect_to_login_payload()
    second = await callback_state._redirect_to_login_payload()

    assert second["state"] == first["state"]
    assert second["code_challenge"] == first["code_challenge"]
    assert await callback_state._validate_auth_callback_request_params({
        "state": first["state"]
    })


async def test_a_consumed_pair_is_not_reused(callback_state, fake_client):
    """Its code was exchanged, so the next login is a new flow."""
    first = await callback_state._redirect_to_login_payload()
    callback_state._consumed_app_state = first["state"]

    second = await callback_state._redirect_to_login_payload()

    assert second["state"] != first["state"]


async def test_a_stale_pair_is_not_reused(callback_state, fake_client):
    first = await callback_state._redirect_to_login_payload()
    callback_state._app_state_issued_at -= _PENDING_LOGIN_REUSE_SECONDS + 1

    second = await callback_state._redirect_to_login_payload()

    assert second["state"] != first["state"]


async def test_a_pair_from_a_clock_slightly_ahead_is_still_reused(
    callback_state, fake_client
):
    """The last start may have run on a process whose clock leads this one."""
    first = await callback_state._redirect_to_login_payload()
    callback_state._app_state_issued_at += 30

    second = await callback_state._redirect_to_login_payload()

    assert second["state"] == first["state"]


async def test_a_pair_this_backend_never_sent_is_not_reused(
    callback_state, fake_client
):
    """A re-minted client token lands on fresh backend vars beside old storage.

    The stored pair came from the browser, and this state has no record of a
    login started with it, so it mints rather than vouching for it.
    """
    first = await callback_state._redirect_to_login_payload()
    callback_state._app_state_issued_at = 0.0

    second = await callback_state._redirect_to_login_payload()

    assert second["state"] != first["state"]


RELAY_URI = "https://relay.example.com/oidc/relay/app-1/callback"


def _relayed_callback(app_state: str) -> str:
    """The callback a relayed ``state`` names ahead of its first ``.``."""
    prefix, _, nonce = app_state.partition(".")
    assert nonce
    return base64.urlsafe_b64decode(prefix + "=" * (-len(prefix) % 4)).decode()


async def test_without_a_configured_redirect_uri_the_login_returns_to_this_app(
    routed_state, fake_client
):
    login = await routed_state._redirect_to_login_payload()

    assert login["redirect_uri"] == routed_state._own_callback_uri()
    assert urlparse(login["redirect_uri"]).netloc == "app.example.com"
    assert "." not in login["state"]


async def test_a_configured_redirect_uri_relays_the_login_back_to_this_app(
    routed_state, fake_client, monkeypatch
):
    """Every copy of an app registers one address; ``state`` names this copy."""
    monkeypatch.setenv("OIDC_REDIRECT_URI", RELAY_URI)

    login = await routed_state._redirect_to_login_payload()
    exchange = await routed_state._auth_callback_payload_from_request_params({
        "code": "auth-code-1"
    })

    assert login["redirect_uri"] == RELAY_URI
    assert exchange["redirect_uri"] == RELAY_URI
    own = routed_state._own_callback_uri()
    assert _relayed_callback(login["state"]) == own
    assert urlparse(own).query == ""
    assert routed_state.app_state == login["state"]


async def test_a_pending_login_is_not_reused_across_a_relay_setting_change(
    routed_state, fake_client, monkeypatch
):
    before = await routed_state._redirect_to_login_payload()
    monkeypatch.setenv("OIDC_REDIRECT_URI", RELAY_URI)

    relayed = await routed_state._redirect_to_login_payload()
    monkeypatch.delenv("OIDC_REDIRECT_URI")
    direct = await routed_state._redirect_to_login_payload()

    assert _relayed_callback(relayed["state"]) == routed_state._own_callback_uri()
    assert relayed["code_challenge"] != before["code_challenge"]
    assert "." not in direct["state"]
    assert direct["state"] not in (before["state"], relayed["state"])


def test_a_provider_s_own_redirect_uri_wins_over_the_shared_one(
    routed_state, monkeypatch
):
    own_key, shared_key = routed_state._env_keys("redirect_uri")
    monkeypatch.setenv(shared_key, "https://shared.example.com/callback")
    monkeypatch.setenv(own_key, RELAY_URI)

    assert routed_state._redirect_uri() == RELAY_URI


def test_a_relayed_login_never_returns_to_its_own_callback(
    state, fake_client, monkeypatch
):
    """The callback page is still this app's, whatever the provider returns to."""
    monkeypatch.setenv("OIDC_REDIRECT_URI", RELAY_URI)
    _set_router_url(state, APP_PAGE_URL)
    callback = urlparse(state._own_callback_uri()).path
    _set_router_url(state, f"https://app.example.com{callback}?code=c&state=s")

    assert state._post_login_redirect_target() == state._index_uri()


async def test_the_logout_request_does_not_replace_the_pending_login(
    callback_state, fake_client
):
    """Nothing checks the logout ``state``, so it has no business in storage."""
    login = await callback_state._redirect_to_login_payload()

    logout = await callback_state._redirect_to_logout_payload()

    assert logout["state"] != login["state"]
    assert callback_state.app_state == login["state"]


async def test_signing_out_ends_the_pending_login(state, fake_client, monkeypatch):
    """The next login after a sign-out is a new flow, not the one before it."""
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _yes_popup)
    state.app_state = secrets.token_urlsafe(64)
    state.code_verifier = secrets.token_urlsafe(64)

    [ev async for ev in state.redirect_to_logout()]

    assert state.app_state == ""
    assert state.code_verifier == ""


async def test_a_mismatch_restarts_once_with_the_stored_pair(
    callback_state, fake_client
):
    """A stale callback sends the user round again instead of dead-ending them.

    The restart carries the pair the tab still holds, which the mismatch never
    consumed, so the flow it starts matches when it comes back.
    """
    pending = await callback_state._redirect_to_login_payload()
    _route_callback(callback_state, secrets.token_urlsafe(64))

    assert "redirect_to_login" in repr(await callback_state.auth_callback())
    restarted = await callback_state._redirect_to_login_payload()
    assert restarted["state"] == pending["state"]

    # The restart's own flow mismatching too is not transient: stop and say so.
    _route_callback(callback_state, secrets.token_urlsafe(64))
    assert "redirect_to_login" not in repr(await callback_state.auth_callback())
    assert callback_state.user_error_message


async def test_a_mismatch_restart_returns_to_the_page_the_login_started_from(
    state, fake_client, monkeypatch
):
    """The restart runs on the rejected callback, which must not become the target.

    Sent back there after the retry succeeds, the browser lands on a callback
    the replay check ignores, and the user sits signed in on the loading page.
    """
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _no_popup)
    _set_router_url(state, APP_PAGE_URL)
    await state.redirect_to_login()
    pending = state.app_state

    _route_callback(state, secrets.token_urlsafe(64))
    assert "redirect_to_login" in repr(await state.auth_callback())
    await state.redirect_to_login()  # the restart, still on the rejected callback

    captured: dict = {}

    def capture_sync(self, callback=None, redirect_url=None, **kwargs):
        captured["redirect_url"] = redirect_url

    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={"token_type": "Bearer", "access_token": "at-1"}
    )
    monkeypatch.setattr(UserinfoAuthState, "_set_tokens", AsyncMock(return_value=None))
    monkeypatch.setattr(UserinfoAuthState, "_cookie_sync_token_update", capture_sync)
    _route_callback(state, pending)
    await state.auth_callback()

    assert captured["redirect_url"] == APP_PAGE_URL


async def test_a_lost_session_restart_does_not_return_to_the_callback(
    callback_state, fake_client, monkeypatch
):
    """The destination was lost with the nonce, so the index is all that is left."""
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _no_popup)
    _route_callback(callback_state, CALLBACK_NONCE)
    callback_state.app_state = ""
    callback_state.redirect_to_url = ""

    assert "redirect_to_login" in repr(await callback_state.auth_callback())
    await callback_state.redirect_to_login()

    assert callback_state.redirect_to_url == APP_INDEX_URL


async def test_a_lost_session_restart_lands_on_the_app_s_fallback(
    callback_state, fake_client, monkeypatch
):
    """An app that finishes sign-ins on a page of its own still gets them.

    The app names that page in ``redirect_to_url``, which a callback arriving in
    a tab without its SessionStorage cannot see. Sent to the index instead, an
    app that creates the account on that page never creates it.
    """
    finish = "https://app.example.com/finish-sign-in/"
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _no_popup)
    monkeypatch.setattr(
        UserinfoAuthState, "_post_login_fallback_uri", lambda self: finish
    )
    _route_callback(callback_state, CALLBACK_NONCE)
    callback_state.app_state = ""
    callback_state.redirect_to_url = ""

    assert "redirect_to_login" in repr(await callback_state.auth_callback())
    await callback_state.redirect_to_login()
    retried = callback_state.app_state

    captured: dict = {}

    def capture_sync(self, callback=None, redirect_url=None, **kwargs):
        captured["redirect_url"] = redirect_url

    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={"token_type": "Bearer", "access_token": "at-1"}
    )
    monkeypatch.setattr(UserinfoAuthState, "_set_tokens", AsyncMock(return_value=None))
    monkeypatch.setattr(UserinfoAuthState, "_cookie_sync_token_update", capture_sync)
    _route_callback(callback_state, retried)
    await callback_state.auth_callback()

    assert captured["redirect_url"] == finish


async def test_a_recovered_sign_in_names_the_failure_it_recovered_from(
    state, fake_client, monkeypatch, caplog
):
    """The mismatch alert and the sign-in that fixed it can be read together.

    Each callback logs under a fresh txid, and nothing about the user is known
    when the mismatch is logged, so the success has to point back at it.
    """
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _no_popup)
    _set_router_url(state, APP_PAGE_URL)
    await state.redirect_to_login()
    pending = state.app_state
    _route_callback(state, secrets.token_urlsafe(64))
    await state.auth_callback()
    failure_txid = state._last_error_txid
    await state.redirect_to_login()  # the restart

    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={"token_type": "Bearer", "access_token": "at-1"}
    )
    monkeypatch.setattr(UserinfoAuthState, "_set_tokens", AsyncMock(return_value=None))
    monkeypatch.setattr(
        UserinfoAuthState, "_validate_tokens", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(
        UserinfoAuthState, "_cookie_sync_token_update", Mock(return_value=None)
    )
    _route_callback(state, pending)
    with caplog.at_level(logging.INFO, logger="reflex_auth.oidc"):
        await state.auth_callback()

    (success,) = [r for r in caplog.records if "Auth callback succeeded" in r.message]
    assert f"after the failure logged as txid={failure_txid}." in success.message
    assert f"[txid={failure_txid}]" not in success.message


async def test_an_ordinary_sign_in_names_no_recovery(
    callback_state, stubbed_callback_exchange, monkeypatch, caplog
):
    monkeypatch.setattr(
        UserinfoAuthState, "_validate_tokens", AsyncMock(return_value=True)
    )

    with caplog.at_level(logging.INFO, logger="reflex_auth.oidc"):
        await callback_state.auth_callback()

    (success,) = [r for r in caplog.records if "Auth callback succeeded" in r.message]
    assert "Recovered" not in success.message


async def test_a_login_the_user_starts_drops_the_recovery_marker(
    callback_state, fake_client
):
    """Only the restart's own flow may claim the failure it restarted after."""
    callback_state._auth_restarted_after_txid = "earlier-failure"
    callback_state._auth_restart_pending = True
    await callback_state._redirect_to_login_payload()  # the restart itself
    assert callback_state._auth_restarted_after_txid == "earlier-failure"

    await callback_state._redirect_to_login_payload()  # the user signs in again

    assert callback_state._auth_restarted_after_txid == ""


async def test_state_mismatch_log_omits_the_state_values(callback_state, caplog):
    """The mismatch diagnostic may carry lengths and digests, never the nonces."""
    stored = secrets.token_urlsafe(64)
    callback_state.app_state = stored

    with caplog.at_level(logging.DEBUG, logger="reflex_auth.oidc"):
        await callback_state.auth_callback()

    assert "App state mismatch" in caplog.text
    assert stored not in caplog.text
    assert CALLBACK_NONCE not in caplog.text
    assert f"len={len(stored)}" in caplog.text


async def test_auth_callback_mismatch_replay_is_reported_once(
    callback_state, fake_client, audit_recorder
):
    """Replaying a mismatched callback is ignored rather than re-reported.

    The request's ``state`` is frozen in the URL while the stored nonce only
    moves further away, so without this a tab left on a stale callback raises
    on every websocket reconnect -- for as long as it stays open, each one at
    ERROR and audited as a suspected CSRF attack.
    """
    events = audit_recorder()
    callback_state.app_state = secrets.token_urlsafe(64)

    await callback_state.auth_callback()
    await callback_state.auth_callback()
    await callback_state.auth_callback()

    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "csrf_state_mismatch"
    assert not _token_posts(fake_client)


async def test_auth_callback_mismatch_is_reported_again_for_a_new_stored_nonce(
    callback_state, audit_recorder
):
    """A different stored nonce is a new question, not the rejection already made.

    The guard is keyed to the pair, because the stored value is the half that
    can still change -- a late session-storage hydrate, or the user starting
    another login. Keying on the request's ``state`` alone would silence every
    later mismatch for that URL, including one worth reporting.
    """
    events = audit_recorder()

    callback_state.app_state = secrets.token_urlsafe(64)
    await callback_state.auth_callback()
    await callback_state.auth_callback()  # suppressed
    callback_state.app_state = secrets.token_urlsafe(64)  # a fresh login flow
    await callback_state.auth_callback()

    assert len(_events_for(events, AuditAction.LOGIN_COMPLETED)) == 2


async def test_mismatch_does_not_suppress_the_nonce_arriving_late(callback_state):
    """A rejection must not outlive the stored nonce it was judged against.

    ``auth_callback`` is an ``on_load`` that reflex replays on reconnect, and it
    can run before session storage has re-hydrated -- so the stored nonce can
    still turn into the one the URL carries. Keyed on the request's ``state``
    alone, the rejection would refuse the login that was about to succeed.
    """
    callback_state.app_state = secrets.token_urlsafe(64)  # stale, mismatching
    await callback_state.auth_callback()

    # Session storage arrives late, carrying the nonce this callback matches.
    callback_state.app_state = CALLBACK_NONCE

    assert not callback_state._is_rejected_callback_replay(
        callback_state.router.url.query_parameters
    )


async def test_mismatch_replay_stays_suppressed_across_a_new_client_token(
    callback_state, audit_recorder
):
    """The guard has to outlive the client token, because the loop does.

    The token survives an ordinary reconnect, but the server re-mints it
    whenever a reconnect looks like a duplicate tab, and every one of those
    lands on a fresh state with the backend vars at their defaults while the
    browser still holds ``app_state`` and the URL still holds its ``state``.
    Held in a backend var the guard would reset with them and the same tab
    would report the same mismatch again -- which is the shape of the
    production trace: one frozen request ``state``, 29 events, 14 tokens.
    """
    events = audit_recorder()
    callback_state.app_state = secrets.token_urlsafe(64)
    await callback_state.auth_callback()

    # The server re-mints the token: every backend var is back to its default,
    # while session storage (app_state, and the guard) came from the browser.
    # Reset them all rather than by name, so moving the guard into one fails.
    state_cls = type(callback_state)
    for name in get_backend_var_names(state_cls):
        setattr(callback_state, name, _field_default(state_cls.get_fields()[name]))

    await callback_state.auth_callback()

    assert len(_events_for(events, AuditAction.LOGIN_COMPLETED)) == 1


async def test_mismatch_replay_keeps_the_error_message(callback_state):
    """The suppressed replay must leave the reason the first report set.

    ``auth_callback``'s error context clears the last error on entry, so a
    replay that returns from inside it would blank the page's explanation and
    put nothing back -- the user is stuck on a callback that has stopped saying
    why it is not signing them in.
    """
    callback_state.app_state = secrets.token_urlsafe(64)
    await callback_state.auth_callback()
    reported = callback_state.user_error_message
    assert reported

    await callback_state.auth_callback()

    assert callback_state.user_error_message == reported


async def test_auth_callback_without_code_is_ignored(
    callback_state, fake_client, audit_recorder
):
    """A matching ``state`` with no ``code`` has nothing to exchange."""
    events = audit_recorder()
    _set_router_url(
        callback_state,
        f"https://app.example.com/callback?state={CALLBACK_NONCE}",
    )

    await callback_state.auth_callback()

    assert not events
    assert not callback_state.user_error_message
    assert not _token_posts(fake_client)


async def test_auth_callback_replay_does_not_exchange_twice(
    callback_state, stubbed_callback_exchange, fake_client, audit_recorder, monkeypatch
):
    """Replaying the callback must not re-exchange an already-spent code.

    Reflex re-sends ``initialEvents`` on websocket reconnect, which re-runs the
    page's ``on_load`` -- so ``auth_callback`` fires again with the same query
    string and no page load at all.
    """
    events = audit_recorder()
    monkeypatch.setattr(
        UserinfoAuthState, "_validate_tokens", AsyncMock(return_value=True)
    )

    await callback_state.auth_callback()
    await callback_state.auth_callback()

    assert len(_token_posts(fake_client)) == 1
    ((_action, outcome, _context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.SUCCESS


async def test_auth_callback_replay_after_failed_exchange_is_ignored(
    callback_state, stubbed_callback_exchange, fake_client, audit_recorder
):
    """A code is spent even when the exchange fails; the retry stays silent.

    Without this the reconnect turns one rejected exchange into a second,
    identical error toast the user cannot act on.
    """
    events = audit_recorder()
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400, text='{"error":"invalid_grant"}'
    )

    await callback_state.auth_callback()
    await callback_state.auth_callback()

    assert len(_token_posts(fake_client)) == 1
    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "token_exchange_failed"


# Attribution for forced logouts: the silent ``return ""`` branches and the
# anonymous-visitor path both produced warnings no operator could act on.


async def test_missing_refresh_token_is_logged_when_tokens_are_present(
    state, fake_client, signing_key, caplog
):
    """A logged-in session that cannot refresh says so instead of returning silently."""
    state._access_token_data = access_token_data("expired-at", expires_in=-10)
    state._id_token = make_id_token(signing_key, exp_offset=-10)

    with caplog.at_level(logging.DEBUG, logger="reflex_auth.oidc"):
        assert await state._try_refresh_access_token() == ""

    assert any(
        record.levelno == logging.WARNING
        and "no refresh token is stored" in record.message
        and "refresh_token=False" in record.message
        for record in caplog.records
    )


async def test_missing_refresh_token_is_debug_for_anonymous_visitors(
    state, fake_client, caplog
):
    """A visitor with no tokens at all was never logged in; nothing to warn about."""
    with caplog.at_level(logging.DEBUG, logger="reflex_auth.oidc"):
        assert await state._refresh_access_token(None) == ""

    records = [r for r in caplog.records if "no refresh token is stored" in r.message]
    assert records
    assert all(record.levelno == logging.DEBUG for record in records)


async def test_get_userinfo_does_not_warn_for_anonymous_visitors(
    state, fake_client, caplog, stub_call_event_from_computed_var
):
    """Anonymous page loads must not log a forced logout.

    ``resetting auth (user will be logged out)`` fired for every visitor with no
    tokens, which buried the token failures that actually needed attention.
    """
    with caplog.at_level(logging.DEBUG, logger="reflex_auth.oidc"):
        assert await state._get_userinfo() is None

    resets = [r for r in caplog.records if "resetting auth" in r.message]
    assert resets
    assert all(record.levelno == logging.DEBUG for record in resets)


async def test_get_userinfo_warns_when_real_tokens_fail(
    state, fake_client, signing_key, caplog, stub_call_event_from_computed_var
):
    """A session that held tokens and lost them is still a warning."""
    state._access_token_data = access_token_data("expired-at", expires_in=-10)
    state._id_token = make_id_token(signing_key, exp_offset=-10)

    with caplog.at_level(logging.DEBUG, logger="reflex_auth.oidc"):
        assert await state._get_userinfo() is None

    assert any(
        record.levelno == logging.WARNING and "resetting auth" in record.message
        for record in caplog.records
    )


# at_hash validation: when the ID token includes at_hash and _expected_at_hash is set,
# _validate_tokens must enforce the match.


async def test_validate_tokens_accepts_matching_at_hash(
    state, fake_client, signing_key
):
    """Tokens whose at_hash matches the expected value must pass validation."""
    raw_at = "the-access-token"
    expected = compute_at_hash(raw_at, "RS256")
    state._access_token_data = access_token_data(raw_at)
    state._id_token = make_id_token(signing_key, at_hash=expected)
    state._expected_at_hash = expected

    assert await state._validate_tokens() is True


async def test_validate_tokens_rejects_mismatched_at_hash(
    state, fake_client, signing_key
):
    """Tokens whose at_hash doesn't match the expected value must fail validation."""
    raw_at = "the-access-token"
    correct_hash = compute_at_hash(raw_at, "RS256")
    wrong_hash = compute_at_hash("a-different-access-token", "RS256")
    state._access_token_data = access_token_data(raw_at)
    state._id_token = make_id_token(signing_key, at_hash=correct_hash)
    state._expected_at_hash = wrong_hash

    assert await state._validate_tokens() is False


# Audit-hook emissions for the provider lifecycle flows. The ``audit_recorder``
# fixture (shared conftest) binds a recording hook on a stub plugin; each test
# asserts the action/outcome/context emitted from one taxonomy row.


async def _no_popup(self) -> bool:  # noqa: RUF029
    """``_use_popup_flow`` stub forcing the direct (non-popup) flow."""
    return False


async def _yes_popup(self) -> bool:  # noqa: RUF029
    """``_use_popup_flow`` stub forcing the popup flow."""
    return True


def _events_for(events: list, action) -> list:
    """Filter recorded ``(action, outcome, context)`` triples by action."""
    return [e for e in events if e[0] is action]


async def test_audit_login_started_success(
    state, fake_client, audit_recorder, monkeypatch
):
    """Issuing the authorization redirect emits ``login_started``/``success``."""
    events = audit_recorder()
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _no_popup)

    result = await state.redirect_to_login()

    assert result is not None
    assert AUTHORIZATION_URL in repr(result)
    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_STARTED)
    assert outcome is AuditOutcome.SUCCESS
    assert context.provider == "test_userinfo"
    assert context.error_txid


async def test_audit_login_started_failure(
    state, fake_client, audit_recorder, monkeypatch
):
    """A failed authorization-request build emits ``login_started``/``failure``."""
    events = audit_recorder()
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _no_popup)
    monkeypatch.setattr(
        UserinfoAuthState,
        "_redirect_to_login_payload",
        AsyncMock(side_effect=RuntimeError("boom")),
    )

    result = await state.redirect_to_login()

    assert result is None
    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_STARTED)
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "authorization_request_failed"
    assert context.error_txid


async def test_audit_login_completed_success(
    callback_state, stubbed_callback_exchange, audit_recorder, monkeypatch
):
    """A validated token exchange emits ``login_completed``/``success``."""
    events = audit_recorder()
    monkeypatch.setattr(
        UserinfoAuthState, "_validate_tokens", AsyncMock(return_value=True)
    )

    await callback_state.auth_callback()

    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.SUCCESS
    assert context.provider == "test_userinfo"


async def test_audit_login_completed_post_exchange_validation_failure(
    callback_state, stubbed_callback_exchange, audit_recorder, monkeypatch
):
    """An exchange whose tokens fail validation emits a ``failure``."""
    events = audit_recorder()
    monkeypatch.setattr(
        UserinfoAuthState, "_validate_tokens", AsyncMock(return_value=False)
    )

    await callback_state.auth_callback()

    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "post_exchange_validation_failed"


async def test_audit_login_completed_csrf_failure(callback_state, audit_recorder):
    """An OAuth ``state`` (CSRF) mismatch emits ``login_completed``/``failure``."""
    events = audit_recorder()
    # Both values present and different: the only suspicious ``state`` outcome.
    callback_state.app_state = "a-different-nonce-of-the-same-length"

    await callback_state.auth_callback()

    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "csrf_state_mismatch"
    assert context.error_txid


async def test_audit_login_completed_token_exchange_failure(
    callback_state, stubbed_callback_exchange, fake_client, audit_recorder
):
    """A token-endpoint HTTP error emits ``login_completed``/``failure``."""
    events = audit_recorder()
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400, text='{"error":"invalid_grant"}'
    )

    await callback_state.auth_callback()

    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "token_exchange_failed"


async def test_audit_login_completed_no_usable_tokens(
    callback_state, stubbed_callback_exchange, audit_recorder, monkeypatch
):
    """An OK exchange with no usable tokens emits ``login_completed``/``failure``."""
    events = audit_recorder()
    monkeypatch.setattr(
        UserinfoAuthState,
        "_validate_auth_callback_exchange",
        AsyncMock(return_value=None),
    )

    await callback_state.auth_callback()

    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "no_usable_tokens"


async def test_audit_token_refresh_success(
    state, fake_client, signing_key, audit_recorder, stub_chain_event_out_of_band
):
    """A successful refresh exchange emits ``token_refresh``/``success``."""
    events = audit_recorder()
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": make_id_token(signing_key),
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )

    new_token = await state._refresh_access_token(None)

    assert new_token == "new-at"
    ((_action, outcome, context),) = _events_for(events, AuditAction.TOKEN_REFRESH)
    assert outcome is AuditOutcome.SUCCESS
    assert context.provider == "test_userinfo"


async def test_audit_token_refresh_failure(
    state, fake_client, audit_recorder, stub_chain_event_out_of_band
):
    """A rejected refresh emits ``token_refresh``/``failure`` before the reset."""
    events = audit_recorder()
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400, text='{"error":"invalid_grant"}'
    )

    new_token = await state._refresh_access_token(None)

    assert new_token == ""
    ((_action, outcome, context),) = _events_for(events, AuditAction.TOKEN_REFRESH)
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "refresh_failed"
    # The forced deauth is still chained; only its audit is left to the
    # session-expiry emissions.
    stub_chain_event_out_of_band.assert_awaited()


async def test_audit_session_expired_tokens_invalid(
    state, fake_client, signing_key, audit_recorder, stub_call_event_from_computed_var
):
    """Unrestorable invalid tokens emit ``session_expired`` with the trigger."""
    events = audit_recorder()
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key, iss="https://wrong-issuer.example.com")

    result = await state._get_userinfo()

    assert result is None
    ((_action, outcome, context),) = _events_for(events, AuditAction.SESSION_EXPIRED)
    assert outcome is AuditOutcome.SUCCESS
    assert context.reason == "tokens_invalid"
    assert context.provider == "test_userinfo"
    stub_call_event_from_computed_var.assert_awaited()


async def test_audit_session_expired_userinfo_rejected(
    state, fake_client, signing_key, audit_recorder, stub_call_event_from_computed_var
):
    """A rejected userinfo the refresh cannot heal emits ``session_expired``."""
    events = audit_recorder()
    state._access_token_data = access_token_data(
        "stale-at", expires_in=STALE_EXPIRES_IN
    )
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    bad_id_token = make_id_token(signing_key, iss="https://other-issuer.example.com")
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": bad_id_token,
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )

    result = await state._get_userinfo()

    assert result is None
    ((_action, outcome, context),) = _events_for(events, AuditAction.SESSION_EXPIRED)
    assert outcome is AuditOutcome.SUCCESS
    assert context.reason == "userinfo_rejected"


async def test_audit_session_expired_userinfo_rejected_when_refresh_rejected(
    state,
    fake_client,
    signing_key,
    audit_recorder,
    stub_call_event_from_computed_var,
    stub_chain_event_out_of_band,
):
    """A rejected userinfo whose refresh is rejected too still books both events.

    The forced logout is only in the trail if the caller reaches its expiry
    emission. While the nested re-raise carried past it, a stale session the
    provider refused produced no ``session_expired`` at all, and no
    ``token_refresh``/``failure`` either, so a session that stopped working left
    nothing behind to audit.
    """
    events = audit_recorder()
    state._access_token_data = access_token_data(
        "stale-at", expires_in=STALE_EXPIRES_IN
    )
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=401, text="invalid_grant"
    )

    result = await state._get_userinfo()

    assert result is None
    ((_action, refresh_outcome, refresh_context),) = _events_for(
        events, AuditAction.TOKEN_REFRESH
    )
    assert refresh_outcome is AuditOutcome.FAILURE
    assert refresh_context.reason == "refresh_failed"
    ((_action, expiry_outcome, expiry_context),) = _events_for(
        events, AuditAction.SESSION_EXPIRED
    )
    assert expiry_outcome is AuditOutcome.SUCCESS
    assert expiry_context.reason == "userinfo_rejected"


@pytest.mark.usefixtures("revocation_ends_session")
async def test_audit_session_expired_when_the_provider_ended_the_session(
    state, fake_client, signing_key, audit_recorder, stub_call_event_from_computed_var
):
    """A session ended at the provider books its expiry and no refresh attempt."""
    events = audit_recorder()
    state._access_token_data = access_token_data("revoked-at")
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )

    assert await state._get_userinfo() is None

    assert _events_for(events, AuditAction.TOKEN_REFRESH) == []
    ((_action, outcome, context),) = _events_for(events, AuditAction.SESSION_EXPIRED)
    assert outcome is AuditOutcome.SUCCESS
    assert context.reason == "userinfo_rejected"


async def test_audit_logout_success_snapshots_identity(
    state,
    fake_client,
    signing_key,
    audit_recorder,
    stub_has_auth_plugin,
    monkeypatch,
):
    """A user logout emits ``logout``/``success`` with the pre-reset identity."""
    from reflex_auth.user_state import AuthUserState

    events = audit_recorder()
    claims = {"sub": "user-1", "name": "Ada"}
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    auth_user = await state.get_state(AuthUserState)
    auth_user._userinfo = dict(claims)
    auth_user._provider_name = "test_userinfo"
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _no_popup)

    collected = [ev async for ev in state.redirect_to_logout()]

    assert collected  # the cookie-sync + redirect event
    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGOUT)
    assert outcome is AuditOutcome.SUCCESS
    assert context.provider == "test_userinfo"
    # The snapshot preserves who logged out even though the reset already
    # wiped the live handle.
    assert context.userinfo == claims
    assert auth_user._userinfo == {}


async def test_audit_logout_failure(
    state,
    fake_client,
    signing_key,
    audit_recorder,
    stub_chain_event_out_of_band,
    monkeypatch,
):
    """A failed logout-redirect build emits ``logout``/``failure``."""
    events = audit_recorder()
    state._id_token = make_id_token(signing_key)
    fake_client.metadata["end_session_endpoint"] = f"{ISSUER}/end-session"
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _no_popup)
    monkeypatch.setattr(
        UserinfoAuthState,
        "_redirect_to_logout_payload",
        AsyncMock(side_effect=RuntimeError("boom")),
    )

    collected = [ev async for ev in state.redirect_to_logout()]

    assert collected == []  # the flow errored before any yield
    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGOUT)
    assert outcome is AuditOutcome.FAILURE
    assert context.reason == "logout_failed"
    assert context.error_txid


async def test_audit_logout_popup_without_end_session_endpoint(
    state, fake_client, audit_recorder, monkeypatch
):
    """The popup-flow logout without an end-session endpoint still audits."""
    events = audit_recorder()
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _yes_popup)

    collected = [ev async for ev in state.redirect_to_logout()]

    assert collected  # the cookie sync
    ((_action, outcome, _context),) = _events_for(events, AuditAction.LOGOUT)
    assert outcome is AuditOutcome.SUCCESS


async def test_audit_logout_emits_once_on_late_failure(
    state, fake_client, audit_recorder, monkeypatch
):
    """A failure suppressed after the success emission adds no second event.

    The session was reset and ``logout``/``success`` emitted; a failure in the
    trailing cookie-sync build lands in the error context, which must not emit
    a contradictory ``logout``/``failure`` for the same logout.
    """
    events = audit_recorder()
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _no_popup)
    monkeypatch.setattr(
        UserinfoAuthState,
        "_cookie_sync_token_update",
        Mock(side_effect=RuntimeError("boom")),
    )

    [ev async for ev in state.redirect_to_logout()]

    ((_action, outcome, _context),) = _events_for(events, AuditAction.LOGOUT)
    assert outcome is AuditOutcome.SUCCESS


@pytest.mark.parametrize("refresh_token", ["", "refresh-1"])
@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("/report?tab=2", "/report?tab=2"),
        ("https://evil.example.net/phish", APP_INDEX_URL),
    ],
)
async def test_matching_popup_tokens_still_redirect_the_opener(
    routed_state,
    fake_client,
    signing_key,
    monkeypatch,
    redirect_path,
    refresh_token,
    target,
    expected,
):
    """Cookie sync can beat postMessage without completing the login redirect."""
    state = routed_state
    state.redirect_to_url = target
    state._access_token_data = access_token_data()
    state._id_token = make_id_token(signing_key)
    state._refresh_token = refresh_token
    state._granted_scopes = "openid email profile"
    set_tokens = AsyncMock()
    sync_tokens = Mock()
    audit = AsyncMock()
    monkeypatch.setattr(UserinfoAuthState, "_set_tokens", set_tokens)
    monkeypatch.setattr(UserinfoAuthState, "_cookie_sync_token_update", sync_tokens)
    monkeypatch.setattr(UserinfoAuthState, "_audit", audit)

    result = await state.on_iframe_auth_success({
        "data": {
            "type": "post_auth_test_userinfo",
            **await state._post_auth_message_payload(),
        }
    })

    assert redirect_path(result) == expected
    set_tokens.assert_not_awaited()
    sync_tokens.assert_not_called()
    audit.assert_not_awaited()


@pytest.mark.parametrize("token_state", ["anonymous", "expired", "invalid"])
async def test_matching_popup_tokens_do_not_redirect_without_valid_login(
    state,
    fake_client,
    signing_key,
    token_state,
):
    """An empty or rejected duplicate handoff must not complete a login."""
    state.redirect_to_url = "/report"
    if token_state != "anonymous":
        state._access_token_data = access_token_data()
        state._id_token = (
            make_id_token(signing_key, exp_offset=-60)
            if token_state == "expired"
            else "invalid-id-token"
        )

    result = await state.on_iframe_auth_success({
        "data": {
            "type": "post_auth_test_userinfo",
            **await state._post_auth_message_payload(),
        }
    })

    assert result is None


async def test_audit_popup_login_sync_marked_on_opener(
    state, fake_client, audit_recorder, monkeypatch
):
    """The opener-side token handoff is marked ``popup_tokens_synced``.

    The popup's own ``auth_callback`` already emitted ``login_completed`` for
    the popup window's session; the reason lets hooks counting unique logins
    key on one side of the pair.
    """
    events = audit_recorder()
    monkeypatch.setattr(UserinfoAuthState, "_set_tokens", AsyncMock())
    monkeypatch.setattr(UserinfoAuthState, "_populate_auth_user_state", AsyncMock())
    state._id_token = "signed-id-token"  # survives the stubbed set → accepted

    await state.on_iframe_auth_success({
        "data": {"type": "post_auth_test_userinfo", "access_token": "at-new"}
    })

    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.SUCCESS
    assert context.reason == "popup_tokens_synced"


async def test_audit_session_expired_emitted_once_across_resolution(
    state, fake_client, signing_key, audit_recorder, stub_call_event_from_computed_var
):
    """One expiry, one ``session_expired`` — the stale sweep cannot re-emit.

    The provider-side detection clears the tree's recorded claims
    synchronously (the queued ``reset_auth`` runs only after this event), so
    ``resolve_userinfo``'s stale-claims sweep finds nothing left and does not
    emit a second ``session_expired`` for the same expiry.
    """
    from reflex_auth import enforcement
    from reflex_auth.user_state import AuthUserState

    events = audit_recorder()
    claims = {"sub": "user-1"}
    auth_user = await state.get_state(AuthUserState)
    auth_user._userinfo = dict(claims)
    auth_user._provider_name = "test_userinfo"
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key, iss="https://wrong-issuer.example.com")

    assert await state._get_userinfo() is None

    ((_action, outcome, context),) = _events_for(events, AuditAction.SESSION_EXPIRED)
    assert outcome is AuditOutcome.SUCCESS
    assert context.reason == "tokens_invalid"
    # The emission carries the pre-clear identity; the recorded claims were
    # cleared synchronously (the queued reset has not run — it is stubbed).
    assert context.userinfo == claims
    assert auth_user._userinfo == {}
    events.clear()
    assert await enforcement.resolve_userinfo(state) is None
    assert _events_for(events, AuditAction.SESSION_EXPIRED) == []


async def test_audit_token_refresh_invalid_tokens_failure(
    state,
    fake_client,
    signing_key,
    audit_recorder,
    stub_chain_event_out_of_band,
    stub_has_auth_plugin,
):
    """A refresh whose stored tokens fail validation emits a ``failure``.

    The refresh exchange itself succeeded, but the tokens it returned do not
    verify (wrong issuer) — the user ends up logged out, so ``success`` would
    misrepresent the outcome in the audit stream. ``stub_has_auth_plugin``
    makes ``_set_tokens``'s validation reset run the full production
    ``_reset_session`` (wiping ``AuthUserState``), so the emission must carry
    the pre-reset snapshot.
    """
    from reflex_auth.user_state import AuthUserState

    events = audit_recorder()
    claims = {"sub": "user-1"}
    auth_user = await state.get_state(AuthUserState)
    auth_user._userinfo = dict(claims)
    auth_user._provider_name = "test_userinfo"
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": make_id_token(
                signing_key, iss="https://wrong-issuer.example.com"
            ),
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )

    # Rejected tokens report failure to the caller (the scheduled-refresh
    # path relies on this to record the forced expiry).
    assert await state._refresh_access_token(None) == ""

    ((_action, outcome, context),) = _events_for(events, AuditAction.TOKEN_REFRESH)
    assert outcome is AuditOutcome.FAILURE
    # ``_set_tokens`` already reset the session; the pre-reset snapshot keeps
    # the emission attributable.
    assert context.userinfo == claims
    assert context.reason == "post_exchange_validation_failed"


async def test_audit_session_expired_on_scheduled_refresh_failure(
    state, fake_client, audit_recorder, stub_chain_event_out_of_band
):
    """The timer-driven refresh failure records the forced logout.

    The chained ``reset_auth`` wipes the claims before any later event could
    observe this expiry, so ``do_access_token_refresh`` must emit
    ``session_expired`` itself, with the pre-reset identity.
    """
    from reflex_auth.user_state import AuthUserState

    events = audit_recorder()
    claims = {"sub": "user-1"}
    auth_user = await state.get_state(AuthUserState)
    auth_user._userinfo = dict(claims)
    auth_user._provider_name = "test_userinfo"
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400, text='{"error":"invalid_grant"}'
    )

    await state.do_access_token_refresh()

    ((_action, outcome, context),) = _events_for(events, AuditAction.SESSION_EXPIRED)
    assert outcome is AuditOutcome.SUCCESS
    assert context.reason == "refresh_failed"
    assert context.userinfo == claims


async def test_audit_expiry_preserves_other_provider_identity(state, audit_recorder):
    """An expiring provider must not clear or claim another provider's identity."""
    from reflex_auth.user_state import AuthUserState

    events = audit_recorder()
    claims = {"sub": "other-user"}
    auth_user = await state.get_state(AuthUserState)
    auth_user._userinfo = dict(claims)
    auth_user._provider_name = "other_provider"

    await state._audit_expiry("tokens_invalid")

    ((_action, _outcome, context),) = _events_for(events, AuditAction.SESSION_EXPIRED)
    assert context.provider == "test_userinfo"
    assert context.userinfo is None
    assert auth_user._userinfo == claims


async def test_audit_login_completed_emits_once_on_sync_build_failure(
    callback_state, stubbed_callback_exchange, audit_recorder, monkeypatch
):
    """A cookie-sync build failure cannot follow ``success`` with a ``failure``.

    The sync event is built before the success emission; when the build
    raises, the error context suppresses it and only the trailing ``failure``
    emission fires — one record per callback, never a contradictory pair.
    """
    events = audit_recorder()
    monkeypatch.setattr(
        UserinfoAuthState, "_validate_tokens", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(
        UserinfoAuthState,
        "_cookie_sync_token_update",
        Mock(side_effect=RuntimeError("boom")),
    )

    await callback_state.auth_callback()

    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.FAILURE
    # Validation had already passed — the reason must name the stage that
    # actually failed, not the token validation.
    assert context.reason == "callback_completion_failed"


async def test_audit_popup_login_sync_emits_once_on_sync_build_failure(
    state, fake_client, audit_recorder, monkeypatch
):
    """The opener-side handoff also emits exactly once when the sync build fails."""
    events = audit_recorder()
    monkeypatch.setattr(UserinfoAuthState, "_set_tokens", AsyncMock())
    monkeypatch.setattr(UserinfoAuthState, "_populate_auth_user_state", AsyncMock())
    monkeypatch.setattr(
        UserinfoAuthState,
        "_cookie_sync_token_update",
        Mock(side_effect=RuntimeError("boom")),
    )
    state._id_token = "signed-id-token"

    await state.on_iframe_auth_success({
        "data": {"type": "post_auth_test_userinfo", "access_token": "at-new"}
    })

    ((_action, outcome, _context),) = _events_for(events, AuditAction.LOGIN_COMPLETED)
    assert outcome is AuditOutcome.FAILURE


async def test_audit_session_expired_on_rejected_refresh_tokens(
    state,
    fake_client,
    signing_key,
    audit_recorder,
    stub_chain_event_out_of_band,
    stub_has_auth_plugin,
):
    """A scheduled refresh whose stored tokens are rejected records the expiry.

    The refresh returns a nonempty exchange, but the tokens fail validation —
    the refresh must report failure so ``do_access_token_refresh`` emits
    ``session_expired`` with the pre-reset identity. ``stub_has_auth_plugin``
    makes ``_set_tokens``'s validation reset wipe ``AuthUserState`` (the
    production path), so the identity must come from the pre-refresh snapshot.
    """
    from reflex_auth.user_state import AuthUserState

    events = audit_recorder()
    claims = {"sub": "user-1"}
    auth_user = await state.get_state(AuthUserState)
    auth_user._userinfo = dict(claims)
    auth_user._provider_name = "test_userinfo"
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": make_id_token(
                signing_key, iss="https://wrong-issuer.example.com"
            ),
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )

    await state.do_access_token_refresh()

    ((_action, outcome, context),) = _events_for(events, AuditAction.SESSION_EXPIRED)
    assert outcome is AuditOutcome.SUCCESS
    assert context.reason == "refresh_failed"
    assert context.userinfo == claims


async def test_audit_expiry_carries_identity_on_rejected_userinfo_refresh(
    state,
    fake_client,
    signing_key,
    audit_recorder,
    stub_call_event_from_computed_var,
    stub_chain_event_out_of_band,
    stub_has_auth_plugin,
):
    """A userinfo-driven rejected refresh still names the expiring user.

    ``_get_userinfo``'s invalid-tokens branch attempts a refresh; when the
    exchange is structurally valid but its tokens fail validation,
    ``_set_tokens`` has already reset the session — the ``tokens_invalid``
    expiry must carry the pre-refresh snapshot, not the wiped live identity.
    """
    from reflex_auth.user_state import AuthUserState

    events = audit_recorder()
    claims = {"sub": "user-1"}
    auth_user = await state.get_state(AuthUserState)
    auth_user._userinfo = dict(claims)
    auth_user._provider_name = "test_userinfo"
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key, iss="https://wrong-issuer.example.com")
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": make_id_token(
                signing_key, iss="https://wrong-issuer.example.com"
            ),
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )

    assert await state._get_userinfo() is None

    ((_action, outcome, context),) = _events_for(events, AuditAction.SESSION_EXPIRED)
    assert outcome is AuditOutcome.SUCCESS
    assert context.reason == "tokens_invalid"
    assert context.userinfo == claims


async def test_audit_userinfo_rejected_expiry_carries_identity(
    state,
    fake_client,
    signing_key,
    audit_recorder,
    stub_call_event_from_computed_var,
    stub_chain_event_out_of_band,
    stub_has_auth_plugin,
):
    """The ``userinfo_rejected`` expiry also survives the refresh's reset.

    Valid tokens, but the userinfo endpoint rejects the access token; the
    retry refresh returns tokens that fail validation (session reset inside
    ``_set_tokens``) — the expiry emission must still carry the identity.
    """
    from reflex_auth.user_state import AuthUserState

    events = audit_recorder()
    claims = {"sub": "user-1"}
    auth_user = await state.get_state(AuthUserState)
    auth_user._userinfo = dict(claims)
    auth_user._provider_name = "test_userinfo"
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.get_responses[USERINFO_URL] = FakeResponse(status=401, text="rejected")
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": make_id_token(
                signing_key, iss="https://wrong-issuer.example.com"
            ),
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )

    assert await state._get_userinfo() is None

    ((_action, outcome, context),) = _events_for(events, AuditAction.SESSION_EXPIRED)
    assert outcome is AuditOutcome.SUCCESS
    assert context.reason == "userinfo_rejected"
    assert context.userinfo == claims


async def test_audit_logout_preserves_other_provider_identity(
    state, fake_client, signing_key, audit_recorder, monkeypatch
):
    """A provider logout must not attribute another provider's identity.

    With multiple providers, the recorded identity may belong to a different
    (still valid) provider; this provider's ``logout`` event must not carry
    those claims.
    """
    from reflex_auth.user_state import AuthUserState

    events = audit_recorder()
    state._id_token = make_id_token(signing_key)
    auth_user = await state.get_state(AuthUserState)
    auth_user._userinfo = {"sub": "other-user"}
    auth_user._provider_name = "other_provider"
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _no_popup)

    [ev async for ev in state.redirect_to_logout()]

    ((_action, outcome, context),) = _events_for(events, AuditAction.LOGOUT)
    assert outcome is AuditOutcome.SUCCESS
    assert context.provider == "test_userinfo"
    assert context.userinfo is None


async def test_snapshot_own_identity_failure_logged(
    state, audit_recorder, monkeypatch, caplog
):
    """A failed identity snapshot is logged, not silently anonymized."""
    audit_recorder()
    monkeypatch.setattr(
        UserinfoAuthState,
        "get_state",
        AsyncMock(side_effect=RuntimeError("backend down")),
    )

    with caplog.at_level(logging.ERROR):
        assert await state._snapshot_own_identity() is None

    assert any(
        "snapshot" in record.message.lower() and record.levelno == logging.ERROR
        for record in caplog.records
    )


async def test_audit_token_refresh_preserves_other_provider_identity(
    state, fake_client, signing_key, audit_recorder, stub_chain_event_out_of_band
):
    """A refresh emission must not attribute another provider's identity.

    When the recorded identity belongs to a different provider, this
    provider's ``token_refresh`` events must not fall back to those claims.
    """
    from reflex_auth.user_state import AuthUserState

    events = audit_recorder()
    auth_user = await state.get_state(AuthUserState)
    auth_user._userinfo = {"sub": "other-user"}
    auth_user._provider_name = "other_provider"
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": make_id_token(signing_key),
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )

    await state._refresh_access_token(None)

    ((_action, outcome, context),) = _events_for(events, AuditAction.TOKEN_REFRESH)
    assert outcome is AuditOutcome.SUCCESS
    assert context.provider == "test_userinfo"
    assert context.userinfo is None


async def test_audit_paths_do_not_load_auth_user_state_without_plugin(
    state, audit_recorder, monkeypatch
):
    """Without an ``AuthPlugin``, the audit paths never reach ``AuthUserState``.

    ``AuthUserState`` only belongs to the state tree of an app that enabled the
    auth plugin; loading it from a provider flow in an app that did not would
    emit deltas for a state the frontend never compiled. Each audit entry point
    is wrapped in ``@requires_plugin(AuthPlugin)``, so it short-circuits before
    touching it, and emits nothing.
    """
    events = audit_recorder()
    monkeypatch.setattr(guards, "has_plugin", lambda _plugin_type: False)
    monkeypatch.setattr(
        UserinfoAuthState,
        "get_state",
        AsyncMock(side_effect=AssertionError("AuthUserState must not be loaded")),
    )

    await state._audit(AuditAction.LOGOUT, AuditOutcome.SUCCESS)
    assert await state._snapshot_own_identity() is None
    await state._audit_expiry("tokens_invalid")

    assert events == []


# Expired ID tokens: routine, not reportable. ``userinfo`` re-polls on an interval,
# so a stale tab re-raises forever; apps that point ``_logger`` at their own logger
# route ERROR+exc_info records into exception reporting and get paged hourly.


async def test_validate_tokens_expired_id_token_is_not_an_error(
    state, fake_client, signing_key, caplog
):
    """An expired ID token fails validation without logging an ERROR."""
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key, exp_offset=-600)

    with caplog.at_level(logging.DEBUG, logger="reflex_auth.oidc"):
        assert await state._validate_tokens() is False

    assert [
        record for record in caplog.records if record.levelno >= logging.ERROR
    ] == []
    assert [record for record in caplog.records if record.exc_info is not None] == []
    # The expiry must not mark the state as errored either.
    assert state._last_error_message == ""


async def test_validate_tokens_expired_id_token_logs_at_info(
    state, fake_client, signing_key, caplog
):
    """The expiry still leaves a trace at INFO so the path stays debuggable."""
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key, exp_offset=-600)

    with caplog.at_level(logging.INFO, logger="reflex_auth.oidc"):
        assert await state._validate_tokens() is False

    assert any(
        record.levelno == logging.INFO and "ID Token verification" in record.message
        for record in caplog.records
    )


async def test_validate_tokens_bad_signature_still_logged_as_error(
    state, fake_client, caplog
):
    """Only expiry is routine: a bad signature keeps ERROR + traceback.

    Guards against a refactor widening the special case from
    ``ExpiredTokenError`` to its parent ``ClaimError`` or to ``JoseError`` --
    which would swallow key-rotation breakage and tampering.
    """
    other_key = jwk.RSAKey.generate_key(2048, parameters={"kid": "other-kid"})
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(other_key)

    with caplog.at_level(logging.DEBUG, logger="reflex_auth.oidc"):
        assert await state._validate_tokens() is False

    assert any(
        record.levelno == logging.ERROR
        and "ID Token verification failed" in record.message
        and record.exc_info is not None
        for record in caplog.records
    )


async def test_set_tokens_with_expired_id_token_resets_session(
    state, fake_client, signing_key, monkeypatch
):
    """The nested re-raise path survives: expired tokens still reset the session.

    ``_set_tokens`` validates from inside its own error context, so
    ``_error_context`` is at depth 2 and must still raise ``NestedExceptionError``
    on the expected-exception branch for ``_validate_tokens`` to return ``False``.
    """
    reset_session = AsyncMock()
    monkeypatch.setattr(type(state), "_reset_session", reset_session, raising=True)

    async with state._error_context("Refreshing access token"):
        await state._set_tokens(
            access_token="at-1",
            id_token=make_id_token(signing_key, exp_offset=-600),
        )

    reset_session.assert_awaited_once()


async def test_iframe_empty_hash_report_heals_partition_instead_of_wiping_session(
    state, stub_chain_event_out_of_band, stub_call_event_from_computed_var
):
    """A fresh iframe's empty hash report must heal the partition, not wipe the session.

    A cross-site iframe's localStorage is partitioned per top-level site, so the
    hash the login popup wrote top-level is invisible there: empty hash + valid
    token cookies is the normal starting state of every first login in a
    partition. Pre-fix, the delta filter read that report as a cross-tab logout
    and queued ``reset_auth``, wiping a valid session whenever the report won
    the race against the server-queued hash write. This walks the fixed
    sequence end to end: the report disagrees with the session's hash ->
    cookie-jar reconcile (never a reset) -> hash re-asserted into the
    partition -> the echoed write agrees with the session and stops.
    """
    import asyncio

    state._access_token_data = access_token_data("at-1")
    await state.update_access_token_hash_in_session()
    at_hash = state._access_token_metadata.sha256_hash()
    key = type(state).latest_access_token_hash_ls._js_expr.rpartition(".")[2]

    # The iframe frontend reports its (still empty) partitioned localStorage
    # while the token cookies are valid.
    delta = {state.get_full_name(): {key: ""}}
    state._handle_latest_access_token_hash_ls_in_delta(delta)
    await asyncio.gather(*state._tasks)

    # No reset queued; the reconcile went out of band to sync the cookie jar,
    # and the unverified empty value is not relayed to other tabs.
    stub_call_event_from_computed_var.assert_not_called()
    stub_chain_event_out_of_band.assert_called_once()
    assert key not in delta[state.get_full_name()]

    # The sync round trip completes: cookies survived, so the verdict adopts
    # the jar instead of resetting. Run the hash re-assert and the partition
    # is healed while the session keeps its token.
    verdict = await state.reconcile_tokens_after_sync()
    handlers = [spec.handler.fn for spec in verdict]
    assert type(state).reset_auth.fn not in handlers
    assert type(state).update_access_token_hash_in_browser.fn in handlers
    await state.update_access_token_hash_in_browser()
    assert state.latest_access_token_hash_ls == at_hash
    assert state._access_token_metadata is not None

    # The re-asserted hash echoes back through the delta filter, agrees with
    # the session's own hash, and queues nothing further -- the reconcile
    # cannot loop.
    stub_chain_event_out_of_band.reset_mock()
    state._handle_latest_access_token_hash_ls_in_delta({
        state.get_full_name(): {key: at_hash}
    })
    stub_chain_event_out_of_band.assert_not_called()
    stub_call_event_from_computed_var.assert_not_called()


def test_oidc_cookie_meta_composes_with_installed_state_metaclass():
    """``OIDCCookieMeta`` must derive from the metaclass ``rx.State`` uses.

    A cookie metaclass that is not a subclass of the base's metaclass makes
    merely importing this module raise ``TypeError: metaclass conflict``, and
    every AuthPlugin / MCPPlugin / EventHandlerAPIPlugin app dies at startup
    (reflex 0.9.12a1 briefly moved ``rx.State`` onto a sibling metaclass, which
    reflex 0.9.12 reverted). ``BaseStateMeta`` is that metaclass on every
    supported reflex and is imported from its public home, ``reflex_base.vars``.
    """
    from reflex_auth.oidc.state import OIDCCookieMeta
    from reflex_base.vars import BaseStateMeta

    assert OIDCCookieMeta.__bases__ == (BaseStateMeta,)
    assert issubclass(OIDCCookieMeta, type(rx.State))
    assert isinstance(OIDCAuthState, OIDCCookieMeta)


@pytest.mark.parametrize(
    ("state_cls", "provider"),
    [(UserinfoAuthState, "test_userinfo"), (OlderSwitchAuthState, "older_switch")],
)
def test_oidc_cookie_meta_assigns_partitioned_cookie_descriptors(state_cls, provider):
    """The metaclass still stamps per-provider cookie descriptors on a provider."""
    from reflex_auth.cookie import HTTPCookie

    for attr in (
        "_access_token_data",
        "_id_token",
        "_refresh_token",
        "_granted_scopes",
    ):
        cookie = getattr(state_cls, attr)
        assert isinstance(cookie, HTTPCookie)
        assert cookie.get_cookie_name() == f"_oidc_{provider}{attr}_partitioned"


_LOGOUT_GRANT_REJECTION = json.dumps({
    "error": "invalid_grant",
    "error_description": "JWT token expired by logout",
})


def _errors(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.levelno >= logging.ERROR]


def _warnings(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.levelno >= logging.WARNING]


def _expired_session(state, signing_key) -> None:
    state._access_token_data = access_token_data("expired-at", expires_in=-10)
    state._id_token = make_id_token(signing_key, exp_offset=-10)
    state._refresh_token = "refresh-1"


@pytest.mark.parametrize(
    ("status", "body", "error", "payload", "rejected"),
    [
        (
            400,
            _LOGOUT_GRANT_REJECTION,
            "invalid_grant",
            json.loads(_LOGOUT_GRANT_REJECTION),
            True,
        ),
        (
            500,
            '{"error":"invalid_grant"}',
            "invalid_grant",
            {"error": "invalid_grant"},
            False,
        ),
        (
            401,
            '{"errorCode":"E064001"}',
            None,
            {"errorCode": "E064001"},
            False,
        ),
        (400, "[]", None, None, False),
        (502, "<html>", None, None, False),
    ],
)
def test_token_refresh_rejected_error_parses_the_response_body(
    status, body, error, payload, rejected
):
    exc = TokenRefreshRejectedError(body, status=status)

    assert str(exc) == f"Token refresh failed with status {status}: {body}"
    assert exc.payload == payload
    assert exc.error == error
    assert exc.refresh_token_rejected is rejected


@pytest.mark.parametrize("status", [400, 401])
async def test_get_userinfo_refresh_refused_by_logout_is_not_an_error(
    state, fake_client, signing_key, stub_call_event_from_computed_var, caplog, status
):
    _expired_session(state, signing_key)
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=status, text=_LOGOUT_GRANT_REJECTION
    )

    with caplog.at_level(logging.INFO, logger="reflex_auth.oidc"):
        assert await state._get_userinfo() is None

    assert not _errors(caplog)
    assert any(
        r.levelno == logging.INFO and "Refreshing access token" in r.message
        for r in caplog.records
    )
    assert not state.has_error
    stub_call_event_from_computed_var.assert_awaited()


@pytest.mark.parametrize(
    ("status", "body", "reset_level"),
    [
        (400, _LOGOUT_GRANT_REJECTION, logging.INFO),
        (401, '{"error":"invalid_client"}', logging.WARNING),
        (400, "invalid_grant", logging.WARNING),
        (500, '{"error":"invalid_grant"}', logging.WARNING),
    ],
)
async def test_refused_refresh_is_an_error_unless_the_grant_is_invalid(
    state, fake_client, signing_key, caplog, status, body, reset_level
):
    _expired_session(state, signing_key)
    fake_client.post_responses[TOKEN_URL] = FakeResponse(status=status, text=body)

    with caplog.at_level(logging.INFO, logger="reflex_auth.oidc"):
        assert await state._try_refresh_access_token() == ""

    (reset,) = [r for r in caplog.records if "Access token refresh failed" in r.message]
    assert reset.levelno == reset_level
    assert bool(_errors(caplog)) is (reset_level == logging.WARNING)


async def test_get_userinfo_revoked_token_with_a_refused_refresh_is_not_an_error(
    state, fake_client, signing_key, stub_call_event_from_computed_var, caplog
):
    state._access_token_data = access_token_data("revoked-at")
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400, text=_LOGOUT_GRANT_REJECTION
    )

    with caplog.at_level(logging.INFO, logger="reflex_auth.oidc"):
        assert await state._get_userinfo() is None

    assert not _errors(caplog)
    assert any(
        r.levelno == logging.INFO and "Fetching userinfo" in r.message
        for r in caplog.records
    )
    _, queued = stub_call_event_from_computed_var.call_args.args
    assert reset_auth_reason(queued, type(state)) == REFRESH_FAILED


async def test_get_userinfo_revoked_token_without_a_refresh_token_is_not_an_error(
    state, fake_client, signing_key, caplog
):
    state._access_token_data = access_token_data("revoked-at")
    state._id_token = make_id_token(signing_key)
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )

    assert await state._get_userinfo() is None

    assert not _errors(caplog)


async def test_get_userinfo_new_login_refused_is_an_error(
    state, fake_client, signing_key, caplog
):
    state._login_unconfirmed = True
    state._access_token_data = access_token_data("fresh-at")
    state._id_token = make_id_token(signing_key)
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="insufficient_scope"
    )

    assert await state._get_userinfo() is None

    assert any("Fetching userinfo failed" in r.message for r in _errors(caplog))


async def test_get_userinfo_failure_other_than_401_is_an_error(
    state, fake_client, signing_key, caplog
):
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.get_responses[USERINFO_URL] = FakeResponse(status=503, text="down")
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400, text=_LOGOUT_GRANT_REJECTION
    )

    assert await state._get_userinfo() is None

    assert any("Fetching userinfo failed" in r.message for r in _errors(caplog))


@pytest.mark.parametrize("login_unconfirmed", [False, True])
async def test_get_userinfo_rejection_after_a_refresh_is_an_error_only_on_a_new_login(
    state,
    fake_client,
    signing_key,
    stub_call_event_from_computed_var,
    caplog,
    login_unconfirmed,
):
    state._login_unconfirmed = login_unconfirmed
    state._access_token_data = access_token_data(
        "stale-at", expires_in=STALE_EXPIRES_IN
    )
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "fresh-at",
            "id_token": make_id_token(signing_key),
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )

    assert await state._get_userinfo() is None

    assert sum(1 for c in fake_client.get_calls if c["url"] == USERINFO_URL) == 2
    assert bool(_errors(caplog)) is login_unconfirmed
    assert state.has_error is login_unconfirmed


async def test_get_userinfo_new_login_stays_an_error_after_its_refresh_resets_the_session(
    state, fake_client, signing_key, stub_call_event_from_computed_var, caplog
):
    state._login_unconfirmed = True
    state._access_token_data = access_token_data(
        "stale-at", expires_in=STALE_EXPIRES_IN
    )
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        json_data={
            "access_token": "new-at",
            "id_token": make_id_token(signing_key, exp_offset=-10),
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="insufficient_scope"
    )

    assert await state._get_userinfo() is None

    assert not state._login_unconfirmed
    assert any("Fetching userinfo failed" in r.message for r in _errors(caplog))
    assert state.has_error


async def test_is_routine_failure_can_be_extended_by_a_subclass(
    state, monkeypatch, caplog
):
    class StaleConfigError(ValueError):
        pass

    monkeypatch.setattr(
        type(state),
        "_is_routine_failure",
        lambda self, exc: isinstance(exc, StaleConfigError),
    )

    async with state._error_context("Refreshing access token") as errors:
        msg = "host no longer validates"
        raise StaleConfigError(msg)

    assert len(errors) == 1
    assert not _errors(caplog)
    assert not state.has_error


@pytest.mark.parametrize(
    ("access_token", "id_token", "refresh_token", "held"),
    [
        (False, False, False, False),
        (True, False, False, True),
        (False, True, False, True),
        (False, False, True, True),
    ],
)
async def test_holds_any_token_counts_every_stored_token(
    state, signing_key, access_token, id_token, refresh_token, held
):
    if access_token:
        state._access_token_data = access_token_data("at-1")
    if id_token:
        state._id_token = make_id_token(signing_key)
    if refresh_token:
        state._refresh_token = "refresh-1"

    assert await holds_any_token(state) is held


def test_holds_any_token_is_exported_with_the_auth_api():
    assert auth.holds_any_token is holds_any_token


#: A refused refresh, and whether the logout it causes is worth a warning.
_REFRESH_REFUSALS = [
    (400, _LOGOUT_GRANT_REJECTION, False),
    (401, '{"error":"invalid_client"}', True),
    (500, "unavailable", True),
]


def _cache_identity(state, sub: str) -> None:
    """Cache ``sub`` as the identity of the current access token, past its interval."""
    at_metadata = state._access_token_metadata
    state._cached_userinfo = UserinfoCacheEntry(
        userinfo=cast("OIDCUserInfo", {"sub": sub}),
        updated_at=time.time() - USERINFO_CACHE_INTERVAL - 1,
        access_token_hash=at_metadata.sha256_hash(),
    )


@pytest.mark.parametrize("refresh", ["none", "renewed", "refused"])
async def test_userinfo_drops_the_cached_identity_when_userinfo_ends_the_session(
    state, fake_client, signing_key, stub_call_event_from_computed_var, refresh
):
    state._access_token_data = access_token_data(
        "stale-at", expires_in=STALE_EXPIRES_IN
    )
    state._id_token = make_id_token(signing_key)
    _cache_identity(state, "signed-out-user")
    if refresh == "renewed":
        state._refresh_token = "refresh-1"
        fake_client.post_responses[TOKEN_URL] = FakeResponse(
            json_data={
                "access_token": "fresh-at",
                "id_token": make_id_token(signing_key),
                "token_type": "Bearer",
                "expires_in": 3600,
            }
        )
    elif refresh == "refused":
        state._refresh_token = "refresh-1"
        fake_client.post_responses[TOKEN_URL] = FakeResponse(
            status=400, text=_LOGOUT_GRANT_REJECTION
        )
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )

    assert await state.userinfo is None

    assert state._cached_userinfo is None
    _, queued = stub_call_event_from_computed_var.call_args.args
    assert reset_auth_reason(queued, type(state)) == REFRESH_FAILED
    assert not state.has_error


@pytest.mark.usefixtures("revocation_ends_session")
async def test_userinfo_drops_the_cached_identity_of_a_session_ended_at_the_provider(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    state._access_token_data = access_token_data("revoked-at")
    state._id_token = make_id_token(signing_key)
    _cache_identity(state, "signed-out-user")
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )

    assert await state.userinfo is None
    assert await state.userinfo is None

    _, queued = stub_call_event_from_computed_var.call_args.args
    assert reset_auth_reason(queued, type(state)) == SESSION_ENDED_AT_PROVIDER


async def test_userinfo_keeps_the_cached_identity_through_a_userinfo_outage(
    state, fake_client, signing_key, stub_call_event_from_computed_var
):
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    _cache_identity(state, "user-1")
    fake_client.get_responses[USERINFO_URL] = FakeResponse(status=503, text="down")

    assert await state.userinfo == {"sub": "user-1"}

    stub_call_event_from_computed_var.assert_not_called()


@pytest.mark.parametrize(("status", "body", "warns"), _REFRESH_REFUSALS)
async def test_userinfo_rejection_logs_a_routine_refresh_refusal_without_warning(
    state,
    fake_client,
    signing_key,
    stub_call_event_from_computed_var,
    caplog,
    status,
    body,
    warns,
):
    state._access_token_data = access_token_data(
        "stale-at", expires_in=STALE_EXPIRES_IN
    )
    state._id_token = make_id_token(signing_key)
    state._refresh_token = "refresh-1"
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )
    fake_client.post_responses[TOKEN_URL] = FakeResponse(status=status, text=body)

    with caplog.at_level(logging.INFO, logger="reflex_auth.oidc"):
        assert await state._get_userinfo() is None

    (logout,) = [
        r for r in caplog.records if "Userinfo fetch was rejected" in r.message
    ]
    assert logout.levelno == (logging.WARNING if warns else logging.INFO)
    assert bool(_warnings(caplog)) is warns


@pytest.mark.parametrize(("status", "body", "warns"), _REFRESH_REFUSALS)
async def test_invalid_tokens_log_a_routine_refresh_refusal_without_warning(
    state,
    fake_client,
    signing_key,
    stub_call_event_from_computed_var,
    caplog,
    status,
    body,
    warns,
):
    _expired_session(state, signing_key)
    fake_client.post_responses[TOKEN_URL] = FakeResponse(status=status, text=body)

    with caplog.at_level(logging.INFO, logger="reflex_auth.oidc"):
        assert await state._get_userinfo() is None

    (logout,) = [r for r in caplog.records if "Tokens invalid" in r.message]
    assert logout.levelno == (logging.WARNING if warns else logging.INFO)
    assert bool(_warnings(caplog)) is warns


async def test_a_routine_refresh_refusal_is_forgotten_by_the_next_refresh(
    state, fake_client, signing_key
):
    _expired_session(state, signing_key)
    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=400, text=_LOGOUT_GRANT_REJECTION
    )
    assert await state._try_refresh_access_token() == ""
    assert state._refresh_failed_routinely

    fake_client.post_responses[TOKEN_URL] = FakeResponse(
        status=401, text='{"error":"invalid_client"}'
    )
    assert await state._try_refresh_access_token() == ""

    assert not state._refresh_failed_routinely


async def test_redirect_to_login_does_not_look_up_a_session_it_replaces(
    state, fake_client, signing_key, stub_call_event_from_computed_var, monkeypatch
):
    monkeypatch.setattr(UserinfoAuthState, "_use_popup_flow", _no_popup)
    state._access_token_data = access_token_data("revoked-at")
    state._id_token = make_id_token(signing_key)
    _cache_identity(state, "signed-out-user")
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        status=401, text="invalid_token"
    )

    await state.redirect_to_login()

    assert not [c for c in fake_client.get_calls if c["url"] == USERINFO_URL]
    assert [
        reset_auth_reason(call.args[1], UserinfoAuthState)
        for call in stub_call_event_from_computed_var.await_args_list
    ] == [None]


MOCK_SECRET = "m" * 32
MOCK_CLAIMS = {"sub": "mock-user", "email": "mock@example.com", "groups": ["admins"]}


def _carry_mock_cookie(state, value: str) -> None:
    from reflex_auth.mock import MOCK_AUTH_COOKIE

    from reflex.istate.data import RouterData

    state.router = RouterData.from_router_data({
        "pathname": "/",
        "query": {},
        "token": "tok",
        "sid": "sid",
        "headers": {"cookie": f"other=1; {MOCK_AUTH_COOKIE}={value}"},
    })


@pytest.fixture
def mock_auth_on(monkeypatch):
    from reflex_auth.mock import MOCK_AUTH_SECRET_ENV

    monkeypatch.setenv(MOCK_AUTH_SECRET_ENV, MOCK_SECRET)
    monkeypatch.setattr("reflex.utils.exec.is_prod_mode", lambda: False)
    monkeypatch.setattr(
        "reflex_auth.enforcement.get_auth_providers",
        lambda: [UserinfoAuthState],
    )


def _mock_cookie(
    provider: str | None = None,
    secret: str = MOCK_SECRET,
    lifetime: datetime.timedelta = datetime.timedelta(hours=1),
) -> str:
    from reflex_auth.mock import sign_mock_identity

    return sign_mock_identity(
        MOCK_CLAIMS, provider=provider, secret=secret, lifetime=lifetime
    )


def _store_synced_mock_cookie(state, value: str) -> None:
    """Store the value ``/_reflex/cookies/sync`` would have brought in."""
    from reflex_auth.cookie import HTTPCookie

    cookie = cast(HTTPCookie, UserinfoAuthState.__dict__["_mock_identity"])
    cookie.set(state, value, from_browser=True)


async def _resolve(state):
    from reflex_auth.enforcement import resolve_userinfo

    return await resolve_userinfo(state)


@pytest.mark.usefixtures("mock_auth_on")
async def test_a_mock_cookie_signs_the_user_in_without_the_idp(state, fake_client):
    from reflex_auth.user_state import AuthUserState

    _carry_mock_cookie(state, _mock_cookie())

    assert await _resolve(state) == MOCK_CLAIMS
    assert (await state.get_state(AuthUserState)).userinfo == MOCK_CLAIMS
    assert fake_client.get_calls == []


@pytest.mark.usefixtures("mock_auth_on")
async def test_the_provider_itself_stays_signed_out(state):
    _carry_mock_cookie(state, _mock_cookie())

    await _resolve(state)

    assert await state.userinfo is None
    assert not await state.has_any_token


@pytest.mark.usefixtures("mock_auth_on")
async def test_a_mock_identity_stops_when_it_expires(state, monkeypatch):
    _carry_mock_cookie(state, _mock_cookie(lifetime=datetime.timedelta(seconds=30)))
    assert await _resolve(state) == MOCK_CLAIMS

    later = time.time() + 31
    monkeypatch.setattr("reflex_auth.mock.time.time", lambda: later)

    assert await _resolve(state) is None


@pytest.mark.usefixtures("mock_auth_on")
async def test_a_mock_identity_stops_when_prod_mode_starts(state, monkeypatch):
    _carry_mock_cookie(state, _mock_cookie())
    assert await _resolve(state) == MOCK_CLAIMS

    monkeypatch.setattr("reflex.utils.exec.is_prod_mode", lambda: True)

    assert await _resolve(state) is None


@pytest.mark.usefixtures("mock_auth_on")
async def test_a_mock_cookie_for_another_provider_signs_nobody_in(state):
    _carry_mock_cookie(state, _mock_cookie(provider="okta"))

    assert await _resolve(state) is None


@pytest.mark.usefixtures("mock_auth_on")
async def test_a_mock_cookie_naming_the_provider_signs_in_through_it(state):
    _carry_mock_cookie(state, _mock_cookie(provider="test_userinfo"))

    assert await _resolve(state) == MOCK_CLAIMS


@pytest.mark.usefixtures("mock_auth_on")
async def test_a_mock_cookie_signed_with_another_secret_signs_nobody_in(state):
    _carry_mock_cookie(state, _mock_cookie(secret="x" * 32))

    assert await _resolve(state) is None


@pytest.mark.usefixtures("mock_auth_on")
async def test_a_mock_cookie_is_ignored_without_the_secret(state, monkeypatch):
    from reflex_auth.mock import MOCK_AUTH_SECRET_ENV

    _carry_mock_cookie(state, _mock_cookie())
    monkeypatch.delenv(MOCK_AUTH_SECRET_ENV)

    assert await _resolve(state) is None


@pytest.mark.usefixtures("mock_auth_on")
async def test_a_mock_identity_wins_over_a_real_session(
    state, fake_client, signing_key
):
    state._access_token_data = access_token_data("at-1")
    state._id_token = make_id_token(signing_key)
    fake_client.get_responses[USERINFO_URL] = FakeResponse(
        json_data={"sub": "real-user"}
    )
    _carry_mock_cookie(state, _mock_cookie())

    assert await _resolve(state) == MOCK_CLAIMS
    assert fake_client.get_calls == []


@pytest.mark.usefixtures("mock_auth_on")
async def test_swapping_the_mock_user_resets_the_app_state(state, monkeypatch):
    from reflex_auth.mock import sign_mock_identity

    reset = AsyncMock()
    monkeypatch.setattr("reflex_auth.enforcement.reset_app_state", reset)
    _carry_mock_cookie(state, _mock_cookie())
    await _resolve(state)
    await _resolve(state)
    reset.assert_not_awaited()

    other = {"sub": "other-user"}
    _carry_mock_cookie(state, sign_mock_identity(other, secret=MOCK_SECRET))

    assert await _resolve(state) == other
    reset.assert_awaited_once()


@pytest.mark.usefixtures("mock_auth_on")
async def test_a_deleted_mock_cookie_stops_signing_in(state):
    from reflex.istate.data import RouterData

    _store_synced_mock_cookie(state, _mock_cookie())
    state.router = RouterData.from_router_data({
        "pathname": "/",
        "query": {},
        "token": "tok",
        "sid": "sid",
        "headers": {"cookie": "other=1"},
    })

    assert await _resolve(state) is None


@pytest.mark.usefixtures("mock_auth_on")
async def test_a_synced_mock_cookie_signs_in_without_request_cookies(state):
    _store_synced_mock_cookie(state, _mock_cookie())

    assert await _resolve(state) == MOCK_CLAIMS


@pytest.mark.usefixtures("mock_auth_on")
async def test_a_new_mock_user_after_an_expired_one_resets_the_app_state(
    state, monkeypatch
):
    from reflex_auth.mock import sign_mock_identity

    reset = AsyncMock()
    monkeypatch.setattr("reflex_auth.enforcement.reset_app_state", reset)
    _carry_mock_cookie(state, _mock_cookie())
    await _resolve(state)
    _carry_mock_cookie(state, "")
    assert await _resolve(state) is None
    reset.assert_not_awaited()

    _carry_mock_cookie(state, sign_mock_identity({"sub": "next"}, secret=MOCK_SECRET))

    assert await _resolve(state) == {"sub": "next"}
    reset.assert_awaited_once()


@pytest.mark.parametrize("advertised", ["ML-DSA-65", None])
async def test_the_token_requests_ask_for_ml_dsa_only_when_the_issuer_offers_it(
    routed_state, fake_client, monkeypatch, advertised
):
    """Both token requests name the algorithm, and the tokens they get must use it."""
    from reflex_auth.oidc import state as state_module
    from reflex_auth.oidc.utils import ALG_PARAMETER

    async def _offered(issuer, *, client):  # noqa: RUF029
        return advertised

    monkeypatch.setattr(state_module, "requested_id_token_alg", _offered)
    routed_state._refresh_token = "refresh-1"

    exchange = await routed_state._auth_callback_payload_from_request_params({
        "code": "auth-code-1"
    })
    refresh = await routed_state._refresh_access_token_payload()

    assert exchange.get(ALG_PARAMETER) == advertised
    assert refresh.get(ALG_PARAMETER) == advertised
    assert await routed_state._id_token_alg() == advertised
