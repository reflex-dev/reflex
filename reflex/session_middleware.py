"""HTTP and WebSocket transport for browser session credentials."""

from __future__ import annotations

import dataclasses
import json
import logging
from contextlib import nullcontext
from ipaddress import ip_address
from typing import TYPE_CHECKING
from urllib.parse import urlsplit
from weakref import WeakSet

from reflex_base import constants
from reflex_base.environment import environment
from reflex_base.event.context import EventContext
from reflex_base.session import SessionToken, SessionTokenManager
from reflex_base.utils.exceptions import SessionAuthorizationError
from reflex_base.utils.types import ASGIApp, Message, Receive, Scope, Send
from starlette.requests import Request
from starlette.responses import JSONResponse

if TYPE_CHECKING:
    from collections.abc import Iterable

    from reflex_base.config import Config

logger = logging.getLogger(__name__)

# The scope key where SessionMiddleware tells the session endpoint whether the
# page that sent the request is served over plain HTTP: its Origin is http, and
# the request did not arrive over https.
_HTTP_PAGE_SCOPE_KEY = "reflex.session_http_page"

# The session managers whose worker already logged an exchange refused to a
# page on an untrusted origin: the browser console of a production page does
# not say why, so the backend log does, once per worker.
_warned_untrusted_origin: WeakSet[SessionTokenManager] = WeakSet()

_DEFAULT_PORTS = {"http": 80, "https": 443}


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


def ssr_server_origins(config: Config) -> list[str]:
    """Get the origins of the SSR server that runs next to this backend.

    Args:
        config: The application configuration.

    Returns:
        The origins its pages have on this machine and on the configured host,
        or an empty list when no SSR server runs next to this backend.
    """
    port = environment.REFLEX_SSR_SERVER_PORT.get()
    if port is None:
        return []
    host = config.backend_host
    hosts = ("localhost", "127.0.0.1", "[::1]", f"[{host}]" if ":" in host else host)
    return list(dict.fromkeys(_origin(f"http://{host}:{port}") for host in hosts))


def trusted_session_origins(config: Config) -> tuple[str, ...]:
    """Get the explicit browser origins allowed to install session credentials.

    A wildcard CORS policy cannot authorize credential exchange: accepting a
    session chosen by another origin would permit session fixation.

    Args:
        config: The application configuration.

    Returns:
        The trusted frontend, API, and explicitly configured CORS origins.
    """
    urls = [
        config.api_url,
        config.deploy_url or "",
        *config.cors_allowed_origins,
        *ssr_server_origins(config),
    ]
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


