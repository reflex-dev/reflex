"""HTTP and WebSocket transport for browser session credentials."""

from __future__ import annotations

import dataclasses
import enum
import json
import logging
from contextlib import nullcontext
from ipaddress import ip_address
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from reflex_base import constants
from reflex_base.environment import environment
from reflex_base.event.context import EventContext
from reflex_base.session import SessionToken, SessionTokenManager
from reflex_base.utils.exceptions import SessionAuthorizationError
from reflex_base.utils.types import ASGIApp, Message, Receive, Scope, Send
from starlette.requests import Request
from starlette.responses import JSONResponse

if TYPE_CHECKING:
    from reflex_base.config import Config

logger = logging.getLogger(__name__)

# The scope key where SessionMiddleware tells the session endpoint which
# session cookies the request's transport can keep.
_COOKIE_TRANSPORT_SCOPE_KEY = "reflex.session_cookie_transport"


class _CookieTransport(enum.Enum):
    """How the browser reaches the backend, which decides its session cookies.

    Each value lists the cookies that the session endpoint sets, by whether each
    is the Secure __Host- cookie.
    """

    SECURE = (True,)
    # Safari refuses Secure cookies over plain HTTP even on a local host.
    LOOPBACK_HTTP = (True, False)
    PLAIN_HTTP = (False,)

    def credentials(self, secure: list[str], plain: list[str]) -> list[str]:
        """Pick the session cookie values that a request may authenticate with.

        A request over HTTPS reads only the __Host- cookie, so a cookie tossed
        over plain HTTP cannot fixate the session of an HTTPS page. A local plain
        HTTP request falls back to the plain cookie only without a __Host-
        cookie.

        Args:
            secure: The values of the request's __Host- session cookies.
            plain: The values of the request's plain HTTP session cookies.

        Returns:
            The values to authenticate with.
        """
        if self is _CookieTransport.PLAIN_HTTP:
            return plain
        if secure or self is _CookieTransport.SECURE:
            return secure
        return plain


def _origin(url: str) -> str:
    """Extract a normalized HTTP origin from a configured URL.

    Args:
        url: The configured frontend or API URL.

    Returns:
        The URL's origin, or an empty string for non-HTTP URLs.
    """
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return ""
    host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
    port = parsed.port
    if port is not None and port != (443 if parsed.scheme == "https" else 80):
        host += f":{port}"
    return f"{parsed.scheme}://{host}"


def trusted_session_origins(config: Config) -> tuple[str, ...]:
    """Get the explicit browser origins allowed to install session credentials.

    A wildcard CORS policy cannot authorize credential exchange: accepting a
    session chosen by another origin would permit session fixation.

    Args:
        config: The application configuration.

    Returns:
        The trusted frontend, API, and explicitly configured CORS origins.
    """
    urls = [config.api_url, config.deploy_url or "", *config.cors_allowed_origins]
    if environment.REFLEX_ENV_MODE.get() == constants.Env.DEV:
        port = config.frontend_port or constants.DefaultPorts.FRONTEND_PORT
        urls.extend(
            f"http://{host}:{port}" for host in ("localhost", "127.0.0.1", "[::1]")
        )
    return tuple(dict.fromkeys(origin for url in urls if (origin := _origin(url))))


_MAX_LOGGED_HEADER = 200


def _clip(value: str | None) -> str:
    """Quote a request header value for a log line, cut to a bounded length.

    Args:
        value: The header value, if any.

    Returns:
        The quoted, possibly shortened value.
    """
    return repr(value if value is None else value[:_MAX_LOGGED_HEADER])


