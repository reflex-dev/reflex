"""The Snowflake and Databricks sign-in providers, and the access-token accessors.

The shared conftest sets ``OIDC_CLIENT_ID`` / ``OIDC_ISSUER_URI``, so every
test here also proves these providers do not fall back to them.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from types import TracebackType
from typing import Any

import pytest
import pytest_asyncio
from reflex_auth.oidc.databricks import DatabricksAuthState
from reflex_auth.oidc.snowflake import SnowflakeAuthState
from reflex_auth.oidc.state import AccessTokenMetadata, UserinfoFetchError

from reflex.istate.manager.token import BaseStateToken

SNOWFLAKE_HOST = "acme-xy12345.snowflakecomputing.com"
STATEMENTS_URL = f"https://{SNOWFLAKE_HOST}/api/v2/statements"
TOKEN_URL = f"https://{SNOWFLAKE_HOST}/oauth/token-request"


class _Response:
    def __init__(self, status: int = 200, json_data: Any = None, text: str = ""):
        self.status = status
        self._json_data = json_data
        self._text = text

    async def json(self) -> Any:
        return self._json_data

    async def text(self) -> str:
        return self._text

    async def __aenter__(self) -> _Response:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None


class _Client:
    def __init__(self) -> None:
        self.post_responses: dict[str, _Response] = {}
        self.post_calls: list[dict[str, Any]] = []

    def get(self, url: str, *, headers: Mapping[str, str] | None = None) -> _Response:
        return _Response(status=404, text=f"unexpected GET {url}")

    def post(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        data: Any = None,
    ) -> _Response:
        self.post_calls.append({
            "url": url,
            "headers": dict(headers or {}),
            "data": data,
        })
        return self.post_responses.get(
            url, _Response(status=404, text=f"unexpected POST {url}")
        )


def _signed(access_token: str, expires_in: int, provider: str = "snowflake") -> str:
    """A token the server got from the token endpoint itself, as its cookie."""
    return (
        AccessTokenMetadata
        .from_exchange({"access_token": access_token, "expires_in": expires_in})
        .signed(provider)
        .to_cookie_value()
    )


async def _issue(  # noqa: RUF029
    state: Any, access_token: str, expires_in: int, refresh_token: str | None = None
) -> None:
    """Hold tokens the server got from the token endpoint itself (a login)."""
    state._access_token_data = _signed(access_token, expires_in)
    if refresh_token:
        state._refresh_token = refresh_token


async def _sign_out(state: Any) -> None:
    """Sign out the way the user does: the provider's logout event."""
    async for _ in state.redirect_to_logout():
        pass


def _forged(access_token: str, expires_at: float = 1e18) -> str:
    """A token the browser handed in, with whatever expiry it likes."""
    return AccessTokenMetadata(
        access_token=access_token, expires_at=expires_at
    ).to_cookie_value()


WHOAMI_ROW = ["JDOE", "ANALYST", "ACME-PROD"]


@pytest.fixture
def client(monkeypatch) -> _Client:
    fake = _Client()
    monkeypatch.setattr(
        SnowflakeAuthState, "_http_client", classmethod(lambda cls: fake)
    )
    return fake


@pytest.fixture
def snowflake_env(monkeypatch) -> None:
    monkeypatch.setenv("SNOWFLAKE_HOST", SNOWFLAKE_HOST)
    monkeypatch.setenv("SNOWFLAKE_OAUTH_CLIENT_ID", "app-client")
    monkeypatch.setenv("SNOWFLAKE_OAUTH_CLIENT_SECRET", "app-secret")
    # A service account's id, which must not be mistaken for the app's.
    monkeypatch.setenv("SNOWFLAKE_CLIENT_ID", "service-client")


@pytest.fixture(autouse=True)
def stub_event_chaining(
    stub_call_event_from_computed_var, stub_chain_event_out_of_band
) -> None:
    return None


@pytest.fixture(autouse=True)
def stub_cookie_sync(monkeypatch) -> None:
    from reflex_auth.cookie import HTTPCookie

    monkeypatch.setattr(
        HTTPCookie, "ensure_handlers_registered", classmethod(lambda cls: None)
    )


@pytest_asyncio.fixture
async def snowflake(mock_event_context, snowflake_env) -> SnowflakeAuthState:
    root = await mock_event_context.state_manager.get_state(
        BaseStateToken(ident=mock_event_context.token, cls=SnowflakeAuthState)
    )
    return await root.get_state(SnowflakeAuthState)


@pytest_asyncio.fixture
async def databricks(mock_event_context) -> DatabricksAuthState:
    root = await mock_event_context.state_manager.get_state(
        BaseStateToken(ident=mock_event_context.token, cls=DatabricksAuthState)
    )
    return await root.get_state(DatabricksAuthState)


# Databricks


