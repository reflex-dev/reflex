"""Reflex state for OIDC authentication."""

import asyncio
import base64
import contextlib
import dataclasses
import datetime
import hashlib
import json
import logging
import math
import os
import random
import secrets
import sys
import time
import uuid
from collections.abc import AsyncGenerator, Callable, Coroutine, Mapping, Sequence
from typing import TYPE_CHECKING, Any, ClassVar, Literal, NoReturn, get_args
from urllib.parse import parse_qsl, urlencode, urlparse

from joserfc.errors import ExpiredTokenError
from joserfc.jwt import Token
from reflex_base.vars import BaseStateMeta

import reflex as rx
from reflex.event import EventSpec, IndividualEventType
from reflex.plugins.base import AddPageProtocol, get_plugin
from reflex.state import Delta
from reflex_auth._events import call_event_from_computed_var, chain_event_out_of_band
from reflex_auth._fields import (
    get_backend_var_default,
    namespace_annotations,
    set_backend_var_default,
)
from reflex_auth._guards import requires_plugin
from reflex_auth.audit import AuditAction, AuditOutcome, emit_audit
from reflex_auth.consts import (
    ACCESS_TOKEN_CACHE_INTERVAL,
    COOKIE_ACCESS_TOKEN,
    COOKIE_GRANTED_SCOPES,
    COOKIE_ID_TOKEN,
    COOKIE_MAX_AGE,
    COOKIE_MOCK_IDENTITY,
    COOKIE_REFRESH_TOKEN,
    MAX_SIGNING_REFRESH_KEY_IDS,
    USERINFO_CACHE_INTERVAL,
)
from reflex_auth.cookie import HTTPCookie
from reflex_auth.message_listener import (
    CLOSE_POPUP,
    POST_MESSAGE_AND_CLOSE_POPUP,
    WINDOW_OPEN,
    WindowMessage,
    message_listener,
)
from reflex_auth.oidc.config import ConfigMixin
from reflex_auth.oidc.token_signing import (
    sign_access_token,
    signing_key_id,
    verify_access_token,
)
from reflex_auth.oidc.types import OIDCUserInfo, is_ok
from reflex_auth.oidc.utils import (
    ALG_PARAMETER,
    compute_at_hash,
    requested_id_token_alg,
    verify_jwt,
)
from reflex_auth.plugin import AuthPlugin
from reflex_auth.types import _UNSET

if TYPE_CHECKING:
    from reflex_auth.user_state import AuthUserState

logger = logging.getLogger("reflex_auth.oidc")


def _merge_scopes(current: str, extra: list[str]) -> str:
    """Merge extra scopes into a space-joined scope string without duplicates.

    Existing scopes (including ``openid`` / ``offline_access``) are preserved in
    order; new scopes are appended only if not already present.

    Args:
        current: The current space-joined scope string.
        extra: Additional scopes to add.

    Returns:
        The merged space-joined scope string.
    """
    scopes = current.split()
    for scope in extra:
        if scope and scope not in scopes:
            scopes.append(scope)
    return " ".join(scopes)


def _redact_url_for_log(url: str) -> str:
    """Strip the query string and fragment from a URL for safe logging.

    Post-login ``redirect_to`` targets can carry app query parameters (e.g.
    invite / password-reset tokens), so only the path portion is logged; a
    ``?…`` marker is appended when a query string was dropped.

    Args:
        url: The redirect URL to redact.

    Returns:
        The URL with query and fragment removed.
    """
    parsed = urlparse(url)
    redacted = parsed._replace(query="", fragment="").geturl()
    return f"{redacted}?…" if parsed.query else redacted


def _state_fingerprint(value: str | None) -> str:
    """Describe an OAuth ``state`` value for logs without disclosing it.

    ``state`` is a per-flow secret, so a mismatch diagnostic only gets the
    length and a short digest. That is enough to tell an echo of the nonce we
    issued from a value the provider generated itself (the lengths differ), and
    a stale nonce from a tampered one (same length, different digest).

    Args:
        value: The state value, or None/empty when absent.

    Returns:
        ``absent`` when there is no value, otherwise ``len=<n>/sha=<8 hex>``.
    """
    if not value:
        return "absent"
    return f"len={len(value)}/sha={hashlib.sha256(value.encode()).hexdigest()[:8]}"


# Every ``state`` nonce and PKCE verifier is ``secrets.token_urlsafe(_NONCE_BYTES)``.
_NONCE_BYTES = 64
# How long an unconsumed ``state``/verifier pair keeps serving later login starts
# in the same tab. Longer than a provider's own sign-in flow (an emailed code is
# typically good for 15 minutes), since a reused pair costs nothing.
_PENDING_LOGIN_REUSE_SECONDS = 60 * 60

#: Why a session ended without the user logging out in that tab, as
#: ``OIDCAuthState._on_session_ended`` receives it. Each value is also a named
#: constant below; the expiries that audit the same cause use the same one.
SessionEndReason = Literal[
    "session_ended_at_provider",
    "logged_out_in_another_tab",
    "refresh_failed",
    "tokens_invalid",
]
#: The provider ended the session, typically a logout in another tab or on
#: another device. Only reported for a provider that sets
#: ``_revoked_access_token_ends_session``.
SESSION_ENDED_AT_PROVIDER: SessionEndReason = "session_ended_at_provider"
#: Another tab cleared this browser's auth cookies.
LOGGED_OUT_IN_ANOTHER_TAB: SessionEndReason = "logged_out_in_another_tab"
#: The tokens expired, or were refused, and could not be renewed.
REFRESH_FAILED: SessionEndReason = "refresh_failed"
#: The stored tokens failed local verification and could not be renewed.
TOKENS_INVALID: SessionEndReason = "tokens_invalid"
#: Audit reason for a userinfo rejection. Not a ``SessionEndReason``: the
#: refresh that follows reports that end as ``REFRESH_FAILED``.
_USERINFO_REJECTED = "userinfo_rejected"


class UserinfoFetchError(RuntimeError):
    """Exception raised when fetching userinfo fails."""

    def __init__(self, message: str, *, status: int | None = None):
        """Record the HTTP status the userinfo endpoint answered with.

        Args:
            message: The error message.
            status: The response status, when the endpoint answered at all.
        """
        super().__init__(message)
        self.status = status


class SessionEndedError(UserinfoFetchError):
    """Exception raised when a userinfo rejection outlives every refresh."""


class TokenRefreshRejectedError(RuntimeError):
    """Exception raised when the token endpoint refuses a refresh."""

    def __init__(self, body: str, *, status: int):
        """Record the response the token endpoint answered with.

        Args:
            body: The response body.
            status: The response status.
        """
        super().__init__(f"Token refresh failed with status {status}: {body}")
        self.status = status
        try:
            payload = json.loads(body)
        except ValueError:
            payload = None
        self.payload: dict[str, Any] | None = (
            payload if isinstance(payload, dict) else None
        )
        self.error = self.payload.get("error") if self.payload else None

    @property
    def refresh_token_rejected(self) -> bool:
        """Whether the refresh token expired or was revoked (``invalid_grant``)."""
        return 400 <= self.status < 500 and self.error == "invalid_grant"


class MissingUserinfoEndpointError(RuntimeError):
    """Exception raised when the OIDC issuer does not have a userinfo endpoint."""


class MissingAccessTokenError(RuntimeError):
    """Exception raised when an access token is required but not available."""


class NestedExceptionError(Exception):
    """Exception raised when an error occurs in a nested error context."""


def _rejected_state_digest(request_state: str, stored_state: str) -> str:
    """Digest identifying a rejected ``(request state, stored nonce)`` pair.

    Both halves are included because the stored one is what can still change --
    a late session-storage hydrate, or the user starting another login -- and a
    new one is a new question. Hashed because this lives in client storage,
    where the pair itself would be two nonces the client need not be handed.

    Args:
        request_state: The ``state`` the callback request carried.
        stored_state: The nonce it was compared against.

    Returns:
        A hex digest over the pair.
    """
    return hashlib.sha256(f"{request_state}\x00{stored_state}".encode()).hexdigest()


class DefaultUserErrorMessage(str):
    """Sentinel value for default user error message."""


class AuthCallbackStateError(ValueError):
    """Base for ``state`` validation failures in the authorization-code callback.

    Each subclass carries the audit reason and user-facing message for its own
    outcome, so the callback reports them distinctly instead of collapsing every
    ``state`` problem into a suspected CSRF attack.

    The two compared values ride along, so a handler records the pair that was
    actually judged rather than reading the request again.
    """

    audit_reason: ClassVar[str] = "csrf_state_mismatch"
    user_error_message: ClassVar[str] = DefaultUserErrorMessage()

    def __init__(
        self, message: str, request_state: str = "", stored_state: str = ""
    ) -> None:
        """Record the failure and the two ``state`` values behind it.

        Args:
            message: The diagnostic message.
            request_state: The ``state`` the callback request carried.
            stored_state: The nonce this session had stored, if any.
        """
        super().__init__(message)
        self.request_state = request_state
        self.stored_state = stored_state


class AuthSessionLostError(AuthCallbackStateError):
    """Raised when a callback arrives with no stored ``state`` nonce to compare.

    The nonce lives in per-tab session storage, so a slow trip through the
    provider can land back in a session that no longer has it. Nothing about
    that implicates the request, and the user just needs to start over.
    """

    audit_reason: ClassVar[str] = "auth_session_lost"
    user_error_message: ClassVar[str] = (
        "Your sign-in session was lost, please try signing in again."
    )


class AuthStateMismatchError(AuthCallbackStateError):
    """Raised when a callback's ``state`` disagrees with the stored nonce.

    Both values are present and differ, which is the only genuinely suspicious
    ``state`` outcome.
    """

    audit_reason: ClassVar[str] = "csrf_state_mismatch"


class IsIframedState(rx.State):
    """State to determine if the app is running inside an iframe.

    Attributes:
        checked_this_session: Whether the iframe check has been performed in this session.
        is_iframed: Whether the app is running inside an iframe.
    """

    checked_this_session: rx.Field[bool] = rx.field(False)
    is_iframed: rx.Field[bool] = rx.field(False)

    @rx.event
    def check_if_iframed(self):
        """Run a short client-side check to determine whether the page is iframed.

        The result is reported to `check_if_iframed_cb`.

        Returns:
            The client-side check to run, or None when it already ran.
        """
        if self.checked_this_session:
            return None
        self.checked_this_session = True
        return rx.call_function(
            """() => {
    try {
        return window.self !== window.top;
    } catch (e) {
        // This catch block handles potential security errors (Same-Origin Policy)
        // if the iframe content and the parent are from different origins.
        // In such cases, access to window.top might be restricted, implying it's in an iframe.
        return true;
    }
}""",
            callback=self.__class__.check_if_iframed_cb,
        )

    @rx.event
    def check_if_iframed_cb(self, is_iframed: bool):
        """Callback invoked with the iframe detection result.

        Args:
            is_iframed: True if the page is inside an iframe or cross-origin
                access prevented detection.
        """
        self.is_iframed = is_iframed


# The keys of the access-token cookie's query string. Browsers already hold
# cookies written with them, so after a rename those would read as having no
# token, no expiry or no signature.
_COOKIE_KEY_ACCESS_TOKEN = "access_token"
_COOKIE_KEY_EXPIRES_AT = "expires_at"
_COOKIE_KEY_SIGNATURE = "sig"


@dataclasses.dataclass
class AccessTokenMetadata:
    """Metadata about an access token stored in a cookie."""

    access_token: str
    expires_at: float
    # The server's signature over the token, its provider and its expiry, set
    # only on a token it got from a token endpoint itself (see ``signed``).
    signature: str = ""

    @classmethod
    def from_exchange(
        cls, exchange_response: Mapping[str, Any]
    ) -> "AccessTokenMetadata":
        """Create AccessTokenMetadata from token exchange response.

        Args:
            exchange_response: The token exchange response from the OIDC provider.

        Returns:
            An AccessTokenMetadata instance.
        """
        access_token = exchange_response["access_token"]
        expires_in = exchange_response.get("expires_in")
        if expires_in is not None:
            expires_at = time.time() + int(expires_in)
        else:
            expires_at = float("inf")
        return cls(
            access_token=access_token,
            expires_at=expires_at,
        )

    @classmethod
    def from_cookie_value(cls, at_data_qs: str) -> "AccessTokenMetadata | None":
        """Parse the access token metadata from the cookie value.

        Args:
            at_data_qs: The access token data query string from the cookie.

        Returns:
            An AccessTokenMetadata instance or None if parsing fails.
        """
        try:
            data = dict(parse_qsl(at_data_qs))
        except Exception:
            return None
        if not data or not (access_token := data.get(_COOKIE_KEY_ACCESS_TOKEN)):
            return None
        try:
            expires_at = float(data[_COOKIE_KEY_EXPIRES_AT])
        except (KeyError, TypeError, ValueError):
            expires_at = float("inf")
        return cls(
            access_token=access_token,
            expires_at=expires_at,
            signature=data.get(_COOKIE_KEY_SIGNATURE, ""),
        )

    def to_cookie_value(self) -> str:
        """Serialize the access token metadata to a cookie value.

        Returns:
            The access token metadata as a query string.
        """
        data = {
            _COOKIE_KEY_ACCESS_TOKEN: self.access_token,
            _COOKIE_KEY_EXPIRES_AT: str(self.expires_at),
        }
        if self.signature:
            data[_COOKIE_KEY_SIGNATURE] = self.signature
        return urlencode(data)

    def signed(self, provider: str) -> "AccessTokenMetadata":
        """This token, signed as one the server got from ``provider``'s endpoint.

        Only a code exchange or a refresh may sign: whatever is signed is
        accepted afterwards as the server's own token.

        Args:
            provider: The provider's ``__provider__``.

        Returns:
            A copy carrying the signature.
        """
        return dataclasses.replace(
            self,
            signature=sign_access_token(
                provider, self.access_token, str(self.expires_at)
            ),
        )

    def signature_verifies(self, provider: str) -> bool:
        """Whether the server signed exactly this token and expiry for ``provider``.

        Args:
            provider: The provider's ``__provider__``.

        Returns:
            True for a token the server obtained from that provider.
        """
        return verify_access_token(
            provider, self.access_token, str(self.expires_at), self.signature
        )

    def sha256_hash(self) -> str:
        """Compute a SHA-256 hash of the access token for change detection.

        Returns:
            The hex digest of the access token.
        """
        return hashlib.sha256(self.access_token.encode("utf-8")).hexdigest()


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class RefreshQueueEntry:
    """Data about a queued access token refresh."""

    queued_at: float
    queued_by_session_id: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class UserinfoCacheEntry:
    """Data about cached userinfo."""

    userinfo: OIDCUserInfo
    updated_at: float
    access_token_hash: str


