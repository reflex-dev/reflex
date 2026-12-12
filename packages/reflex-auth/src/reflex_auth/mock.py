"""Mock sign-in for development and tests.

With ``REFLEX_MOCK_AUTH_SECRET`` set, a browser carrying a ``_rxe_mock_auth``
cookie signed with that secret is signed in as whoever the cookie names, with no
identity provider involved. The identity is resolved where every authorization
decision reads the user (``resolve_userinfo``), so the page guard,
``@reflex_auth.event(auth=...)`` checks and ``AuthUserState`` see the mock user. The
provider's own state does not: its ``userinfo`` var, ``has_any_token`` and access
token stay empty, so code calling the identity provider's APIs gets nothing.

A mock identity is resolved ahead of any real session and checked on every
event, so it stops working the moment it expires; a deleted cookie stops on the
next page load. Swapping the cookie for another user resets the app state, as a
logout would. Logging out does not clear it; delete the cookie to sign out. Anyone
holding the secret can mint any identity for every app that shares it, so give
each app its own.

It is never active in prod mode: :func:`check_mock_auth_allowed` makes the
``AuthPlugin`` refuse to start there, and :func:`mock_auth_enabled` reads as off
regardless. Everything else counts as development, including a backend started
without ``--env prod``, so set the secret only where that is acceptable.
"""

from __future__ import annotations

import base64
import binascii
import datetime
import hashlib
import hmac
import json
import logging
import os
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from starlette.requests import cookie_parser

from reflex_auth.consts import MOCK_AUTH_COOKIE

if TYPE_CHECKING:
    from reflex.state import BaseState
    from reflex_auth.oidc.state import OIDCAuthState
    from reflex_auth.oidc.types import OIDCUserInfo

__all__ = [
    "MOCK_AUTH_COOKIE",
    "MOCK_AUTH_SECRET_ENV",
    "MockAuthError",
    "MockIdentity",
    "check_mock_auth_allowed",
    "mock_auth_enabled",
    "read_mock_identity",
    "sign_mock_identity",
]

MOCK_AUTH_SECRET_ENV = "REFLEX_MOCK_AUTH_SECRET"
"""Environment variable holding the secret mock sign-in cookies are signed with."""

logger = logging.getLogger(__name__)

_VERSION = "v1"
_MIN_SECRET_LENGTH = 32
_DEFAULT_LIFETIME = datetime.timedelta(hours=1)
_warned = False

# The signed payload's keys.
_CLAIMS = "claims"
_EXPIRES = "exp"
_PROVIDER = "provider"


class MockAuthError(RuntimeError):
    """Mock sign-in is configured where it may not be, or misconfigured."""


@dataclass(frozen=True, kw_only=True)
class MockIdentity:
    """A verified mock identity.

    Attributes:
        claims: The userinfo claims the app sees.
        provider: The ``__provider__`` to sign in through; ``None`` means the
            first configured provider.
    """

    claims: dict[str, Any]
    provider: str | None = None


def _secret() -> str | None:
    """Read the mock sign-in secret from the environment.

    Returns:
        The secret, or None when it is unset or empty.
    """
    return os.environ.get(MOCK_AUTH_SECRET_ENV) or None


def _is_prod_mode() -> bool:
    """Whether the app is running in prod mode.

    Returns:
        True in prod mode.
    """
    from reflex.utils.exec import is_prod_mode

    return is_prod_mode()


def check_mock_auth_allowed() -> None:
    """Refuse a mock sign-in configuration that must not run, else warn it is on.

    Raises:
        MockAuthError: The secret is set in prod mode, or is too short to sign
            with.
    """
    secret = _secret()
    if secret is None:
        return
    if _is_prod_mode():
        msg = (
            f"{MOCK_AUTH_SECRET_ENV} is set but the app is running in prod mode. "
            "Mock sign-in is for development and tests only; unset it."
        )
        raise MockAuthError(msg)
    if len(secret) < _MIN_SECRET_LENGTH:
        msg = (
            f"{MOCK_AUTH_SECRET_ENV} must be at least {_MIN_SECRET_LENGTH} characters."
        )
        raise MockAuthError(msg)
    global _warned
    if _warned:
        return
    _warned = True
    logger.warning(
        "Mock sign-in is on (%s is set): a signed %s cookie signs a browser in "
        "without the identity provider.",
        MOCK_AUTH_SECRET_ENV,
        MOCK_AUTH_COOKIE,
    )


def mock_auth_enabled() -> bool:
    """Whether mock sign-in cookies are honored by this process.

    Returns:
        True when the secret is set, long enough, and the app is not in prod
        mode.
    """
    secret = _secret()
    return (
        secret is not None and len(secret) >= _MIN_SECRET_LENGTH and not _is_prod_mode()
    )


