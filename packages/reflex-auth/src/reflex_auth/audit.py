"""The user-defined audit hook: observe auth actions and access decisions.

An app registers a single callable via ``AuthPlugin(audit=...)`` and receives
``(action, outcome, context)`` for every auth lifecycle action (login, logout,
token refresh, session expiry) and every access decision (event gate, page
guard) the plugin makes on its behalf. The hook is observe-only: its return
value is ignored and it can never veto or alter a decision — authorization
semantics stay in ``auth=`` checks.

Emission goes through the single ``emit_audit`` chokepoint: a fast no-op when
no hook is configured, fail-open when the hook raises (logged at ERROR, the
auth flow proceeds), and awaited inline so a token's events arrive in causal
order. Hooks must therefore be fast; heavy sinks (HTTP/DB) should enqueue
internally and flush out-of-band — projecting the context to the plain fields
they need, since ``auth_user_state`` is a live handle that keeps the whole
per-token state tree alive for as long as it is queued::

    # rxconfig.py
    config = rx.Config(
        plugins=[reflex_auth.AuthPlugin(audit="my_app.audit.audit_auth")],
    )

    # my_app/audit.py
    async def audit_auth(action, outcome, context) -> None:
        audit_logger.info(
            "%s %s user=%s", action.value, outcome.value, context.userinfo or {}
        )

``AuditAction`` / ``AuditOutcome`` are str-valued enums and ``AuditContext`` is
a flat frozen dataclass, so events serialize into log/JSON sinks without
importing framework internals; changes are additive (new members, new optional
fields), never repurposed values. Always read ``.value`` when formatting: on
Python 3.11+ ``f"{action}"`` renders ``AuditAction.LOGIN_COMPLETED`` while 3.10
renders the bare value.

Coverage and volume. The audited access decisions are the event gate and the
page guard; field/computed-var withholding (delta filtering, redelivery) is
NOT audited — it re-derives from the same identity those decisions recorded.
``EVENT_HANDLER``/``ALLOWED`` is the highest-frequency emission (once per
protected handler per event); hooks that only care about denials should filter
on outcome first, before any I/O.

Privacy. ``payload`` carries the gated event's arguments verbatim and
``userinfo`` carries the full IdP claims — both may contain PII or secrets.
Redaction is the hook's responsibility; project to the fields the sink needs.

Popup flows emit for both windows' sessions: the popup window's own session
records the provider round-trip (``login_started``, ``login_completed``), and
the opener's session records the token handoff — ``login_completed`` with
reason ``"popup_tokens_synced"``, ``logout`` with reason
``"popup_logout_synced"``. Hooks counting unique logins should key on one
side; identity (``userinfo``) is most complete on the opener's events.
"""

from __future__ import annotations

import copy
import dataclasses
import enum
import inspect
import logging
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit, urlunsplit

from reflex_auth.types import _UNSET

if TYPE_CHECKING:
    from reflex.event import EventHandler
    from reflex.state import BaseState
    from reflex_auth.oidc.types import OIDCUserInfo
    from reflex_auth.user_state import AuthUserState

__all__ = [
    "AuditAction",
    "AuditContext",
    "AuditHook",
    "AuditOutcome",
    "emit_audit",
    "snapshot_identity",
]

logger = logging.getLogger(__name__)


class AuditAction(str, enum.Enum):
    """The auditable auth action (str-valued so it serializes directly)."""

    # Lifecycle actions — the user interacting with the plugin.
    LOGIN_STARTED = "login_started"
    LOGIN_COMPLETED = "login_completed"
    LOGOUT = "logout"
    TOKEN_REFRESH = "token_refresh"
    SESSION_EXPIRED = "session_expired"
    # Access decisions — every allow/deny the plugin makes.
    EVENT_HANDLER = "event_handler"
    PAGE_LOAD = "page_load"


class AuditOutcome(str, enum.Enum):
    """The outcome of an audited action (str-valued so it serializes directly).

    Access-decision outcomes record what the user experienced: the event gate
    materializes a deny as the "Action not allowed" toast, the page guard as
    the redirect to the forbidden endpoint — hence ``DENIED_TOAST`` vs
    ``REDIRECTED_TO_FORBIDDEN`` rather than a shared ``denied``.
    """

    # Lifecycle outcomes.
    SUCCESS = "success"
    FAILURE = "failure"
    # Access-decision outcomes.
    ALLOWED = "allowed"
    REDIRECTED_TO_LOGIN = "redirected_to_login"
    DENIED_TOAST = "denied_toast"
    REDIRECTED_TO_FORBIDDEN = "redirected_to_forbidden"