def _trusted_forwarded_value(
    value: str, trusted_proxy_hops: int, *, appended: bool = True
) -> str | None:
    """Pick the entry a trusted proxy chain wrote into a comma-separated header.

    A proxy that appends what it received makes the entry ``trusted_proxy_hops``
    from the right the outermost trusted proxy's, and any entry left of it the
    client's. Proxies set ``X-Forwarded-Host`` and ``X-Forwarded-Proto`` rather
    than append to them, so for those a chain shorter than
    ``trusted_proxy_hops`` holds only entries trusted proxies wrote, and its
    leftmost entry is the outermost one.

    Args:
        value: The header value, e.g. of ``X-Forwarded-For``.
        trusted_proxy_hops: The number of trusted reverse proxies; 0 trusts none.
        appended: Whether every trusted proxy appends an entry, as for
            ``X-Forwarded-For``.

    Returns:
        The trusted entry, or None when no proxy is trusted, the header is
        empty, or an appended chain is shorter than ``trusted_proxy_hops``.
    """
    if not trusted_proxy_hops:
        return None
    entries = [entry.strip() for entry in value.split(",") if entry.strip()]
    if len(entries) >= trusted_proxy_hops:
        return entries[-trusted_proxy_hops]
    return None if appended or not entries else entries[0]


def _is_loopback(hostname: str) -> bool:
    """Whether browsers treat a host as local, so it accepts Secure cookies over HTTP.

    Args:
        hostname: The host name or IP address, without IPv6 brackets.

    Returns:
        Whether the host is localhost, a subdomain of it, or a loopback address.
    """
    if hostname == "localhost" or hostname.endswith(".localhost"):
        return True
    try:
        return ip_address(hostname).is_loopback
    except ValueError:
        return False


def _cookie_name(manager: SessionTokenManager, secure: bool) -> str:
    """Get the app-specific cookie name for this transport.

    Args:
        manager: The app's session manager.
        secure: Whether the cookie uses the secure host prefix.

    Returns:
        The cookie name.
    """
    return f"__Host-{manager.cookie_name}" if secure else manager.cookie_name


def _session_cookie(
    manager: SessionTokenManager, session: SessionToken, secure: bool
) -> bytes:
    """Serialize a session cookie without requiring Python's Partitioned support.

    Args:
        manager: The app's session manager.
        session: The session to encode.
        secure: Whether to use a secure, partitioned cookie.

    Returns:
        The Set-Cookie header value.
    """
    attributes = "SameSite=None; Secure; Partitioned" if secure else "SameSite=Lax"
    return (
        f"{_cookie_name(manager, secure)}={manager.encode(session)}; "
        f"Path=/; Max-Age={session.expires_at - session.issued_at}; HttpOnly; "
        f"{attributes}"
    ).encode("ascii")