async def test_databricks_reads_its_own_client_not_the_service_principal(
    databricks, monkeypatch
):
    monkeypatch.setenv("DATABRICKS_CLIENT_ID", "service-principal")
    monkeypatch.setenv("DATABRICKS_OAUTH_CLIENT_ID", "app-client")

    assert await databricks._client_id() == "app-client"


async def test_databricks_has_no_client_without_its_own_setting(
    databricks, monkeypatch
):
    monkeypatch.setenv("DATABRICKS_CLIENT_ID", "service-principal")

    with pytest.raises(RuntimeError, match="client ID not configured"):
        await databricks._client_id()


@pytest.mark.parametrize(
    "host",
    [
        "dbc-1234.cloud.databricks.com",
        "https://dbc-1234.cloud.databricks.com",
        "https://dbc-1234.cloud.databricks.com/",
    ],
)
async def test_databricks_issuer_is_the_workspace_oidc_root(
    databricks, monkeypatch, host
):
    monkeypatch.setenv("DATABRICKS_HOST", host)

    assert (
        await databricks._issuer_uri() == "https://dbc-1234.cloud.databricks.com/oidc"
    )


async def test_databricks_issuer_needs_a_host(databricks, monkeypatch):
    monkeypatch.delenv("DATABRICKS_HOST", raising=False)

    with pytest.raises(RuntimeError, match="DATABRICKS_HOST"):
        await databricks._issuer_uri()


def test_databricks_requests_api_access_and_a_refresh_token() -> None:
    scopes = DatabricksAuthState.get_fields()["_requested_scopes"].default
    assert set(str(scopes).split()) >= {"all-apis", "offline_access", "openid"}


# Snowflake


async def test_snowflake_reads_its_own_client(snowflake):
    assert await snowflake._client_id() == "app-client"
    assert await snowflake._client_secret() == "app-secret"


async def test_snowflake_endpoints_are_fixed_under_oauth(snowflake):
    assert await snowflake._issuer_endpoint("authorization_endpoint") == (
        f"https://{SNOWFLAKE_HOST}/oauth/authorize"
    )
    assert await snowflake._issuer_endpoint("token_endpoint") == TOKEN_URL
    for service in ("userinfo_endpoint", "end_session_endpoint", "jwks_uri"):
        assert await snowflake._issuer_endpoint(service) == ""


async def test_snowflake_host_from_account(snowflake, monkeypatch):
    monkeypatch.delenv("SNOWFLAKE_HOST")
    monkeypatch.setenv("SNOWFLAKE_ACCOUNT", "acme-xy12345")

    assert await snowflake._issuer_uri() == f"https://{SNOWFLAKE_HOST}/oauth"


async def test_snowflake_accepts_only_a_token_the_server_obtained(snowflake):
    assert not await snowflake._validate_tokens()
    # Handed in by the browser (cookie jar or popup), e.g. a token Snowflake
    # issued to another OAuth client in the account: never accepted.
    snowflake._access_token_data = _forged("at-from-another-client")
    assert not await snowflake._validate_tokens()

    await _issue(snowflake, "at-1", 600)
    assert await snowflake._validate_tokens()


async def test_snowflake_token_expiry_is_the_servers_not_the_cookies(snowflake):
    await _issue(snowflake, "at-1", -10)
    assert not await snowflake._validate_tokens()

    # Rewriting the cookie's expiry does not revive it, signature or not.
    signed = AccessTokenMetadata.from_cookie_value(snowflake._access_token_data)
    assert signed is not None
    snowflake._access_token_data = AccessTokenMetadata(
        access_token="at-1", expires_at=1e18, signature=signed.signature
    ).to_cookie_value()
    assert not await snowflake._validate_tokens()
    snowflake._access_token_data = _forged("at-1")
    assert not await snowflake._validate_tokens()


async def test_snowflake_refuses_a_signature_for_another_token(snowflake):
    signed = AccessTokenMetadata.from_cookie_value(_signed("at-1", 600))
    assert signed is not None
    snowflake._access_token_data = AccessTokenMetadata(
        access_token="at-other",
        expires_at=signed.expires_at,
        signature=signed.signature,
    ).to_cookie_value()

    assert not await snowflake._validate_tokens()


async def test_snowflake_refuses_a_token_signed_for_another_provider(snowflake):
    # A Databricks token this server obtained is not a Snowflake session.
    snowflake._access_token_data = _signed("at-1", 600, provider="databricks")

    assert not await snowflake._validate_tokens()


async def test_sign_out_clears_the_tokens(snowflake):
    await _issue(snowflake, "at-1", 600, refresh_token="rt-1")

    await _sign_out(snowflake)

    assert not await snowflake._access_token
    assert not snowflake._refresh_token


