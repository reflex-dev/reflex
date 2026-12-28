"""Tests for browser session cookies, bootstrap requests, and request contexts."""

import asyncio
from functools import partial
from unittest.mock import AsyncMock

import pytest
from pytest_mock import MockerFixture
from reflex_base.config import Config
from reflex_base.environment import environment
from reflex_base.event.context import EventContext
from reflex_base.session import SessionToken, SessionTokenManager
from reflex_base.utils.exceptions import SessionAuthorizationError
from reflex_base.utils.types import Scope
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from reflex.app import _SocketOriginCheck
from reflex.session_middleware import (
    SessionMiddleware,
    session_authorization_error,
    session_endpoint,
    trusted_session_origins,
)


@pytest.fixture
def manager() -> SessionTokenManager:
    """Create an isolated session codec.

    Returns:
        A manager with a fixed test signing key.
    """
    return SessionTokenManager("session_test", ttl=100, secrets=(b"s" * 32,))


def _inspect(request: Request) -> JSONResponse:
    """Expose non-secret request details for transport assertions.

    Args:
        request: The request after middleware processing.

    Returns:
        The cookie header and public session identifier.
    """
    session = request.scope["reflex.session"]
    return JSONResponse({
        "cookies": request.headers.getlist("cookie"),
        "session": session.id if session else None,
    })


def _app(
    manager: SessionTokenManager,
    allowed_origins: tuple[str, ...] = ("https://api.test",),
    trusted_proxy_hops: int = 0,
) -> SessionMiddleware:
    """Build the session routes without Reflex application state.

    Args:
        manager: The session manager.
        allowed_origins: Origins allowed to exchange a session credential.
        trusted_proxy_hops: The number of trusted reverse proxies.

    Returns:
        A minimal ASGI app with session middleware.
    """
    return SessionMiddleware(
        Starlette(
            routes=[
                Route("/", _inspect),
                Route(
                    "/_reflex/session",
                    partial(
                        session_endpoint,
                        manager=manager,
                        allowed_origins=allowed_origins,
                        trusted_proxy_hops=trusted_proxy_hops,
                    ),
                    methods=["POST"],
                ),
            ]
        ),
        manager=manager,
        trusted_proxy_hops=trusted_proxy_hops,
    )


def test_bootstrap_session(manager: SessionTokenManager):
    """The bootstrap returns only a bound client token and an HttpOnly cookie.

    Args:
        manager: The session manager.
    """
    with TestClient(_app(manager), base_url="https://api.test") as client:
        response = client.post("/_reflex/session", json={})
        cookie = response.cookies[f"__Host-{manager.cookie_name}"]
        session = manager.decode(cookie)
        assert session is not None
        assert response.json() == {
            "token_type": "cookie",
            "expires_in": 100,
            "refresh_in": 50,
            "client_token": response.json()["client_token"],
        }
        assert session.authorizes(response.json()["client_token"])
        assert cookie not in response.text
        assert response.headers["cache-control"] == "no-store"
        attributes = set(response.headers["set-cookie"].split("; ")[1:])
        assert attributes == {
            "Path=/",
            "Max-Age=100",
            "HttpOnly",
            "SameSite=None",
            "Secure",
            "Partitioned",
        }
        inspected = client.get("/")
        assert inspected.json() == {"cookies": [], "session": session.id}
        assert "set-cookie" not in inspected.headers


def test_bootstrap_preserves_owned_client_token(manager: SessionTokenManager):
    """Renewal preserves the session identity and the client token it owns.

    Args:
        manager: The session manager.
    """
    with TestClient(_app(manager), base_url="https://api.test") as client:
        first = client.post("/_reflex/session", json={})
        first_session = manager.decode(first.cookies[f"__Host-{manager.cookie_name}"])
        assert first_session is not None
        token = first.json()["client_token"]
        second = client.post("/_reflex/session", headers={"Reflex-Client-Token": token})
        assert second.json()["client_token"] == token
        second_session = manager.decode(second.cookies[f"__Host-{manager.cookie_name}"])
        assert second_session is not None
        assert second_session.id == first_session.id


