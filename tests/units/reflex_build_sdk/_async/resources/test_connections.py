from __future__ import annotations

import datetime
from collections.abc import AsyncIterator
from types import SimpleNamespace
from urllib.parse import parse_qsl

import pytest
from reflex_build_sdk import (
    AsyncReflexBuild,
    BadRequestError,
    ConflictError,
    InternalServerError,
    MissingTokenError,
)
from reflex_build_sdk._async.resources import connections as connections_module
from reflex_build_sdk.types import (
    ConnectionProvider,
    ConnectionStatus,
    ConnectLink,
    Credential,
)

from tests.units.reflex_build_sdk.conftest import (
    AsyncMockTransport,
    MockAPI,
    json_body,
    reply,
)

APP_ID = "5f0c5e0e-8f6a-4d57-9a55-3c1c1d7b6a01"
CONNECTIONS_PATH = f"/api/v1/apps/{APP_ID}/connections"
PROVIDER_PATH = f"{CONNECTIONS_PATH}/openai"
END_USER = "auth0|visitor-7"
UTC = datetime.UTC
NOON = datetime.datetime(2026, 9, 17, 12, tzinfo=UTC)


@pytest.fixture
async def client(mock_api: MockAPI) -> AsyncIterator[AsyncReflexBuild]:
    """A client talking to the mock API.

    Args:
        mock_api: The mock API.

    Yields:
        The client.
    """
    async with AsyncReflexBuild(
        token="test-token", transport=AsyncMockTransport(mock_api)
    ) as client:
        yield client


async def test_providers(client: AsyncReflexBuild, mock_api: MockAPI):
    mock_api.add(
        "GET",
        "/api/v1/connections/providers",
        reply(
            200,
            json=[
                {
                    "id": "openai",
                    "display_name": "OpenAI",
                    "broker": "nango",
                    "logo_url": None,
                }
            ],
        ),
    )
    assert await client.apps.connections.providers() == [
        ConnectionProvider(
            id="openai", display_name="OpenAI", broker="nango", logo_url=None
        )
    ]


async def test_list(client: AsyncReflexBuild, mock_api: MockAPI):
    mock_api.add(
        "GET",
        CONNECTIONS_PATH,
        reply(
            200,
            json=[
                {
                    "provider": "openai",
                    "connected": True,
                    "broker": "nango",
                    "connected_at": "2026-09-17T12:00:00+00:00",
                }
            ],
        ),
    )
    assert await client.apps.connections.list(APP_ID) == [
        ConnectionStatus(
            provider="openai", connected=True, broker="nango", connected_at=NOON
        )
    ]


async def test_status_reads_the_apps_own_connection(
    client: AsyncReflexBuild, mock_api: MockAPI
):
    mock_api.add(
        "GET",
        f"{PROVIDER_PATH}/status",
        reply(200, json={"provider": "openai", "connected": False}),
    )
    assert await client.apps.connections.status(APP_ID, "openai") == ConnectionStatus(
        provider="openai", connected=False
    )
    # Absent, not empty: the API reads a missing header as the app's own connection.
    assert "X-End-User" not in mock_api.requests[0].headers


async def test_status_names_a_user(client: AsyncReflexBuild, mock_api: MockAPI):
    mock_api.add(
        "GET",
        f"{PROVIDER_PATH}/status",
        reply(200, json={"provider": "openai", "connected": True}),
    )
    await client.apps.connections.status(APP_ID, "openai", end_user=END_USER)
    assert mock_api.requests[0].headers["X-End-User"] == END_USER


@pytest.mark.parametrize(
    ("body", "credential"),
    [
        (
            {
                "access_token": "sk-live",
                "kind": "oauth2",
                "expires_at": "2026-09-17T12:00:00+00:00",
                "username": None,
            },
            Credential(access_token="sk-live", kind="oauth2", expires_at=NOON),
        ),
        (
            {"access_token": "hunter2", "kind": "basic", "username": "svc"},
            Credential(access_token="hunter2", kind="basic", username="svc"),
        ),
        # The API defaults the kind for a connection that predates it.
        ({"access_token": "sk-live"}, Credential(access_token="sk-live")),
    ],
)
async def test_credential(
    client: AsyncReflexBuild, mock_api: MockAPI, body: dict, credential: Credential
):
    mock_api.add("GET", f"{PROVIDER_PATH}/credential", reply(200, json=body))
    assert await client.apps.connections.credential(APP_ID, "openai") == credential
    assert "X-End-User" not in mock_api.requests[0].headers