async def test_a_copy_kept_from_before_sign_out_verifies_until_it_expires(snowflake):
    # Signatures are stateless: signing out clears this browser's cookies, but
    # a copy of the token taken before it (another tab that has not synced, a
    # stolen cookie) still verifies until the expiry Snowflake reported, as an
    # ID token does for the other providers.
    await _issue(snowflake, "at-1", 600)
    data = snowflake._access_token_data

    await _sign_out(snowflake)
    snowflake._access_token_data = data

    assert await snowflake._validate_tokens()


async def test_snowflake_identity_comes_from_the_sql_api(snowflake, client):
    await _issue(snowflake, "at-1", 600)
    client.post_responses[STATEMENTS_URL] = _Response(json_data={"data": [WHOAMI_ROW]})

    userinfo = await snowflake._get_userinfo()

    assert userinfo == {
        "sub": "JDOE@ACME-PROD",
        "name": "JDOE",
        "preferred_username": "JDOE",
        "role": "ANALYST",
        "account": "ACME-PROD",
    }
    [call] = client.post_calls
    assert call["headers"]["Authorization"] == "Bearer at-1"
    assert call["headers"]["X-Snowflake-Authorization-Token-Type"] == "OAUTH"
    statement = json.loads(call["data"])["statement"]
    assert "CURRENT_USER()" in statement
    assert "CURRENT_ACCOUNT_NAME()" in statement


@pytest.mark.parametrize(
    "row", [["JDOE", "ANALYST"], [None, "ANALYST", "ACME-PROD"], ["JDOE", "R", None]]
)
async def test_snowflake_identity_needs_a_user_and_an_account(snowflake, client, row):
    await _issue(snowflake, "at-1", 600)
    client.post_responses[STATEMENTS_URL] = _Response(json_data={"data": [row]})

    with pytest.raises(UserinfoFetchError):
        await snowflake._fetch_userinfo()


async def test_snowflake_forged_token_never_reaches_the_sql_api(snowflake, client):
    snowflake._access_token_data = _forged("at-from-another-client")
    client.post_responses[STATEMENTS_URL] = _Response(json_data={"data": [WHOAMI_ROW]})

    assert await snowflake._get_userinfo() is None
    assert all(call["url"] != STATEMENTS_URL for call in client.post_calls)


async def test_snowflake_userinfo_resolves_without_an_id_token(snowflake, client):
    # Read through the cached var the gate and AuthUserState use, not the
    # uncached lookup under it.
    await _issue(snowflake, "at-1", 600)
    client.post_responses[STATEMENTS_URL] = _Response(json_data={"data": [WHOAMI_ROW]})

    userinfo = await snowflake.userinfo

    assert userinfo is not None
    assert userinfo["sub"] == "JDOE@ACME-PROD"


@pytest.fixture
def audits(monkeypatch) -> list[tuple[Any, Any]]:
    recorded: list[tuple[Any, Any]] = []

    async def audit(self, action, outcome, **_kwargs):  # noqa: RUF029
        recorded.append((action, outcome))

    monkeypatch.setattr(SnowflakeAuthState, "_audit", audit)
    return recorded


async def test_snowflake_popup_login_is_accepted_without_an_id_token(
    snowflake, client, audits
):
    from reflex_auth.audit import AuditAction, AuditOutcome

    client.post_responses[STATEMENTS_URL] = _Response(json_data={"data": [WHOAMI_ROW]})
    # The popup's own callback obtained and signed it.
    data = _signed("at-1", 600)

    await snowflake.on_iframe_auth_success({
        "data": {
            "type": "post_auth_snowflake",
            "access_token": data,
            "refresh_token": "rt-1",
        }
    })

    assert (AuditAction.LOGIN_COMPLETED, AuditOutcome.SUCCESS) in audits


async def test_snowflake_popup_handoff_refuses_a_token_the_server_did_not_obtain(
    snowflake, client, audits
):
    from reflex_auth.audit import AuditAction, AuditOutcome

    client.post_responses[STATEMENTS_URL] = _Response(json_data={"data": [WHOAMI_ROW]})

    await snowflake.on_iframe_auth_success({
        "data": {
            "type": "post_auth_snowflake",
            "access_token": _forged("at-from-another-client"),
            "id_token": "not.a.jwt",
        }
    })

    assert (AuditAction.LOGIN_COMPLETED, AuditOutcome.FAILURE) in audits
    assert not await snowflake._access_token
    assert all(call["url"] != STATEMENTS_URL for call in client.post_calls)


async def test_snowflake_drops_an_id_token_it_cannot_verify(snowflake, client):
    snowflake._id_token = "from.the.cookie.jar"
    data = _signed("at-1", 600)

    await snowflake._set_tokens(access_token=data, id_token="not.a.jwt")

    assert not snowflake._id_token
    assert await snowflake._validate_tokens()
    # No attempt to verify it against a discovery document Snowflake lacks.
    assert client.post_calls == []