@pytest.mark.parametrize("mode", ["off", "warn", "enforce"])
def test_bootstrap_replaces_unowned_client_token_only_when_enforced(
    manager: SessionTokenManager, monkeypatch: pytest.MonkeyPatch, mode: str
):
    """Only enforcement replaces a client token that the session does not own.

    The compatibility modes keep the token, as the socket connection does. A
    browser that does not store the cookie gets a new session for each
    connection, so a replaced token would reset its state each time.

    Args:
        manager: The session manager.
        monkeypatch: Environment fixture.
        mode: The session token mode.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    foreign_token = manager.create_client_token(manager.create())
    with TestClient(_app(manager), base_url="https://api.test") as client:
        response = client.post(
            "/_reflex/session", headers={"Reflex-Client-Token": foreign_token}
        )
    session = manager.decode(response.cookies[f"__Host-{manager.cookie_name}"])
    assert session is not None
    token = response.json()["client_token"]
    if mode == "enforce":
        assert token != foreign_token
        assert session.authorizes(token)
    else:
        assert token == foreign_token


def test_exchange_websocket_session(manager: SessionTokenManager):
    """A trusted frontend can persist a session received over its WebSocket.

    Args:
        manager: The session manager.
    """
    session = manager.create()
    token = manager.create_client_token(session)
    credential = manager.encode(session, exchange=True)
    with TestClient(_app(manager), base_url="https://api.test") as client:
        response = client.post(
            "/_reflex/session",
            json={"session_token": credential},
            headers={"Origin": "https://api.test", "Reflex-Client-Token": token},
        )
    assert response.status_code == 200
    exchanged = manager.decode(response.cookies[f"__Host-{manager.cookie_name}"])
    assert exchanged is not None
    assert exchanged.id == session.id
    assert response.json()["client_token"] == token
    assert credential not in response.text


@pytest.mark.parametrize(
    "origin",
    [None, "null", "https://evil.test", "*", "https://api.test.evil.test", "https://["],
)
def test_exchange_rejects_untrusted_origin(
    manager: SessionTokenManager,
    origin: str | None,
    caplog: pytest.LogCaptureFixture,
):
    """An attacker cannot install a known session through wildcard CORS.

    The worker logs the first refusal for a page, since the page's own console
    leaves the cause to the backend log in production.

    Args:
        manager: The session manager.
        origin: An untrusted or missing request Origin.
        caplog: Captured log fixture.
    """
    with TestClient(_app(manager), base_url="https://api.test") as client:
        responses = [
            client.post(
                "/_reflex/session",
                json={"session_token": manager.encode(manager.create(), exchange=True)},
                headers={"Origin": origin} if origin else {},
            )
            for _ in range(2)
        ]
    for response in responses:
        assert response.status_code == 403
        assert "set-cookie" not in response.headers
    warning = (
        f"Refused a browser session to the page at {origin!r}, whose origin "
        "the backend does not trust, so the page loses its state on every "
        "reload and every reconnect. Add the origin to deploy_url or "
        "cors_allowed_origins. This warning is logged once per worker."
    )
    assert caplog.messages == ([] if origin is None else [warning])


@pytest.mark.parametrize(
    ("mode", "scheme", "origin", "status"),
    [
        ("dev", "https", "https://api.test:3000", 200),
        ("dev", "https", "http://api.test:3000", 403),
        ("dev", "https", "https://other.test:3000", 403),
        ("dev", "https", "https://sub.api.test", 403),
        ("dev", "http", "http://api.test:3000", 200),
        ("dev", "http", "https://api.test:3000", 200),
        ("dev", "http", "https://other.test:3000", 403),
        ("prod", "https", "https://api.test", 200),
        ("prod", "https", "https://api.test:3000", 403),
        ("prod", "https", "http://api.test", 403),
        ("prod", "http", "http://api.test", 200),
        # A TLS-terminating proxy forwards an https page's request over http.
        ("prod", "http", "https://api.test", 200),
        ("prod", "http", "https://api.test:3000", 403),
        ("prod", "http", "https://other.test", 403),
        ("prod", "http", "ftp://api.test", 403),
    ],
)
def test_exchange_trusts_origins_on_the_backend_host(
    manager: SessionTokenManager,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    scheme: str,
    origin: str,
    status: int,
):
    """A frontend on the host that serves the backend can exchange credentials.

    The frontend replaces a loopback API host with the host of its own page, so
    the configured URLs do not list that origin. Development serves the
    frontend on another port of that host. Production trusts only the origin
    of the request itself. An https page is trusted also on a request that
    arrived over plain http, which is how a TLS-terminating proxy forwards it,
    but a plain HTTP page is never trusted on a request that arrived over
    https, where a network attacker could have injected it.

    Args:
        manager: The session manager.
        monkeypatch: Environment fixture.
        mode: The app runtime mode.
        scheme: The scheme that the request reached the backend over.
        origin: The request Origin.
        status: The expected response status.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", mode)
    app = _app(manager, allowed_origins=())
    with TestClient(app, base_url=f"{scheme}://api.test") as client:
        response = client.post(
            "/_reflex/session",
            json={"session_token": manager.encode(manager.create(), exchange=True)},
            headers={"Origin": origin},
        )
    assert response.status_code == status


