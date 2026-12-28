"""The page-level auth guard.

Pages opt into protection by injecting an on-load guard event. Because
``PageGuardState`` lives in ``reflex_auth`` it is exempt from the gate, so
it resolves the user itself and decides the redirect/deny inline. Guard events:

- ``enforce_login`` applies the configured secure-by-default ``auth``
  (``AuthPlugin(auth=...)``): it is injected for pages that did NOT specify
  ``auth`` (the secure default). With the ``True`` default it requires login;
  with ``False`` the page is public; with a callable it runs the check after
  authentication and redirects an unauthorized user to the forbidden endpoint.
- ``require_login`` always requires an authenticated user regardless of the
  configured default: it is injected for pages that pass an explicit
  ``auth=True``, so a page-level override always takes precedence over the
  global default.
- ``redeliver`` enforces nothing; it only re-delivers protected vars for
  authenticated visitors on explicit ``auth=False`` pages.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import reflex as rx
from reflex_auth.audit import AuditAction, AuditOutcome, emit_audit
from reflex_auth.enforcement import (
    _AUDIT_OUTCOME,
    AuthOutcome,
    _auth_user_for_state,
    evaluate_auth_async,
    get_default_auth,
    get_forbidden_endpoint,
    login_url_for,
    redeliver_protected,
    resolve_userinfo,
)
from reflex_auth.replay import replay_pending_event

if TYPE_CHECKING:
    from reflex.event import EventSpec
    from reflex.state import BaseState

__all__ = [
    "PageGuardState",
    "login_guard",
    "page_guard",
    "prepend_page_guard",
]

logger = logging.getLogger(__name__)

# The shared outcome mapping, with the one row where the page guard differs
# from the event gate: a deny becomes the redirect to the forbidden endpoint
# rather than the gate's toast.
_PAGE_AUDIT_OUTCOME = {
    **_AUDIT_OUTCOME,
    AuthOutcome.DENY_TOAST: AuditOutcome.REDIRECTED_TO_FORBIDDEN,
}


def _prepend_guard(page_kwargs: dict[str, Any], guard: Any) -> None:
    """Prepend a page-load guard event to ``on_load`` in ``page_kwargs``.

    Normalizes ``on_load`` (absent, a single event, or a list) to a list with
    ``guard`` first, so the guard runs before any user-supplied on-load event.
    Mutates ``page_kwargs``.

    Args:
        page_kwargs: The page keyword args; its ``on_load`` is updated in place.
        guard: The ``PageGuardState`` event to prepend.
    """
    on_load = page_kwargs.get("on_load")
    if on_load is None:
        on_load = []
    elif not isinstance(on_load, list):
        on_load = [on_load]
    page_kwargs["on_load"] = [guard, *on_load]


def prepend_page_guard(page_kwargs: dict[str, Any], auth: bool | None) -> None:
    """Prepend the page-load guard implied by a page-level ``auth``.

    A page-level ``auth`` always takes precedence over the configured
    ``AuthPlugin(auth=...)`` default:

    - ``True`` injects ``require_login`` — an authenticated user is required
      regardless of the configured default.
    - ``None`` injects ``enforce_login`` — the page follows the configured
      secure-by-default value.
    - ``False`` is public; the non-enforcing ``redeliver`` guard only
      re-delivers protected vars for authenticated visitors.

    Mutates ``page_kwargs`` in place.

    Args:
        page_kwargs: The page keyword args; its ``on_load`` is updated in place.
        auth: The page-level auth value (``True`` / ``None`` / ``False``).
    """
    if auth is True:
        _prepend_guard(page_kwargs, PageGuardState.require_login)
    elif auth is None:
        _prepend_guard(page_kwargs, PageGuardState.enforce_login)
    else:
        _prepend_guard(page_kwargs, PageGuardState.redeliver)


async def _redeliver_if_stale(state: BaseState) -> None:
    """Re-deliver protected vars when the client's copy is stale.

    If ``AuthUserState`` is not loaded, redeliver unconditionally to preserve the
    recovery path for withheld values.

    Args:
        state: The state the on-load event runs on.
    """
    auth_user = _auth_user_for_state(state)
    if auth_user is not None and not auth_user._needs_protected_redeliver:
        return
    await redeliver_protected(state)
    if auth_user is not None:
        auth_user._needs_protected_redeliver = False


async def _redeliver_if_authenticated(state: BaseState) -> bool:
    """Re-deliver protected vars when the page load resolves a user.

    Args:
        state: The state the on-load event runs on.

    Returns:
        True when a user was resolved and redelivery ran.
    """
    if await resolve_userinfo(state) is None:
        return False
    await _redeliver_if_stale(state)
    return True


async def login_guard(state: BaseState) -> EventSpec | None:
    """Redirect to the login endpoint when there is no authenticated user.

    Always requires login (it does not consult the configured default); backs
    the ``require_login`` guard injected for an explicit ``auth=True`` page. The
    page the visitor was trying to reach is passed to the login endpoint as a
    ``redirect_to`` query parameter (via ``login_url_for``) so the post-login
    flow returns there instead of leaving them on the login page.

    Args:
        state: The state the on-load event runs on (used to resolve the user).

    Returns:
        A redirect to the login endpoint for anonymous visitors; for an
        authenticated visitor, the replayed pending event (if any) or ``None``.
    """
    if await _redeliver_if_authenticated(state):
        await emit_audit(state, AuditAction.PAGE_LOAD, AuditOutcome.ALLOWED)
        return await replay_pending_event(state)
    await emit_audit(state, AuditAction.PAGE_LOAD, AuditOutcome.REDIRECTED_TO_LOGIN)
    # ``replace=True``: drop the protected page from history so the browser Back
    # button does not bounce the visitor straight back into this redirect.
    return rx.redirect(login_url_for(str(state.router.url)), replace=True)


async def page_guard(state: BaseState) -> list[EventSpec] | EventSpec | None:
    """Enforce the configured secure-by-default ``auth`` on page load.

    Runs the value set by ``AuthPlugin(auth=...)`` (``get_default_auth``) through
    the shared async decision tree. With the ``True`` / ``False`` default this is
    observably identical to ``login_guard`` (anonymous → redirect, authenticated →
    allow, public → allow). With a callable default it additionally runs the
    check after authentication: an authenticated-but-unauthorized visitor is
    redirected to the forbidden endpoint.

    Args:
        state: The state the on-load event runs on (used to resolve the user).

    Returns:
        For an allowed load, the replayed pending event (authenticated visitors
        only) or ``None`` (protected vars are re-delivered first); a redirect
        with ``redirect_to`` for an anonymous visitor; or a redirect to the
        forbidden endpoint for an authenticated-but-unauthorized visitor.
    """
    auth = get_default_auth()
    userinfo = await resolve_userinfo(state)
    # ``resolve_userinfo`` loaded the AuthUserState into this token's tree on
    # success; read it synchronously (from the cache) for a callable check. A
    # failed load yields ``None``, so the check fails closed (mirrors the gate).
    auth_user = (
        _auth_user_for_state(state) if callable(auth) and userinfo is not None else None
    )
    outcome = await evaluate_auth_async(auth, userinfo, auth_user=auth_user)
    if auth is not False:
        # Audit only actually-protected loads: with a ``False`` default the
        # page is public and auditing every load would flood the sink. An
        # unmapped ``AuthOutcome`` loses the audit event, never the guard.
        audit_outcome = _PAGE_AUDIT_OUTCOME.get(outcome)
        if audit_outcome is None:
            logger.error(
                "No audit outcome mapped for %s; page load not audited.", outcome
            )
        else:
            # Both resolved above; passing them skips re-loading the same
            # state/claims for every guarded load.
            await emit_audit(
                state,
                AuditAction.PAGE_LOAD,
                audit_outcome,
                userinfo=userinfo,
                auth_user=auth_user,
            )
    if outcome is AuthOutcome.REDIRECT_TO_LOGIN:
        # ``replace=True``: see ``login_guard`` — keep the protected page out of
        # history so Back does not return to it and re-trigger the redirect.
        return rx.redirect(login_url_for(str(state.router.url)), replace=True)
    if outcome is AuthOutcome.DENY_TOAST:
        # ``replace=True``: same reason as the login redirect — keep the
        # protected page out of history so Back does not bounce the
        # unauthorized visitor onto it and re-trigger this denial.
        return rx.redirect(get_forbidden_endpoint(), replace=True)
    # ALLOW: re-deliver protected values after hydrate, skipping steady-state
    # same-user navigations where the client already holds them.
    await _redeliver_if_stale(state)
    if userinfo is None:
        # ALLOW without a user (public-by-default page): replaying now would
        # re-gate the event as anonymous and bounce the visitor straight back
        # to the login they may have just backed out of. Leave the pending
        # event stored for a login within the TTL.
        return None
    return await replay_pending_event(state)


class PageGuardState(rx.State):
    """Framework state hosting the page-load auth guards (exempt from the gate)."""

    @rx.event
    async def enforce_login(self):
        """On-load guard: enforce the configured secure-by-default ``auth``.

        Returns:
            The redirect or replay event the guard produced, if any.
        """
        return await page_guard(self)

    @rx.event
    async def require_login(self):
        """On-load guard: require an authenticated user (explicit ``auth=True``).

        Returns:
            The redirect or replay event the guard produced, if any.
        """
        return await login_guard(self)

    @rx.event
    async def redeliver(self):
        """On-load guard for public pages: re-deliver withheld protected vars.

        Also replays a pending gate-blocked event for authenticated visitors —
        a protected event can fire from a public page, and after login the
        ``redirect_to`` flow returns the visitor to that public page.

        Returns:
            The replayed pending event (if any), else ``None``.
        """
        if await _redeliver_if_authenticated(self):
            return await replay_pending_event(self)
        return None