def test_a_provider_class_keeps_its_own_annotations() -> None:
    # Its module has no ``from __future__ import annotations``: on 3.14 the
    # cookie metaclass used to replace the class body's lazy annotations with
    # an empty dict, and the ClassVar became a per-session backend var.
    from reflex_auth._fields import get_backend_var_names

    assert "_identity_query_timeout" not in get_backend_var_names(SnowflakeAuthState)


async def test_snowflake_identity_query_timeout_is_configurable(
    snowflake, client, monkeypatch
):
    await _issue(snowflake, "at-1", 600)
    client.post_responses[STATEMENTS_URL] = _Response(json_data={"data": [WHOAMI_ROW]})

    await snowflake._fetch_userinfo()
    monkeypatch.setattr(SnowflakeAuthState, "_identity_query_timeout", 3)
    await snowflake._fetch_userinfo()

    timeouts = [json.loads(call["data"])["timeout"] for call in client.post_calls]
    assert timeouts == [10, 3]


async def test_snowflake_identity_query_failure_carries_its_status(snowflake, client):
    await _issue(snowflake, "at-1", 600)
    client.post_responses[STATEMENTS_URL] = _Response(status=401, text="expired")

    with pytest.raises(UserinfoFetchError) as raised:
        await snowflake._fetch_userinfo()
    assert raised.value.status == 401


# Host settings


@pytest.mark.parametrize(
    ("value", "host"),
    [
        ("acme-xy12345.snowflakecomputing.com", "acme-xy12345.snowflakecomputing.com"),
        ("acme-xy12345.snowflakecomputing.com/", "acme-xy12345.snowflakecomputing.com"),
        (
            "https://Acme-XY12345.snowflakecomputing.com",
            "acme-xy12345.snowflakecomputing.com",
        ),
        (
            "https://acme.snowflakecomputing.com:8443/",
            "acme.snowflakecomputing.com:8443",
        ),
        (
            "myorg-my_account.snowflakecomputing.com",
            "myorg-my_account.snowflakecomputing.com",
        ),
        ("  dbc-1234.cloud.databricks.com  ", "dbc-1234.cloud.databricks.com"),
    ],
)
def test_env_host_accepts_a_host_or_an_https_origin(monkeypatch, value, host) -> None:
    from reflex_auth.oidc._vendor import env_host

    monkeypatch.setenv("SOME_HOST", value)
    assert env_host("SOME_HOST") == host


@pytest.mark.parametrize(
    "value",
    [
        "evil.example.com#@acme.snowflakecomputing.com",
        "acme.snowflakecomputing.com/oauth",
        "acme.snowflakecomputing.com?x=1",
        "https://acme.snowflakecomputing.com/path",
        "https://acme.snowflakecomputing.com?x=1",
        "https://user@acme.snowflakecomputing.com",
        "http://acme.snowflakecomputing.com",
        "ftp://acme.snowflakecomputing.com",
        "//acme.snowflakecomputing.com",
        "acme.snowflakecomputing.com:99999",
        "acme snowflakecomputing.com",
    ],
)
def test_env_host_refuses_anything_but_a_host(monkeypatch, value) -> None:
    from reflex_auth.oidc._vendor import env_host

    monkeypatch.setenv("SOME_HOST", value)
    with pytest.raises(ValueError, match="SOME_HOST"):
        env_host("SOME_HOST")


async def test_snowflake_account_is_not_a_host_with_a_port(snowflake, monkeypatch):
    monkeypatch.delenv("SNOWFLAKE_HOST")
    monkeypatch.setenv("SNOWFLAKE_ACCOUNT", "acme-xy12345:443")

    with pytest.raises(ValueError, match="SNOWFLAKE_ACCOUNT"):
        await snowflake._issuer_uri()


# _get_access_token / current_access_token


async def test_get_access_token_returns_a_live_token(snowflake, client):
    await _issue(snowflake, "at-1", 3600)

    assert await snowflake._get_access_token() == "at-1"
    assert client.post_calls == []


async def test_get_access_token_is_empty_when_signed_out(snowflake, client):
    assert await snowflake._get_access_token() == ""
    assert client.post_calls == []


async def test_get_access_token_is_empty_for_an_expired_token_it_cannot_refresh(
    snowflake,
):
    await _issue(snowflake, "at-1", -10)

    assert await snowflake._get_access_token() == ""


async def test_get_access_token_refreshes_a_token_about_to_expire(snowflake, client):
    await _issue(snowflake, "at-1", 5)
    snowflake._refresh_token = "rt-1"
    client.post_responses[TOKEN_URL] = _Response(
        json_data={"access_token": "at-2", "token_type": "Bearer", "expires_in": 600}
    )

    assert await snowflake._get_access_token() == "at-2"
    [call] = client.post_calls
    assert call["url"] == TOKEN_URL
    assert call["data"]["refresh_token"] == "rt-1"
    assert call["headers"]["Authorization"].startswith("Basic ")
    # The refreshed token is the server's own, so the stored copy yields it too.
    assert await SnowflakeAuthState.current_access_token() == "at-2"