@pytest.mark.parametrize(
    ("host", "origin", "status"),
    [
        ("API.test", "https://api.test", 200),
        ("api.test:443", "https://api.test", 200),
        ("api.test", "https://api.test:443", 200),
        ("api.test:8443", "https://api.test:8443", 200),
        ("api.test:8443", "https://api.test", 403),
    ],
)
def test_production_same_origin_ignores_host_case_and_default_port(
    manager: SessionTokenManager,
    monkeypatch: pytest.MonkeyPatch,
    host: str,
    origin: str,
    status: int,
):
    """A proxy can forward the Host header in another case or with the default port.

    Args:
        manager: The session manager.
        monkeypatch: Environment fixture.
        host: The Host header that the backend receives.
        origin: The request Origin.
        status: The expected response status.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    app = _app(manager, allowed_origins=())
    with TestClient(app, base_url="https://api.test") as client:
        response = client.post(
            "/_reflex/session",
            json={"session_token": manager.encode(manager.create(), exchange=True)},
            headers={"Origin": origin, "Host": host},
        )
    assert response.status_code == status


_XFH_APP = (("X-Forwarded-Host", "app.example.com"),)
_XFP_HTTPS = (("X-Forwarded-Proto", "https"),)
_XFP_HTTP = (("X-Forwarded-Proto", "http"),)


def _post_exchange(
    manager: SessionTokenManager,
    base_url: str,
    headers: tuple[tuple[str, str], ...],
    trusted_proxy_hops: int,
) -> int:
    """Send a session exchange in prod mode and return its status.

    Args:
        manager: The session manager.
        base_url: The URL that the request reaches the backend at.
        headers: The request headers, repeated names included.
        trusted_proxy_hops: The configured trusted_proxy_hops.

    Returns:
        The response status code.
    """
    app = _app(manager, allowed_origins=(), trusted_proxy_hops=trusted_proxy_hops)
    with TestClient(app, base_url=base_url) as client:
        return client.post(
            "/_reflex/session",
            json={"session_token": manager.encode(manager.create(), exchange=True)},
            headers=list(headers),
        ).status_code


@pytest.mark.parametrize(
    ("origin", "forwarded", "hops", "trusted"),
    [
        # Azure Front Door, and nginx with proxy_set_header X-Forwarded-Host
        # $host; but its default Host, rewrite Host and send the original host
        # as X-Forwarded-Host.
        ("https://app.example.com", _XFH_APP + _XFP_HTTPS, 1, True),
        ("https://app.example.com", _XFH_APP + _XFP_HTTPS, 0, False),
        ("https://app.example.com", _XFH_APP, 1, True),
        ("https://app.example.com", (), 1, False),
        (
            "https://app.example.com:8443",
            (("X-Forwarded-Host", "app.example.com:8443"),),
            1,
            True,
        ),
        ("https://app.example.com:8443", _XFH_APP, 1, False),
        (
            "https://app.example.com",
            (("X-Forwarded-Host", "APP.example.com:443"),),
            1,
            True,
        ),
        # A trusted chain takes the entry trusted_proxy_hops from the right,
        # also when the client and the proxy each send a line of the header.
        (
            "https://app.example.com",
            (("X-Forwarded-Host", "evil.example, app.example.com"),),
            1,
            True,
        ),
        (
            "https://evil.example",
            (("X-Forwarded-Host", "evil.example, app.example.com"),),
            1,
            False,
        ),
        (
            "https://app.example.com",
            (("X-Forwarded-Host", "evil.example"), *_XFH_APP),
            1,
            True,
        ),
        (
            "https://evil.example",
            (("X-Forwarded-Host", "evil.example"), *_XFH_APP),
            1,
            False,
        ),
        (
            "https://app.example.com",
            (("X-Forwarded-Host", "app.example.com, edge.internal"),),
            2,
            True,
        ),
        # Proxies set X-Forwarded-Host rather than append, so a chain shorter
        # than the trusted hops is read from its leftmost entry.
        ("https://app.example.com", _XFH_APP, 2, True),
        ("https://evil.example", _XFH_APP, 2, False),
        # A trusted X-Forwarded-Proto of https rejects a page served over http.
        ("http://app.example.com", _XFH_APP + _XFP_HTTPS, 1, False),
        ("http://app.example.com", _XFH_APP + _XFP_HTTP + _XFP_HTTPS, 1, False),
        ("http://app.example.com", _XFH_APP + _XFP_HTTP, 1, True),
        ("http://app.example.com", _XFH_APP, 1, True),
        # The Host header that reached the backend still names its own origin.
        ("http://origin.internal:8000", _XFH_APP, 1, True),
        ("http://origin.internal:8000", (), 0, True),
    ],
)
def test_exchange_trusts_forwarded_host_like_the_websocket(
    manager: SessionTokenManager,
    monkeypatch: pytest.MonkeyPatch,
    origin: str,
    forwarded: tuple[tuple[str, str], ...],
    hops: int,
    trusted: bool,
):
    """A proxy that rewrites Host keeps sessions when it sends X-Forwarded-Host.

    The backend reads X-Forwarded-Host and X-Forwarded-Proto only through
    trusted_proxy_hops trusted proxies, and from a browser page on the origin
    that it fetches, the session exchange accepts exactly the page origins
    that the event WebSocket accepts, or the page would have a working
    WebSocket but lose its state on every reload. Engine.IO joins repeated
    header lines with commas, and so does the session exchange.

    Args:
        manager: The session manager.
        monkeypatch: Environment fixture.
        origin: The request Origin.
        forwarded: The forwarding header lines that reach the backend.
        hops: The configured trusted_proxy_hops.
        trusted: Whether the page's origin is trusted.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    status = _post_exchange(
        manager,
        "http://origin.internal:8000",
        (("Origin", origin), ("Sec-Fetch-Site", "same-origin"), *forwarded),
        hops,
    )
    socket_check = _SocketOriginCheck((), same_origin=True, trusted_proxy_hops=hops)
    environ = {"HTTP_HOST": "origin.internal:8000"}
    for name, value in forwarded:
        key = "HTTP_" + name.upper().replace("-", "_")
        environ[key] = f"{environ[key]},{value}" if key in environ else value
    assert status == (200 if trusted else 403)
    assert socket_check(origin, environ) is trusted