class SessionMiddleware:
    """Validate sessions, hide their credentials, and scope request state access.

    Browsers drop a Secure cookie that a plain HTTP response from a host other
    than localhost sets, so each request's transport, not the configuration,
    decides which session cookie the request reads and the endpoint sets.
    """

    def __init__(
        self,
        app: ASGIApp,
        manager: SessionTokenManager,
        api_url: str,
        trusted_proxy_hops: int = 0,
    ):
        """Wrap an ASGI app with browser session handling.

        Args:
            app: The next ASGI application.
            manager: The app's session manager.
            api_url: The configured externally reachable backend URL.
            trusted_proxy_hops: The number of trusted reverse proxies, whose
                X-Forwarded-Proto names the scheme that the browser used.
        """
        self.app = app
        self.manager = manager
        # The frontend keeps the https scheme of an API URL on any page.
        self._https_api = urlsplit(api_url).scheme == "https"
        self._trusted_proxy_hops = trusted_proxy_hops
        self._secure_cookie_name = _cookie_name(manager, secure=True)
        self._warned = False

    def _transport(
        self, scope: Scope, origin: str, forwarded_proto: str
    ) -> _CookieTransport:
        """Decide how the page that sent a request reaches the backend.

        An https page cannot call a plain HTTP backend, so the Origin shows the
        browser's scheme even behind a TLS proxy that sends no
        X-Forwarded-Proto. A request without an Origin is not a page's fetch or
        WebSocket, or is a same-origin GET, which a cookie tossed over plain
        HTTP must not authenticate.

        Args:
            scope: The incoming ASGI scope.
            origin: The request's Origin header, or an empty string.
            forwarded_proto: The request's X-Forwarded-Proto header, or an empty
                string.

        Returns:
            The transport, which decides the request's session cookies.
        """
        if self._https_api or not origin.startswith("http://"):
            return _CookieTransport.SECURE
        scheme = _trusted_forwarded_value(
            forwarded_proto, self._trusted_proxy_hops, appended=False
        ) or scope.get("scheme", "")
        if scheme.lower() in {"https", "wss"}:
            return _CookieTransport.SECURE
        try:
            hostname = urlsplit(origin).hostname
        except ValueError:
            return _CookieTransport.SECURE
        if hostname is None:
            return _CookieTransport.SECURE
        if _is_loopback(hostname):
            return _CookieTransport.LOOPBACK_HTTP
        return _CookieTransport.PLAIN_HTTP

    def _split_session_headers(
        self, scope: Scope
    ) -> tuple[list[tuple[bytes, bytes]], str, str, list[str], list[str]]:
        """Take the session cookies out of a request's headers in one pass.

        Args:
            scope: The incoming ASGI scope.

        Returns:
            The headers without the session cookies, the Origin and the
            X-Forwarded-Proto header (each an empty string when absent), and the
            values of the __Host- and the plain HTTP session cookies.
        """
        origin = forwarded_proto = ""
        secure_credentials, plain_credentials = [], []
        headers = []
        for name, value in scope.get("headers", []):
            lowered = name.lower()
            if lowered == b"origin":
                origin = value.decode("latin-1")
            elif lowered == b"x-forwarded-proto":
                proto = value.decode("latin-1")
                forwarded_proto = (
                    f"{forwarded_proto},{proto}" if forwarded_proto else proto
                )
            elif lowered == b"cookie":
                remaining = []
                for part in value.decode("latin-1").split(";"):
                    cookie_name, _, cookie_value = part.strip().partition("=")
                    if cookie_name == self._secure_cookie_name:
                        secure_credentials.append(cookie_value)
                    elif cookie_name == self.manager.cookie_name:
                        plain_credentials.append(cookie_value)
                    else:
                        remaining.append(part)
                if remaining:
                    headers.append((
                        name,
                        ";".join(remaining).strip().encode("latin-1"),
                    ))
                continue
            headers.append((name, value))
        return headers, origin, forwarded_proto, secure_credentials, plain_credentials

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Validate credentials before invoking HTTP or WebSocket handlers.

        Args:
            scope: The incoming ASGI scope.
            receive: The request message receiver.
            send: The response message sender.

        Raises:
            SessionAuthorizationError: If state access fails after a response started.
        """
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return

        headers, origin, forwarded_proto, secure_credentials, plain_credentials = (
            self._split_session_headers(scope)
        )
        transport = self._transport(scope, origin, forwarded_proto)
        if transport is _CookieTransport.PLAIN_HTTP and not self._warned:
            self._warned = True
            logger.warning(
                f"Session cookies for the page at {_clip(origin)} are not Secure, "
                "because it calls the backend over plain HTTP, where browsers drop "
                "Secure cookies. Serve the app over HTTPS. If browsers already use "
                "HTTPS through a reverse proxy, set api_url to the public https URL "
                "or set trusted_proxy_hops so that X-Forwarded-Proto counts. This "
                "warning is logged once per worker."
            )
        credentials = transport.credentials(secure_credentials, plain_credentials)
        scope["headers"] = headers
        scope[_COOKIE_TRANSPORT_SCOPE_KEY] = transport
        session = self.manager.decode(credentials[0]) if len(credentials) == 1 else None
        scope["reflex.session"] = session
        response_started = False

        async def send_response(message: Message) -> None:
            """Record that the response started, so a late error is not replaced.

            Args:
                message: The outgoing ASGI message.
            """
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            context = dataclasses.replace(
                EventContext.get(), token="", session_token=session
            )
        except LookupError:
            context = nullcontext()
        with context:
            try:
                await self.app(
                    scope,
                    receive,
                    send if scope["type"] == "websocket" else send_response,
                )
            except SessionAuthorizationError as error:
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                    return
                if response_started:
                    raise
                response = await session_authorization_error(Request(scope), error)
                await response(scope, receive, send_response)


async def session_authorization_error(  # noqa: RUF029
    _request: Request, _exception: Exception
) -> JSONResponse:
    """Reject unauthorized state access without disclosing credential details.

    Args:
        _request: The incoming request.
        _exception: The authorization failure.

    Returns:
        A no-store forbidden response.
    """
    return JSONResponse(
        {"detail": "The session does not authorize this client token."},
        status_code=403,
        headers={"Cache-Control": "no-store"},
    )


def _trusted_origin(request: Request, allowed_origins: tuple[str, ...]) -> bool:
    """Check whether the page that sent a request may install a session credential.

    The frontend replaces a loopback API host with the host of its own page, so
    a page on the host that this request reached is trusted when it uses the
    scheme of the request. Development serves that page on another port.
    Production trusts only the origin of the request itself.

    Args:
        request: The incoming session request.
        allowed_origins: Explicit browser origins trusted to exchange credentials.

    Returns:
        Whether the request Origin is trusted.
    """
    origin = request.headers.get("origin")
    if origin is None:
        return False
    if origin in allowed_origins:
        return True
    try:
        page = urlsplit(origin)
        hostname, port = page.hostname, page.port
    except ValueError:
        return False
    if page.scheme != request.url.scheme or hostname != request.url.hostname:
        return False
    # Development serves the frontend on another port of the backend host.
    if environment.REFLEX_ENV_MODE.get() == constants.Env.DEV:
        return True
    # A proxy can forward the Host header with the default port written out.
    default_port = 443 if page.scheme == "https" else 80
    return (port or default_port) == (request.url.port or default_port)


async def session_endpoint(
    request: Request,
    *,
    manager: SessionTokenManager,
    allowed_origins: tuple[str, ...] = (),
) -> JSONResponse:
    """Create or renew a browser session and return a bound client token.

    The JSON response never includes the session credential. Non-simple fetch
    requests are required so browser cross-origin requests must pass CORS.
    Installing a credential supplied by a WebSocket bootstrap additionally
    requires an explicit trusted Origin to prevent session fixation.

    Args:
        request: The incoming POST request, after SessionMiddleware.
        manager: The app's session manager.
        allowed_origins: Explicit browser origins trusted to exchange credentials.

    Returns:
        A no-store response with session metadata or a request rejection.
    """
    if request.headers.get("sec-fetch-mode") == "navigate" or (
        request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        != "application/json"
        and "reflex-client-token" not in request.headers
    ):
        return JSONResponse(
            {"detail": "Use a JSON fetch request to establish a session."},
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )

    try:
        payload = json.loads(await request.body() or b"{}")
    except (ValueError, UnicodeError, RecursionError):
        payload = None
    if not isinstance(payload, dict) or (
        "session_token" in payload and not isinstance(payload["session_token"], str)
    ):
        return JSONResponse(
            {"detail": "Expected a JSON object with an optional session_token string."},
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )

    session = request.scope.get("reflex.session")
    if session is None and "session_token" in payload:
        if not _trusted_origin(request, allowed_origins):
            return JSONResponse(
                {"detail": "Session exchange requires a trusted Origin."},
                status_code=403,
                headers={"Cache-Control": "no-store"},
            )
        session = manager.decode(payload["session_token"], exchange=True)
        if session is None:
            return JSONResponse(
                {"detail": "Invalid or expired session token."},
                status_code=401,
                headers={"Cache-Control": "no-store"},
            )
    session = manager.refresh(session) if session is not None else manager.create()
    client_token = manager.client_token_for(
        session, request.headers.get("reflex-client-token", "")
    )
    response = JSONResponse(
        {
            "token_type": "cookie",
            "expires_in": session.expires_at - session.issued_at,
            "refresh_in": manager.refresh_interval,
            "client_token": client_token,
        },
        headers={"Cache-Control": "no-store"},
    )
    response.raw_headers.extend(
        (b"set-cookie", _session_cookie(manager, session, secure))
        for secure in request.scope[_COOKIE_TRANSPORT_SCOPE_KEY].value
    )
    return response