async def test_get_access_token_refreshes_a_token_signed_with_another_key(
    snowflake, client, monkeypatch
):
    from reflex_auth.oidc.token_signing import reset_signing_keys

    # E.g. signed before a restart without REFLEX_SECRET_KEY, or by a worker
    # that generated its own key: the refresh is a server exchange, so its
    # token is signed with this process's key.
    monkeypatch.setenv("REFLEX_SECRET_KEY", "an-earlier-key-" + "1" * 32)
    reset_signing_keys()
    snowflake._access_token_data = _signed("at-1", 3600)
    monkeypatch.setenv("REFLEX_SECRET_KEY", "the-current-key-" + "2" * 32)
    reset_signing_keys()
    snowflake._refresh_token = "rt-1"
    client.post_responses[TOKEN_URL] = _Response(
        json_data={"access_token": "at-2", "token_type": "Bearer", "expires_in": 600}
    )

    assert await snowflake._get_access_token() == "at-2"


def _use_signing_key(monkeypatch, key: str) -> None:
    """Sign as a process (a restarted one, or another worker) with this key."""
    from reflex_auth.oidc.token_signing import reset_signing_keys

    monkeypatch.setenv("REFLEX_SECRET_KEY", key * 32)
    reset_signing_keys()


def _reconnect(state: Any) -> Any:
    """What the server queues when a reconnecting browser reports its token hash."""
    at_metadata = state._access_token_metadata
    key = type(state).latest_access_token_hash_ls._js_expr.rpartition(".")[2]
    state._last_access_token_hash = at_metadata.sha256_hash()
    state._last_refresh_queued_entry = None
    return state._handle_latest_access_token_hash_ls_in_delta({
        state.get_full_name(): {key: at_metadata.sha256_hash()}
    })


def _refresh_delay_ms(spec: Any) -> int:
    """The delay the browser waits before it asks for the refresh."""
    import re

    found = re.search(r"trigger_refresh\((\d+)\);[^;]*$", str(spec.args))
    assert found is not None, spec.args
    return int(found[1])


@pytest.fixture
def databricks_tokens(monkeypatch) -> _Client:
    """A Databricks token endpoint; its sessions are proven by the ID token."""
    from unittest.mock import AsyncMock

    fake = _Client()
    monkeypatch.setattr(
        DatabricksAuthState, "_http_client", classmethod(lambda cls: fake)
    )
    monkeypatch.setattr(
        DatabricksAuthState, "_issuer_endpoint", AsyncMock(return_value=TOKEN_URL)
    )
    monkeypatch.setattr(
        DatabricksAuthState, "_validate_tokens", AsyncMock(return_value=True)
    )
    monkeypatch.setenv("DATABRICKS_HOST", "dbc-1234.cloud.databricks.com")
    monkeypatch.setenv("DATABRICKS_OAUTH_CLIENT_ID", "app-client")
    fake.post_responses[TOKEN_URL] = _Response(
        json_data={"access_token": "at-2", "token_type": "Bearer", "expires_in": 3600}
    )
    return fake


async def test_a_reconnect_renews_a_token_signed_with_another_key(
    databricks, databricks_tokens, stub_call_event_from_computed_var, monkeypatch
):
    import asyncio

    _use_signing_key(monkeypatch, "a")
    databricks._access_token_data = _signed("at-1", 3600, "databricks")
    databricks._refresh_token = "rt-1"
    _use_signing_key(monkeypatch, "b")
    assert await DatabricksAuthState.current_access_token() == ""

    _reconnect(databricks)
    await asyncio.gather(*databricks._tasks)
    [queued] = stub_call_event_from_computed_var.await_args.args[1]
    assert queued.handler.fn is DatabricksAuthState.trigger_access_token_refresh.fn
    # Soon, not near the hour-long expiry, and through the browser: its script
    # syncs the cookies first and lets one tab at a time refresh.
    script = await databricks.trigger_access_token_refresh()
    assert _refresh_delay_ms(script) <= 60_000
    assert databricks_tokens.post_calls == []

    await databricks.do_access_token_refresh()

    [call] = databricks_tokens.post_calls
    assert call["data"]["refresh_token"] == "rt-1"
    assert await DatabricksAuthState.current_access_token() == "at-2"


async def test_an_identity_lookup_does_not_renew_the_token_itself(
    databricks, databricks_tokens, monkeypatch
):
    # Every tab looks its identity up when it reconnects after a restart, so
    # renewing here would spend the same refresh token once per tab.
    from unittest.mock import AsyncMock

    _use_signing_key(monkeypatch, "a")
    databricks._access_token_data = _signed("at-1", 3600, "databricks")
    databricks._refresh_token = "rt-1"
    _use_signing_key(monkeypatch, "b")
    for name, value in (
        ("_fetch_userinfo", {"sub": "u-1"}),
        ("_userinfo_is_for_id_token", True),
    ):
        monkeypatch.setattr(DatabricksAuthState, name, AsyncMock(return_value=value))

    assert await databricks._get_userinfo() == {"sub": "u-1"}

    assert databricks_tokens.post_calls == []