class OIDCCookieMeta(BaseStateMeta):
    """Meta class to assign HTTPCookie descriptors to the final class.

    ``BaseStateMeta`` is the metaclass of ``rx.State`` on every supported reflex, so
    deriving from it keeps the states built here composable with the framework's own.
    """

    if TYPE_CHECKING:
        _access_token_data: str = COOKIE_ACCESS_TOKEN
        _id_token: str = COOKIE_ID_TOKEN
        _granted_scopes: str = COOKIE_GRANTED_SCOPES
        _refresh_token: str = COOKIE_REFRESH_TOKEN
        _mock_identity: str = COOKIE_MOCK_IDENTITY

    def __new__(cls, name: str, bases: tuple, attrs: dict[str, Any], **kwargs):
        """Assign HTTPCookie descriptors to the final class."""
        if not kwargs.get("mixin"):
            inherited_fields = {}
            for base in bases[::-1]:
                if hasattr(base, "__inherited_fields__"):
                    inherited_fields.update(base.__inherited_fields__)

            provider = attrs.get("__provider__", "generic")
            annotations = attrs["__annotations__"] = namespace_annotations(attrs)

            def apply_cookie(name: str, cookie: HTTPCookie):
                """Give the class its own copy of a token cookie, named for its provider.

                Args:
                    name: The backend var holding the cookie.
                    cookie: The cookie to copy.
                """
                if name not in inherited_fields:
                    annotations[name] = str
                    attrs[name] = cookie._replace(
                        name=f"_oidc_{provider}{name}_partitioned"
                    )

            apply_cookie("_access_token_data", COOKIE_ACCESS_TOKEN)
            apply_cookie("_id_token", COOKIE_ID_TOKEN)
            apply_cookie("_refresh_token", COOKIE_REFRESH_TOKEN)
            apply_cookie("_granted_scopes", COOKIE_GRANTED_SCOPES)
            # One name for every provider: the cookie says which one it is for.
            if "_mock_identity" not in inherited_fields:
                annotations["_mock_identity"] = str
                attrs["_mock_identity"] = COOKIE_MOCK_IDENTITY._replace()
        return super().__new__(cls, name, bases, attrs, **kwargs)