# Flat frozen dataclass, no shared base — see the CPython gh-88105 slots note
# in ``auth/types.py``. ``kw_only`` makes future field additions non-breaking.
@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class AuditContext:
    """The context an audit hook receives: ``audit(action, outcome, ctx)``.

    All future growth goes into this dataclass (new optional fields), so the
    hook's 3-argument signature never changes.
    """

    #: The state instance the audited flow ran on — always present, and the
    #: door into app state (``await context.state.get_state(...)``).
    state: BaseState
    #: Live per-token user handle (claims via ``.userinfo``); read from the
    #: token's already-loaded tree — ``None`` when it is not loaded (the audit
    #: path never loads identity state as a side effect).
    auth_user_state: AuthUserState | None
    #: Claims snapshot at emission time. Emissions adjacent to a session reset
    #: capture it before the reset runs, preserving *who* logged out / expired
    #: even though the live handle is already empty.
    userinfo: OIDCUserInfo | None
    #: ``__provider__`` of the provider involved, when known.
    provider: str | None
    #: Current page URL without query/fragment, when available — the query can
    #: carry credentials (OAuth ``code``/``state``, invite tokens) and is
    #: never forwarded to sinks.
    route: str | None
    #: Router session id, when available.
    session_id: str | None
    #: The gated handler's plain function name (``EVENT_HANDLER`` action only)
    #: — use this in log/JSON sinks; ``event_handler`` is the framework object.
    handler_name: str | None
    #: The gated handler (``EVENT_HANDLER`` action only).
    event_handler: EventHandler | None
    #: The gated event's payload, verbatim (``EVENT_HANDLER`` action only).
    #: May contain user input/secrets — redact in the hook before sinking.
    payload: dict[str, Any] | None
    #: Machine-readable cause, e.g. ``"csrf_state_mismatch"``,
    #: ``"refresh_failed"``, ``"stale_cookies"``.
    reason: str | None
    #: Correlates with the provider's ``last_error_txid`` surfaced in the
    #: error UI and backend logs.
    error_txid: str | None
    #: ``time.time()`` at emission.
    timestamp: float


#: The audit hook contract. Sync and async callables are both accepted; the
#: result is awaited iff it is awaitable. The return value is ignored.
AuditHook = Callable[[AuditAction, AuditOutcome, AuditContext], Awaitable[None] | None]


def _claims_of(auth_user: AuthUserState | None) -> OIDCUserInfo | None:
    """Copy a resolved user's claims, or ``None`` when there are none.

    A deep copy, not the live mapping: the emissions adjacent to a session
    reset hand the result to a hook that runs after the reset wiped it, and a
    hook redacting nested claims in place must not alter the persisted
    identity.

    Args:
        auth_user: The resolved user, or ``None`` when unresolved.

    Returns:
        A snapshot of the claims, or ``None`` when anonymous/unresolved.
    """
    if auth_user is None:
        return None
    return copy.deepcopy(dict(auth_user._userinfo)) or None  # pyright: ignore[reportReturnType]


def _load_auth_user(state: BaseState) -> AuthUserState | None:
    """Read the token's ``AuthUserState`` from its already-loaded tree.

    Cache-only by design: the audit path must never load identity state as a
    side effect. After a negative resolution, ``AuthUserState`` may hold stale
    persisted claims the sweep deliberately left unloaded — loading it here
    would put those claims back in the tree cache, and the synchronous delta
    filter would authorize with them.

    Args:
        state: Any state instance off the current token's state tree.

    Returns:
        The cached ``AuthUserState``, or ``None`` when it is not loaded.
    """
    from reflex_auth.enforcement import _auth_user_for_state

    try:
        return _auth_user_for_state(state)
    except Exception:
        # Fail open, loudly: the event still emits without identity, but a
        # silently anonymized security event would hide a real backend fault.
        logger.exception(
            "Failed to read AuthUserState for the audit context; emitting without identity."
        )
        return None


def _redact_route(url: str) -> str | None:
    """Strip the query string and fragment from the audited route.

    The query can carry live credentials — OAuth ``code``/``state`` on the
    callback route, invite or password-reset tokens on app routes — which must
    not reach audit sinks by default (same rationale as the login flow's
    ``_redact_url_for_log``).

    Args:
        url: The current page URL.

    Returns:
        The URL without query/fragment, or ``None`` when empty.
    """
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", "")) or None