@pytest.mark.parametrize(
    ("base_url", "headers", "status"),
    [
        # A fetch can set X-Forwarded-Host, and a proxy may pass it through, so
        # it names the page's host only where the browser says the page is on
        # the origin that it fetches. Sec-Fetch-Site is the browser's own.
        (
            "http://origin.internal:8000",
            (("Origin", "https://app.example.com"), *_XFH_APP),
            403,
        ),
        (
            "http://origin.internal:8000",
            (
                ("Origin", "https://app.example.com"),
                ("Sec-Fetch-Site", "cross-site"),
                *_XFH_APP,
            ),
            403,
        ),
        (
            "http://origin.internal:8000",
            (
                ("Origin", "https://app.example.com"),
                ("Sec-Fetch-Site", "same-site"),
                *_XFH_APP,
            ),
            403,
        ),
        (
            "http://origin.internal:8000",
            (
                ("Origin", "https://app.example.com"),
                ("Sec-Fetch-Site", "same-origin"),
                *_XFH_APP,
            ),
            200,
        ),
        # A page cannot set Host, which needs no Sec-Fetch-Site.
        ("http://app.example.com", (("Origin", "https://app.example.com"),), 200),
        # A trusted X-Forwarded-Proto of http does not make a plain HTTP page
        # trusted on a request that arrived over https.
        (
            "https://app.example.com",
            (("Origin", "http://app.example.com"), *_XFP_HTTP),
            403,
        ),
        (
            "https://app.example.com",
            (("Origin", "https://app.example.com"), *_XFP_HTTP),
            200,
        ),
    ],
)
def test_exchange_guards_what_a_page_can_forge(
    manager: SessionTokenManager,
    monkeypatch: pytest.MonkeyPatch,
    base_url: str,
    headers: tuple[tuple[str, str], ...],
    status: int,
):
    """A page on another origin cannot pick the host that its Origin must match.

    Under wildcard CORS, a page on another origin passes the preflight for a
    fetch that sets X-Forwarded-Host. A WebSocket handshake carries no such
    header, but a session exchange from that page would install a session that
    the page chose.

    Args:
        manager: The session manager.
        monkeypatch: Environment fixture.
        base_url: The URL that the request reaches the backend at.
        headers: The request headers.
        status: The expected response status.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    assert _post_exchange(manager, base_url, headers, 1) == status


def test_exchange_rejects_cookie_credential_and_cookie_rejects_exchange(
    manager: SessionTokenManager,
):
    """A credential works only for the purpose that it was encoded for.

    The socket sends a short-lived exchange credential to page scripts. It is
    not a session cookie, and a session cookie value is not exchangeable.

    Args:
        manager: The session manager.
    """
    session = manager.create()
    cookie_name = f"__Host-{manager.cookie_name}"
    with TestClient(_app(manager), base_url="https://api.test") as client:
        cookie_as_exchange = client.post(
            "/_reflex/session",
            json={"session_token": manager.encode(session)},
            headers={"Origin": "https://api.test"},
        )
        exchange_as_cookie = client.get(
            "/",
            headers={
                "cookie": f"{cookie_name}={manager.encode(session, exchange=True)}"
            },
        )
    assert cookie_as_exchange.status_code == 401
    assert exchange_as_cookie.json()["session"] is None


def test_exchange_cookie_has_precedence(manager: SessionTokenManager):
    """A body credential cannot replace an existing authenticated session.

    Args:
        manager: The session manager.
    """
    session = manager.create()
    cookie_name = f"__Host-{manager.cookie_name}"
    with TestClient(_app(manager), base_url="https://api.test") as client:
        response = client.post(
            "/_reflex/session",
            json={"session_token": manager.encode(manager.create(), exchange=True)},
            headers={
                "Cookie": f"{cookie_name}={manager.encode(session)}",
                "Origin": "https://evil.test",
            },
        )
    assert response.status_code == 200
    refreshed = manager.decode(response.cookies[cookie_name])
    assert refreshed is not None
    assert refreshed.id == session.id


@pytest.mark.parametrize(
    "body",
    [b"not-json", b"null", b"[]", b'{"session_token":null}', b'{"session_token":42}'],
)
def test_exchange_rejects_malformed_body(manager: SessionTokenManager, body: bytes):
    """Malformed exchange payloads are rejected without creating a session.

    Args:
        manager: The session manager.
        body: The malformed JSON payload.
    """
    with TestClient(_app(manager), base_url="https://api.test") as client:
        response = client.post(
            "/_reflex/session",
            content=body,
            headers={"Content-Type": "application/json", "Origin": "https://api.test"},
        )
    assert response.status_code == 400
    assert "set-cookie" not in response.headers


def test_exchange_rejects_deeply_nested_body(manager: SessionTokenManager):
    """A body nested past the recursion limit is a malformed request.

    Args:
        manager: The session manager.
    """
    with TestClient(_app(manager), base_url="https://api.test") as client:
        response = client.post(
            "/_reflex/session",
            content=b"[" * 200_000,
            headers={"Content-Type": "application/json"},
        )
    assert response.status_code == 400


@pytest.mark.parametrize("navigate", [False, True])
def test_exchange_rejects_invalid_credential_or_navigation(
    manager: SessionTokenManager, navigate: bool
):
    """Only verified credentials sent by fetch can become cookies.

    Args:
        manager: The session manager.
        navigate: Whether the request is a browser navigation.
    """
    with TestClient(_app(manager), base_url="https://api.test") as client:
        response = client.post(
            "/_reflex/session",
            json={
                "session_token": manager.encode(manager.create(), exchange=True)
                if navigate
                else "invalid"
            },
            headers={
                "Origin": "https://api.test",
                "Sec-Fetch-Mode": "navigate" if navigate else "cors",
            },
        )
    assert response.status_code == (403 if navigate else 401)
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize("mode", ["dev", "prod"])
def test_trusted_session_origins(monkeypatch: pytest.MonkeyPatch, mode: str):
    """Exchange trusts explicit configured origins and development loopbacks.

    Args:
        monkeypatch: Environment fixture.
        mode: The runtime mode.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", mode)
    config = Config(
        app_name="test",
        api_url="https://API.test:443/backend/",
        deploy_url="https://frontend.test/app/",
        frontend_port=3456,
        cors_allowed_origins=["*", "https://embed.test", "https://frontend.test"],
    )
    origins = trusted_session_origins(config)
    assert origins[:3] == (
        "https://api.test",
        "https://frontend.test",
        "https://embed.test",
    )
    assert "*" not in origins
    assert origins[3:] == (
        ("http://localhost:3456", "http://127.0.0.1:3456", "http://[::1]:3456")
        if mode == "dev"
        else ()
    )