class OIDCAuthState(ConfigMixin, rx.State, mixin=True, metaclass=OIDCCookieMeta):
    """Reflex base state class for managing OIDC authentication flows.

    This state class handles the OAuth 2.0 Authorization Code flow with PKCE
    for OIDC authentication, including token storage, validation, and user
    information retrieval.

    Users should subclass this state and set the `__provider__` attribute
    to specify the OIDC provider (e.g., "okta", "databricks"), and supply
    appropriate environment variables for client ID, secret, and issuer URI.

    For example:
    ```python
    class OktaAuthState(OIDCAuthState, rx.State):
        __provider__ = "okta"
    ```

    Then use the `OktaAuthState.get_login_button()` method to render a login
    button in your app.

    Cookies from metaclass OIDCCookieMeta:
        _access_token: The OAuth 2.0 access token stored in cookie.
        _id_token: The OpenID Connect ID token stored in cookie.
        _granted_scopes: The scopes granted for the access_token stored in cookie.
        _refresh_token: The OAuth 2.0 refresh token stored in cookie.

    Attributes:
        from_popup: Whether the current page was opened as a popup.
        user_error_message: A user-friendly error message to display in the UI when authentication errors occur.
        latest_access_token_hash_ls: A hash of the latest access token stored in local storage for cross-tab synchronization.

        redirect_to_url: URL to redirect to after successful authentication, stored in SessionStorage.
        app_state: Random state parameter for CSRF protection, stored in SessionStorage. Shared by every login started in the tab until a callback consumes it.
        code_verifier: PKCE code verifier for secure authorization, stored in SessionStorage. Paired with ``app_state``.
        _requested_scopes: Scopes requested during authentication.
        _expected_at_hash: Expected at_hash value for access token validation in ID token.

        _error_context_depth: Internal counter to track nested error contexts for proper logging indentation.
        _last_error_message: Error message for authentication failures.
        _last_error_txid: Transaction ID for correlating logs related to a specific authentication flow.

        _last_auth_callback_exchange: The token exchange response from the last authentication callback, used for debugging and logging.
        _consumed_app_state: The ``state`` nonce whose authorization code was already exchanged, so a replayed callback is a no-op.
        _auth_session_restarted: Whether the current login flow already auto-restarted after a lost or mismatched sign-in state.
        _auth_restart_pending: Whether the next login flow is our own auto-restart rather than a user-initiated one.
        _auth_restarted_after_txid: The transaction ID of the callback failure the current flow auto-restarted after, so its success can name it.
        _app_state_issued_at: When a login last started with the current ``app_state``, to identify the most recently started flow and to expire the pair.
        _last_access_token_hash: A hash of the last access token seen in this session, updated when the access token changes.
        _last_refresh_queued_entry: Data about the last queued access token refresh, used to avoid duplicate refreshes.
        _signing_refresh_key_ids: The signing keys this session already refreshed for because its access token did not verify with them.
        _cached_userinfo: Cached user information retrieved from the userinfo endpoint.
        _session_confirmed: Whether the provider has confirmed this session (a userinfo lookup succeeded) since the last reset.
        _login_unconfirmed: Whether this state just completed a login whose session the provider has not confirmed yet.
        _rejected_access_token_hash: A hash of the access token the provider refused as revoked, so it is not sent again before the queued reset runs.
        _refresh_failed_routinely: Whether the last token refresh failed only for routine reasons (see ``_is_routine_failure``), so its callers log the reset at the same level it did.
        _refresh_token_unjudged: Whether the last token refresh failed without the token endpoint accepting or rejecting the refresh token (e.g. it was unreachable or overloaded).
        _refreshing_early: Whether the refresh under way only re-signs a token that is not due, so failing without the refresh token being rejected leaves the session alone.

    ClassVars:
        _revoked_access_token_ends_session: Whether the provider revokes the whole session, refresh token included, when it revokes an access token.
        _tasks: A set of currently running asyncio tasks spawned by this state, used to keep references to tasks until they complete to avoid garbage collection.
    """

    __provider__: ClassVar[str] = "generic"
    _has_registered_endpoints: ClassVar[bool] = False
    # Off by default: OIDC lets a provider revoke an access token and keep its
    # refresh token (an RFC 7009 revocation), and then refreshing after a
    # userinfo 401 is what keeps the user signed in. A provider that ends the
    # whole session instead (Descope, on logout) sets it, so a 401 on an access
    # token far from its expiry ends the session without a refresh the provider
    # can only refuse.
    _revoked_access_token_ends_session: ClassVar[bool] = False
    # Whether a login yields an ID token. A plain OAuth 2.0 provider (Snowflake)
    # issues only an access token, and its ``_validate_tokens`` and
    # ``_fetch_userinfo`` answer for the session without one: nothing signed
    # proves the session, so ``_validate_tokens`` accepts only an access token
    # this server signed (``_issued_access_token_expiry``), and an ID
    # token handed in for it is dropped rather than kept unverified.
    _issues_id_token: ClassVar[bool] = True
    _logger: ClassVar[logging.Logger] = logger
    _default_user_error_message: ClassVar[str] = (
        "Authentication error, please try again."
    )

    from_popup: bool = False
    user_error_message: str
    # Auto-sync local storage var allows other tabs to know when they need to re-sync cookies.
    latest_access_token_hash_ls: rx.Field[str] = rx.field(rx.LocalStorage(sync=True))

    redirect_to_url: str = rx.SessionStorage()
    app_state: str = rx.SessionStorage()
    code_verifier: str = rx.SessionStorage()
    # Session storage rather than a backend var, because the client token is
    # less stable than it looks. It lives in session storage too, so it does
    # survive an ordinary reconnect -- but ``link_token_to_sid`` re-mints it
    # whenever the token is still registered in redis against a different sid,
    # and a reconnect that raced the old socket's cleanup is indistinguishable
    # there from a duplicate tab. Each of those lands on a fresh state with the
    # backend vars at their defaults, while the browser still holds
    # ``app_state`` and the URL still holds its ``state`` -- so a guard kept in
    # a backend var resets under exactly the tab it is meant to quiet. A
    # digest, so ending the loop costs the client no nonce it did not have.
    rejected_state_digest: str = rx.SessionStorage(name="rxe_auth_rejected_state")
    _requested_scopes: str = "openid email profile"
    _expected_at_hash: str | None = None
    _error_context_depth: int = 0
    _last_error_message: str
    _last_error_txid: str
    _last_auth_callback_exchange: dict | None = None
    # Backend vars, so they survive the websocket reconnect that replays
    # ``on_load`` (and arrives before session storage has re-hydrated).
    _consumed_app_state: str
    _auth_session_restarted: bool = False
    _auth_restart_pending: bool = False
    _auth_restarted_after_txid: str = ""
    _app_state_issued_at: float = 0.0
    _last_access_token_hash: str | None = None
    _last_refresh_queued_entry: RefreshQueueEntry | None = None
    _signing_refresh_key_ids: list[str] = []
    _cached_userinfo: UserinfoCacheEntry | None = None
    _session_confirmed: bool = False
    _login_unconfirmed: bool = False
    _rejected_access_token_hash: str | None = None
    _refresh_failed_routinely: bool = False
    _refresh_token_unjudged: bool = False
    _refreshing_early: bool = False

    _tasks: ClassVar[set[asyncio.Task]] = set()

    @classmethod
    def _set_extra_scopes(cls, scopes: list[str]) -> None:
        """Merge extra scopes into the provider's default requested scopes.

        Forwarded from ``AuthPlugin.extra_scopes`` at registration. The merge is
        applied to the backend-var default so every per-user instance created
        afterward requests the extra scopes, while ``openid`` / ``offline_access``
        and any existing scopes are preserved and never duplicated.

        Args:
            scopes: Additional scope strings to request.
        """
        key = "_requested_scopes"
        current = get_backend_var_default(cls, key)
        set_backend_var_default(cls, key, _merge_scopes(current, scopes))

    def _queue_async_task(self, coro: Coroutine) -> asyncio.Task:
        """Helper to queue an async task from sync context.

        Keeps a reference to the task until it is complete to avoid garbage collection.

        Args:
            coro: The coroutine to run as a task.

        Returns:
            The created asyncio.Task.
        """
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    @rx.var(
        interval=COOKIE_MAX_AGE,
        deps=["_access_token_data"],
        auto_deps=False,
        initial_value=None,
    )
    def _access_token_metadata(self) -> AccessTokenMetadata | None:
        """Get the access token metadata from the cookie.

        Returns:
            The metadata parsed from the cookie, or None when there is none.
        """
        return AccessTokenMetadata.from_cookie_value(self._access_token_data)

    @rx.var(
        interval=ACCESS_TOKEN_CACHE_INTERVAL,
        deps=["_access_token_metadata"],
        auto_deps=False,
        initial_value="",
    )
    async def _access_token(self) -> str:
        """Get the access token from the cookie.

        Returns:
            The access token, or an empty string when there is none.
        """
        if (at_metadata := self._access_token_metadata) is not None:
            return at_metadata.access_token
        return ""

    async def _get_access_token(self) -> str:
        """The signed-in user's access token, for calling the provider's own APIs.

        A token within the scheduled refresh's margin of its expiry is refreshed
        first, so a call that races the background refresh is not sent with a
        token the provider is about to refuse; so is one whose signature does
        not verify (see ``_verified_access_token``), e.g. after the key changed. Call it on the
        state in the event's own tree (``await self.get_state(Provider)``), so
        the refreshed tokens reach the browser. Server-side only: never put the
        result in a state field or return it to the browser.

        Returns:
            The access token, or an empty string when nobody is signed in with
            this provider or the token expired and could not be refreshed.
        """
        if self._access_token_metadata is None:
            return ""
        if (
            token := await self._verified_access_token()
        ) and not self._access_token_due_for_refresh():
            return token
        await self._try_refresh_access_token()
        # Checked again either way: the token held before a failed refresh may
        # have expired while it ran.
        return await self._verified_access_token()

    def _issued_access_token_expiry(self) -> float | None:
        """When the current access token expires, if the server signed it.

        The expiry in the cookie is covered by the signature, so it is the one
        the token endpoint reported when the server obtained the token.

        Returns:
            The expiry (unix seconds), or None when there is no access token or
            the server did not sign it (with any key it still holds).
        """
        if (at_metadata := self._access_token_metadata) is None or not (
            at_metadata.access_token
        ):
            return None
        if not at_metadata.signature_verifies(self.__provider__):
            return None
        return at_metadata.expires_at

    def _access_token_needs_signing(self) -> bool:
        """Whether a refresh should replace the held token with one signed here.

        True for an access token whose signature this process does not accept
        (signed with another key: a restart or another worker without a shared
        ``REFLEX_SECRET_KEY``) while a refresh token can renew it. Until then
        ``current_access_token`` reads it as signed out.

        Only once per session and signing key: tabs on workers with different
        keys adopt each other's tokens through the shared cookies, and would
        otherwise keep renewing them in turn.

        Returns:
            True when such a refresh is possible and was not tried yet.
        """
        return (
            bool(self._refresh_token)
            and (at_metadata := self._access_token_metadata) is not None
            and bool(at_metadata.access_token)
            and self._issued_access_token_expiry() is None
            and signing_key_id() not in self._signing_refresh_key_ids
        )

    async def _verified_access_token(self) -> str:
        """The access token, when this server obtained it and it is still live.

        Returns:
            The access token, or an empty string when there is none, it is not
            one the server obtained, or it expired.
        """
        if (expiry := self._issued_access_token_expiry()) is None or (
            expiry <= time.time()
        ):
            return ""
        return await self._access_token

    @classmethod
    async def current_access_token(cls) -> str:
        """The current event's user's access token, for helpers not handed a state.

        Keyed on the event's own token, like ``AuthUserState.current()``, and
        read from the stored state: with redis that can be a tree of its own,
        whose writes are never delivered, so this never refreshes (a refresh
        that rotates the refresh token would lose it). The scheduled refresh
        keeps the token current; an expired one reads as signed out.

        Only a token the server signed is returned, so one handed in by the
        browser that the server did not obtain reads as signed out too. The
        stored state can trail the event's own tree (within the event that
        changed it, or for the lease hold time with ``REFLEX_OPLOCK_ENABLED``),
        and in that window it can still yield a token the event just signed
        out: a handler that holds the provider state should call
        ``_get_access_token`` on it instead.

        Server-side only: use the token to call the provider, and never put it
        in a state field, return it from an event handler, or log it.

        Returns:
            The access token, or an empty string when the event's user is not
            signed in with this provider, the token has expired, or the server
            did not obtain it.

        Raises:
            LookupError: If called outside an event.
        """
        from reflex_base.event.context import EventContext

        from reflex_auth.enforcement import _stored_state

        state = await _stored_state(EventContext.get().token, cls)
        return await state._verified_access_token()

    @rx.event
    async def update_access_token_hash_in_browser(
        self, redirect_url: str | None = None
    ):
        """Update the current access token hash in local storage to notify other tabs.

        This is a callback for HTTPCookie.sync and should only be called after
        the updated cookies are set in the browser.

        Args:
            redirect_url: Optional URL to redirect to after syncing the access token hash.

        Returns:
            A redirect to the given URL, or None when no redirect was requested.
        """
        if (at_metadata := self._access_token_metadata) is not None:
            if (
                current_at_hash := at_metadata.sha256_hash()
            ) != self.latest_access_token_hash_ls:
                # Set the local storage var to notify other tabs/windows.
                self.latest_access_token_hash_ls = current_at_hash
        else:
            self.latest_access_token_hash_ls = ""
        if redirect_url:
            return rx.redirect(redirect_url)
        return None

    @rx.event
    async def reconcile_tokens_after_sync(self):
        """Adopt the cookie jar's verdict after a cross-tab hash disagreement.

        Queued as the ``HTTPCookie.sync`` callback whenever the browser's
        reported hash disagrees with this session's own -- login, logout, and
        refresh in another tab all funnel through here, as does a cross-site
        iframe partition whose localStorage never saw the login popup's
        top-level hash write. Token material survived the sync: adopt it and
        re-assert the session's hash. An empty jar is a real logout: reset.

        Returns:
            The adopt events when token material survived, else the reset.
        """
        if await holds_any_token(self):
            return [
                self.__class__.update_access_token_hash_in_session(),
                self.__class__.update_access_token_hash_in_browser(),
                self.__class__.trigger_access_token_refresh(),
            ]
        return self.__class__.reset_auth(LOGGED_OUT_IN_ANOTHER_TAB)

    @rx.event
    async def update_access_token_hash_in_session(self):
        """Update the current access token hash in state to notice refreshed tokens.

        Returns:
            The token-change event to run, or None when the hash is unchanged.
        """
        if (at_metadata := self._access_token_metadata) is not None:
            if (current_at_hash := at_metadata.sha256_hash()) != (
                last_access_token_hash := self._last_access_token_hash
            ):
                self._last_access_token_hash = current_at_hash
                if (
                    self.__class__._on_refresh_access_token
                    is not OIDCAuthState._on_refresh_access_token
                    or self.__class__._on_access_token_change
                    is not OIDCAuthState._on_access_token_change
                ):
                    is_refresh = last_access_token_hash is not None
                    return self.__class__.on_access_token_change(is_refresh)
        else:
            self._last_access_token_hash = None
        return None

    def _cookie_sync_token_update(
        self,
        callback: IndividualEventType | list[IndividualEventType] | None = None,
        redirect_url: str | None = None,
    ) -> EventSpec:
        """Queue a cookie sync from the browser and update the access token hash after.

        Returns:
            The cookie sync event carrying the follow-up callbacks.
        """
        if callback is not None and not isinstance(callback, Sequence):
            callback = [callback]
        return HTTPCookie.sync(
            callback=[
                self.__class__.update_access_token_hash_in_browser(redirect_url),
                *(callback if callback is not None else []),
            ]
        )

    def _handle_latest_access_token_hash_ls_in_delta(self, delta: Delta) -> Delta:
        """Check the latest_access_token_hash_ls from the frontend delta.

        This avoids a local storage sync race where multiple tab sessions fight
        to update the latest_access_token_hash_ls, particularly when their
        access_token is NOT up to date.

        In case this session's _access_token hash does not match the latest
        hash, or if there is no current access token, we remove the
        latest_access_token_hash_ls from the delta so it does not trigger
        updates on other tabs, allowing this session to perform the cookie sync
        and bring in the latest access token from the browser.

        If the latest hash does match the access token that we have, and there
        is a refresh token available, trigger_access_token_refresh to
        proactively refresh the access token before it expires.

        Args:
            delta: The original delta.

        Returns:
            The modified delta with latest_access_token_hash_ls removed if the
            access token is not up to date.
        """
        subdelta = delta.get(self.get_full_name())
        key = self.__class__.latest_access_token_hash_ls._js_expr.rpartition(".")[2]
        if (
            subdelta is not None
            and (latest_access_token_hash := subdelta.get(key)) is not None
        ):
            at_metadata = self._access_token_metadata
            session_hash = "" if at_metadata is None else at_metadata.sha256_hash()
            if latest_access_token_hash != session_hash:
                # The reported hash is a change ping, not a verdict: sync the
                # cookie jar and let reconcile_tokens_after_sync adopt whatever
                # it holds instead of interpreting the value here.
                self._queue_async_task(
                    chain_event_out_of_band(
                        self,
                        HTTPCookie.sync(
                            callback=self.__class__.reconcile_tokens_after_sync
                        ),
                    )
                )
                # Don't relay the unverified value to other tabs.
                del subdelta[key]
            else:
                events: list[IndividualEventType] = []
                if self._last_access_token_hash != latest_access_token_hash:
                    events.append(self.__class__.update_access_token_hash_in_session())
                if self._should_trigger_access_token_refresh():
                    # Tokens are synced, so queue a frontend task to trigger proactive access token refresh if possible.
                    events.append(self.__class__.trigger_access_token_refresh())
                if events:
                    self._queue_async_task(call_event_from_computed_var(self, events))
        return delta

    async def _update_access_token_cache_expiry(self):
        """Update the access token computed var cache expiry based on token metadata."""
        if (at_metadata := self._access_token_metadata) is not None:
            if math.isinf(at_metadata.expires_at):
                # The provider issued a token with no expiry, so expires_at is
                # the float("inf") sentinel set by AccessTokenMetadata. There is
                # no expiry to tie the cache lifetime to, so pin it as far into
                # the future as datetime allows; the cache is still busted when
                # the underlying _access_token_metadata dep changes.
                new_update_time = datetime.datetime.max
            else:
                new_update_time = datetime.datetime.fromtimestamp(
                    at_metadata.expires_at
                ) - datetime.timedelta(seconds=ACCESS_TOKEN_CACHE_INTERVAL)
            setattr(
                self,
                self.computed_vars["_access_token"]._last_updated_attr,
                new_update_time,
            )

    @rx.var(deps=["_access_token", "_id_token"], auto_deps=False, initial_value=False)
    async def has_any_token(self) -> bool:
        """Whether any authentication token is present.

        Returns:
            True when an access token or an ID token is present.
        """
        has_any_token = bool((await self._access_token) or self._id_token)
        # This var updates whenever _access_token changes, so fix the _access_token cache expiry time here.
        await self._update_access_token_cache_expiry()
        return has_any_token

    @rx.var(initial_value="")
    def granted_scopes(self) -> str:
        """Get the granted scopes from the cookie.

        Returns:
            The space-separated scopes the provider granted.
        """
        return self._granted_scopes or ""

    def _reset_auth(self):
        """Reset authentication state and clear tokens."""
        del self._access_token_data
        del self._id_token
        del self._refresh_token
        del self._granted_scopes
        self.latest_access_token_hash_ls = ""
        self._expected_at_hash = None
        self._last_access_token_hash = None
        self._last_refresh_queued_entry = None
        self._signing_refresh_key_ids = []
        self._cached_userinfo = None
        self._session_confirmed = False
        self._login_unconfirmed = False
        self._rejected_access_token_hash = None
        self._refresh_failed_routinely = False
        self._refresh_token_unjudged = False
        self._refreshing_early = False
        self._logger.debug(self._format_log_message("Reset auth cookies"))

    @requires_plugin(AuthPlugin)
    async def _audit(
        self,
        action: AuditAction,
        outcome: AuditOutcome,
        *,
        reason: str | None = None,
        userinfo: OIDCUserInfo | None = _UNSET,
    ) -> None:
        """Emit one audit event for this provider's flows.

        Every provider emission carries the same two context fields — this
        provider's name and the current error transaction id — so they live
        here rather than at each of the flow call sites.

        Args:
            action: The auditable action.
            outcome: The action's outcome.
            reason: Machine-readable cause, for failures.
            userinfo: A pre-captured claims snapshot (see ``snapshot_identity``)
                for emissions that follow a session reset; defaults to the live
                claims at emission time — scoped to this provider (a recorded
                identity belonging to another provider is never attributed to
                this provider's events).
        """
        from reflex_auth.enforcement import _auth_user_for_state

        if userinfo is _UNSET:
            auth_user = _auth_user_for_state(self)
            if auth_user is not None and auth_user._provider_name != self.__provider__:
                userinfo = None
        await emit_audit(
            self,
            action,
            outcome,
            provider=self.__provider__,
            userinfo=userinfo,
            reason=reason,
            error_txid=self._last_error_txid,
        )

    @requires_plugin(AuthPlugin)
    async def _snapshot_own_identity(self) -> "OIDCUserInfo | None":
        """Snapshot this provider's recorded claims before a destructive step.

        Some flows (a rejected token refresh) reset the session inside
        ``_set_tokens`` before the failure is observable at the emission point;
        callers capture the identity first and pass it to the emission. Fast
        ``None`` when auditing is off; ``None`` (fail-open) when no identity is
        recorded or it belongs to another provider (it must not be attributed
        to this provider's events).

        Returns:
            A copy of this provider's recorded claims, or ``None``.
        """
        from reflex_auth.enforcement import get_audit_hook
        from reflex_auth.user_state import AuthUserState

        try:
            if get_audit_hook() is None:
                return None
            auth_user = await self.get_state(AuthUserState)
            if auth_user._provider_name != self.__provider__:
                return None
            return dict(auth_user._userinfo) or None  # pyright: ignore[reportReturnType]
        except Exception:
            # Fail open, loudly: the flow proceeds, but the events that relied
            # on this snapshot will be anonymous — say why.
            self._logger.exception(
                self._format_log_message(
                    "Audit identity snapshot failed; subsequent emissions for this flow will carry no identity."
                )
            )
            return None

    @requires_plugin(AuthPlugin)
    async def _audit_expiry(
        self, reason: str, *, userinfo: "OIDCUserInfo | None" = None
    ) -> None:
        """Emit ``session_expired`` for a provider-detected dead session.

        Clears the tree's recorded claims *synchronously* (the full
        ``reset_auth`` this path queues runs only after the current event) and
        emits with the pre-clear identity — so ``resolve_userinfo``'s
        stale-claims sweep finds nothing left to clear and cannot emit a
        second ``session_expired`` for the same expiry. Clearing early is also
        strictly fail-closed: the delta filter stops authorizing with the dead
        identity this event rather than the next. Only this provider's own
        recorded identity is cleared/snapshotted: with multiple providers, the
        current identity may belong to another (still valid) provider, and its
        claims must be neither wiped nor attributed to this expiry.

        Args:
            reason: The expiry cause, e.g. ``"tokens_invalid"``.
            userinfo: A pre-captured snapshot (``_snapshot_own_identity``) used
                when the session was already reset and there is nothing left
                to clear.
        """
        from reflex_auth.enforcement import _auth_user_for_state, _clear_stale_auth_user

        auth_user = _auth_user_for_state(self)
        cleared = (
            _clear_stale_auth_user(self)
            if auth_user is not None and auth_user._provider_name == self.__provider__
            else None
        )
        await self._audit(
            AuditAction.SESSION_EXPIRED,
            AuditOutcome.SUCCESS,
            reason=reason,
            userinfo=cleared if cleared is not None else userinfo,
        )

    async def _reset_session(self):
        """Clear this provider's tokens and reset non-exempt app state.

        The single deauthentication chokepoint: every logout / expiry / token
        failure path funnels here so a user's app state never outlives their
        tokens. Without it, the per-client state (and cached computed vars)
        would survive a logout and leak to the next user logging in on the same
        client token (the Reflex client token outlives the OIDC session).
        """
        self._reset_auth()
        await self._reset_plugin_owned_state()

    @requires_plugin(AuthPlugin)
    async def _reset_plugin_owned_state(self) -> None:
        """Reset the deauthentication state the ``AuthPlugin`` owns.

        The half of ``_reset_session`` that reaches outside this provider: the
        app-state sweep and ``AuthUserState`` both belong to the plugin, while
        clearing this provider's own cookies does not. Split out so the
        plugin-presence guard sits on a definition of its own — the provider
        still clears its cookies in an app with no ``AuthPlugin``.
        """
        from reflex_auth.enforcement import reset_app_state
        from reflex_auth.user_state import AuthUserState

        auth_user = await self.get_state(AuthUserState)
        # First, so that a reset that raises leaves nobody authorized.
        auth_user._userinfo = {}
        await reset_app_state(self)
        auth_user.reset()

    @rx.event
    async def reset_auth(self, reason: SessionEndReason | None = None):
        """Reset authentication and app state, then sync cookies.

        Args:
            reason: Why the session ended. Given one, ``_on_session_ended`` is
                told, but only when this tab still held a session: a visitor
                who never signed in is not told they were signed out, and a
                second reset queued for the same end finds the first has already
                cleared it, so the app hears about each end once.

        Returns:
            The cookie sync event that clears the session in the browser.
        """
        if reason not in get_args(SessionEndReason):
            # The browser can queue this event itself, with any argument.
            reason = None
        held_session = reason is not None and (
            await holds_any_token(self)
            or self._session_confirmed
            or self._last_access_token_hash is not None
        )
        await self._reset_session()
        if reason is None or not held_session:
            return HTTPCookie.sync()
        try:
            ended = await self._on_session_ended(reason)
        except Exception:
            # The app's hook must not cost the cookie sync: the tokens are
            # already gone from the state, and without the sync the browser
            # keeps the old cookies and brings them back on the next load.
            self._logger.exception(
                self._format_log_message(
                    f"_on_session_ended({reason!r}) raised; the session was "
                    "still reset."
                )
            )
            return HTTPCookie.sync()
        # As the sync's callback, not beside it: the sync finishes in the
        # browser after an HTTP round trip, and a redirect the hook returns
        # must not leave the page while the old cookies are still set.
        return HTTPCookie.sync(callback=ended)

    async def _on_session_ended(
        self, reason: SessionEndReason
    ) -> IndividualEventType | list[IndividualEventType] | None:
        """Called once after a session ends without the user logging out in this tab.

        Returns nothing by default; override it in a provider subclass to tell
        the user, e.g. by returning a toast or a redirect to a signed-out page.
        It runs after the session and the app state are reset, so it sees a
        signed-out user, and the events it returns run once the browser has
        dropped the old cookies.
        A logout the user starts in this tab (``redirect_to_logout``) and the
        stale tokens cleared before a new login do not call it.

        Args:
            reason: Why the session ended; see ``SessionEndReason``.

        Returns:
            An event or a list of events to run, if any.
        """
        return None

    @rx.event
    async def sync_auth_user_state(self) -> None:
        """Re-populate ``AuthUserState`` from the current provider's cached userinfo.

        Enqueued by the ``userinfo`` computed var whenever it fetches fresh claims
        so that ``AuthUserState`` is kept in sync even after state eviction or a
        server restart clears it while the provider's tokens remain valid.
        """
        await self._populate_auth_user_state()

    @requires_plugin(AuthPlugin)
    async def _populate_auth_user_state(
        self, *, clear_previous_provider: bool = False
    ) -> None:
        """Write current provider's resolved claims into ``AuthUserState``.

        Called after a successful token exchange (``auth_callback``,
        ``on_iframe_auth_success``) so frontend ``Var``s bound to
        ``AuthUserState`` reflect the logged-in user regardless of which
        provider authenticated them. Logs any error instead of raising, so the
        auth flow always completes; the claims are then left for
        ``resolve_userinfo``, which accepts the user only once a previous
        user's app state is reset.

        Args:
            clear_previous_provider: Whether to clear the provider that was
                recorded before this provider takes over the user state, as a
                sign-in does. Otherwise a user another provider signed in is
                left alone.
        """
        from reflex_auth.enforcement import _reset_on_identity_change
        from reflex_auth.user_state import AuthUserState

        try:
            # Read through the cached ``userinfo`` var (not the uncached
            # ``_get_userinfo``) so this shares the cache the gate flow and
            # ``provider.userinfo`` already use — no redundant fetch per login.
            userinfo = await self.userinfo
            if userinfo is not None:
                auth_user = await self.get_state(AuthUserState)
                if clear_previous_provider:
                    await self._reset_previous_provider_auth(auth_user)
                elif auth_user._provider_name not in ("", self.__class__.__provider__):
                    # Refreshed claims are not a sign-in: ``resolve_userinfo``
                    # decides which of two live sessions is the user.
                    return
                await _reset_on_identity_change(self, userinfo, type(self))
                auth_user._set_user(userinfo, self.__class__.__provider__)
        except Exception:
            self._logger.warning(
                self._format_log_message(
                    "Failed to populate AuthUserState; user claims will be empty."
                ),
                exc_info=True,
            )

    async def _reset_previous_provider_auth(self, auth_user: "AuthUserState") -> None:
        """Clear the previously recorded provider after a provider switch.

        Args:
            auth_user: The token's normalized auth state before this provider
                records itself as the current provider.
        """
        previous_provider = auth_user.provider
        if (
            previous_provider is None
            or previous_provider.__provider__ == self.__class__.__provider__
        ):
            return
        try:
            previous_provider_state = await self.get_state(previous_provider)
        except Exception:
            self._logger.debug(
                self._format_log_message(
                    f"Could not load {previous_provider.__name__} while clearing old auth cookies."
                ),
                exc_info=True,
            )
            return
        previous_provider_state._reset_auth()

    async def _id_token_alg(self) -> str | None:
        """The id token algorithm this client asks for and then requires, if any.

        ML-DSA-65 when the issuer advertises it and the request parameter that
        selects it; otherwise None, and the issuer's default is accepted.

        Returns:
            The algorithm name, or None.
        """
        try:
            issuer = await self._issuer_uri()
            client = self._http_client()
        except Exception:
            return None
        return await requested_id_token_alg(issuer, client=client)

    async def _verify_jwt(self, token_json: str) -> Token:
        """Subclasses can override to customize id_token JWT verification.

        Args:
            token_json: The JWT as a string.

        Returns:
            The verified Token object.
        """
        return await verify_jwt(
            token_json,
            issuer=await self._issuer_uri(),
            audience=await self._client_id(),
            at_hash=self._expected_at_hash,
            client=self._http_client(),
            valid_issuers=await self._valid_issuers(),
            required_alg=await self._id_token_alg(),
        )

    async def _validate_tokens(self) -> bool:
        """Subclasses can override to customize access_token and id_token validation.

        Returns:
            True if tokens are valid, False otherwise.
        """
        if not await self._access_token or not self._id_token:
            return False

        try:
            async with self._error_context(
                "ID Token verification",
                user_error_message=None,
                # An expired token is a routine outcome of a validity check, not a
                # failure of the check; logging it at ERROR (with a traceback) sends
                # every stale browser tab into apps' exception reporting.
                expected_exceptions=(ExpiredTokenError,),
            ) as errors:
                await self._verify_jwt(self._id_token)
        except NestedExceptionError:
            # Verification failed inside a nested error context; treat as invalid.
            return False
        return not errors

    async def _token_presence_summary(self) -> str:
        """Summarize which tokens are present, for diagnosing forced logouts.

        The silent branches that lead to a logout (missing access/id token or
        no refresh token) don't otherwise log anything, so this makes the
        cause visible without enabling DEBUG logging.

        Returns:
            A log-friendly string like
            ``access_token=True id_token=False refresh_token=False``.
        """
        return (
            f"access_token={bool(await self._access_token)} "
            f"id_token={bool(self._id_token)} "
            f"refresh_token={bool(self._refresh_token)}"
        )

    async def _log_no_refresh_token(self, operation: str) -> None:
        """Record that a refresh was impossible because no refresh token is stored.

        Both refresh entry points return an empty string here, which their
        callers report as a forced logout -- without this line that warning has
        no attributable cause. An anonymous visitor reaches the same branch with
        no tokens at all, which is routine rather than a logout.

        Args:
            operation: What was attempted, for the log message.
        """
        message = self._format_log_message(
            f"{operation}: no refresh token is stored, cannot refresh. "
            f"{await self._token_presence_summary()}"
        )
        if await holds_any_token(self):
            self._logger.warning(message)
        else:
            self._logger.debug(message)

    def _ensure_last_error_txid(self):
        """Ensure there is a transaction ID for logging correlation."""
        if not self._last_error_txid:
            self._last_error_txid = uuid.uuid4().hex

    def _clear_last_error(self):
        """Called when starting a new auth operation to clear previous saved errors."""
        self.user_error_message = ""
        self._error_context_depth = 0
        self._last_error_message = ""
        self._last_error_txid = ""
        self._ensure_last_error_txid()

    def _format_log_message(self, msg: str) -> str:
        """Format a log message with client token and transaction ID.

        Args:
            msg: The message to format.

        Returns:
            The formatted log message.
        """
        error_context_prefix = "".join([
            " " if self._error_context_depth > 1 else "",
            "─" * max(self._error_context_depth - 1, 0),
        ])
        self._ensure_last_error_txid()
        return (
            f"{self.router.session.client_token} "
            f"[txid={self._last_error_txid}]{error_context_prefix} {msg}"
        )

    def _set_last_error_message(
        self,
        msg: str,
        user_error_message: str | None = DefaultUserErrorMessage(),
        level: int = logging.ERROR,
    ):
        """Store and log the last error message and user-facing error message.

        Args:
            msg: The error message to set and log.
            user_error_message: Message to show to the user via toast.
            level: Level to log at. Callers reporting a failure that is not an
                exception (e.g. an authorization error redirect from the
                provider) pass WARNING rather than blaming the backend.

        Returns:
            A toast component with the user error message, or None.
        """
        self._last_error_message = msg
        # ERROR so the failure reaches the backend console even when the app
        # never configures logging (Python only auto-emits WARNING+).
        self._logger.log(
            level,
            self._format_log_message(self._last_error_message),
            # The instance rather than the triple: ``None`` outside an ``except``
            # block, instead of a "NoneType: None" pseudo-traceback.
            exc_info=sys.exc_info()[1],
        )
        if isinstance(user_error_message, DefaultUserErrorMessage):
            user_error_message = self._default_user_error_message
        if user_error_message is not None:
            self.user_error_message = user_error_message
            return rx.toast.error(user_error_message)
        return None

    @contextlib.asynccontextmanager
    async def _error_context(
        self,
        operation: str,
        user_error_message: str | None = DefaultUserErrorMessage(),
        clear_last_error: bool = False,
        expected_exceptions: tuple[type[BaseException], ...] = (),
    ):
        """Async context manager to wrap auth operations and handle errors.

        Args:
            operation: Description of the operation being performed.
            user_error_message: Message to show to the user via toast on error.
            clear_last_error: Whether to clear the last error at the start.
            expected_exceptions: Exception types that are routine outcomes of the
                operation rather than failures; these are logged at INFO without a
                traceback and do not set the last error message.

        Yields:
            A list of exceptions encountered in the block.
        """
        if clear_last_error:
            self._clear_last_error()
        self._error_context_depth += 1
        self._logger.debug(self._format_log_message(f"{operation}"))
        exceptions = []
        try:
            yield exceptions
        except NestedExceptionError as nested_exc:
            exceptions.append(nested_exc.__cause__ or nested_exc)
            # No re-logging or re-toasting for nested exceptions, just stop processing.
            return
        except Exception as e:
            exceptions.append(e)
            if isinstance(e, expected_exceptions) or self._is_routine_failure(e):
                self._logger.info(self._format_log_message(f"{operation}: {e}"))
            elif (
                error_toast := self._set_last_error_message(
                    f"{operation} failed: {e}",
                    user_error_message=user_error_message,
                )
            ) is not None:
                await chain_event_out_of_band(self, error_toast)
            if self._error_context_depth > 1:
                # Also raise the error in nested contexts to stop further processing.
                raise NestedExceptionError from e
        finally:
            self._error_context_depth = max(self._error_context_depth - 1, 0)

    def _is_routine_failure(self, exc: Exception) -> bool:
        """Whether a failure is an ordinary end of a session rather than an error.

        Consulted by every error context (login callback, token exchange,
        refresh, userinfo), so a failure marked routine is quiet in all of them:
        it is logged at INFO without a traceback and sets no last error. A
        refresh that fails routinely also resets the session at INFO. Override
        it to add a provider's own failures.

        Args:
            exc: The exception an error context caught.

        Returns:
            True for a refresh token the provider no longer accepts, and for a
            userinfo rejection that no refresh could renew.
        """
        return isinstance(exc, SessionEndedError) or (
            isinstance(exc, TokenRefreshRejectedError) and exc.refresh_token_rejected
        )

    @rx.var(initial_value=False)
    def has_error(self) -> bool:
        """Whether there was an authentication error.

        Returns:
            True when the last authentication attempt failed.
        """
        return bool(self._last_error_message)

    @rx.var
    def last_error_txid(self) -> str:
        """Get the last error transaction ID for logging correlation.

        Returns:
            The transaction ID of the last error, or an empty string.
        """
        return self._last_error_txid

    async def _fetch_userinfo(self) -> OIDCUserInfo:
        """Retrievfe data from the OIDC userinfo endpoint.

        Returns:
            The userinfo data as a dictionary.

        Raises:
            UserinfoFetchError: If the userinfo request is made and returns a non-OK
                response.
            MissingUserinfoEndpointError: If the OIDC issuer does not have a userinfo endpoint.
            MissingAccessTokenError: If there is no access token available to fetch userinfo.
        """
        if not (userinfo_endpoint := await self._issuer_endpoint("userinfo_endpoint")):
            msg = "OIDC issuer does not have a userinfo endpoint"
            raise MissingUserinfoEndpointError(msg)
        if not (access_token := await self._access_token):
            msg = "No access token available to fetch userinfo"
            raise MissingAccessTokenError(msg)
        async with self._http_client().get(
            userinfo_endpoint,
            headers={"Authorization": f"Bearer {access_token}"},
        ) as resp:
            if not is_ok(resp):
                msg = f"Userinfo request failed with status {resp.status}: {await resp.text()}"
                raise UserinfoFetchError(
                    msg,
                    status=resp.status,
                )
            return await resp.json()  # pyright: ignore[reportReturnType]

    async def _get_id_token_claims(self) -> OIDCUserInfo:
        """Get the claims from the ID token.

        Returns:
            The validated claims of the ID token.
        """
        return (await self._verify_jwt(self._id_token)).claims  # pyright: ignore[reportReturnType]

    async def _try_refresh_access_token(self) -> str:
        """Refresh the access token using the refresh token, if available.

        Wraps `_refresh_access_token` with the current access token's
        `expires_at` so the de-duplication check is performed when there is
        existing metadata.

        Returns:
            The new access token on success, or empty string when no refresh
            token is available or the refresh failed.
        """
        # Reset here rather than in ``_refresh_access_token``, so an override
        # that never sets it does not leave an earlier refresh's answer.
        self._refresh_failed_routinely = False
        self._refresh_token_unjudged = False
        at_metadata = self._access_token_metadata
        return await self._refresh_access_token(
            at_metadata.expires_at if at_metadata is not None else None
        )

    def _access_token_due_for_refresh(self) -> bool:
        """Whether the access token is within the scheduled refresh's margin of its expiry.

        Returns:
            True when the token expires within the refresh margin.
        """
        return (at_metadata := self._access_token_metadata) is not None and (
            at_metadata.expires_at - time.time() <= ACCESS_TOKEN_CACHE_INTERVAL
        )

    def _access_token_may_have_expired(self) -> bool:
        """Whether the provider could be rejecting the access token for its age.

        Only the ID token is verified locally, so this is the one check that
        tells an outlived access token (which a refresh cures) from a revoked
        one (which it cannot). A token issued without an ``expires_in`` cannot
        be told apart, so it counts as possibly expired.

        Returns:
            True when the token is past, or close enough to, its expiry.
        """
        if (at_metadata := self._access_token_metadata) is None or math.isinf(
            at_metadata.expires_at
        ):
            return True
        return self._access_token_due_for_refresh()

    def _refresh_failure_level(self) -> int:
        """The level for logging a logout caused by the last refresh failing.

        The refresh logged its own reset at INFO when it failed only for a
        routine reason, so a caller reporting the same logout does too.

        Returns:
            INFO after a routine refresh failure, otherwise WARNING.
        """
        return logging.INFO if self._refresh_failed_routinely else logging.WARNING

    async def _expire_session(
        self,
        reason: SessionEndReason | None,
        *,
        audit_reason: str,
        identity: OIDCUserInfo | None,
    ) -> None:
        """Audit a session's expiry and queue its reset.

        The reset runs only after the current event, and until then the
        ``userinfo`` var would fall back to the cached identity, so that is
        dropped now: a lookup that ends the session never returns the user it
        signed out.

        Args:
            reason: The reason the reset reports, or None when the app is not
                to be told a session ended.
            audit_reason: The expiry cause to audit.
            identity: The claims snapshotted before anything was reset.
        """
        self._cached_userinfo = None
        await self._audit_expiry(audit_reason, userinfo=identity)
        await call_event_from_computed_var(self, self.__class__.reset_auth(reason))

    async def _end_session_and_raise(
        self,
        rejection: UserinfoFetchError,
        *,
        login_unconfirmed: bool,
        identity: OIDCUserInfo | None,
    ) -> NoReturn:
        """Raise a userinfo rejection that was not renewed, ending the session on a 401.

        Any other status may be transient, so the session is left alone.

        Args:
            rejection: The userinfo error that was not renewed.
            login_unconfirmed: Whether the session is a new login the provider
                has not confirmed yet, whose end the app is not told about.
            identity: The claims snapshotted before the refresh.
        """
        if rejection.status == 401:
            self._logger.info(
                self._format_log_message(
                    "Userinfo rejected the access token and it was not renewed; "
                    "resetting auth (user will be logged out). "
                    f"{await self._token_presence_summary()}"
                )
            )
            await self._expire_session(
                None if login_unconfirmed else REFRESH_FAILED,
                audit_reason=_USERINFO_REJECTED,
                identity=identity,
            )
        _raise_unrenewed_rejection(rejection, login_unconfirmed=login_unconfirmed)

    async def _get_userinfo(self) -> OIDCUserInfo | None:
        """Get the authenticated user's information from OIDC token.

        Returns:
            The user's claims, or None when the user is not authenticated.
        """
        if (rejected := self._rejected_access_token_hash) is not None and (
            (at_metadata := self._access_token_metadata) is not None
            and at_metadata.sha256_hash() == rejected
        ):
            # The provider already refused this token as revoked and the reset
            # is queued; asking again would repeat the rejection, its warning
            # and its audit event.
            return None
        if not await self._validate_tokens():
            # A structurally valid refresh whose tokens fail validation resets
            # the session inside ``_set_tokens`` — snapshot first so the
            # expiry still records who was logged out.
            pre_claims = await self._snapshot_own_identity()
            await self._try_refresh_access_token()
            if not await self._validate_tokens():
                # Every anonymous visitor lands here too -- they have no tokens
                # to invalidate and no session to lose, so only a session that
                # actually held tokens is a forced logout worth warning about.
                self._logger.log(
                    self._refresh_failure_level()
                    if await holds_any_token(self)
                    else logging.DEBUG,
                    self._format_log_message(
                        "Tokens invalid and refresh did not restore them while "
                        "resolving userinfo; resetting auth (user will be logged "
                        f"out). {await self._token_presence_summary()}"
                    ),
                )
                await self._expire_session(
                    TOKENS_INVALID, audit_reason=TOKENS_INVALID, identity=pre_claims
                )
                return None
        # Get the latest userinfo
        async with self._error_context("Fetching userinfo", user_error_message=None):
            try:
                userinfo = await self._fetch_userinfo()
            except MissingUserinfoEndpointError:
                # Have to just trust the ID token claims.
                userinfo = await self._get_id_token_claims()
            except UserinfoFetchError as err:
                # Read before a refresh can reset it.
                login_unconfirmed = self._login_unconfirmed
                pre_claims = await self._snapshot_own_identity()
                if (
                    err.status == 401
                    and self._revoked_access_token_ends_session
                    and not self._access_token_may_have_expired()
                ):
                    # The provider refused an access token that is nowhere near
                    # its expiry, so it was revoked, not outlived. This provider
                    # revokes the whole session with it (a logout in another tab
                    # or on another device), so a refresh could only be refused
                    # too.
                    if (at_metadata := self._access_token_metadata) is not None:
                        self._rejected_access_token_hash = at_metadata.sha256_hash()
                    if login_unconfirmed:
                        # Not a logout elsewhere: a new login refused is an error.
                        await self._end_session_and_raise(
                            err, login_unconfirmed=True, identity=pre_claims
                        )
                    self._logger.warning(
                        self._format_log_message(
                            "Userinfo rejected an unexpired access token; the "
                            "session was ended at the provider, resetting auth "
                            f"(user will be logged out): {err}"
                        )
                    )
                    await self._expire_session(
                        SESSION_ENDED_AT_PROVIDER,
                        audit_reason=_USERINFO_REJECTED,
                        identity=pre_claims,
                    )
                    return None
                # The access token may have expired; refresh and retry.
                if not self._refresh_token:
                    await self._end_session_and_raise(
                        err, login_unconfirmed=login_unconfirmed, identity=pre_claims
                    )
                # An empty return means the refresh yielded no usable access
                # token, and that has to be terminal on its own. The rejection
                # came from the provider, so ``_validate_tokens`` (a local
                # signature and expiry check) still passes on the untouched
                # tokens the provider just refused, and the retry below would
                # walk into the same 401. It only answers the other case: a
                # refresh that succeeded but exchanged tokens that fail
                # validation.
                refreshed = await self._try_refresh_access_token()
                if not refreshed or not await self._validate_tokens():
                    self._logger.log(
                        self._refresh_failure_level(),
                        self._format_log_message(
                            "Userinfo fetch was rejected and the token refresh did "
                            "not yield valid tokens; resetting auth (user will be "
                            f"logged out). {await self._token_presence_summary()}"
                        ),
                    )
                    # The same reason the failed refresh's own reset carries:
                    # that one goes out of band and may run after this one, and
                    # whichever runs first is the one that reports the end.
                    await self._expire_session(
                        REFRESH_FAILED,
                        audit_reason=_USERINFO_REJECTED,
                        identity=pre_claims,
                    )
                    _raise_unrenewed_rejection(err, login_unconfirmed=login_unconfirmed)
                try:
                    userinfo = await self._fetch_userinfo()
                except UserinfoFetchError as retry_err:
                    await self._end_session_and_raise(
                        retry_err,
                        login_unconfirmed=login_unconfirmed,
                        identity=pre_claims,
                    )
            if not await self._userinfo_is_for_id_token(userinfo):
                self._logger.warning(
                    self._format_log_message(
                        "Userinfo answered for another user or client than the "
                        "id token; resetting auth (user will be logged out)."
                    )
                )
                await self._expire_session(
                    TOKENS_INVALID,
                    audit_reason=TOKENS_INVALID,
                    identity=await self._snapshot_own_identity(),
                )
                return None
            self._session_confirmed = True
            self._login_unconfirmed = False
            return userinfo

    async def _userinfo_is_for_id_token(self, userinfo: OIDCUserInfo) -> bool:
        """Whether userinfo describes the id token's user, for this client.

        The access token cookie is not signed, so it can carry a token another
        app was issued. OIDC Core 5.3.2 requires the userinfo ``sub`` to match
        the id token's; an ``aud`` in the answer must name this client.

        Args:
            userinfo: The userinfo endpoint's answer.

        Returns:
            True when the answer may be used as this session's identity.
        """
        if not self._issues_id_token:
            return True
        if userinfo.get("sub") != (await self._get_id_token_claims()).get("sub"):
            return False
        if (aud := userinfo.get("aud")) is None:
            return True
        audiences = [aud] if isinstance(aud, str) else aud
        return await self._client_id() in audiences

    @rx.var(
        interval=datetime.timedelta(seconds=USERINFO_CACHE_INTERVAL),
        deps=["_access_token", "_id_token", "_cached_userinfo"],
        auto_deps=False,
        initial_value=None,
    )
    async def userinfo(self) -> OIDCUserInfo | None:
        """Get the authenticated user's information from OIDC token.

        This property retrieves the user's profile information from the OIDC
        userinfo endpoint using the stored access token. The result is cached
        for 30 minutes and automatically revalidated.

        Returns:
            OIDCUserInfo or subclass containing user profile data if authentication is valid,
            None if tokens are invalid or the request fails.
        """
        if (
            (at_metadata := self._access_token_metadata) is None
            or (self._issues_id_token and not self._id_token)
            or not await self._access_token
        ):
            return None
        current_at_hash = None
        if (
            self._cached_userinfo is None
            or time.time() - self._cached_userinfo.updated_at > USERINFO_CACHE_INTERVAL
            or (
                self._cached_userinfo.access_token_hash
                != (current_at_hash := at_metadata.sha256_hash())
            )
        ) and (userinfo := await self._get_userinfo()) is not None:
            self._cached_userinfo = UserinfoCacheEntry(
                userinfo=userinfo,
                updated_at=time.time(),
                access_token_hash=current_at_hash or at_metadata.sha256_hash(),
            )
            await call_event_from_computed_var(
                self, self.__class__.sync_auth_user_state
            )
        return (
            self._cached_userinfo.userinfo
            if self._cached_userinfo is not None
            else None
        )

    @classmethod
    def _configured_redirect_uri(cls) -> str:
        """The ``REDIRECT_URI`` config value, or ``""`` where none is set.

        Set where several copies of one app share a single redirect URI
        registered with the provider, and a relay at that address returns each
        sign-in to the copy that started it (see ``_relayed_app_state``).

        Returns:
            The configured redirect URI, or ``""``.
        """
        full_key, fallback_key = cls._env_keys("redirect_uri")
        return os.environ.get(full_key) or os.environ.get(fallback_key) or ""

    def _redirect_uri(self) -> str:
        """Construct the redirect URI for the OAuth 2.0 authorization code flow.

        This must match the redirect URI registered with the OIDC provider: the
        configured one where set, else this app's own callback.

        Returns:
            The redirect URI as a string.
        """
        return self._configured_redirect_uri() or self._own_callback_uri()

    def _own_callback_uri(self) -> str:
        """This app's own authorization-code callback, on the current origin.

        Returns:
            The callback URI as a string.
        """
        current_url = urlparse(self.router.url)
        return current_url._replace(
            path=self._authorization_code_endpoint(),
            query=None,
            fragment=None,
        ).geturl()

    def _index_uri(self) -> str:
        """Get the app's index URI.

        Returns:
            The current page's url without path, query, or fragment.
        """
        current_url = urlparse(self.router.url)
        return current_url._replace(path="/", query=None, fragment=None).geturl()

    def _safe_redirect_url(self, url: str) -> str:
        """Validate a post-auth redirect target against the app origin.

        ``redirect_to_url`` round-trips through client-writable SessionStorage,
        so it is only honored as an absolute path or a URL sharing the app's
        scheme and host; anything else (cross-origin, scheme-relative,
        backslash/scheme tricks) falls back to the index page to prevent an
        open redirect after login.

        Args:
            url: The proposed redirect target.

        Returns:
            The validated target, or the index URI when the target is unsafe.
        """
        # Browsers treat backslashes in URLs as forward slashes.
        candidate = (url or "").strip().replace("\\", "/")
        parsed = urlparse(candidate)
        if not parsed.scheme and not parsed.netloc:
            if candidate.startswith("/") and not candidate.startswith("//"):
                return candidate
            return self._index_uri()
        current = urlparse(self.router.url)
        if (parsed.scheme, parsed.netloc) == (current.scheme, current.netloc):
            return candidate
        return self._index_uri()

    async def _use_popup_flow(self) -> bool:
        """Determine whether to use the popup flow for authentication.

        This can be used to detect if the app is embedded in a context where
        redirects are not possible (e.g., inside another app's iframe) and
        switch to a popup-based flow instead.

        Returns:
            True if the popup flow should be used, False otherwise.
        """
        return await self.get_var_value(IsIframedState.is_iframed)

    async def _popup_login_url(self) -> str:
        """Get the popup login endpoint URL.

        Returns:
            The popup login endpoint URL.
        """
        return self._popup_login_endpoint()

    async def _popup_login_options(self) -> tuple[str, str]:
        """Get the popup login window name and features.

        Returns:
            A tuple of (window_name, window_features).
        """
        window_name = f"{self.__provider__}_popup_login"
        window_features = "width=600,height=600"
        return window_name, window_features

    _popup_logout_options = _popup_login_options

    @rx.event
    async def redirect_to_login_popup(self):
        """Open a small popup window to initiate the login flow.

        This is used when the app detects it's embedded and needs to open a
        dedicated popup for the authorization flow.

        Returns:
            The script that opens the login popup.
        """
        window_name, window_features = await self._popup_login_options()
        return rx.call_script(
            WINDOW_OPEN(
                await self._popup_login_url(),
                window_name,
                window_features,
            )
        )

    async def _popup_logout_url(self) -> str:
        """Get the popup logout endpoint URL.

        Returns:
            The popup logout endpoint URL.
        """
        return self._popup_logout_endpoint()

    @rx.event
    async def redirect_to_logout_popup(self):
        """Open a small popup window to initiate the logout flow.

        Returns:
            The script that opens the logout popup.
        """
        window_name, window_features = await self._popup_logout_options()
        return rx.call_script(
            WINDOW_OPEN(
                await self._popup_logout_url(),
                window_name,
                window_features,
            )
        )

    @rx.event
    def set_from_popup(self, from_popup: bool):
        """Set whether the current page was opened as a popup.

        Returns:
            The popup on-load event when the page is a popup, otherwise None.
        """
        self.from_popup = from_popup
        if from_popup:
            return self.__class__.popup_on_load()
        return None

    @rx.event
    def popup_on_load(self):
        """Handler to run when a popup login or logout page is loaded."""

    async def _post_auth_message_payload(self) -> dict[str, str]:
        """Get the token payload to send to the opener via postMessage.

        Received by `on_iframe_auth_success` and passed to `_set_tokens`.

        Returns:
            The token cookie values and the granted scopes.
        """
        return {
            "access_token": self._access_token_data,
            "id_token": self._id_token,
            "refresh_token": self._refresh_token,
            "scope": self._granted_scopes,
        }

    @rx.event
    async def post_auth_message(self, fallback_url: str = ""):
        """Post tokens to the opening window and close the popup.

        Used to transfer tokens to an opener that cannot read the popup's
        cookies or localStorage (e.g., the opener is iframed in a different
        storage partition).

        Args:
            fallback_url: where to navigate when there is no opener to post to.
                Omitted, the window stays put.

        Returns:
            The script that posts the payload and closes the popup.
        """
        async with self._error_context("Posting auth message to opener"):
            payload = {
                "type": f"post_auth_{self.__provider__}",
                **(await self._post_auth_message_payload()),
            }
            return rx.call_script(
                POST_MESSAGE_AND_CLOSE_POPUP(payload, self.origin, 500, fallback_url)
            )

    @rx.event
    async def on_iframe_auth_success(self, event: WindowMessage):
        """Handle an auth or logout message posted from the popup.

        Persists the tokens to this state's cookies (or clears them on logout)
        so the opener stays in sync with the popup.

        Args:
            event: The window message; `data["type"]` must be
                `post_auth_<provider>`

        Returns:
            The follow-up sync or redirect event, or None when the message is ignored.
        """
        msg_type = event["data"].get("type")
        if msg_type != f"post_auth_{self.__provider__}":
            return None
        event_data = dict(event["data"])
        event_data.pop("type", None)
        new_access_token = event_data.pop("access_token", "")
        new_id_token = event_data.pop("id_token", None) or None
        new_refresh_token = event_data.pop("refresh_token", None) or None
        new_granted_scopes = event_data.pop("scope", None) or None
        # Skip the redundant set + cookie sync if the tokens already match.
        if (
            new_access_token == self._access_token_data
            and (new_id_token or "") == (self._id_token or "")
            and (new_refresh_token or "") == (self._refresh_token or "")
            and (new_granted_scopes or "") == (self._granted_scopes or "")
        ):
            # Shared-cookie sync may adopt the popup's tokens before this
            # message arrives. The opener still needs its return navigation
            # so the destination's page-load guard can replay a pending event.
            if await self._validate_tokens():
                return rx.redirect(self._safe_redirect_url(self.redirect_to_url))
            return None
        async with self._error_context(
            "Processing popup auth success", clear_last_error=True
        ):
            self._login_unconfirmed = True
            await self._set_tokens(
                access_token=new_access_token,
                id_token=new_id_token,
                refresh_token=new_refresh_token,
                granted_scopes=new_granted_scopes,
                **event_data,
            )
            await self._populate_auth_user_state(clear_previous_provider=True)
            # ``_set_tokens`` resets the session when the handed-off tokens fail
            # post-exchange validation, wiping them — so what survives
            # distinguishes a completed login from a rejected one. The popup's
            # own ``auth_callback`` already emitted for the popup window's
            # session; ``popup_tokens_synced`` marks this opener-side emission
            # so hooks counting logins can key on one or the other.
            accepted = (
                bool(self._id_token)
                if self._issues_id_token
                else bool(await self._access_token)
            )
            # Build the sync event before emitting: if the build raises, the
            # error context suppresses it and only the trailing ``failure``
            # emission fires — never a contradictory pair.
            redirect_url = self._safe_redirect_url(self.redirect_to_url)
            sync_event = self._cookie_sync_token_update(redirect_url=redirect_url)
            await self._audit(
                AuditAction.LOGIN_COMPLETED,
                AuditOutcome.SUCCESS if accepted else AuditOutcome.FAILURE,
                reason="popup_tokens_synced"
                if accepted
                else "post_exchange_validation_failed",
            )
            return sync_event
        # The error context suppressed a failure persisting the popup's tokens.
        await self._audit(
            AuditAction.LOGIN_COMPLETED,
            AuditOutcome.FAILURE,
            reason="popup_auth_failed",
        )
        return None

    def _post_login_redirect_target(self) -> str:
        """The URL to return to after a successful login.

        Prefers the ``redirect_to`` query parameter the page guard adds (the page
        the visitor was originally trying to reach), falling back to the current
        URL. The login endpoint itself is never returned: landing back on it
        would re-run the (now authenticated) login flow, which only renders the
        loading page and never navigates away. Nor is the callback endpoint,
        which is where an automatic restart runs: returning to that rejected
        callback after the retry succeeds is ignored as a replay, leaving the
        user signed in on the loading page. Either one is replaced by
        ``_post_login_fallback_uri``.

        Returns:
            The post-login redirect target (validated later by ``_safe_redirect_url``).
        """
        from reflex.config import get_config
        from reflex_auth.enforcement import get_login_endpoint

        requested = self.router.url.query_parameters.get("redirect_to")
        candidate = requested or self.router.url
        login = get_config().prepend_frontend_path(get_login_endpoint()).rstrip("/")
        callback = urlparse(self._own_callback_uri()).path.rstrip("/")
        if urlparse(str(candidate)).path.rstrip("/") in (login, callback):
            return self._post_login_fallback_uri()
        return str(candidate)

    def _post_login_fallback_uri(self) -> str:
        """Where a login lands when nothing usable names its destination.

        Returns the index by default. Override it in a provider subclass when
        the app finishes a sign-in on a page of its own (creating the account,
        say) and sets ``redirect_to_url`` to that page after starting the
        login. That value lives in the tab's SessionStorage, so a callback that
        comes back to a tab without it -- another tab, an in-app browser, a
        cleared session -- is restarted from the callback page with no
        destination at all, and lands here instead of on the app's page.

        Returns:
            The fallback post-login target (validated later by ``_safe_redirect_url``).
        """
        return self._index_uri()

    def _pending_login_reusable(self) -> bool:
        """Whether the tab's stored ``state`` and verifier can serve this login too.

        Minting a fresh pair over the previous one strands any flow already in
        progress: a double click on sign in, or a retry while a slow
        authorization request is still being built, sends the browser to the
        provider with one pair while the tab keeps the other, and the callback
        fails the ``state`` check. Reusing an unconsumed pair gives every start
        in the tab the same values, so whichever flow completes matches.

        A pair is spent once a callback has exchanged (or tried to exchange) its
        code, and goes stale after ``_PENDING_LOGIN_REUSE_SECONDS`` with no new
        start. ``_app_state_issued_at`` is a backend var, so a fresh backend
        state -- a re-minted client token -- mints a new pair rather than
        reusing one it has no record of sending. So does a ``state`` built for
        another relay setting (see ``_relayed_app_state``), which the provider
        would return where nothing can route it.

        Returns:
            True when this login should carry the stored pair.
        """
        if not (self.app_state and self.code_verifier):
            return False
        if self.app_state == self._consumed_app_state:
            return False
        nonce = self.app_state.rpartition(".")[2]
        if self.app_state != self._relayed_app_state(nonce):
            return False
        age = time.time() - self._app_state_issued_at
        # Either sign: the last start may have run on a process whose clock differs.
        return abs(age) < _PENDING_LOGIN_REUSE_SECONDS

    def _relayed_app_state(self, nonce: str) -> str:
        """*nonce*, led by this app's own callback where a relay returns the login.

        The relay at the configured redirect URI reads the callback ahead of the
        first ``.``, base64url-encoded without padding, and sends the browser on
        to it; the whole value is still what the callback checks. The prefix is
        not authenticated: anyone can start a login naming any callback, so the
        relay must forward only to callbacks of this app it has verified.

        Args:
            nonce: The random part of the ``state`` parameter.

        Returns:
            The ``state`` parameter for a new login.
        """
        if not self._configured_redirect_uri():
            return nonce
        callback = base64.urlsafe_b64encode(self._own_callback_uri().encode("utf-8"))
        return f"{callback.rstrip(b'=').decode('ascii')}.{nonce}"

    async def _redirect_to_login_payload(self) -> dict:
        """Get the payload for initial authorization request.

        Returns:
            A dictionary containing any necessary parameters for login redirection.
        """
        if not self._pending_login_reusable():
            self.app_state = self._relayed_app_state(
                secrets.token_urlsafe(_NONCE_BYTES)
            )
            self.code_verifier = secrets.token_urlsafe(_NONCE_BYTES)
        # Identifies the most recently started flow when a callback's ``state``
        # matches no provider (see ``AuthRouteState.do_callback``).
        self._app_state_issued_at = time.time()
        if self._auth_restart_pending:
            self._auth_restart_pending = False
        else:
            # A login the user asked for; the previous flow's retry is spent but
            # this one has its own.
            self._auth_session_restarted = False
            self._auth_restarted_after_txid = ""

        # calculate code challenge
        hashed = hashlib.sha256(self.code_verifier.encode("ascii")).digest()
        encoded = base64.urlsafe_b64encode(hashed)
        code_challenge = encoded.decode("ascii").strip("=")

        # get request params
        return {
            "client_id": await self._client_id(),
            "redirect_uri": self._redirect_uri(),
            "scope": self._requested_scopes,
            "state": self.app_state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "response_type": "code",
            "response_mode": "query",
        }

    @rx.event
    async def redirect_to_login(self):
        """Initiate the OAuth 2.0 authorization code flow with PKCE.

        This method generates the necessary state and code verifier for PKCE,
        constructs the authorization URL, and redirects the user to OIDC
        authorization endpoint.

        If the user's token is already valid (popup flow), then post the tokens
        to the opener and close the popup.

        Returns:
            - If iframed, a script to open the login popup window.
            - If already authenticated in the popup, a post-authentication
              message to the opener followed by closing the popup window.
            - If already authenticated outside the popup, a new authorization
              redirect (the callback replaces the session).
            - If login flow cannot be initiated due to error, None.
            - A redirect response to the provider's OIDC authorization endpoint
        """
        # Save the redirect url before opening the popup so we can redirect to
        # it after the popup flow completes. An automatic restart runs on the
        # rejected callback, so it keeps the destination the retried flow chose.
        if not (self._auth_restart_pending and self.redirect_to_url):
            self.redirect_to_url = self._post_login_redirect_target()

        if not self.from_popup and await self._use_popup_flow():
            return self.__class__.redirect_to_login_popup()

        async with self._error_context("Processing login flow", clear_last_error=True):
            # Only the popup asks: anywhere else the new login replaces the
            # session, and a lookup could end it as a logout the app is told of.
            if self.from_popup and (await self.userinfo) is not None:
                # Already authenticated in popup: hand off tokens and close. The
                # fallback is the index rather than ``redirect_to_url``, which on
                # this page names the popup-login route itself: a window with no
                # opener would navigate straight back here and hand off again.
                return [
                    rx.toast("You are logged in."),
                    self.__class__.post_auth_message(self._index_uri()),
                ]
            # Already authenticated but user clicked login again (e.g. to
            # switch accounts): fall through to start a new OIDC flow — the
            # callback will overwrite the session once the new auth completes.
        if await self.has_any_token:
            # The session being replaced, or one userinfo could not resolve.
            self._logger.info(
                self._format_log_message(
                    "Login requested while tokens were present; clearing them "
                    "before starting a new login."
                )
            )
            await call_event_from_computed_var(self, self.__class__.reset_auth)
        # ``login_started`` is emitted here — not in the popup opener — so the
        # popup flow (whose popup page re-enters this handler) fires it once.
        async with self._error_context("Building authorization request"):
            query_params = await self._redirect_to_login_payload()
            request_uri = f"{await self._issuer_endpoint('authorization_endpoint')}?{urlencode(query_params)}"
            await self._audit(AuditAction.LOGIN_STARTED, AuditOutcome.SUCCESS)
            return rx.redirect(request_uri)
        # The error context suppressed a failure building the redirect; the
        # handler falls through (returns None) without starting the flow.
        await self._audit(
            AuditAction.LOGIN_STARTED,
            AuditOutcome.FAILURE,
            reason="authorization_request_failed",
        )
        return None

    async def _redirect_to_logout_payload(self) -> dict[str, str]:
        """Get the payload for initiating logout request.

        Returns:
            A dictionary containing any necessary parameters for logout redirection.
        """
        query_params = {
            # Nothing compares it on the way back, so it is not stored: storing it
            # in ``app_state`` would replace the tab's pending login.
            "state": secrets.token_urlsafe(_NONCE_BYTES),
        }
        if self._id_token:
            query_params["id_token_hint"] = self._id_token
        post_logout_redirect_uri = self._index_uri()
        if self.from_popup:
            post_logout_redirect_uri = (
                post_logout_redirect_uri.rstrip("/") + await self._popup_logout_url()
            )
        query_params["post_logout_redirect_uri"] = post_logout_redirect_uri
        return query_params

    @rx.event
    async def redirect_to_logout(self):
        """Initiate the OAuth 2.0 logout flow.

        This method generates a new state parameter, constructs the logout URL
        with the ID token hint, and redirects the user to OIDC's logout endpoint.

        The user's tokens are cleared from cookies after this event.

        Returns:
            - If iframed, a script to open the logout popup window if supported by the provider.
            - If logout flow cannot be initiated due to error or omission, None.
            - A redirect response to the provider's OIDC end_session endpoint

        Yields:
            The events that clear the session and navigate to the provider's logout.
        """
        from_popup = self.from_popup
        # Snapshot the identity before ``_reset_session`` wipes it, so the
        # audit event records who logged out (no-op when auditing is off).
        # Provider-scoped: with multiple providers the recorded identity may
        # belong to another provider and must not be attributed to this one.
        userinfo_snapshot = await self._snapshot_own_identity()
        # Signing out ends any login this tab had started; the next one is new.
        self.app_state = ""
        self.code_verifier = ""
        # One emission per logout: a failure suppressed *after* the success
        # emission (e.g. building the cookie-sync update) must not add a
        # second, contradictory ``logout``/``failure`` event.
        audited = False
        async with self._error_context(
            f"Processing logout flow ({from_popup=})",
            user_error_message="Logout error",
            clear_last_error=True,
        ) as errors:
            self._logger.info(
                self._format_log_message(
                    f"User initiated logout ({from_popup=}); clearing session."
                )
            )
            end_session_endpoint = await self._issuer_endpoint("end_session_endpoint")
            if await self._use_popup_flow():
                if end_session_endpoint:
                    # Best effort to end provider session in popup.
                    yield self.__class__.redirect_to_logout_popup
                # Reset the session; the app is effectively logged out.
                await self._reset_session()
                await self._audit(
                    AuditAction.LOGOUT,
                    AuditOutcome.SUCCESS,
                    userinfo=userinfo_snapshot,
                )
                audited = True
                yield self._cookie_sync_token_update(redirect_url=self._index_uri())
                return
            if from_popup and not await self.has_any_token:
                # Re-entry after provider logout completed; just close.
                yield rx.call_script(CLOSE_POPUP(self.origin, 500))
                return
            try:
                if end_session_endpoint:
                    # Get the logout redirect payload while we still have the tokens.
                    query_params = await self._redirect_to_logout_payload()
                    # Redirect to initiate provider logout flow.
                    redirect_url = f"{end_session_endpoint}?{urlencode(query_params)}"
                else:
                    # No end_session_endpoint, so just redirect to the app index after clearing tokens.
                    redirect_url = self._index_uri()
            finally:
                # Clear tokens and app state after the user requested logout, so
                # the session's data cannot outlive it (even if building the
                # redirect payload above raised).
                await self._reset_session()
            await self._audit(
                AuditAction.LOGOUT, AuditOutcome.SUCCESS, userinfo=userinfo_snapshot
            )
            audited = True
            yield self._cookie_sync_token_update(redirect_url=redirect_url)
        if errors and not audited:
            # The error context suppressed a failure mid-logout (the session
            # was still reset when the failure came from the redirect build).
            await self._audit(
                AuditAction.LOGOUT,
                AuditOutcome.FAILURE,
                userinfo=userinfo_snapshot,
                reason="logout_failed",
            )

    def _auth_callback_skip_reason(
        self, request_params: Mapping[str, Any]
    ) -> str | None:
        """Why this callback request should be ignored, or None to process it.

        ``auth_callback`` runs as a page ``on_load``, and reflex replays
        ``initialEvents`` on every websocket reconnect -- so it has to be
        idempotent. A request with no authorization code, or one whose nonce was
        already exchanged, is a replay of a completed (or never-started) flow
        rather than a failure to report.

        Args:
            request_params: The request parameters from the callback.

        Returns:
            A short reason for the debug log, or None when the request should be
            processed.
        """
        if not (app_state := request_params.get("state")):
            # Landing on the callback page without a ``state`` is not an
            # authorization-code callback at all.
            return "no state parameter in the request"
        if not request_params.get("code"):
            return "no code parameter in the request"
        if self._consumed_app_state and app_state == self._consumed_app_state:
            return "the code for this state was already exchanged"
        return None

    def _is_rejected_callback_replay(self, request_params: Mapping[str, Any]) -> bool:
        """Whether this callback is a replay of one already reported as a mismatch.

        Asked before the error context opens, so a replay leaves the message
        that context would clear: the first report is still the answer, and the
        page owes the user a reason for as long as it is showing.

        An authorization *error* redirect can never match, because those are
        answered before validation and so are never recorded.

        Args:
            request_params: The request parameters from the callback.

        Returns:
            True when this exact pair was already judged and reported.
        """
        if not (digest := self.rejected_state_digest):
            return False
        return digest == _rejected_state_digest(
            str(request_params.get("state") or ""), self.app_state
        )

    async def _validate_auth_callback_request_params(
        self, request_params: Mapping[str, Any]
    ) -> Literal[True]:
        """Validate the auth callback request parameters.

        Args:
            request_params: The request parameters from the callback.

        Returns:
            True if the request parameters are valid.

        Raises:
            AuthSessionLostError: If no nonce was stored for this session.
            AuthStateMismatchError: If the stored nonce and the request's
                ``state`` are both present and differ.
        """
        app_state = request_params.get("state")
        if app_state == self.app_state:
            return True
        discriminator = (
            f"request={_state_fingerprint(app_state)} "
            f"stored={_state_fingerprint(self.app_state)}"
        )
        if not self.app_state:
            msg = f"No sign-in state was stored for this session ({discriminator})."
            raise AuthSessionLostError(
                msg,
                request_state=app_state or "",
            )
        msg = f"App state mismatch ({discriminator})."
        raise AuthStateMismatchError(
            msg,
            request_state=app_state or "",
            stored_state=self.app_state,
        )

    async def _handle_auth_callback_error_response(
        self, request_params: Mapping[str, Any]
    ) -> EventSpec | None:
        """Report an authorization error redirect from the provider.

        Per RFC 6749 section 4.1.2.1 the provider may redirect back with
        ``error``/``error_description`` instead of a code. There is nothing to
        exchange, and the ``state`` it echoes is often a value of its own rather
        than our nonce -- so a mismatch here is a log detail, not a CSRF signal.

        Args:
            request_params: The request parameters from the callback.

        Returns:
            An error toast for the user, or None when toasts are suppressed.
        """
        error = str(request_params.get("error") or "")
        description = str(request_params.get("error_description") or "").strip()
        if (app_state := request_params.get("state")) != self.app_state:
            self._logger.debug(
                self._format_log_message(
                    "Auth callback error response also carried a non-matching "
                    f"state; not treated as CSRF. request={_state_fingerprint(app_state)} "
                    f"stored={_state_fingerprint(self.app_state)}"
                )
            )
        toast = self._set_last_error_message(
            f"Authorization request failed: {error}"
            + (f": {description}" if description else ""),
            user_error_message=description or f"Sign-in failed: {error}",
            # The provider rejected the authorization request; nothing failed here.
            level=logging.WARNING,
        )
        await self._audit(
            AuditAction.LOGIN_COMPLETED, AuditOutcome.FAILURE, reason="idp_error"
        )
        return toast

    async def _handle_auth_callback_state_error(
        self, exc: AuthCallbackStateError
    ) -> IndividualEventType | None:
        """Report a ``state`` validation failure and audit its distinct cause.

        Either failure auto-restarts the flow at most once *per flow*: a
        restart costs the user one more trip to the provider, where a toast
        leaves them signed out with nothing to do. A second failure in the same flow is unlikely
        to be transient and would otherwise bounce the user off to the provider
        forever. Starting a login the user actually asked for clears the guard
        (see ``_redirect_to_login_payload``), so every new flow gets its own
        retry. A mismatch restarts with the stored pair, which it never
        consumed, so the flow it started can still match.

        A mismatch records the pair it rejected, so replays of this same
        callback are skipped instead of re-reporting it. Nothing recorded the
        outcome before, and unlike a lost session a mismatch never resolves on
        its own: the request's ``state`` is frozen in the URL while the stored
        nonce only ever moves further away, so a tab left on a stale callback
        raised this on every reconnect for as long as it stayed open -- each one
        logged at ERROR and audited as a suspected CSRF attack. A lost session
        is deliberately not recorded: it is the case where the stored nonce is
        merely absent, which a late session-storage hydrate can undo.

        Args:
            exc: The validation failure to report.

        Returns:
            The event to emit -- a fresh login redirect, or an error toast.
        """
        if isinstance(exc, AuthStateMismatchError):
            self.rejected_state_digest = _rejected_state_digest(
                exc.request_state, exc.stored_state
            )
        toast = self._set_last_error_message(
            str(exc),
            user_error_message=exc.user_error_message,
            level=logging.WARNING
            if isinstance(exc, AuthSessionLostError)
            else logging.ERROR,
        )
        await self._audit(
            AuditAction.LOGIN_COMPLETED, AuditOutcome.FAILURE, reason=exc.audit_reason
        )
        if not self._auth_session_restarted:
            self._auth_session_restarted = True
            # Each callback logs under a fresh txid, so the one that recovers
            # this flow has to be told which failure it recovered from.
            self._auth_restarted_after_txid = self._last_error_txid
            # Marks the redirect below as ours, so the flow it starts does not
            # clear the guard and re-arm the loop it exists to stop.
            self._auth_restart_pending = True
            return self.__class__.redirect_to_login()
        return toast

    async def _auth_callback_payload_from_request_params(
        self, request_params: Mapping[str, Any]
    ) -> dict[str, str]:
        """Get the payload for the token exchange request from auth callback request parameters.

        Args:
            request_params: The request parameters from the callback.

        Returns:
            A dictionary containing the necessary parameters for the auth callback.

        Raises:
            ValueError: If any required parameters are missing.
        """
        if not (code := request_params.get("code")):
            msg = "No code provided in the callback."
            raise ValueError(msg)
        query_params = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self._redirect_uri(),
            "code_verifier": self.code_verifier,
            "scope": self._requested_scopes,
        }
        if alg := await self._id_token_alg():
            query_params[ALG_PARAMETER] = alg
        if not await self._client_secret():
            query_params["client_id"] = await self._client_id()
        return query_params

    async def _auth_callback_authorization_headers(self) -> dict[str, str] | None:
        """Get the authorization headers for the token exchange request.

        Returns:
            A dictionary containing the authorization headers if client_secret is set,
            None otherwise.
        """
        if client_secret := await self._client_secret():
            return {
                "Authorization": f"Basic {base64.b64encode(f'{await self._client_id()}:{client_secret}'.encode()).decode()}"
            }
        return None

    async def _validate_auth_callback_exchange(
        self, exchange: Mapping[str, Any]
    ) -> dict[str, Any] | None:
        """Validate the token exchange response from the auth callback.

        Subclasses may override this method to implement additional validation
        logic on the token exchange response.

        Args:
            exchange: The token exchange dictionary.

        Returns:
            The validated exchange dictionary if valid, None otherwise.

        Raises:
            ValueError: If the exchange is invalid.
        """
        if (
            (token_type := exchange.get("token_type")) is None
            or not isinstance(token_type, str)
            or token_type.lower().strip() != "bearer"
        ):
            msg = f"Unsupported token type {token_type!r}. Should be 'Bearer'."
            raise ValueError(msg)
        return dict(exchange)

    async def _set_tokens_payload_from_exchange(
        self, exchange: Mapping[str, Any]
    ) -> dict[str, str]:
        """Get the payload for setting tokens from the token exchange.

        The returned value will be passed as keyword arguments to `_set_tokens`.

        Args:
            exchange: The token exchange dictionary.

        Returns:
            A dictionary containing the authentication tokens and scopes.
        """
        payload = {
            # Signed: the token came from this provider's endpoint, through the
            # server, so it is accepted as the server's own when handed back.
            "access_token": AccessTokenMetadata
            .from_exchange(exchange)
            .signed(self.__provider__)
            .to_cookie_value(),
        }
        if "id_token" in exchange:
            payload["id_token"] = exchange["id_token"]
        if "refresh_token" in exchange:
            payload["refresh_token"] = exchange["refresh_token"]
        if "scope" in exchange:
            payload["granted_scopes"] = exchange["scope"]
        return payload

    @rx.event
    async def auth_callback(self):
        """Handle the OAuth 2.0 authorization-code callback.

        This method is called when the user is redirected back from OIDC
        authorization endpoint. It reports an authorization error redirect,
        validates the state parameter to prevent CSRF attacks, exchanges the
        authorization code for tokens using PKCE, and stores the tokens for
        future use.

        The handler is idempotent: it is a page ``on_load``, which reflex replays
        on every websocket reconnect, so a request that carries no code or whose
        code was already exchanged is ignored rather than re-attempted.

        Returns:
            A redirect response to the original requested URL, or an error toast
            if authentication fails.
        """
        self._last_auth_callback_exchange = None
        request_params = self.router.url.query_parameters
        if self._is_rejected_callback_replay(request_params):
            # Ahead of the error context: entering it clears the last error,
            # and this replay has nothing to put back in its place.
            self._logger.debug(
                self._format_log_message(
                    "Auth callback ignored: this state was already rejected "
                    "against the stored nonce."
                )
            )
            return None
        # Tracks which stage a suppressed failure happened in, for the audit
        # emission after the outer error context swallows it.
        failure_reason = "csrf_state_mismatch"
        async with self._error_context(
            "Processing auth callback", clear_last_error=True
        ):
            if request_params.get("error"):
                # An error response has no code to exchange; ``state`` is not
                # checked for CSRF because the provider may not echo ours.
                return await self._handle_auth_callback_error_response(request_params)
            if skip_reason := self._auth_callback_skip_reason(request_params):
                self._logger.debug(
                    self._format_log_message(f"Auth callback ignored: {skip_reason}.")
                )
                return None
            try:
                await self._validate_auth_callback_request_params(request_params)
            except AuthCallbackStateError as state_error:
                return await self._handle_auth_callback_state_error(state_error)
            failure_reason = "token_exchange_failed"
            # The code is single-use, so from here it counts as spent whatever
            # the exchange does: a replay of this same request must not retry it.
            self._consumed_app_state = self.app_state
            self._auth_session_restarted = False
            async with self._error_context("Building token request payload"):
                query_params = await self._auth_callback_payload_from_request_params(
                    request_params
                )
                headers = {"Content-Type": "application/x-www-form-urlencoded"}
                if auth_headers := await self._auth_callback_authorization_headers():
                    headers.update(auth_headers)
            async with (
                self._error_context("Exchanging authorization code for tokens"),
                self._http_client().post(
                    await self._issuer_endpoint("token_endpoint"),
                    headers=headers,
                    data=query_params,
                ) as resp,
            ):
                if not is_ok(resp):
                    msg = f"Token request failed with status {resp.status}: {await resp.text()}"
                    raise RuntimeError(msg)
                if exchange := (
                    await self._validate_auth_callback_exchange(await resp.json())
                ):
                    self._last_auth_callback_exchange = exchange
                else:
                    self._logger.warning(
                        self._format_log_message(
                            "Auth callback: token endpoint responded OK but the "
                            "exchange contained no usable tokens; user will NOT be "
                            "logged in."
                        )
                    )
                    await self._audit(
                        AuditAction.LOGIN_COMPLETED,
                        AuditOutcome.FAILURE,
                        reason="no_usable_tokens",
                    )
                    return None
            failure_reason = "post_exchange_validation_failed"
            # Store tokens.
            async with self._error_context("Setting authentication tokens"):
                self._login_unconfirmed = True
                await self._set_tokens(
                    **await self._set_tokens_payload_from_exchange(
                        self._last_auth_callback_exchange
                    )
                )
                await self._populate_auth_user_state(clear_previous_provider=True)
                redirect_url = self._safe_redirect_url(self.redirect_to_url)
                # ``_set_tokens`` resets the session (rather than raising) when the
                # exchanged tokens fail validation, so only log success when the
                # user is actually authenticated -- otherwise it already logged the
                # failure and this redirect just clears the cookies.
                accepted = await self._validate_tokens()
                # ``redirect_to_url`` cannot decide this: ``window.open`` copies the
                # opener's session storage into the popup, so it may hold the
                # opener's page rather than this window's. ``from_popup`` is no
                # better as proof, since nothing ever clears it, so it only picks
                # the script and the script asks the browser, falling back to
                # ``redirect_url`` when there is no opener to hand to.
                if accepted:
                    # Validation passed: a failure suppressed from here on is
                    # a completion problem (e.g. the cookie-sync build), and
                    # the trailing emission must not blame the tokens.
                    failure_reason = "callback_completion_failed"
                    outcome = (
                        "handing the tokens to the popup opener"
                        if self.from_popup
                        else f"redirecting to {_redact_url_for_log(redirect_url)!r}"
                    )
                    recovered = (
                        " Recovered by the automatic restart after the failure "
                        f"logged as txid={self._auth_restarted_after_txid}."
                        if self._auth_restarted_after_txid
                        else ""
                    )
                    self._logger.info(
                        self._format_log_message(
                            f"Auth callback succeeded; user logged in, {outcome}."
                            + recovered
                        )
                    )
                # Build the sync event before emitting: if the build raises,
                # the error context suppresses it and only the trailing
                # ``failure`` emission fires — never a contradictory pair.
                if self.from_popup:
                    # Rejected tokens close without posting: the session is
                    # already reset, and handing that over logs the opener out.
                    sync_event = self._cookie_sync_token_update(
                        callback=self.__class__.post_auth_message(redirect_url)
                        if accepted
                        else rx.call_script(CLOSE_POPUP(self.origin, 500, redirect_url))
                    )
                else:
                    sync_event = self._cookie_sync_token_update(
                        redirect_url=redirect_url
                    )
                await self._audit(
                    AuditAction.LOGIN_COMPLETED,
                    AuditOutcome.SUCCESS if accepted else AuditOutcome.FAILURE,
                    reason=None if accepted else failure_reason,
                )
                return sync_event
        # A stage failed and its error context suppressed the exception; the
        # user is not logged in.
        await self._audit(
            AuditAction.LOGIN_COMPLETED, AuditOutcome.FAILURE, reason=failure_reason
        )
        return None

    def _trigger_access_token_refresh_script(self, delay: float) -> EventSpec:
        """Generate JavaScript code to trigger access token refresh after a delay.

        Args:
            delay: The delay in seconds before triggering the refresh.

        Returns:
            An EventSpec representing the JavaScript code to set a timeout for refreshing the access token.
        """
        timer_ref = f"refs['rxe_oidc_{self.__provider__}_access_token_refresh_timer']"
        ls_last_updated_key = f"rxe_oidc_{self.__provider__}_last_access_token_update"
        do_refresh = HTTPCookie._get_sync_javascript_code().then(
            rx.Var.create(
                rx.event.EventChain.create(
                    self.__class__.do_access_token_refresh,
                    args_spec=rx.event.no_args_event_spec,
                    invocation=rx.vars.function.ArgsFunctionOperation.create(
                        args_names=["events"],
                        return_expr=rx.Var(
                            "queueEvents(events, {current: socket}, false, navigate, params)"
                        ),
                    ),
                )
            )
        )
        return rx.call_script(
            "const trigger_refresh = (delayMs) => {"
            f"let current_timer = {timer_ref};"
            "if (current_timer) {window.clearTimeout(current_timer);};"
            f"{timer_ref} = window.setTimeout(() => {{"
            f"delete {timer_ref};"
            f'if ((new Date()).getTime() - (parseInt(window.localStorage.getItem("{ls_last_updated_key}")) || 0) > {ACCESS_TOKEN_CACHE_INTERVAL * 1000}) {{'
            f'window.localStorage.setItem("{ls_last_updated_key}", (new Date()).getTime().toString());'
            f"{do_refresh!s};"
            f"}} else {{"
            f"trigger_refresh({ACCESS_TOKEN_CACHE_INTERVAL * 1000});"
            f"}}}}, delayMs);"
            f"}}; trigger_refresh({int(delay * 1000)});"
        )

    def _should_trigger_access_token_refresh(self) -> bool:
        """Determine whether an access token refresh should be triggered.

        This checks if there is valid access token metadata and a refresh token,
        and whether a refresh is not already queued by this session.

        Returns:
            True if an access token refresh should be triggered, False otherwise.
        """
        return bool(
            self._access_token_metadata is not None
            and self._refresh_token
            and (
                self._last_refresh_queued_entry is None
                or (
                    self.router.session.session_id
                    != self._last_refresh_queued_entry.queued_by_session_id
                )
                or (
                    time.time() - self._last_refresh_queued_entry.queued_at
                    > ACCESS_TOKEN_CACHE_INTERVAL
                )
            )
        )

    @rx.event
    async def trigger_access_token_refresh(self):
        """Trigger an access token refresh from the browser.

        Returns:
            The script that schedules the refresh, or None when none is needed.
        """
        if (
            at_metadata := self._access_token_metadata
        ) is None or not self._should_trigger_access_token_refresh():
            return None
        self._last_refresh_queued_entry = RefreshQueueEntry(
            queued_at=time.time(),
            queued_by_session_id=self.router.session.session_id,
        )
        expires_in = max(at_metadata.expires_at - time.time(), 0)
        # Add jitter to avoid multiple tabs refreshing at the same time.
        delay = max(
            expires_in
            - (1.5 * ACCESS_TOKEN_CACHE_INTERVAL)
            + random.uniform(0, ACCESS_TOKEN_CACHE_INTERVAL),
            0,
        )
        if self._access_token_needs_signing():
            # Nothing can use the token until it is renewed, so do not wait for
            # its expiry. Going through the browser still syncs the cookies
            # first and lets one tab at a time refresh, so tabs that reconnect
            # together do not spend the same refresh token twice.
            delay = min(delay, random.uniform(0, ACCESS_TOKEN_CACHE_INTERVAL))
        return self._trigger_access_token_refresh_script(delay)

    @rx.event
    async def do_access_token_refresh(self):
        """Initiate an access token refresh on the backend if needed.

        If the token is not imminently expiring (i.e. another tab already refreshed)
        and verifies with this process's key, then requeue the frontend refresh
        trigger to check again later.

        Returns:
            The event re-arming the browser's refresh trigger when the token is
            not yet due or an early refresh left the session alone, otherwise None.
        """
        if not self._refresh_token:
            return None
        self._last_refresh_queued_entry = None
        not_due = (
            self._access_token_metadata is not None
            and not self._access_token_due_for_refresh()
        )
        if self._access_token_needs_signing():
            self._signing_refresh_key_ids = [
                *self._signing_refresh_key_ids,
                signing_key_id(),
            ][-MAX_SIGNING_REFRESH_KEY_IDS:]
        elif not_due:
            return self.__class__.trigger_access_token_refresh()
        # Snapshot before refreshing: a rejected exchange resets the session
        # inside ``_set_tokens``, and the chained ``reset_auth`` wipes the
        # claims before any later event could observe the expiry — so this is
        # the last point the identity is reliably available.
        pre_claims = await self._snapshot_own_identity()
        self._refreshing_early = not_due
        try:
            refreshed = await self._try_refresh_access_token()
        finally:
            self._refreshing_early = False
        if refreshed:
            return None
        if not_due and self._refresh_token_unjudged:
            # The session was left alone: try again when the token is due.
            return self.__class__.trigger_access_token_refresh()
        await self._audit_expiry(REFRESH_FAILED, userinfo=pre_claims)
        return None

    async def _refresh_access_token_payload(self) -> dict[str, str]:
        """Get the payload for refreshing the access token.

        Returns:
            A dictionary containing the necessary parameters for token refresh.
        """
        query_params = {
            "grant_type": "refresh_token",
            "refresh_token": self._refresh_token,
        }
        # RFC 6749 §6: a refresh request may only ask for scopes originally
        # granted. The requested scopes can include scopes the IdP consumed
        # without granting (e.g. ``offline_access``), which would get the
        # refresh rejected with ``invalid_scope``. When no granted scopes were
        # recorded, omit the parameter so the IdP defaults to the original
        # grant.
        if self._granted_scopes:
            query_params["scope"] = self._granted_scopes
        if alg := await self._id_token_alg():
            query_params[ALG_PARAMETER] = alg
        if not await self._client_secret():
            query_params["client_id"] = await self._client_id()
        return query_params

    async def _on_access_token_change(
        self, new_access_token: str, refresh: bool = False
    ) -> Sequence[IndividualEventType] | None:
        """Called when the access token is set or refreshed.

        Args:
            new_access_token: The new access token value.
            refresh: Whether this change is due to a token refresh (True) or an initial set (False).

        Returns:
            An iterable of events to trigger in response to the access token change.
        """

    async def _on_refresh_access_token(
        self, new_access_token: str
    ) -> Sequence[IndividualEventType] | None:
        """Called when the access token is successfully refreshed.

        Args:
            new_access_token: The new access token value.

        Returns:
            An iterable of events to trigger in response to the access token refresh.
        """

    @rx.event
    async def on_access_token_change(
        self, refresh: bool = False
    ) -> AsyncGenerator[Sequence[IndividualEventType] | None]:
        """Event handler called when the access token is refreshed.

        Downstream implementations should override `_on_refresh_access_token` or
        `_on_access_token_change` to perform any necessary actions when the
        access token changes.

        Yields:
            The events returned by the token-change hooks.
        """
        if (at_metadata := self._access_token_metadata) is not None:
            yield await self._on_access_token_change(at_metadata.access_token, refresh)
            if refresh:
                yield await self._on_refresh_access_token(at_metadata.access_token)

    async def _refresh_access_token(self, expires_at: float | None) -> str:
        """Refresh the access token using the refresh token.

        Args:
            expires_at: The expiration timestamp of the current access token,
                used to check if another task has already refreshed it. Pass
                ``None`` to skip the de-duplication check (e.g., when there is
                no current access token).

        Returns:
            The new access token, or an empty string if the refresh failed. A
            failure is always reported that way and never raised, because the
            reset below has to run before any caller reacts to it.
        """
        if not self._refresh_token:
            # Cannot refresh without a refresh token.
            await self._log_no_refresh_token("Refreshing access token")
            return ""
        if (
            expires_at is not None
            and (at_metadata := self._access_token_metadata) is not None
            and at_metadata.expires_at != expires_at
        ):
            # The token has already been refreshed by another task, so just return the current token.
            return at_metadata.access_token
        errors: list[Exception] = []
        token_judged = False
        try:
            async with self._error_context(
                "Refreshing access token",
                user_error_message=None
                if self._refreshing_early
                else DefaultUserErrorMessage(),
            ) as errors:
                query_params = await self._refresh_access_token_payload()
                headers = {"Content-Type": "application/x-www-form-urlencoded"}
                if auth_headers := await self._auth_callback_authorization_headers():
                    headers.update(auth_headers)
                async with self._http_client().post(
                    await self._issuer_endpoint("token_endpoint"),
                    headers=headers,
                    data=query_params,
                ) as resp:
                    if not is_ok(resp):
                        rejection = TokenRefreshRejectedError(
                            await resp.text(), status=resp.status
                        )
                        token_judged = rejection.refresh_token_rejected
                        raise rejection
                    token_judged = True
                    exchange = await self._validate_auth_callback_exchange(
                        await resp.json()
                    )
                    if not exchange:
                        msg = "Invalid token refresh response."
                        raise ValueError(msg)
                    # ``_set_tokens`` resets the session (wiping ``AuthUserState``)
                    # when the exchanged tokens fail validation — snapshot first so
                    # a failure emission still records who was logged out.
                    pre_claims = await self._snapshot_own_identity()
                    await self._set_tokens(
                        **await self._set_tokens_payload_from_exchange(exchange)
                    )
                    await chain_event_out_of_band(
                        self, self._cookie_sync_token_update()
                    )
                    # The exchange validation only checks the response shape; the
                    # stored tokens may still fail JWT verification (and the user
                    # then gets logged out), so audit the outcome the user actually
                    # got — mirroring the login callback.
                    if accepted := await self._validate_tokens():
                        await self._audit(
                            AuditAction.TOKEN_REFRESH, AuditOutcome.SUCCESS
                        )
                    else:
                        await self._audit(
                            AuditAction.TOKEN_REFRESH,
                            AuditOutcome.FAILURE,
                            reason="post_exchange_validation_failed",
                            userinfo=pre_claims,
                        )
                    # Rejected tokens are a failed refresh to the caller: the
                    # scheduled path relies on the empty return to record the
                    # forced expiry.
                    return exchange.get("access_token", "") if accepted else ""
        except NestedExceptionError:
            # The context above re-raises instead of swallowing when this
            # refresh is itself nested in another operation's context, so that
            # the caller's block stops too. ``_get_userinfo`` retries the
            # refresh from inside its "Fetching userinfo" context, and there the
            # re-raise carried straight past the reset below: a session whose
            # refresh token the provider had revoked kept its dead cookies and
            # repeated the failure on every userinfo interval instead of ending
            # in a logout. Catching it also restores the empty return every
            # caller is written against.
            pass
        self._refresh_token_unjudged = not token_judged
        if self._refreshing_early and self._refresh_token_unjudged:
            # The session is still good until its token is due, so an outage or
            # an unrelated refusal right after a restart must not end it.
            self._logger.warning(
                self._format_log_message(
                    "Access token renewal failed; keeping the session until the "
                    f"scheduled refresh. {await self._token_presence_summary()}"
                )
            )
            await self._audit(
                AuditAction.TOKEN_REFRESH, AuditOutcome.FAILURE, reason=REFRESH_FAILED
            )
            return ""
        # If we failed to refresh, reset the tokens.
        self._refresh_failed_routinely = bool(errors) and all(
            self._is_routine_failure(e) for e in errors
        )
        self._logger.log(
            logging.INFO if self._refresh_failed_routinely else logging.WARNING,
            self._format_log_message(
                "Access token refresh failed; resetting auth (user will be logged "
                f"out). {await self._token_presence_summary()}"
            ),
        )
        # ``token_refresh``/failure only: the forced deauth is audited where the
        # expiry is detected (``_get_userinfo``'s invalid-token paths, or
        # ``do_access_token_refresh`` for the scheduled-refresh path).
        await self._audit(
            AuditAction.TOKEN_REFRESH, AuditOutcome.FAILURE, reason=REFRESH_FAILED
        )
        await chain_event_out_of_band(self, self.__class__.reset_auth(REFRESH_FAILED))
        return ""

    async def _set_tokens(
        self,
        access_token: str,
        id_token: str | None = None,
        refresh_token: str | None = None,
        granted_scopes: str | None = None,
        **kwargs,
    ):
        """Validate and set the authentication tokens in state.

        Subclasses may override this method when handling additional data
        returned from the token exchange that must be persisted in the state or
        validated in some way.

        Args:
            access_token: The urlencoded OAuth 2.0 access token and expires_at value.
            id_token: The OpenID Connect ID token.
            refresh_token: The OAuth 2.0 refresh token.
            granted_scopes: The scopes granted for the access_token.
            kwargs: Additional keyword arguments (ignored in default implementation).
        """
        if not self._issues_id_token:
            # Nothing could verify it: a provider without ID tokens never sends
            # one, so this came from the browser (the popup handoff). Clear any
            # the cookie jar brought in, too.
            id_token = None
            if self._id_token:
                del self._id_token
        self._access_token_data = access_token
        if id_token is not None:
            self._id_token = id_token
        if refresh_token is not None:
            self._refresh_token = refresh_token
        if granted_scopes is not None:
            self._granted_scopes = granted_scopes
        self._expected_at_hash = None

        # compute at_hash and store for additional validation
        if id_token is not None:
            try:
                token = await self._verify_jwt(id_token)
                alg = token.header.get("alg")
                at_hash = compute_at_hash(await self._access_token, alg)
                # store expected at_hash in a transient property (not persisted)
                self._expected_at_hash = at_hash
            except Exception:
                self._logger.warning(
                    self._format_log_message(
                        "Failed to verify id_token / compute at_hash while setting "
                        "tokens; continuing without an expected at_hash."
                    ),
                    exc_info=True,
                )
                self._expected_at_hash = None

        # Validate again after setting expected_at_hash
        if not await self._validate_tokens():
            self._logger.warning(
                self._format_log_message(
                    "Tokens failed validation immediately after the exchange; "
                    "resetting session (user will NOT be logged in)."
                )
            )
            await self._reset_session()

    @rx.var
    def origin(self) -> str:
        """Return the app origin URL (used as postMessage target origin)."""
        return self._index_uri().rstrip("/")

    @rx.state._override_base_method
    def get_delta(self) -> Delta:
        """Override BaseState.get_delta to perform post-event filtering.

        Returns:
            The filtered delta.
        """
        return self._handle_latest_access_token_hash_ls_in_delta(super().get_delta())

    @classmethod
    def get_login_button(cls, *children) -> rx.Component:
        """Return a login button component that initiates OIDC auth.

        If `children` are provided they will be placed inside the clickable
        element; otherwise a default button label is used. When iframed, the
        component also mounts a message listener to receive auth tokens
        posted from the popup window.
        """
        cls._register_auth_endpoints()
        if not children:
            children = [rx.button(f"Login with {cls.display_name()}")]
        return rx.el.div(
            *children,
            rx.cond(
                IsIframedState.is_iframed,
                message_listener(
                    allowed_origin=cls.origin,
                    on_message=cls.on_iframe_auth_success,
                    filter_attributes={
                        "type": f"^post_(auth|logout)_{cls.__provider__}$",
                    },
                ),
            ),
            on_click=cls.redirect_to_login,
            on_mount=rx.cond(
                ~IsIframedState.checked_this_session,
                IsIframedState.check_if_iframed.throttle(100),
                rx.noop(),
            ),
            width="fit-content",
        )

    @classmethod
    def get_state_hydrating_component(cls) -> rx.Component:
        """Loading spinner shown before state is hydrated.

        Returns:
            The loading component.
        """
        return rx.vstack(
            rx.spinner(),
            align="center",
            justify="center",
            height="50vh",
            width="100%",
        )

    @classmethod
    def _with_hydrated(cls, *components: rx.Component) -> rx.Component:
        """Wrap components to wait for state hydration before rendering.

        Args:
            components: The components to render after hydration.

        Returns:
            A component that shows a loading spinner until state is hydrated,
            then renders the provided components.
        """
        return rx.cond(
            rx.State.is_hydrated,
            rx.fragment(*components),
            cls.get_state_hydrating_component(),
        )

    @classmethod
    def get_error_component(
        cls,
        operation: Literal["authentication", "logout"],
        suggestion: str,
        error_id: rx.Var[str],
    ) -> rx.Component:
        """Return a component to display an error message.

        Args:
            operation: The operation during which the error occurred.
            suggestion: A suggestion for the user to resolve the error.
            error_id: The error transaction ID for logging correlation.

        Returns:
            A component that displays the error message, suggestion, and error ID.
        """
        return rx.container(
            rx.vstack(
                rx.heading(f"An error occurred during {operation}."),
                rx.text(suggestion),
                rx.text(
                    "An administrator may provide more information about error ID: ",
                    rx.badge(error_id),
                ),
            )
        )

    @classmethod
    def get_authentication_error_component(cls) -> rx.Component:
        """Return a component to display an authentication error message."""
        return cls.get_error_component(
            operation="authentication",
            suggestion="Please close this window and try again.",
            error_id=cls.last_error_txid,
        )

    @classmethod
    def get_logout_error_component(cls) -> rx.Component:
        """Return a component to display a logout error message."""
        return cls.get_error_component(
            operation="logout",
            suggestion="Please close this window and clear browser cookies to manually log out.",
            error_id=cls.last_error_txid,
        )

    @classmethod
    def get_validating_authentication_component(cls) -> rx.Component:
        """Return a component to display a validating authentication message."""
        return rx.container(
            rx.hstack(
                rx.heading("Validating Authentication..."),
                rx.spinner(),
                width="50%",
                justify="between",
            )
        )

    @classmethod
    def get_redirecting_component(cls) -> rx.Component:
        """Return a component to display a redirecting message."""
        return rx.container(rx.heading("Redirecting to app..."))

    @classmethod
    def get_logout_process_component(cls) -> rx.Component:
        """Return a component to display a logout process message."""
        return rx.container(
            rx.hstack(
                rx.heading("Complete logout process."),
                rx.spinner(),
                width="50%",
                justify="between",
            )
        )

    @classmethod
    def get_logout_success_component(cls) -> rx.Component:
        """Return a component to display a logout success message."""
        return rx.container(
            rx.heading("You are logged out. You may close this window.")
        )

    @classmethod
    def get_authentication_loading_page(cls) -> rx.Component:
        """Small loading page shown while authentication is validated.

        This page is registered by the package as the callback target when the
        authorization response is being processed.

        Returns:
            The loading page component.
        """
        return cls._with_hydrated(
            rx.cond(
                cls.has_error,
                cls.get_authentication_error_component(),
                rx.cond(
                    ~cls.userinfo,
                    cls.get_validating_authentication_component(),
                    cls.get_redirecting_component(),
                ),
            ),
        )

    @classmethod
    def get_authentication_popup_logout(cls) -> rx.Component:
        """Simple page shown during the logout flow.

        Registered at `/_reflex_oidc_{provider}/popup-logout` to complete the sign-out handshake.

        Returns:
            The logout page component.
        """
        return cls._with_hydrated(
            rx.cond(
                cls.has_error,
                cls.get_logout_error_component(),
                rx.cond(
                    cls.has_any_token,
                    cls.get_logout_process_component(),
                    cls.get_logout_success_component(),
                ),
            ),
        )

    @classmethod
    def display_name(cls) -> str:
        """Return the display name of the authentication provider."""
        return cls.__provider__.title()

    @classmethod
    def _register_auth_endpoints(cls, add_page: AddPageProtocol | None = None):
        """Register the OIDC authentication pages.

        Adds the popup login and logout pages, and the OAuth callback page
        unless ``AuthPlugin`` owns the callback route (``_auth_callback_route``
        is set). The callback page handles the authorization code exchange and
        redirects the user.

        Args:
            add_page: The registrar to add the pages through. Without one the
                pages are added to the running app, once per provider, unless
                an ``AuthPlugin`` is configured: the plugin registers them.

        Raises:
            TypeError: If the running app is not a ``reflex_auth.App``.
        """
        register: Callable[..., None]
        if add_page is None:
            if cls._has_registered_endpoints or get_plugin(AuthPlugin) is not None:
                return
            from reflex.utils.prerequisites import get_app
            from reflex_auth.app import App

            app = get_app().app
            if not isinstance(app, App):
                msg = "The app must be an instance of reflex_auth.App."
                raise TypeError(msg)
            register = app.add_page
        else:
            register = add_page

        cls._has_registered_endpoints = True
        context = {"sitemap": None}
        if cls._auth_callback_route is None:
            register(
                cls.get_authentication_loading_page(),
                route=cls._authorization_code_endpoint(),
                auth=False,
                on_load=cls.auth_callback,
                title=f"{cls.display_name()} Auth Callback",
                context=context,
            )
        register(
            cls.get_authentication_loading_page(),
            route=cls._popup_login_endpoint(),
            auth=False,
            on_load=[
                cls.set_from_popup(True),
                cls.redirect_to_login,
            ],
            title=f"{cls.display_name()} Auth Initiator",
            context=context,
        )
        register(
            cls.get_authentication_popup_logout(),
            route=cls._popup_logout_endpoint(),
            auth=False,
            on_load=[
                cls.set_from_popup(True),
                cls.redirect_to_logout,
            ],
            title=f"{cls.display_name()} Auth Logout",
            context=context,
        )