def _is_loopback(origin: str) -> bool:
    """Whether a page origin is on a host that browsers treat as local.

    Args:
        origin: The page's Origin header.

    Returns:
        Whether the host is localhost, a subdomain of it, or a loopback address.
    """
    try:
        hostname = urlsplit(origin).hostname or ""
    except ValueError:
        return False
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

    Browsers drop a Secure cookie over plain HTTP, and Safari even on localhost,
    so a page served over plain HTTP also gets a plain cookie. Only such a page
    may authenticate with it, and only without a __Host- cookie, so a cookie
    tossed over plain HTTP cannot fixate the session of an HTTPS page. Any
    client can send an http Origin, so a request that arrived over https is
    never such a page's.
    """

    def __init__(
        self, app: ASGIApp, manager: SessionTokenManager, trusted_proxy_hops: int = 0
    ):
        """Wrap an ASGI app with browser session handling.

        Args:
            app: The next ASGI application.
            manager: The app's session manager.
            trusted_proxy_hops: The number of trusted reverse proxies, whose
                X-Forwarded-Proto says whether a request arrived over https.
        """
        self.app = app
        self.manager = manager
        self._trusted_proxy_hops = trusted_proxy_hops
        # Each session cookie name, mapped to whether it is the Secure one.
        self._cookie_names = {
            _cookie_name(manager, secure=True): True,
            _cookie_name(manager, secure=False): False,
        }
        self._warned = False

    def _split_session_headers(
        self, scope: Scope
    ) -> tuple[list[tuple[bytes, bytes]], str, dict[bool, list[str]]]:
        """Take the session cookies out of a request's headers in one pass.

        Args:
            scope: The incoming ASGI scope.

        Returns:
            The headers without the session cookies, the Origin header (an empty
            string when absent), and the session cookie values, keyed by whether
            each is the Secure __Host- cookie.
        """
        origin = ""
        found: dict[bool, list[str]] = {True: [], False: []}
        headers = []
        for name, value in scope.get("headers", []):
            lowered = name.lower()
            if lowered == b"origin":
                origin = value.decode("latin-1")
            if lowered != b"cookie":
                headers.append((name, value))
                continue
            remaining = []
            for part in value.decode("latin-1").split(";"):
                cookie_name, _, cookie_value = part.strip().partition("=")
                secure = self._cookie_names.get(cookie_name)
                if secure is None:
                    remaining.append(part)
                else:
                    found[secure].append(cookie_value)
            if remaining:
                headers.append((name, ";".join(remaining).strip().encode("latin-1")))
        return headers, origin, found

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

        headers, origin, found = self._split_session_headers(scope)
        http_page = origin.startswith("http://") and not _is_https(
            _request_scheme(scope, self._trusted_proxy_hops)
        )
        credentials = found[True]
        if not credentials and http_page:
            credentials = found[False]
            # Only the plain cookie came back, so the browser dropped the Secure
            # one, which Safari does even on a local host.
            if credentials and not self._warned and not _is_loopback(origin):
                self._warned = True
                logger.warning(
                    f"Session cookies for the page at {_clip(origin)} are not "
                    "Secure, because the page is served over plain HTTP, where "
                    "browsers drop Secure cookies. Serve the app over HTTPS. This "
                    "warning is logged once per worker."
                )
        scope["headers"] = headers
        scope[_HTTP_PAGE_SCOPE_KEY] = http_page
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


def _host_authority(host: str, default_port: int) -> tuple[str | None, int] | None:
    """Split a ``Host`` header value into a lowercase hostname and a port.

    Args:
        host: The header value; only its first comma-separated entry is used.
        default_port: The port to assume when the value names none.

    Returns:
        The (hostname, port) pair, or None when the value is malformed.
    """
    try:
        parts = urlsplit(f"//{host.partition(',')[0].strip()}")
        port = parts.port
    except ValueError:
        return None
    return parts.hostname, port or default_port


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


def _is_https(scheme: str | None) -> bool:
    """Whether a request scheme, or an ``X-Forwarded-Proto`` entry, is a TLS one.

    Args:
        scheme: The scheme, if known.

    Returns:
        Whether it is https or wss, in any case.
    """
    return (scheme or "").lower() in ("https", "wss")


def _request_scheme(scope: Scope, trusted_proxy_hops: int) -> str | None:
    """Get the scheme that a request arrived over, at the backend or a trusted proxy.

    The session exchange's origin check and the session cookies both go by it,
    so that they agree on which requests arrived over https.

    Args:
        scope: The request's ASGI scope.
        trusted_proxy_hops: The number of trusted reverse proxies; 0 trusts none.

    Returns:
        ``https`` when the ASGI scheme is https or wss, otherwise the trusted
        ``X-Forwarded-Proto`` entry, if any.
    """
    if _is_https(scope.get("scheme")):
        return "https"
    # Join repeated header lines as engine.io does for the websocket.
    return _trusted_forwarded_value(
        ",".join(
            value.decode("latin-1")
            for name, value in scope.get("headers", [])
            if name.lower() == b"x-forwarded-proto"
        ),
        trusted_proxy_hops,
        appended=False,
    )


def _request_hosts(
    host: str | None,
    forwarded_host: str | None,
    forwarded_proto: str | None,
    trusted_proxy_hops: int,
) -> tuple[tuple[str | None, str | None], str | None]:
    """Get the hosts that a request was sent to, as trusted proxies report them.

    The event websocket and the session exchange both read the forwarded host
    here, so that they trust the same page origins. The session exchange reads
    the scheme with ``_request_scheme``, which also counts the ASGI scheme.

    Args:
        host: The request's ``Host`` header.
        forwarded_host: The request's ``X-Forwarded-Host`` header.
        forwarded_proto: The request's ``X-Forwarded-Proto`` header.
        trusted_proxy_hops: The number of trusted reverse proxies; 0 trusts none.

    Returns:
        The ``Host`` header and the trusted ``X-Forwarded-Host`` entry, and the
        trusted ``X-Forwarded-Proto`` entry, if any.
    """
    trusted_host = _trusted_forwarded_value(
        forwarded_host or "", trusted_proxy_hops, appended=False
    )
    trusted_proto = _trusted_forwarded_value(
        forwarded_proto or "", trusted_proxy_hops, appended=False
    )
    return (host, trusted_host), trusted_proto


def _origin_matches_request(
    origin: str,
    hosts: Iterable[str | None],
    forwarded_proto: str | None,
    *,
    any_port: bool = False,
) -> bool:
    """Whether a browser ``Origin`` names the host the request was sent to.

    An https origin matches a request that arrived over plain http, since a
    TLS-terminating proxy need not send ``X-Forwarded-Proto``, but an http
    origin never matches a request that arrived over https.

    Args:
        origin: The request's ``Origin`` header.
        hosts: The request's ``Host`` header and any trusted forwarded host.
        forwarded_proto: The trusted ``X-Forwarded-Proto`` entry or the scheme
            that the request arrived over, if known.
        any_port: Whether to match the host on any port.

    Returns:
        Whether the origin is the request's own origin.
    """
    try:
        parts = urlsplit(origin)
        port = parts.port
    except ValueError:
        return False
    default_port = _DEFAULT_PORTS.get(parts.scheme)
    # A browser serializes an origin as scheme://host[:port], nothing more.
    if (
        default_port is None
        or not parts.hostname
        or "@" in parts.netloc
        or origin != f"{parts.scheme}://{parts.netloc}"
    ):
        return False
    if parts.scheme == "http" and _is_https(forwarded_proto):
        return False
    hostname, port = parts.hostname, port or default_port
    return any(
        (authority := _host_authority(host, default_port)) is not None
        and authority[0] == hostname
        and (any_port or authority[1] == port)
        for host in hosts
        if host
    )


def _trusted_origin(
    request: Request, allowed_origins: tuple[str, ...], trusted_proxy_hops: int
) -> bool:
    """Check whether the page that sent a request may install a session credential.

    The frontend replaces a loopback API host with the host of its own page, so
    a page on the host that this request was sent to is trusted as the event
    websocket trusts it: by the ``Host`` header, or an ``X-Forwarded-Host``
    from a trusted proxy. A page cannot set headers on a websocket handshake,
    but it can set ``X-Forwarded-Host`` on a fetch, which a proxy may pass
    through, so that header counts only when the browser reports the page as
    same-origin. A plain HTTP page never matches a request that arrived over
    https, whatever a trusted proxy reports. Development serves that page on
    another port.

    Args:
        request: The incoming session request.
        allowed_origins: Explicit browser origins trusted to exchange credentials.
        trusted_proxy_hops: The number of trusted reverse proxies.

    Returns:
        Whether the request Origin is trusted.
    """
    headers = request.headers
    origin = headers.get("origin")
    if origin is None:
        return False
    if origin in allowed_origins:
        return True
    # Join repeated header lines as engine.io does for the websocket.
    (host, forwarded_host), _ = _request_hosts(
        headers.get("host"),
        ",".join(headers.getlist("x-forwarded-host")),
        None,
        trusted_proxy_hops,
    )
    scheme = _request_scheme(request.scope, trusted_proxy_hops)
    any_port = environment.REFLEX_ENV_MODE.get() == constants.Env.DEV
    if _origin_matches_request(origin, (host,), scheme, any_port=any_port):
        return True
    return headers.get("sec-fetch-site") == "same-origin" and _origin_matches_request(
        origin, (forwarded_host,), scheme, any_port=any_port
    )


async def session_endpoint(
    request: Request,
    *,
    manager: SessionTokenManager,
    allowed_origins: tuple[str, ...] = (),
    trusted_proxy_hops: int = 0,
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
        trusted_proxy_hops: The number of trusted reverse proxies, whose
            X-Forwarded-Host and X-Forwarded-Proto name the page's host.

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
        if not _trusted_origin(request, allowed_origins, trusted_proxy_hops):
            origin = request.headers.get("origin")
            if origin is not None and manager not in _warned_untrusted_origin:
                _warned_untrusted_origin.add(manager)
                logger.warning(
                    f"Refused a browser session to the page at {_clip(origin)}, "
                    "whose origin the backend does not trust, so the page loses "
                    "its state on every reload and every reconnect. Add the "
                    "origin to deploy_url or cors_allowed_origins. This warning "
                    "is logged once per worker."
                )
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
        for secure in (
            (True, False) if request.scope[_HTTP_PAGE_SCOPE_KEY] else (True,)
        )
    )
    return response