@pytest.mark.parametrize(
    ("port", "backend_host", "expected"),
    [
        (
            3456,
            "192.168.1.5",
            (
                "http://localhost:3456",
                "http://127.0.0.1:3456",
                "http://[::1]:3456",
                "http://192.168.1.5:3456",
            ),
        ),
        # A browser leaves the default port out of the Origin header.
        (80, "::1", ("http://localhost", "http://127.0.0.1", "http://[::1]")),
    ],
)
def test_trusted_session_origins_include_the_ssr_server_in_prod(
    monkeypatch: pytest.MonkeyPatch,
    port: int,
    backend_host: str,
    expected: tuple[str, ...],
):
    """Exchange trusts the pages of the SSR server that runs next to the backend.

    Args:
        monkeypatch: Environment fixture.
        port: The port of the SSR server.
        backend_host: The address both servers listen on.
        expected: The origins trusted next to the API's.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    monkeypatch.setenv(environment.REFLEX_SSR_SERVER_PORT.name, str(port))
    config = Config(
        app_name="test", api_url="https://api.test", backend_host=backend_host
    )

    assert trusted_session_origins(config) == ("https://api.test", *expected)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Content-Type": "text/plain"},
        {"Content-Type": "application/x-www-form-urlencoded"},
        {"Content-Type": "application/json", "Sec-Fetch-Mode": "navigate"},
    ],
)
def test_bootstrap_rejects_simple_requests(manager: SessionTokenManager, headers: dict):
    """Forms and navigation cannot mint a session.

    Args:
        manager: The session manager.
        headers: Headers that do not identify a permitted fetch request.
    """
    with TestClient(_app(manager), base_url="https://api.test") as client:
        response = client.post("/_reflex/session", headers=headers)
        assert response.status_code == 403
        assert response.headers["cache-control"] == "no-store"
        assert "set-cookie" not in response.headers
        assert client.get("/_reflex/session").status_code == 405


@pytest.mark.parametrize("cookie", [None, "invalid"])
def test_ordinary_requests_never_create_sessions(
    manager: SessionTokenManager, mocker: MockerFixture, cookie: str | None
):
    """Missing and malformed credentials remain unauthenticated.

    Args:
        manager: The session manager.
        mocker: Mock fixture.
        cookie: An optional malformed cookie.
    """
    create = mocker.spy(manager, "create")
    with TestClient(_app(manager), base_url="https://api.test") as client:
        response = client.get(
            "/",
            headers={"cookie": f"__Host-{manager.cookie_name}={cookie}"}
            if cookie
            else {},
        )
    assert response.json() == {"cookies": [], "session": None}
    assert "set-cookie" not in response.headers
    create.assert_not_called()


@pytest.mark.parametrize("duplicate", [False, True])
def test_session_cookie_stripping(manager: SessionTokenManager, duplicate: bool):
    """Split cookie headers retain unrelated cookies and reject duplicate sessions.

    Args:
        manager: The session manager.
        duplicate: Whether the expected cookie name appears twice.
    """
    session = manager.create()
    cookie = manager.encode(session)
    cookie_name = f"__Host-{manager.cookie_name}"
    headers = [
        ("cookie", f"auth=enterprise; {cookie_name}={cookie}; preference=dark"),
        ("cookie", f"{manager.cookie_name}=invalid; other_app_session=keep"),
    ]
    if duplicate:
        headers.append(("cookie", f"{cookie_name}={cookie}"))
    with TestClient(_app(manager), base_url="https://api.test") as client:
        response = client.get("/", headers=headers)
    assert response.json() == {
        "cookies": ["auth=enterprise; preference=dark", "other_app_session=keep"],
        "session": None if duplicate else session.id,
    }


def test_only_the_session_endpoint_refreshes_the_cookie(
    manager: SessionTokenManager, mocker: MockerFixture
):
    """The credential is renewed on the no-store endpoint, never on other responses.

    A shared cache can store an ordinary response, and with it a cookie.

    Args:
        manager: The session manager.
        mocker: Mock fixture.
    """
    now = mocker.patch("reflex_base.session.time.time", return_value=1000)
    session = manager.create()
    token = manager.create_client_token(session)
    cookie_name = f"__Host-{manager.cookie_name}"
    cookie = manager.encode(session)
    now.return_value = 1060
    with TestClient(_app(manager), base_url="https://api.test") as client:
        response = client.get("/", headers={"cookie": f"{cookie_name}={cookie}"})
        assert response.json()["session"] == session.id
        assert "set-cookie" not in response.headers
        bootstrap = client.post(
            "/_reflex/session", json={}, headers={"cookie": f"{cookie_name}={cookie}"}
        )
        assert bootstrap.headers["cache-control"] == "no-store"
        assert len(bootstrap.headers.get_list("set-cookie")) == 1
        refreshed = manager.decode(bootstrap.cookies[cookie_name])
        assert refreshed is not None
        assert refreshed.id == session.id
        assert refreshed.expires_at == 1160
        assert refreshed.authorizes(token)


def test_session_endpoint_renews_a_cookie_from_a_faster_clock(
    manager: SessionTokenManager, mocker: MockerFixture
):
    """A replica whose clock is behind keeps the session that a peer issued.

    Args:
        manager: The session manager.
        mocker: Mock fixture.
    """
    now = mocker.patch("reflex_base.session.time.time", return_value=1030)
    session = manager.create()
    token = manager.create_client_token(session)
    cookie_name = f"__Host-{manager.cookie_name}"
    cookie = manager.encode(session)
    now.return_value = 1000
    with TestClient(_app(manager), base_url="https://api.test") as client:
        response = client.post(
            "/_reflex/session",
            json={},
            headers={"cookie": f"{cookie_name}={cookie}", "reflex-client-token": token},
        )
        assert response.json() == {
            "token_type": "cookie",
            "expires_in": 100,
            "refresh_in": 50,
            "client_token": token,
        }
        assert response.headers["set-cookie"] == (
            f"{cookie_name}={response.cookies[cookie_name]}; Path=/; Max-Age=100; "
            "HttpOnly; SameSite=None; Secure; Partitioned"
        )
        refreshed = manager.decode(response.cookies[cookie_name])
        assert refreshed is not None
        assert (refreshed.id, refreshed.issued_at, refreshed.expires_at) == (
            session.id,
            1030,
            1130,
        )


_PLAIN_HTTP_WARNING = (
    "Session cookies for the page at 'http://192.0.2.2:3000' are not Secure, "
    "because the page is served over plain HTTP, where browsers drop Secure "
    "cookies. Serve the app over HTTPS. This warning is logged once per worker."
)


@pytest.mark.parametrize("mode", ["dev", "prod"])
@pytest.mark.parametrize(
    ("base_url", "headers", "cookies"),
    [
        # A plain HTTP page gets both cookies and the browser keeps what it can,
        # also behind a proxy whose X-Forwarded-Proto Reflex does not trust.
        ("http://192.0.2.2:3000", {"Origin": "http://192.0.2.2:3000"}, "both"),
        (
            "http://internal-proxy",
            {"Origin": "http://192.0.2.2:3000", "X-Forwarded-Proto": "https"},
            "both",
        ),
        # A request that arrived over https is not a plain HTTP page's.
        ("https://api.test", {"Origin": "http://192.0.2.2:3000"}, "secure"),
        # Safari refuses Secure cookies over plain HTTP even on local hosts.
        ("http://localhost:8000", {"Origin": "http://localhost:3000"}, "both"),
        ("http://app.localhost:8000", {"Origin": "http://app.localhost:3000"}, "both"),
        ("http://127.0.0.2:8000", {"Origin": "http://127.0.0.2:3000"}, "both"),
        ("http://[::1]:8000", {"Origin": "http://[::1]:3000"}, "both"),
        # An https page gets only the Secure cookie, also behind a TLS proxy that
        # sends no X-Forwarded-Proto.
        ("http://internal-proxy", {"Origin": "https://app.test"}, "secure"),
        # Without an Origin, the request is not a page script's.
        ("http://192.0.2.2:8000", {}, "secure"),
        ("http://192.0.2.2:3000", {"Origin": "null"}, "secure"),
        # Only a client other than a browser sends a malformed Origin, and it
        # gains nothing from the plain cookie, since it can send any cookie.
        ("http://192.0.2.2:3000", {"Origin": "http://["}, "both"),
    ],
)
def test_cookie_policy(
    manager: SessionTokenManager,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    mode: str,
    base_url: str,
    headers: dict[str, str],
    cookies: str,
):
    """The scheme of the page that sent a request decides its session cookies.

    Browsers drop a Secure cookie over plain HTTP, and Safari even on
    localhost, so a plain HTTP page also gets a cookie without Secure and
    without the __Host- prefix, which requires Secure. Issuing cookies logs
    nothing, because the browser may still keep the Secure one.

    Args:
        manager: The session manager.
        monkeypatch: Environment fixture.
        caplog: Captured log fixture.
        mode: The app runtime mode.
        base_url: The URL that the backend receives the request on.
        headers: The request's Origin and forwarding headers.
        cookies: The expected cookies: secure or both.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", mode)
    with TestClient(_app(manager), base_url=base_url) as client:
        response = client.post("/_reflex/session", json={}, headers=headers)
    set_cookies = response.headers.get_list("set-cookie")
    credential = set_cookies[0].partition("=")[2].partition(";")[0]
    assert manager.decode(credential) is not None
    secure = (
        f"__Host-{manager.cookie_name}={{}}; Path=/; Max-Age=100; HttpOnly; "
        "SameSite=None; Secure; Partitioned"
    )
    plain = f"{manager.cookie_name}={{}}; Path=/; Max-Age=100; HttpOnly; SameSite=Lax"
    expected = {"secure": [secure], "both": [secure, plain]}[cookies]
    assert set_cookies == [template.format(credential) for template in expected]
    assert caplog.messages == []