async def test_credential_for_a_user(client: AsyncReflexBuild, mock_api: MockAPI):
    mock_api.add(
        "GET",
        f"{PROVIDER_PATH}/credential",
        reply(200, json={"access_token": "sk-live"}),
    )
    await client.apps.connections.credential(APP_ID, "openai", end_user=END_USER)
    assert mock_api.requests[0].headers["X-End-User"] == END_USER


async def test_credential_keeps_the_token_out_of_its_repr(
    client: AsyncReflexBuild, mock_api: MockAPI
):
    mock_api.add(
        "GET",
        f"{PROVIDER_PATH}/credential",
        reply(200, json={"access_token": "sk-live"}),
    )
    credential = await client.apps.connections.credential(APP_ID, "openai")
    assert credential.access_token == "sk-live"
    assert "sk-live" not in repr(credential)


async def test_credential_refusal_names_its_condition(
    client: AsyncReflexBuild, mock_api: MockAPI
):
    mock_api.add(
        "GET",
        f"{PROVIDER_PATH}/credential",
        reply(
            409,
            json={"detail": "not_connected"},
            headers={"x-reflex-error-code": "not_connected"},
        ),
    )
    with pytest.raises(ConflictError) as exc_info:
        await client.apps.connections.credential(APP_ID, "openai")
    assert exc_info.value.code == "not_connected"


async def test_connect_link_for_the_app(client: AsyncReflexBuild, mock_api: MockAPI):
    mock_api.add(
        "POST",
        f"{PROVIDER_PATH}/authorize",
        reply(
            200,
            json={
                "url": "https://connect.example.com/abc",
                "expires_at": "2026-09-17T12:00:00+00:00",
            },
        ),
    )
    assert await client.apps.connections.connect_link(
        APP_ID, "openai", return_to="https://dashboard.reflex.run/done"
    ) == ConnectLink(url="https://connect.example.com/abc", expires_at=NOON)
    (request,) = mock_api.requests
    assert json_body(request) == {"return_to": "https://dashboard.reflex.run/done"}
    assert "X-End-User" not in request.headers


async def test_connect_link_for_a_user(client: AsyncReflexBuild, mock_api: MockAPI):
    # A user connects through a different route than the app itself.
    mock_api.add(
        "POST",
        f"{PROVIDER_PATH}/session",
        reply(200, json={"url": "https://connect.example.com/xyz"}),
    )
    link = await client.apps.connections.connect_link(
        APP_ID, "openai", end_user=END_USER
    )
    assert link == ConnectLink(url="https://connect.example.com/xyz")
    (request,) = mock_api.requests
    assert json_body(request) == {"return_to": None}
    assert request.headers["X-End-User"] == END_USER


@pytest.mark.parametrize("end_user", [None, END_USER])
async def test_connect_link_with_scopes(
    client: AsyncReflexBuild, mock_api: MockAPI, end_user: str | None
):
    # Both routes take scopes; leaving them out keeps the bodies above unchanged.
    suffix = "/authorize" if end_user is None else "/session"
    mock_api.add(
        "POST",
        f"{PROVIDER_PATH}{suffix}",
        reply(200, json={"url": "https://connect.example.com/abc"}),
    )
    link = await client.apps.connections.connect_link(
        APP_ID, "openai", end_user=end_user, scopes=["crm.objects.deals.write"]
    )
    assert link == ConnectLink(url="https://connect.example.com/abc")
    (request,) = mock_api.requests
    assert json_body(request) == {
        "return_to": None,
        "scopes": ["crm.objects.deals.write"],
    }


async def test_disconnect_the_app(client: AsyncReflexBuild, mock_api: MockAPI):
    mock_api.add("DELETE", PROVIDER_PATH, reply(200, json={"disconnected": True}))
    assert await client.apps.connections.disconnect(APP_ID, "openai") is None
    assert "X-End-User" not in mock_api.requests[0].headers