def _raise_unrenewed_rejection(
    rejection: UserinfoFetchError, *, login_unconfirmed: bool
) -> NoReturn:
    """Raise a userinfo rejection that was not renewed.

    An established session refused with 401 has ended, which is routine. A new
    login refused on its first lookup is misconfiguration (scopes, audience),
    and any other status may be an outage, so both stay errors.

    Args:
        rejection: The userinfo error that was not renewed.
        login_unconfirmed: Whether the session is a new login the provider has
            not confirmed yet.

    Raises:
        SessionEndedError: For an established session refused with 401.
        UserinfoFetchError: The rejection itself, otherwise.
    """
    if rejection.status != 401 or login_unconfirmed:
        raise rejection
    raise SessionEndedError(str(rejection), status=rejection.status) from rejection


async def holds_any_token(state: OIDCAuthState) -> bool:
    """Whether a provider state stores any token at all, valid or not.

    Unlike the ``has_any_token`` var this has no cache-expiry side effect and
    also counts a lone refresh token. It is not a method because a public
    method on a state would be an event the browser could call.

    Args:
        state: The provider state to inspect.

    Returns:
        True if an access, id, or refresh token is stored.
    """
    return bool((await state._access_token) or state._id_token or state._refresh_token)


class GenericOIDCAuthState(OIDCAuthState, rx.State):
    """The default generic OIDC provider.

    Reads ``OIDC_CLIENT_ID`` / ``OIDC_CLIENT_SECRET`` / ``OIDC_ISSUER_URI`` and
    satisfies the auth-provider Protocol. ``AuthPlugin.auth_providers`` defaults to
    ``[GenericOIDCAuthState]``.
    """

    __provider__ = "generic"

    class UserInfo(OIDCUserInfo, total=False):
        """Standard OIDC claims covered by the generic provider."""

        groups: list[str]
        name: str
        email: str
        picture: str