def test_plain_http_warning_is_logged_once(
    manager: SessionTokenManager, caplog: pytest.LogCaptureFixture
):
    """A worker warns about plain HTTP once, not on every request.

    Args:
        manager: The session manager.
        caplog: Captured log fixture.
    """
    cookie = f"{manager.cookie_name}={manager.encode(manager.create())}"
    app = _app(manager)
    with TestClient(app, base_url="http://192.0.2.2:3000") as client:
        for origin in (
            "http://192.0.2.2:3000",
            "http://192.0.2.2:3000",
            "http://lan.test",
        ):
            client.get("/", headers={"Origin": origin, "cookie": cookie})
    assert caplog.messages == [_PLAIN_HTTP_WARNING]


@pytest.mark.parametrize(
    ("origin", "sent", "read", "warned"),
    [
        # A plain HTTP page keeps a __Host- cookie only when the backend is https.
        ("http://192.0.2.2:3000", ("__Host-", ""), "__Host-", False),
        # Its browser dropped the Secure cookie.
        ("http://192.0.2.2:3000", ("",), "", True),
        # A first visit, or a client such as a scanner that sends any Origin.
        ("http://192.0.2.2:3000", (), None, False),
        ("https://app.test", ("__Host-", ""), "__Host-", False),
        (None, ("__Host-", ""), "__Host-", False),
        ("http://localhost:3000", ("__Host-", ""), "__Host-", False),
        # Safari keeps only the plain cookie over plain HTTP on a local host.
        ("http://localhost:3000", ("",), "", False),
        ("https://app.test", ("",), None, False),
        (None, ("",), None, False),
    ],
)
def test_transport_selects_session_cookie(
    manager: SessionTokenManager,
    caplog: pytest.LogCaptureFixture,
    origin: str | None,
    sent: tuple[str, ...],
    read: str | None,
    warned: bool,
):
    """A plain HTTP page alone may read the plain cookie, and only without __Host-.

    A cookie without the __Host- prefix can be set over plain HTTP, or by a
    sibling subdomain, so it must not authenticate a request from an https
    page or without an Origin. A worker warns only when a page on a host other
    than a loopback address sends the plain cookie alone, which shows that its
    browser dropped the Secure one.

    Args:
        manager: The session manager.
        caplog: Captured log fixture.
        origin: The request Origin.
        sent: The prefixes of the session cookies that the request sends.
        read: The prefix of the cookie expected to be read, or None for none.
        warned: Whether the plain HTTP warning is expected.
    """
    sessions = {prefix: manager.create() for prefix in ("__Host-", "")}
    cookies = [
        f"{prefix}{manager.cookie_name}={manager.encode(sessions[prefix])}"
        for prefix in sent
    ]
    headers = {"cookie": "; ".join([*cookies, "preference=dark"])}
    if origin:
        headers["Origin"] = origin
    app = _app(manager)
    with TestClient(app, base_url="http://192.0.2.2:3000") as client:
        response = client.get("/", headers=headers)
    assert response.json() == {
        "cookies": ["preference=dark"],
        "session": None if read is None else sessions[read].id,
    }
    assert caplog.messages == ([_PLAIN_HTTP_WARNING] if warned else [])


@pytest.mark.parametrize(
    ("base_url", "forwarded_proto", "trusted_proxy_hops"),
    [
        ("https://api.test", (), 0),
        ("http://internal-proxy", ("https",), 1),
        # Repeated header lines join, and the trusted proxy's entry is the last.
        ("http://internal-proxy", ("http", "https"), 1),
        ("http://internal-proxy", ("WSS",), 1),
    ],
)
def test_https_request_ignores_plain_http_origin(
    manager: SessionTokenManager,
    caplog: pytest.LogCaptureFixture,
    base_url: str,
    forwarded_proto: tuple[str, ...],
    trusted_proxy_hops: int,
):
    """A request that arrived over https never counts as a plain HTTP page's.

    Any client can send an http Origin. When the backend or a trusted proxy
    received the request over https, the plain cookie authenticates nothing,
    the session endpoint sets only the Secure cookie, and the worker keeps its
    plain HTTP warning for a page really served over plain HTTP.

    Args:
        manager: The session manager.
        caplog: Captured log fixture.
        base_url: The URL that the backend receives the request on.
        forwarded_proto: The X-Forwarded-Proto header lines.
        trusted_proxy_hops: The number of trusted reverse proxies.
    """
    plain = manager.create()
    cookie = f"{manager.cookie_name}={manager.encode(plain)}"
    headers = [
        ("Origin", "http://attacker.invalid"),
        *(("X-Forwarded-Proto", value) for value in forwarded_proto),
    ]
    app = _app(manager, trusted_proxy_hops=trusted_proxy_hops)
    with TestClient(app, base_url=base_url) as client:
        inspected = client.get("/", headers=[*headers, ("cookie", cookie)])
        response = client.post("/_reflex/session", json={}, headers=headers)
    with TestClient(app, base_url="http://192.0.2.2:3000") as client:
        genuine = client.get(
            "/", headers={"Origin": "http://192.0.2.2:3000", "cookie": cookie}
        )
    [set_cookie] = response.headers.get_list("set-cookie")
    credential = set_cookie.partition("=")[2].partition(";")[0]
    assert manager.decode(credential) is not None
    assert set_cookie == (
        f"__Host-{manager.cookie_name}={credential}; Path=/; Max-Age=100; HttpOnly; "
        "SameSite=None; Secure; Partitioned"
    )
    assert inspected.json() == {"cookies": [], "session": None}
    assert genuine.json() == {"cookies": [], "session": plain.id}
    assert caplog.messages == [_PLAIN_HTTP_WARNING]


