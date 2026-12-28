"""The ``AuthUserState``: normalized identity across all OIDC providers.

``AuthUserState`` (also exported under the friendlier name ``User``) is the
single app-facing handle on the current user. The resolved userinfo is stored
once in the server-only backend var ``_userinfo``
(written by ``OIDCAuthState._populate_auth_user_state`` after a successful token
exchange, cleared by ``OIDCAuthState._reset_session`` on logout/expiry). The
normalized claims are **read-only computed vars** projected over that dict, so no
``set_*`` handler is ever generated for them — downstream code can't overwrite
the authenticated identity, even with ``state_auto_setters`` enabled.

Apps read the claims as frontend ``Var``s directly off the class
(``AuthUserState.name`` etc.), correct for any configured provider including
multi-provider setups. ``current()`` / ``current_provider()`` resolve the
per-event user on the backend from the event token's own ``AuthUserState``.
"""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING

import reflex as rx
from reflex_auth.enforcement import _event_auth_user, get_auth_providers
from reflex_auth.oidc.types import OIDCUserInfo

if TYPE_CHECKING:
    from reflex_auth.oidc.state import OIDCAuthState

__all__ = ["AuthUserState", "User"]


def _subject_of(userinfo: OIDCUserInfo) -> str:
    """Name the user that claims describe, to tell one identity from another.

    Args:
        userinfo: The resolved claims.

    Returns:
        The ``sub`` claim. OIDC requires one, but a custom provider may not send
        it: then a digest of all the claims, so that two such users still
        differ. ``""`` when there are no claims.
    """
    if sub := userinfo.get("sub"):
        return str(sub)
    if not userinfo:
        return ""
    claims = json.dumps(userinfo, sort_keys=True, default=str)
    return "claims:" + hashlib.sha256(claims.encode()).hexdigest()


class AuthUserState(rx.State):
    """Normalized current-user identity, shared across all OIDC providers.

    Claims are empty-string when unauthenticated and populated after a
    successful login by whichever provider handled the auth flow. They are
    computed vars over the server-only ``_userinfo`` dict, so they are read-only
    from the frontend and cleared in ``_reset_session`` so a logged-out user's
    claims never persist into the next user's session.

    A substate can expose further custom claims (e.g. ``groups``) as computed
    vars over the same ``_userinfo`` without copying it.
    """

    _userinfo: OIDCUserInfo = {}
    _provider_name: str = ""
    #: The last identity's subject (``_subject_of``). Server-only, and unlike ``_userinfo`` it
    #: survives the claims-only clear an expired session gets, so a later
    #: identity can still tell it replaced someone.
    _last_subject: str = ""
    #: Set when protected client values need one page-load redelivery.
    #: Server-only; consumed by the page guard.
    _needs_protected_redeliver: bool = False

    @property
    def userinfo(self) -> OIDCUserInfo:
        """The full resolved claims dict for the current user (``{}`` if anon).

        A plain (server-only) property, NOT a computed var: ``AuthUserState`` is
        framework-exempt and unswept, so exposing the raw claims as a ``rx.var``
        would serialize every claim to the client. Authorization checks receive
        this state as their ``auth_user`` argument and read ``auth_user.userinfo``
        server-side to authorize on arbitrary claims (e.g. ``groups``) without a
        second userinfo channel.
        """
        return self._userinfo

    @rx.var
    def name(self) -> str:
        """The user's display name, or ``""`` when unauthenticated.

        Returns:
            The display name.
        """
        return self._userinfo.get("name", "")

    @rx.var
    def email(self) -> str:
        """The user's email, or ``""`` when unauthenticated.

        Returns:
            The email address.
        """
        return self._userinfo.get("email", "")

    @rx.var
    def sub(self) -> str:
        """The user's stable subject identifier, or ``""`` when unauthenticated.

        Returns:
            The subject identifier.
        """
        return self._userinfo.get("sub", "")

    @rx.var
    def picture(self) -> str:
        """The user's avatar URL, or ``""`` when unauthenticated.

        Returns:
            The avatar URL.
        """
        return self._userinfo.get("picture", "")

    @rx.var
    def provider_name(self) -> str:
        """The ``__provider__`` of the provider that authenticated the user.

        Returns:
            The provider name.
        """
        return self._provider_name

    @property
    def provider(self) -> type[OIDCAuthState] | None:
        """The provider state class that authenticated the user (``None`` if anon).

        Resolves :attr:`provider_name` back to the configured ``OIDCAuthState``
        subclass so authorization code can ``await auth_user.get_state(provider)``
        to reach provider-specific state (tokens, ``has_any_token``, ...). A plain
        (server-only) property, NOT a computed var: a state class can't be
        serialized to the frontend. Matches against the active providers — the
        same list ``resolve_userinfo`` authenticates against — so it returns
        ``None`` when unauthenticated or when no configured provider owns the
        stored name.
        """
        if not self._provider_name:
            return None
        for provider in get_auth_providers():
            if provider.__provider__ == self._provider_name:
                return provider
        return None

    def _set_user(self, userinfo: OIDCUserInfo, provider_name: str) -> None:
        """Store a resolved ``OIDCUserInfo`` as the current identity.

        Args:
            userinfo: The verified user claims from the authenticating provider.
            provider_name: The ``__provider__`` string of the provider.
        """
        self._userinfo = userinfo.copy()
        self._provider_name = provider_name
        self._last_subject = _subject_of(userinfo)
        # Identity changes can change every protected value's allow/deny result.
        self._needs_protected_redeliver = True

    @classmethod
    async def current(cls) -> OIDCUserInfo | None:
        """Resolve the current user's claims for this event.

        Loads the ``AuthUserState`` for the event's own token (via the per-event
        ``EventContext``) and returns its claims, or ``None`` when
        unauthenticated. Keyed on the event's token, so it stays correct even
        when invoked while another client's state is being updated (the
        shared-state fan-out). Must be called within an event.

        Returns:
            The current ``OIDCUserInfo``, or ``None`` when unauthenticated.
        """
        return (await _event_auth_user()).userinfo or None

    @classmethod
    async def current_provider(cls) -> type[OIDCAuthState] | None:
        """Resolve the provider the current user authenticated with.

        Resolved from the event token's ``AuthUserState`` (its recorded
        ``_provider_name``), so it returns the provider that actually
        authenticated this event's user — correct in multi-provider setups,
        unlike picking a provider from the configured list. Returns ``None``
        when unauthenticated.

        Returns:
            The active ``OIDCAuthState`` subclass, or ``None`` when unauthenticated.
        """
        return (await _event_auth_user()).provider

    @rx.event
    def logout(self):
        """Log the current user out.

        Uses the recorded provider when available; falls back to the ``/logout``
        route dispatcher when the user state was evicted and provider tokens must
        be rediscovered from cookies.

        Returns:
            The event that clears the active provider's session.
        """
        if (provider := self.provider) is not None:
            return provider.redirect_to_logout

        from reflex_auth.routes import AuthRouteState

        return AuthRouteState.do_logout


#: ``User`` is the friendly public name for the current-user handle. It is the
#: same class as ``AuthUserState`` (an alias, not a wrapper) — apps can read
#: claims off either name (``reflex_auth.User.name`` / ``AuthUserState.name``) and
#: call ``current()`` / ``current_provider()`` on either.
User = AuthUserState