def _b64encode(raw: bytes) -> str:
    """Encode bytes as unpadded URL-safe base64.

    Args:
        raw: The bytes to encode.

    Returns:
        The encoded text.
    """
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    """Decode unpadded URL-safe base64.

    Args:
        text: The encoded text.

    Returns:
        The decoded bytes.
    """
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _signature(secret: str, payload: str) -> str:
    """Sign a mock identity payload with HMAC-SHA256.

    Args:
        secret: The mock sign-in secret.
        payload: The encoded payload to sign.

    Returns:
        The encoded signature.
    """
    digest = hmac.new(
        secret.encode(), f"{_VERSION}.{payload}".encode(), hashlib.sha256
    ).digest()
    return _b64encode(digest)


def sign_mock_identity(
    claims: Mapping[str, Any],
    *,
    provider: str | None = None,
    lifetime: datetime.timedelta = _DEFAULT_LIFETIME,
    secret: str | None = None,
) -> str:
    """Mint the ``_rxe_mock_auth`` cookie value for an identity.

    Args:
        claims: The userinfo claims the app will see; ``sub`` is required.
        provider: The ``__provider__`` to sign in through, for an app with
            several. Defaults to the first configured provider.
        lifetime: How long the cookie value is accepted (one hour by default).
        secret: The signing secret; defaults to ``REFLEX_MOCK_AUTH_SECRET``.

    Returns:
        The cookie value.

    Raises:
        MockAuthError: No usable secret, or no ``sub`` claim.
    """
    secret = secret if secret is not None else _secret()
    if not secret or len(secret) < _MIN_SECRET_LENGTH:
        msg = (
            f"{MOCK_AUTH_SECRET_ENV} must be at least {_MIN_SECRET_LENGTH} characters."
        )
        raise MockAuthError(msg)
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        msg = "A mock identity needs a non-empty string 'sub' claim."
        raise MockAuthError(msg)
    body: dict[str, Any] = {
        _CLAIMS: dict(claims),
        _EXPIRES: int(time.time() + lifetime.total_seconds()),
    }
    if provider is not None:
        body[_PROVIDER] = provider
    payload = _b64encode(json.dumps(body, separators=(",", ":")).encode())
    return f"{_VERSION}.{payload}.{_signature(secret, payload)}"


def read_mock_identity(
    value: str | None, *, secret: str | None = None, now: float | None = None
) -> MockIdentity | None:
    """Verify a ``_rxe_mock_auth`` cookie value.

    Args:
        value: The cookie value.
        secret: The signing secret; defaults to ``REFLEX_MOCK_AUTH_SECRET``.
        now: The current time, for tests.

    Returns:
        The identity, or ``None`` for anything not signed with the secret,
        expired, or malformed.
    """
    secret = secret if secret is not None else _secret()
    if not value or not secret:
        return None
    version, _, rest = value.partition(".")
    payload, _, signature = rest.partition(".")
    if version != _VERSION or not payload or not signature:
        return None
    if not hmac.compare_digest(
        signature.encode(), _signature(secret, payload).encode()
    ):
        return None
    try:
        body = json.loads(_b64decode(payload))
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(body, dict):
        return None
    claims, exp, provider = body.get(_CLAIMS), body.get(_EXPIRES), body.get(_PROVIDER)
    if (
        not isinstance(claims, dict)
        or not isinstance(claims.get("sub"), str)
        or not claims["sub"]
        or not isinstance(exp, int)
        or (provider is not None and not isinstance(provider, str))
    ):
        return None
    if exp <= (now if now is not None else time.time()):
        return None
    return MockIdentity(claims=claims, provider=provider)


def _cookie_value(provider_state: BaseState) -> str:
    """The browser's ``_rxe_mock_auth`` as this event sees it.

    The request's own ``Cookie`` header decides when there is one, so a deleted
    cookie stops signing in on the next connection; the value
    ``/_reflex/cookies/sync`` last stored is only used without one, as when a
    cross-site websocket carries no cookies.

    Returns:
        The raw cookie value, or an empty string when the cookie is absent.
    """
    header = provider_state.router.headers.cookie
    if header:
        return cookie_parser(header).get(MOCK_AUTH_COOKIE, "")
    return str(getattr(provider_state, "_mock_identity", "") or "")


async def resolve_mock_identity(
    state: BaseState, providers: Sequence[type[OIDCAuthState]]
) -> tuple[OIDCUserInfo, type[OIDCAuthState]] | None:
    """The mock identity this event signs in with, and the provider it names.

    Args:
        state: Any state on the current event's tree.
        providers: The configured providers, in order.

    Returns:
        The claims and provider when mock sign-in is on and the browser carries
        a valid cookie naming a configured provider (or naming none, which
        means the first); otherwise ``None``.
    """
    if not mock_auth_enabled() or not providers:
        return None
    first = await state.get_state(providers[0])
    identity = read_mock_identity(_cookie_value(first))
    if identity is None:
        return None
    for provider in providers:
        if identity.provider in (None, provider.__provider__):
            return identity.claims, provider  # pyright: ignore[reportReturnType]
    return None