@pytest.mark.parametrize("forwarded_proto", [("http",), ("https", "http")])
def test_trusted_plain_http_proxy_keeps_plain_cookie(
    manager: SessionTokenManager,
    caplog: pytest.LogCaptureFixture,
    forwarded_proto: tuple[str, ...],
):
    """A plain HTTP page behind a trusted proxy that reports http keeps its session.

    The trusted proxy's entry is the last one, so an https entry that a client
    sent left of it changes nothing.

    Args:
        manager: The session manager.
        caplog: Captured log fixture.
        forwarded_proto: The X-Forwarded-Proto header lines.
    """
    headers = [
        ("Origin", "http://192.0.2.2:3000"),
        *(("X-Forwarded-Proto", value) for value in forwarded_proto),
    ]
    app = _app(manager, trusted_proxy_hops=1)
    with TestClient(app, base_url="http://internal-proxy") as client:
        response = client.post("/_reflex/session", json={}, headers=headers)
        set_cookies = response.headers.get_list("set-cookie")
        cookie = set_cookies[-1].partition(";")[0]
        client.cookies.clear()
        reload = client.get("/", headers=[*headers, ("cookie", cookie)])
    credential = cookie.partition("=")[2]
    session = manager.decode(credential)
    assert session is not None
    assert set_cookies == [
        (
            f"__Host-{manager.cookie_name}={credential}; Path=/; Max-Age=100; "
            "HttpOnly; SameSite=None; Secure; Partitioned"
        ),
        f"{manager.cookie_name}={credential}; Path=/; Max-Age=100; HttpOnly; SameSite=Lax",
    ]
    assert reload.json() == {"cookies": [], "session": session.id}
    assert caplog.messages == [_PLAIN_HTTP_WARNING]


@pytest.mark.asyncio
@pytest.mark.parametrize(("scheme", "plain_http"), [("ws", True), ("wss", False)])
async def test_websocket_plain_cookie_follows_scheme(
    manager: SessionTokenManager, scheme: str, plain_http: bool
):
    """The event WebSocket of a plain HTTP page authenticates with its plain cookie.

    A handshake that arrived over wss is not a plain HTTP page's, whatever its
    Origin says, so the plain cookie authenticates nothing there.

    Args:
        manager: The session manager.
        scheme: The scheme that the handshake arrived over.
        plain_http: Whether the plain cookie is expected to authenticate.
    """
    session = manager.create()
    app = AsyncMock()
    scope: Scope = {
        "type": "websocket",
        "scheme": scheme,
        "headers": [
            (b"origin", b"http://192.0.2.2:3000"),
            (b"cookie", f"{manager.cookie_name}={manager.encode(session)}".encode()),
        ],
    }
    await SessionMiddleware(app, manager)(scope, AsyncMock(), AsyncMock())
    assert scope["reflex.session"] == (session if plain_http else None)
    assert scope["headers"] == [(b"origin", b"http://192.0.2.2:3000")]


@pytest.mark.asyncio
async def test_websocket_validates_without_setting_cookie(
    manager: SessionTokenManager, mocker: MockerFixture
):
    """WebSocket handshakes expose the session without refreshing its credential.

    Args:
        manager: The session manager.
        mocker: Mock fixture.
    """
    session = manager.create()
    cookie = manager.encode(session)
    app, receive, send = AsyncMock(), AsyncMock(), AsyncMock()
    refresh = mocker.spy(manager, "refresh")
    scope: Scope = {
        "type": "websocket",
        "headers": [(b"cookie", f"__Host-{manager.cookie_name}={cookie}".encode())],
    }
    await SessionMiddleware(app, manager)(scope, receive, send)
    assert scope["reflex.session"].id == session.id
    assert scope["headers"] == []
    app.assert_awaited_once_with(scope, receive, send)
    refresh.assert_not_called()
    send.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("scope_type", ["http", "websocket"])
async def test_request_context_isolation(manager: SessionTokenManager, scope_type: str):
    """Concurrent requests narrow the root context and restore it afterward.

    Args:
        manager: The session manager.
        scope_type: The ASGI transport type.
    """
    sessions = [manager.create(), manager.create()]
    root = EventContext(
        token="",
        session_token=SessionToken.SYSTEM,
        state_manager=AsyncMock(),
        enqueue_impl=AsyncMock(),
    )
    observed = []

    async def inner(scope, receive, send):
        """Observe the request context across task switches."""
        await asyncio.sleep(0)
        context = EventContext.get()
        assert context.token == ""
        assert context is not root
        assert context.session_token is scope["reflex.session"]
        observed.append(context.session_token.id if context.session_token else None)

    middleware = SessionMiddleware(inner, manager)
    with root:
        await asyncio.gather(
            *[
                middleware(
                    {
                        "type": scope_type,
                        "headers": [
                            (
                                b"cookie",
                                f"__Host-{manager.cookie_name}={manager.encode(session)}".encode(),
                            )
                        ],
                    },
                    AsyncMock(),
                    AsyncMock(),
                )
                for session in sessions
            ],
            middleware({"type": scope_type, "headers": []}, AsyncMock(), AsyncMock()),
        )
        assert EventContext.get() is root
    assert set(observed) == {None, *(session.id for session in sessions)}