async def test_disconnect_a_user(client: AsyncReflexBuild, mock_api: MockAPI):
    mock_api.add(
        "POST", f"{PROVIDER_PATH}/disconnect", reply(200, json={"disconnected": True})
    )
    await client.apps.connections.disconnect(APP_ID, "openai", end_user=END_USER)
    assert mock_api.requests[0].headers["X-End-User"] == END_USER


async def test_mutations_are_not_retried(client: AsyncReflexBuild, mock_api: MockAPI):
    # A retried session mints a second link, so an ambiguous failure is raised.
    mock_api.add("POST", f"{PROVIDER_PATH}/session", reply(503))
    with pytest.raises(InternalServerError):
        await client.apps.connections.connect_link(APP_ID, "openai", end_user=END_USER)
    assert len(mock_api.requests) == 1


SIGN_IN = "person-sign-in-token"
TOKEN_PATH = "/oidc/token"


def _traded(token: str = "traded-1", expires_in: int = 300):
    return reply(
        200,
        json={
            "access_token": token,
            "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
            "token_type": "Bearer",
            "expires_in": expires_in,
            "scope": "connections",
        },
    )


def _form(request) -> dict[str, str]:
    assert request.headers["Content-Type"] == "application/x-www-form-urlencoded"
    content = request.content
    assert isinstance(content, bytes)
    return dict(parse_qsl(content.decode()))


@pytest.mark.parametrize(
    ("method", "suffix", "call"),
    [
        ("GET", "/status", "status"),
        ("GET", "/credential", "credential"),
        ("POST", "/session", "connect_link"),
        ("POST", "/disconnect", "disconnect"),
    ],
)
async def test_a_sign_in_is_traded_for_a_connections_token(
    client: AsyncReflexBuild, mock_api: MockAPI, method: str, suffix: str, call: str
):
    mock_api.add("POST", TOKEN_PATH, _traded())
    body: dict = {"provider": "openai", "connected": True}
    if call == "credential":
        body = {"access_token": "sk-live", "kind": "oauth2"}
    elif call == "connect_link":
        body = {"url": "https://connect.example/start"}
    mock_api.add(method, f"{PROVIDER_PATH}{suffix}", reply(200, json=body))

    await getattr(client.apps.connections, call)(
        APP_ID, "openai", end_user_token=SIGN_IN
    )

    exchange, routed = mock_api.requests
    assert exchange.url == f"https://build.reflex.dev{TOKEN_PATH}"
    assert "X-API-TOKEN" not in exchange.headers
    assert _form(exchange) == {
        "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
        "client_id": APP_ID,
        "client_secret": "test-token",
        "subject_token": SIGN_IN,
        "subject_token_type": "urn:ietf:params:oauth:token-type:access_token",
        "resource": "urn:reflex:resource:connections",
    }
    # The traded token, never the sign-in itself, and nobody named beside it.
    assert routed.headers["X-End-User-Token"] == "traded-1"
    assert "X-End-User" not in routed.headers