async def snapshot_identity(
    state: BaseState, *, auth_user: AuthUserState | None = None
) -> OIDCUserInfo | None:
    """Snapshot the current user's claims before a session reset wipes them.

    Callers that emit an audit event *after* resetting the session (logout,
    expiry) capture the claims first and pass them as ``emit_audit``'s
    ``userinfo`` so the event still records who was logged out.

    Args:
        state: Any state instance off the current token's state tree.
        auth_user: The already-loaded ``AuthUserState``, when the caller holds
            it — skips the redundant ``get_state``.

    Returns:
        A copy of the claims, or ``None`` when auditing is disabled (fast
        no-op), the user is anonymous, or the state cannot be loaded.
    """
    # Imported lazily: ``enforcement`` imports this module at top level for the
    # action/outcome enums, so the reverse import must not run at module scope.
    from reflex_auth.enforcement import get_audit_hook
    from reflex_auth.user_state import AuthUserState

    # Fail-open backstop: the hook is resolved/validated at wiring time, but a
    # snapshot must never take the auth flow down with it.
    try:
        if get_audit_hook() is None:
            return None
        if auth_user is None:
            # A real load (unlike ``emit_audit``'s cache-only read): snapshots
            # run before a reset on a still-valid session, where loading the
            # identity is both safe and the point.
            auth_user = await state.get_state(AuthUserState)
        return _claims_of(auth_user)
    except Exception:
        logger.exception("Audit identity snapshot failed; continuing without it.")
        return None


async def emit_audit(
    state: BaseState,
    action: AuditAction,
    outcome: AuditOutcome,
    *,
    provider: str | None = None,
    userinfo: OIDCUserInfo | None = _UNSET,
    auth_user: AuthUserState | None = None,
    event_handler: EventHandler | None = None,
    payload: dict[str, Any] | None = None,
    reason: str | None = None,
    error_txid: str | None = None,
) -> None:
    """Invoke the configured audit hook for one auth action / access decision.

    The single emission chokepoint: a fast no-op when no hook is configured;
    builds the ``AuditContext`` (loads the token's ``AuthUserState`` and
    snapshots claims/router fields); invokes the hook, awaiting the result iff
    it is awaitable. Fail-open, loudly: any exception — from context building
    or the hook itself — is logged at ERROR with traceback and swallowed, so a
    broken sink can never block or alter the auth flow.

    Args:
        state: Any state instance off the current token's state tree.
        action: The auditable action.
        outcome: The action's outcome.
        provider: The involved provider's ``__provider__``; defaults to the
            provider recorded on the token's ``AuthUserState``.
        userinfo: A pre-captured claims snapshot (see ``snapshot_identity``);
            defaults to the live claims at emission time.
        auth_user: The already-loaded ``AuthUserState``, when the caller holds
            it — skips the redundant cache read. Absent that, the identity is
            read from the tree cache only (never loaded as a side effect).
        event_handler: The gated handler (``EVENT_HANDLER`` action only).
        payload: The gated event's payload (``EVENT_HANDLER`` action only).
        reason: Machine-readable cause, e.g. ``"csrf_state_mismatch"``.
        error_txid: The provider's error transaction id for log correlation.
    """
    # Imported lazily: ``enforcement`` imports this module at top level for the
    # action/outcome enums, so the reverse import must not run at module scope.
    from reflex_auth.enforcement import get_audit_hook

    hook = None
    try:
        # Inside the try: the hook is resolved/validated at wiring time, but a
        # hot-reloaded misconfig must fail auditing, never the auth flow.
        hook = get_audit_hook()
        if hook is None:
            return
        if auth_user is None:
            auth_user = _load_auth_user(state)
        if userinfo is _UNSET:
            userinfo = _claims_of(auth_user)
        elif userinfo is not None:
            # Deep copy: explicitly supplied claims are typically the
            # provider's live cached mapping; a hook redacting them in place
            # must not alter what later resolutions persist and authorize on.
            userinfo = copy.deepcopy(userinfo) or None
        if provider is None and auth_user is not None:
            provider = auth_user._provider_name or None
        router = state.router
        context = AuditContext(
            state=state,
            auth_user_state=auth_user,
            userinfo=userinfo,
            provider=provider,
            route=_redact_route(str(router.url)),
            session_id=router.session.session_id or None,
            handler_name=event_handler.fn.__name__ if event_handler else None,
            event_handler=event_handler,
            # A deep copy: the gate passes the live ``event.payload``, and a
            # hook redacting ``context.payload`` in place — including nested
            # arguments — must not alter the real handler arguments (or the
            # payload replayed after login).
            payload=copy.deepcopy(payload) if payload is not None else None,
            reason=reason,
            error_txid=error_txid,
            timestamp=time.time(),
        )
        result = hook(action, outcome, context)
        if inspect.isawaitable(result):
            await result
    except Exception:
        # ERROR so a broken sink reaches the backend console even when the app
        # never configures logging; the auth flow proceeds unaffected.
        logger.exception(
            f"Audit hook {hook!r} raised for {action.value}/{outcome.value}; continuing without auditing this event."
        )