@pytest.mark.asyncio
@pytest.mark.parametrize("authorized", [False, True])
async def test_custom_websocket_state_authority(manager, monkeypatch, authorized):
    """Custom WebSocket state access uses the browser session instead of SYSTEM."""
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    session = manager.create()
    token = manager.create_client_token(session)
    root = EventContext(
        token="",
        session_token=SessionToken.SYSTEM,
        state_manager=AsyncMock(),
        enqueue_impl=AsyncMock(),
    )

    async def inner(scope, receive, send):
        """Access a client through the ambient request context."""
        with EventContext.get().fork(token=token):
            await send({"type": "websocket.accept"})

    headers = (
        [
            (
                b"cookie",
                f"__Host-{manager.cookie_name}={manager.encode(session)}".encode(),
            )
        ]
        if authorized
        else []
    )
    send = AsyncMock()
    with root:
        await SessionMiddleware(inner, manager)(
            {"type": "websocket", "headers": headers},
            AsyncMock(),
            send,
        )
        assert EventContext.get() is root
    send.assert_awaited_once_with(
        {"type": "websocket.accept"}
        if authorized
        else {"type": "websocket.close", "code": 1008}
    )


@pytest.mark.asyncio
async def test_http_unauthorized_state_access_is_forbidden(
    manager: SessionTokenManager,
):
    """State authorization errors become 403 before a response starts.

    Args:
        manager: The session manager.
    """
    send = AsyncMock()
    await SessionMiddleware(
        AsyncMock(side_effect=SessionAuthorizationError("private diagnostics")),
        manager,
    )(
        {"type": "http", "headers": []},
        AsyncMock(),
        send,
    )
    assert send.await_args_list[0].args[0]["status"] == 403
    assert b"private diagnostics" not in send.await_args_list[1].args[0]["body"]


def test_starlette_unauthorized_state_access_is_forbidden(manager: SessionTokenManager):
    """Starlette handles authorization failures before its generic 500 handler.

    Args:
        manager: The session manager.
    """

    def forbidden(request: Request) -> JSONResponse:
        """Reject access to another session's client state.

        Args:
            request: The incoming request.

        Raises:
            SessionAuthorizationError: Always.
        """
        msg = "private diagnostics"
        raise SessionAuthorizationError(msg)

    app = Starlette(
        routes=[Route("/", forbidden)],
        exception_handlers={SessionAuthorizationError: session_authorization_error},
    )
    with TestClient(SessionMiddleware(app, manager)) as client:
        response = client.get("/")
    assert response.status_code == 403
    assert response.headers["cache-control"] == "no-store"
    assert "private diagnostics" not in response.text


@pytest.mark.parametrize("origin", ["http://192.0.2.2:3000", "http://localhost:3000"])
@pytest.mark.parametrize("mode", ["dev", "prod"])
def test_plain_http_session_survives_reload(
    manager: SessionTokenManager,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    origin: str,
):
    """A page served over plain HTTP keeps its session in any browser.

    The frontend rewrites the default loopback api_url to the page host, so the
    browser calls the backend over plain HTTP. There every browser drops a
    Secure cookie on a LAN address, and Safari also drops it on localhost. The
    test client, like Safari, never sends a Secure cookie over plain HTTP.

    Args:
        manager: The session manager.
        monkeypatch: Environment fixture.
        mode: The app runtime mode.
        origin: The page's origin, which the backend also serves.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", mode)
    with TestClient(_app(manager), base_url=origin) as client:
        first = client.post("/_reflex/session", json={}, headers={"Origin": origin})
        token = first.json()["client_token"]
        reload = client.post(
            "/_reflex/session",
            json={},
            headers={"Origin": origin, "Reflex-Client-Token": token},
        )
        inspected = client.get("/", headers={"Origin": origin})
    session = manager.decode(first.cookies[manager.cookie_name])
    assert session is not None
    assert reload.json()["client_token"] == token
    assert inspected.json() == {"cookies": [], "session": session.id}


@pytest.mark.parametrize("forwarded", [{}, {"X-Forwarded-Proto": "https"}])
def test_https_session_survives_reload_behind_tls_terminating_proxy(
    manager: SessionTokenManager,
    monkeypatch: pytest.MonkeyPatch,
    forwarded: dict[str, str],
):
    """A single-port app behind a TLS-terminating proxy needs no api_url.

    The proxy keeps the Host header and forwards the page's requests over plain
    http, with or without X-Forwarded-Proto. The page exchanges the credential
    from its WebSocket for the Secure cookie, which the browser sends back over
    https after a reload.

    Args:
        manager: The session manager.
        monkeypatch: Environment fixture.
        forwarded: The forwarding headers that the proxy adds.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    session = manager.create()
    token = manager.create_client_token(session)
    headers = {"Origin": "https://app.test", **forwarded}
    app = _app(manager, allowed_origins=())
    with TestClient(app, base_url="http://app.test") as client:
        exchange = client.post(
            "/_reflex/session",
            json={"session_token": manager.encode(session, exchange=True)},
            headers={**headers, "Reflex-Client-Token": token},
        )
        assert exchange.status_code == 200
        [set_cookie] = exchange.headers.get_list("set-cookie")
        cookie = set_cookie.partition(";")[0]
        client.cookies.clear()
        reload = client.get("/", headers={**headers, "cookie": cookie})
    credential = cookie.partition("=")[2]
    exchanged = manager.decode(credential)
    assert exchanged is not None
    assert exchanged.id == session.id
    assert set_cookie == (
        f"__Host-{manager.cookie_name}={credential}; Path=/; Max-Age=100; HttpOnly; "
        "SameSite=None; Secure; Partitioned"
    )
    assert exchange.json() == {
        "token_type": "cookie",
        "expires_in": 100,
        "refresh_in": manager.refresh_interval,
        "client_token": token,
    }
    assert reload.json() == {"cookies": [], "session": session.id}