async def test_workers_with_different_keys_do_not_renew_in_turn_forever(
    databricks, databricks_tokens, monkeypatch
):
    _use_signing_key(monkeypatch, "a")
    databricks._access_token_data = _signed("at-1", 3600, "databricks")
    databricks._refresh_token = "rt-1"
    _use_signing_key(monkeypatch, "b")
    await databricks.do_access_token_refresh()
    assert len(databricks_tokens.post_calls) == 1

    # Another tab's worker renewed it in turn, and this tab adopted the cookies.
    _use_signing_key(monkeypatch, "a")
    databricks._access_token_data = _signed("at-3", 3600, "databricks")
    _use_signing_key(monkeypatch, "b")
    await databricks.do_access_token_refresh()
    assert len(databricks_tokens.post_calls) == 1
    script = await databricks.trigger_access_token_refresh()
    assert _refresh_delay_ms(script) > 60_000

    # A restart since then has a new key, so it may renew once more.
    _use_signing_key(monkeypatch, "c")
    await databricks.do_access_token_refresh()
    assert len(databricks_tokens.post_calls) == 2

    # This tab itself moving between those workers does not start over.
    for key in "bcbc":
        _use_signing_key(monkeypatch, key)
        await databricks.do_access_token_refresh()
    assert len(databricks_tokens.post_calls) == 2


async def test_a_new_session_may_renew_with_a_key_the_last_one_used(
    databricks, databricks_tokens, monkeypatch
):
    for expected_calls in (1, 2):
        _use_signing_key(monkeypatch, "a")
        databricks._access_token_data = _signed("at-1", 3600, "databricks")
        databricks._refresh_token = "rt-1"
        _use_signing_key(monkeypatch, "b")
        await databricks.do_access_token_refresh()
        assert len(databricks_tokens.post_calls) == expected_calls
        databricks._reset_auth()


@pytest.mark.parametrize(
    "failure", [503, 429, 403, 401, 400, "unreachable", "no metadata"]
)
@pytest.mark.parametrize("due", [False, True])
async def test_an_outage_ends_the_session_only_when_the_token_is_due(
    databricks,
    databricks_tokens,
    stub_chain_event_out_of_band,
    monkeypatch,
    failure,
    due,
):
    from unittest.mock import AsyncMock

    import httpx2

    _use_signing_key(monkeypatch, "a")
    databricks._access_token_data = _signed("at-1", 5 if due else 3600, "databricks")
    databricks._refresh_token = "rt-1"
    _use_signing_key(monkeypatch, "b")
    if failure == "unreachable":

        def post(*args, **kwargs):
            msg = "down"
            raise httpx2.ConnectError(msg)

        monkeypatch.setattr(databricks_tokens, "post", post)
    elif failure == "no metadata":
        # A restarted process has to fetch the issuer's metadata again.
        monkeypatch.setattr(
            DatabricksAuthState,
            "_issuer_endpoint",
            AsyncMock(side_effect=RuntimeError("Failed to fetch OIDC metadata")),
        )
    else:
        databricks_tokens.post_responses[TOKEN_URL] = _Response(
            status=failure, text='{"error": "temporarily_unavailable"}'
        )

    queued = await databricks.do_access_token_refresh()

    if due:
        # The scheduled refresh: a failure ends the session, as it always has.
        assert queued is None
        assert any(
            getattr(call.args[1], "handler", None) is not None
            and call.args[1].handler.fn is DatabricksAuthState.reset_auth.fn
            for call in stub_chain_event_out_of_band.await_args_list
        )
        return
    stub_chain_event_out_of_band.assert_not_awaited()
    assert databricks._refresh_token == "rt-1"
    assert queued.handler.fn is DatabricksAuthState.trigger_access_token_refresh.fn
    script = await databricks.trigger_access_token_refresh()
    assert _refresh_delay_ms(script) > 60_000


async def test_a_token_signed_here_is_not_renewed_early(databricks, databricks_tokens):
    databricks._access_token_data = _signed("at-1", 3600, "databricks")
    databricks._refresh_token = "rt-1"

    script = await databricks.trigger_access_token_refresh()
    assert _refresh_delay_ms(script) > 60_000
    await databricks.do_access_token_refresh()

    assert databricks_tokens.post_calls == []


async def test_a_token_from_another_app_is_replaced_not_signed(
    databricks, databricks_tokens
):
    # The browser put a token here that this server never obtained. The refresh
    # token decides whose token comes back; the foreign one is never signed.
    databricks._access_token_data = _forged("at-from-another-app")

    await databricks.do_access_token_refresh()
    assert databricks_tokens.post_calls == []
    assert await DatabricksAuthState.current_access_token() == ""

    databricks._refresh_token = "rt-1"
    await databricks.do_access_token_refresh()
    assert await DatabricksAuthState.current_access_token() == "at-2"