async def test_a_traded_token_is_reused_until_it_nears_expiry(
    client: AsyncReflexBuild, mock_api: MockAPI
):
    mock_api.add("POST", TOKEN_PATH, _traded("traded-1"), _traded("traded-2"))
    mock_api.add(
        "GET",
        f"{PROVIDER_PATH}/status",
        reply(200, json={"provider": "openai", "connected": True}),
    )

    for _ in range(3):
        await client.apps.connections.status(APP_ID, "openai", end_user_token=SIGN_IN)

    sent = [r.headers.get("X-End-User-Token") for r in mock_api.requests]
    assert sent == [None, "traded-1", "traded-1", "traded-1"]


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Drive the clock the traded-token cache reads.

    Args:
        monkeypatch: The pytest monkeypatch fixture.

    Returns:
        A one-item list holding the current time; set it to move the clock.
    """
    now = [1000.0]
    monkeypatch.setattr(
        connections_module, "time", SimpleNamespace(monotonic=lambda: now[0])
    )
    return now


async def test_a_traded_token_is_traded_again_30s_before_it_expires(
    client: AsyncReflexBuild, mock_api: MockAPI, clock: list[float]
):
    mock_api.add("POST", TOKEN_PATH, _traded("traded-1"), _traded("traded-2"))
    mock_api.add(
        "GET",
        f"{PROVIDER_PATH}/status",
        reply(200, json={"provider": "openai", "connected": True}),
    )

    for at in (1000.0, 1269.0, 1270.0):
        clock[0] = at
        await client.apps.connections.status(APP_ID, "openai", end_user_token=SIGN_IN)

    sent = [r.headers.get("X-End-User-Token") for r in mock_api.requests]
    assert sent == [None, "traded-1", "traded-1", None, "traded-2"]


async def test_a_full_cache_drops_expired_tokens_then_the_oldest(
    client: AsyncReflexBuild,
    mock_api: MockAPI,
    clock: list[float],
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(connections_module, "_MAX_TRADED", 3)
    mock_api.add(
        "POST",
        TOKEN_PATH,
        _traded("traded-a", 300),
        _traded("traded-b", 40),
        _traded("traded-c", 300),
        _traded("traded-d", 300),
        _traded("traded-e", 300),
    )
    mock_api.add(
        "GET",
        f"{PROVIDER_PATH}/status",
        reply(200, json={"provider": "openai", "connected": True}),
    )

    async def sign_in(name: str) -> None:
        await client.apps.connections.status(
            APP_ID, "openai", end_user_token=f"sign-in-{name}"
        )

    def held() -> dict[str, str]:
        return {
            sign_in: traded
            for (_, sign_in), (traded, _) in client.apps.connections._traded.items()
        }

    for name in ("a", "b", "c"):
        await sign_in(name)
    clock[0] = 1020.0
    await sign_in("d")
    # b expired at 1010, so it goes and a, the oldest, stays.
    assert held() == {
        "sign-in-a": "traded-a",
        "sign-in-c": "traded-c",
        "sign-in-d": "traded-d",
    }
    await sign_in("e")
    assert held() == {
        "sign-in-c": "traded-c",
        "sign-in-d": "traded-d",
        "sign-in-e": "traded-e",
    }


async def test_a_token_too_short_lived_to_reuse_is_traded_again(
    client: AsyncReflexBuild, mock_api: MockAPI
):
    mock_api.add("POST", TOKEN_PATH, _traded("traded-1", 10), _traded("traded-2", 10))
    mock_api.add(
        "GET",
        f"{PROVIDER_PATH}/status",
        reply(200, json={"provider": "openai", "connected": True}),
    )

    for _ in range(2):
        await client.apps.connections.status(APP_ID, "openai", end_user_token=SIGN_IN)

    sent = [r.headers.get("X-End-User-Token") for r in mock_api.requests]
    assert sent == [None, "traded-1", None, "traded-2"]


async def test_a_sign_in_named_beside_its_user_sends_both(
    client: AsyncReflexBuild, mock_api: MockAPI
):
    mock_api.add("POST", TOKEN_PATH, _traded())
    mock_api.add(
        "GET",
        f"{PROVIDER_PATH}/credential",
        reply(200, json={"access_token": "sk-live", "kind": "oauth2"}),
    )

    await client.apps.connections.credential(
        APP_ID, "openai", end_user=END_USER, end_user_token=SIGN_IN
    )

    routed = mock_api.requests[1]
    assert routed.headers["X-End-User"] == END_USER
    assert routed.headers["X-End-User-Token"] == "traded-1"


async def test_a_refused_trade_reaches_no_connection(
    client: AsyncReflexBuild, mock_api: MockAPI
):
    mock_api.add(
        "POST",
        TOKEN_PATH,
        reply(400, json={"error": "invalid_scope", "error_description": "no"}),
    )

    with pytest.raises(BadRequestError):
        await client.apps.connections.credential(
            APP_ID, "openai", end_user_token=SIGN_IN
        )
    assert len(mock_api.requests) == 1


@pytest.fixture
async def anonymous(mock_api: MockAPI) -> AsyncIterator[AsyncReflexBuild]:
    """A client with no token, talking to the mock API.

    Args:
        mock_api: The mock API.

    Yields:
        The client.
    """
    async with AsyncReflexBuild(transport=AsyncMockTransport(mock_api)) as client:
        yield client


async def test_trading_needs_the_apps_own_token(
    anonymous: AsyncReflexBuild, mock_api: MockAPI
):
    with pytest.raises(MissingTokenError):
        await anonymous.apps.connections.status(
            APP_ID, "openai", end_user_token=SIGN_IN
        )
    assert mock_api.requests == []
