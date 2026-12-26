"""The friendly-route dispatcher.

``AuthPlugin`` chains these events from its ``/callback`` and ``/logout`` routes.
``AuthRouteState`` lives in ``reflex_auth`` so it is framework-exempt; with
a single configured provider each event chains it directly, with several it
resolves the *initiating* provider (callback, via the OAuth ``state`` parameter
matched against each provider's stored ``app_state``) or the *active* provider
(logout, via token presence).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import reflex as rx
from reflex_auth.audit import AuditAction, AuditOutcome, emit_audit, snapshot_identity
from reflex_auth.enforcement import (
    get_auth_providers,
    recorded_provider_first,
    reset_app_state,
)
from reflex_auth.user_state import AuthUserState

if TYPE_CHECKING:
    from reflex_auth.oidc.state import OIDCAuthState

__all__ = ["AuthRouteState"]


class AuthRouteState(rx.State):
    """Framework state hosting the multi-provider route dispatch events."""

    async def _provider_app_state(self, provider: type[OIDCAuthState]) -> str | None:
        """Read a provider's stored OAuth ``app_state``, or None on any failure.

        Args:
            provider: The provider state class.

        Returns:
            The per-user ``app_state`` value, or None (fail-closed).
        """
        try:
            return (await self.get_state(provider)).app_state
        except Exception:
            return None

    async def _provider_flow_started_at(self, provider: type[OIDCAuthState]) -> float:
        """When a provider last minted an ``app_state`` nonce, or 0.0 on failure.

        Args:
            provider: The provider state class.

        Returns:
            The per-user ``_app_state_issued_at`` timestamp, or 0.0 (fail-closed).
        """
        try:
            return (await self.get_state(provider))._app_state_issued_at
        except Exception:
            return 0.0

    async def _provider_has_token(self, provider: type[OIDCAuthState]) -> bool:
        """Whether a provider holds tokens for this user; False on any failure.

        Args:
            provider: The provider state class.

        Returns:
            True if the per-user provider state holds tokens (fail-closed).
        """
        try:
            provider_state = await self.get_state(provider)
            return bool(await provider_state.has_any_token)
        except Exception:
            return False

    @rx.event
    async def do_callback(self):
        """Chain the ``auth_callback`` of the provider that initiated login.

        The initiating provider is the one whose stored ``app_state`` matches the
        OAuth ``state`` query parameter. When nothing matches, chain the provider
        whose flow started most recently: an authorization *error* redirect
        echoes the provider's own ``state`` rather than our nonce (RFC 6749
        §4.1.2.1), so it can never match, and the callback still has to be
        reported against the provider the user was actually signing in with.
        Stored nonces are never cleared, so several providers can hold one at
        once and presence alone does not identify the flow that just came back.
        With no flow in progress at all the first provider handles it and its own
        validation produces the visible error.

        Recency is a heuristic, and deliberately so: an error redirect carries
        nothing that identifies the provider it came from, so with this route
        shared between providers there is no way to attribute one exactly. It is
        only ever consulted when two flows are in flight at once, and the cost of
        guessing wrong is a misattributed audit record -- no tokens are exchanged
        on an error response. Providers that register their own callback route
        (``_auth_callback_route is None``) never reach this code and are always
        attributed exactly.

        Returns:
            The matched provider's ``auth_callback`` event.
        """
        providers = get_auth_providers()
        if len(providers) > 1:
            state_param = self.router.url.query_parameters.get("state")
            latest = None
            latest_started_at = 0.0
            for provider in providers:
                app_state = await self._provider_app_state(provider)
                if state_param and app_state == state_param:
                    return provider.auth_callback
                if not app_state:
                    continue
                started_at = await self._provider_flow_started_at(provider)
                if latest is None or started_at > latest_started_at:
                    latest, latest_started_at = provider, started_at
            if latest is not None:
                return latest.auth_callback
        return providers[0].auth_callback

    @rx.event
    async def do_logout(self):
        """Chain ``redirect_to_logout`` of the active provider.

        The active provider is the recorded identity's own when it holds tokens,
        else the first one that does (as in ``resolve_userinfo``), resolved
        from the browser's token cookies (so logout is correct per provider and
        survives state eviction). If none holds tokens there is nobody to bounce
        through the provider's OIDC end-session endpoint. If a prior session's
        identity is still recorded on ``AuthUserState`` (the cookies expired or
        were cleared while the cached state survived), that stale state is
        cleared the same way ``_reset_session`` does on a normal logout, so a
        logout attempt never leaves claims behind. A genuinely anonymous visitor
        has no recorded identity, so this is a plain redirect home that leaves
        their in-progress (non-authenticated) app state untouched.

        Returns:
            The active provider's ``redirect_to_logout`` event, or a redirect to
            the index page when no provider holds tokens.
        """
        try:
            recorded_provider = (await self.get_state(AuthUserState))._provider_name
        except Exception:
            recorded_provider = ""  # the tokens alone can still pick a provider
        for provider in recorded_provider_first(
            get_auth_providers(), recorded_provider
        ):
            if await self._provider_has_token(provider):
                return provider.redirect_to_logout
        # No live tokens. Clear state only when a prior session's identity is
        # still recorded — the cookies expired or were cleared while the cached
        # AuthUserState survived. A genuinely anonymous visitor has no recorded
        # identity, so logout stays a no-op redirect and keeps any in-progress
        # (non-authenticated) app state intact.
        auth_user = await self.get_state(AuthUserState)
        if auth_user._provider_name:
            # Snapshot before the reset wipes the identity, so the audit event
            # still records who was logged out (both no-ops when auditing off).
            provider_name = auth_user._provider_name
            userinfo = await snapshot_identity(self, auth_user=auth_user)
            try:
                # First, so that a reset that raises leaves nobody authorized.
                auth_user._userinfo = {}
                await reset_app_state(self)
                auth_user.reset()
            except Exception:
                # The cleanup failed (possibly partially applied): record it
                # with the snapshot before the error propagates, so the logout
                # does not silently vanish from the audit stream.
                await emit_audit(
                    self,
                    AuditAction.LOGOUT,
                    AuditOutcome.FAILURE,
                    provider=provider_name,
                    userinfo=userinfo,
                    auth_user=auth_user,
                    reason="stale_identity_cleanup_failed",
                )
                raise
            await emit_audit(
                self,
                AuditAction.LOGOUT,
                AuditOutcome.SUCCESS,
                provider=provider_name,
                userinfo=userinfo,
                auth_user=auth_user,
                reason="stale_identity_cleanup",
            )
        return rx.redirect("/")