@pytest.mark.parametrize(
    "response",
    [
        _Response(status=400, text='{"error": "invalid_grant"}'),
        # The refresh token may have been spent, with nothing to show for it.
        _Response(json_data={"token_type": "Bearer"}),
    ],
    ids=["rejected", "no token"],
)
async def test_a_refresh_token_that_no_longer_works_ends_the_session(
    databricks, databricks_tokens, stub_chain_event_out_of_band, monkeypatch, response
):
    _use_signing_key(monkeypatch, "a")
    databricks._access_token_data = _signed("at-1", 3600, "databricks")
    databricks._refresh_token = "rt-1"
    _use_signing_key(monkeypatch, "b")
    databricks_tokens.post_responses[TOKEN_URL] = response

    await databricks.do_access_token_refresh()

    [reset] = [call.args[1] for call in stub_chain_event_out_of_band.await_args_list]
    assert reset.handler.fn is DatabricksAuthState.reset_auth.fn


async def test_get_access_token_never_returns_a_forged_token(snowflake, client):
    snowflake._access_token_data = _forged("at-from-another-client")

    assert await snowflake._get_access_token() == ""


async def test_current_access_token_reads_the_events_own_state(snowflake):
    await _issue(snowflake, "at-1", 3600)

    assert await SnowflakeAuthState.current_access_token() == "at-1"


async def test_current_access_token_does_not_refresh(snowflake, client):
    # It reads a stored tree whose writes may never be delivered, so a refresh
    # there could lose a rotated refresh token.
    await _issue(snowflake, "at-1", 5)
    snowflake._refresh_token = "rt-1"

    assert await SnowflakeAuthState.current_access_token() == "at-1"
    assert client.post_calls == []


async def test_current_access_token_reads_an_expired_token_as_signed_out(
    snowflake, client
):
    await _issue(snowflake, "at-1", -10)
    snowflake._refresh_token = "rt-1"

    assert await SnowflakeAuthState.current_access_token() == ""
    assert client.post_calls == []


async def test_current_access_token_reads_a_forged_token_as_signed_out(snowflake):
    snowflake._access_token_data = _forged("at-from-another-client")

    assert await SnowflakeAuthState.current_access_token() == ""


async def test_get_access_token_rechecks_expiry_after_a_failed_refresh(
    snowflake, client, monkeypatch
):
    import time

    await _issue(snowflake, "at-1", 5, refresh_token="rt-1")
    real_time = time.time

    async def refresh_outlasting_the_token(self) -> str:  # noqa: RUF029
        monkeypatch.setattr(time, "time", lambda: real_time() + 10)
        return ""

    monkeypatch.setattr(
        SnowflakeAuthState, "_try_refresh_access_token", refresh_outlasting_the_token
    )

    assert await snowflake._get_access_token() == ""


async def test_a_stale_copy_failing_its_refresh_keeps_the_live_session(
    snowflake, client
):
    from reflex_auth.oidc.state import REFRESH_FAILED

    # The browser refreshes, and the provider rotates the refresh token.
    await _issue(snowflake, "at-1", 5, refresh_token="rt-1")
    stale_access, stale_refresh = snowflake._access_token_data, "rt-1"
    client.post_responses[TOKEN_URL] = _Response(
        json_data={
            "access_token": "at-2",
            "refresh_token": "rt-2",
            "token_type": "Bearer",
            "expires_in": 600,
        }
    )
    assert await snowflake._get_access_token() == "at-2"
    live = snowflake._access_token_data

    # A copy still holding the old tokens (the MCP session, a tab that did not
    # sync) fails its own refresh and resets.
    snowflake._access_token_data = stale_access
    snowflake._refresh_token = stale_refresh
    await snowflake.reset_auth(REFRESH_FAILED)

    snowflake._access_token_data = live
    assert await snowflake._validate_tokens()


async def test_tearing_down_a_copy_of_the_tokens_keeps_their_session(snowflake):
    # What the MCP session does when it ends.
    await _issue(snowflake, "at-1", 600, refresh_token="rt-1")
    data = snowflake._access_token_data

    await snowflake._reset_session()
    snowflake._access_token_data = data

    assert await snowflake._validate_tokens()


# Access-token cookie


