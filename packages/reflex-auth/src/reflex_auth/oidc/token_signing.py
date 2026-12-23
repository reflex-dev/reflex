"""Signatures that mark an access token as one this server obtained itself.

The tokens ride in cookies the browser can rewrite, and reach the server again
through the cookie sync and the popup handoff. A provider whose login yields a
signed ID token proves the session with it; a plain OAuth 2.0 provider
(Snowflake) has nothing but the access token, and nothing in that token says
which client it was issued to. So the server signs each access token it gets
from its own token endpoint (a code exchange or a refresh), together with the
provider and the expiry the endpoint reported, and accepts only a token whose
signature verifies.

The key is the app's ``REFLEX_SECRET_KEY`` ring (comma-separated, newest
first, each at least 32 bytes), the same one Reflex signs browser sessions
with: on a Reflex release with signed sessions it is read through Reflex, so a
key ``reflex run`` generated is shared too. Without one, a random key is
generated for this process, with a warning. A signature from another key (a
restart, a worker that generated its own, a rotated-out key) does not verify,
and the session recovers through its refresh token: the refresh is a server
exchange, so its new token is signed with this process's key.

A purpose-specific key is derived from each secret, so these signatures cannot
be confused with any other use of the secret.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import logging
import os
import secrets
from functools import cache

logger = logging.getLogger(__name__)

_PURPOSE = b"reflex-enterprise/oidc-access-token/v1"
_MIN_KEY_BYTES = 32


def _secret_ring() -> list[str]:
    """The app's secret keys, newest first.

    Returns:
        The configured keys, or a single key generated for this process.

    Raises:
        ValueError: If a configured key is shorter than 32 bytes.
    """
    try:
        from reflex_base.session import ensure_secret_key
    except ImportError:
        ensure_secret_key = None
    if ensure_secret_key is not None:
        # Reflex validates the ring, and shares a key `reflex run` generated
        # with its workers.
        return [key.strip() for key in ensure_secret_key().split(",")]
    if configured := os.environ.get("REFLEX_SECRET_KEY", "").strip():
        keys = [key.strip() for key in configured.split(",")]
        if any(len(key.encode()) < _MIN_KEY_BYTES for key in keys):
            msg = f"REFLEX_SECRET_KEY keys must each be at least {_MIN_KEY_BYTES} bytes"
            raise ValueError(msg)
        return keys
    logger.warning(
        "REFLEX_SECRET_KEY is not set; access tokens are signed with a key "
        "generated for this process. A restart, or another worker, refreshes "
        "each session once before accepting it. Set REFLEX_SECRET_KEY to a "
        "random value of at least 32 bytes on every backend process."
    )
    return [secrets.token_hex(32)]


@cache
def _keys() -> tuple[bytes, ...]:
    """The signing keys derived from the secret ring, the signing key first.

    Returns:
        The derived keys, the current signing key first.
    """
    return tuple(
        hmac.digest(secret.encode(), _PURPOSE, "sha256") for secret in _secret_ring()
    )


def signing_key_id() -> str:
    """Identify the key this process signs with, without revealing it.

    Returns:
        A digest that differs between signing keys.
    """
    return _encode(hmac.digest(_keys()[0], b"key-id", "sha256"))


def _message(provider: str, access_token: str, expires_at: str) -> bytes:
    """Build the bytes that are signed for an access token.

    Args:
        provider: The provider that issued the token.
        access_token: The access token.
        expires_at: The token's expiry, as text.

    Returns:
        The fields joined with a length prefix each.
    """
    # Length-prefixed, so no field can run into the next.
    fields = (provider, expires_at, access_token)
    return b"".join(
        len(raw := field.encode()).to_bytes(4, "big") + raw for field in fields
    )


def _encode(digest: bytes) -> str:
    """Encode a digest as unpadded URL-safe base64.

    Args:
        digest: The digest to encode.

    Returns:
        The encoded text.
    """
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def sign_access_token(provider: str, access_token: str, expires_at: str) -> str:
    """Sign an access token the server obtained from a token endpoint.

    Args:
        provider: The provider's ``__provider__``.
        access_token: The access token.
        expires_at: Its expiry, exactly as the cookie carries it.

    Returns:
        The signature, base64url without padding.
    """
    return _encode(
        hmac.digest(_keys()[0], _message(provider, access_token, expires_at), "sha256")
    )


def verify_access_token(
    provider: str, access_token: str, expires_at: str, signature: str
) -> bool:
    """Whether a signature marks this token as one the server obtained.

    Args:
        provider: The provider's ``__provider__``.
        access_token: The access token.
        expires_at: Its expiry, exactly as the cookie carries it.
        signature: The signature from the cookie.

    Returns:
        True when any key in the ring signed exactly these values.
    """
    if not signature or len(signature) > 64:
        return False
    try:
        presented = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
    except (binascii.Error, ValueError):
        return False
    message = _message(provider, access_token, expires_at)
    return any(
        hmac.compare_digest(hmac.digest(key, message, "sha256"), presented)
        for key in _keys()
    )


def reset_signing_keys() -> None:
    """Read the secret ring again on next use (after changing it in tests)."""
    _keys.cache_clear()
