"""Default values for the auth package.

A single place to find and tune auth defaults without digging through
enforcement or OIDC state modules.
"""

from reflex_auth.cookie import HTTPCookie

LOGIN_ENDPOINT: str = "/login"
"""Default route shown to unauthenticated users."""

FORBIDDEN_ENDPOINT: str = "/forbidden"
"""Default route shown when an authenticated user lacks page permission."""

DENY_MESSAGE: str = "Action not allowed"
"""Toast shown to an authenticated-but-unauthorized caller."""

FORBIDDEN_MESSAGE: str = "You don't have permission to view this page."
"""Body text on the default 403 Forbidden page."""

COOKIE_MAX_AGE: int = 604800
"""Max age in seconds for auth cookies (7 days)."""

ACCESS_TOKEN_CACHE_INTERVAL: int = 60
"""Seconds to cache the access token in the computed var (1 minute)."""

USERINFO_CACHE_INTERVAL: int = 1800
"""Seconds to cache userinfo (30 minutes)."""

MAX_SIGNING_REFRESH_KEY_IDS: int = 64
"""Most signing keys a session remembers refreshing for, newest kept."""

COOKIE_ACCESS_TOKEN = HTTPCookie(
    max_age=COOKIE_MAX_AGE,
    secure=True,
    same_site="none",
    partitioned=True,
    _sync_on_set=False,
)
"""HTTP cookie for the OAuth 2.0 access token."""

COOKIE_CHUNK_SIZE: int = 3800
"""Characters per cookie for a value split across several.

Browsers drop a cookie whose name and value pass 4096 bytes; this leaves room
for the name and the chunk count.
"""

COOKIE_ID_TOKEN = HTTPCookie(
    max_age=COOKIE_MAX_AGE,
    secure=True,
    same_site="none",
    partitioned=True,
    chunk_size=COOKIE_CHUNK_SIZE,
    _sync_on_set=False,
)
"""HTTP cookie for the OpenID Connect ID token.

Chunked: an ML-DSA-65 id token is about 5 KB, past what one cookie holds.
"""

COOKIE_REFRESH_TOKEN = HTTPCookie(
    max_age=COOKIE_MAX_AGE,
    secure=True,
    same_site="none",
    partitioned=True,
    _sync_on_set=False,
)
"""HTTP cookie for the OAuth 2.0 refresh token."""

COOKIE_GRANTED_SCOPES = HTTPCookie(
    max_age=COOKIE_MAX_AGE,
    secure=True,
    same_site="none",
    partitioned=True,
    _sync_on_set=False,
)
"""HTTP cookie for the granted OAuth scopes."""

MOCK_AUTH_COOKIE: str = "_rxe_mock_auth"
"""Name of the cookie carrying a signed mock sign-in identity (see ``auth.mock``)."""

COOKIE_MOCK_IDENTITY = HTTPCookie(name=MOCK_AUTH_COOKIE, _sync_on_set=False)
"""HTTP cookie read for a mock sign-in identity; the backend never writes it."""