@pytest.mark.parametrize(
    ("cookie", "metadata"),
    [
        pytest.param(
            "access_token=at-1&expires_at=100.0&sig=c2ln",
            AccessTokenMetadata("at-1", expires_at=100.0, signature="c2ln"),
            id="signed",
        ),
        pytest.param(
            "access_token=at-1&expires_at=100.0",
            AccessTokenMetadata("at-1", expires_at=100.0),
            id="unsigned",
        ),
        pytest.param(
            "access_token=at-1&expires_at=inf",
            AccessTokenMetadata("at-1", expires_at=float("inf")),
            id="no-expiry",
        ),
        pytest.param(
            "access_token=a%2Bb%2Fc%3D&expires_at=100.0",
            AccessTokenMetadata("a+b/c=", expires_at=100.0),
            id="reserved-characters",
        ),
    ],
)
def test_the_access_token_cookie_format_is_stable(
    cookie: str, metadata: AccessTokenMetadata
) -> None:
    # Browsers hold cookies written in this format, so it is spelled out here
    # rather than built from the constants the code uses.
    assert metadata.to_cookie_value() == cookie
    assert AccessTokenMetadata.from_cookie_value(cookie) == metadata


# Signing keys


def test_a_rotated_key_still_verifies_while_it_is_in_the_ring(monkeypatch) -> None:
    from reflex_auth.oidc.token_signing import (
        reset_signing_keys,
        sign_access_token,
        verify_access_token,
    )

    old, new = "the-old-key-" + "1" * 32, "the-new-key-" + "2" * 32
    monkeypatch.setenv("REFLEX_SECRET_KEY", old)
    reset_signing_keys()
    signature = sign_access_token("snowflake", "at-1", "100.0")

    # Newest first: signs with the new key, still verifies the old one.
    monkeypatch.setenv("REFLEX_SECRET_KEY", f"{new},{old}")
    reset_signing_keys()
    assert verify_access_token("snowflake", "at-1", "100.0", signature)
    assert sign_access_token("snowflake", "at-1", "100.0") != signature

    # Dropped from the ring: no longer verifies.
    monkeypatch.setenv("REFLEX_SECRET_KEY", new)
    reset_signing_keys()
    assert not verify_access_token("snowflake", "at-1", "100.0", signature)


@pytest.mark.parametrize("signature", ["", "garbage!!", "A" * 200, "AAAA"])
def test_a_malformed_signature_does_not_verify(signature) -> None:
    from reflex_auth.oidc.token_signing import verify_access_token

    assert not verify_access_token("snowflake", "at-1", "100.0", signature)


def test_a_short_secret_key_is_refused(monkeypatch) -> None:
    from reflex_auth.oidc.token_signing import reset_signing_keys, sign_access_token

    monkeypatch.setenv("REFLEX_SECRET_KEY", "too-short")
    reset_signing_keys()
    with pytest.raises(ValueError, match="32 bytes"):
        sign_access_token("snowflake", "at-1", "100.0")


def test_without_a_secret_key_a_process_key_is_generated(monkeypatch, caplog) -> None:
    import sys

    from reflex_auth.oidc.token_signing import (
        reset_signing_keys,
        sign_access_token,
        verify_access_token,
    )

    # A Reflex release without signed sessions (newer ones generate the key
    # themselves, which the next test covers).
    monkeypatch.setitem(sys.modules, "reflex_base.session", None)
    monkeypatch.delenv("REFLEX_SECRET_KEY", raising=False)
    reset_signing_keys()
    with caplog.at_level("WARNING"):
        signature = sign_access_token("snowflake", "at-1", "100.0")

    assert verify_access_token("snowflake", "at-1", "100.0", signature)
    assert "REFLEX_SECRET_KEY is not set" in caplog.text


def test_signing_reads_the_key_through_reflex_when_it_has_signed_sessions(
    monkeypatch,
) -> None:
    import sys
    import types

    from reflex_auth.oidc.token_signing import reset_signing_keys, sign_access_token

    reflex_key = "reflex-generated-key-" + "3" * 32
    fake = types.ModuleType("reflex_base.session")
    fake.ensure_secret_key = lambda: reflex_key  # pyright: ignore[reportAttributeAccessIssue]
    monkeypatch.setitem(sys.modules, "reflex_base.session", fake)
    monkeypatch.delenv("REFLEX_SECRET_KEY", raising=False)
    reset_signing_keys()
    via_reflex = sign_access_token("snowflake", "at-1", "100.0")

    monkeypatch.delitem(sys.modules, "reflex_base.session")
    monkeypatch.setenv("REFLEX_SECRET_KEY", reflex_key)
    reset_signing_keys()
    assert sign_access_token("snowflake", "at-1", "100.0") == via_reflex


async def test_current_access_token_needs_an_event() -> None:
    with pytest.raises(LookupError):
        await SnowflakeAuthState.current_access_token()


@pytest.mark.parametrize("provider", [SnowflakeAuthState, DatabricksAuthState])
def test_the_token_accessors_are_not_events_the_browser_can_call(provider) -> None:
    assert "_get_access_token" not in provider.event_handlers
    assert "get_access_token" not in provider.event_handlers
    assert "current_access_token" not in provider.event_handlers
    assert "_issued_access_token_expiry" not in provider.event_handlers
