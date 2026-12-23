"""The endpoints for an app's connections to third-party services."""

from __future__ import annotations

import builtins
import time
import uuid
from typing import TYPE_CHECKING, Any

from reflex_build_sdk._base import path_segment
from reflex_build_sdk._errors import MissingTokenError
from reflex_build_sdk.types import (
    ConnectionProvider,
    ConnectionStatus,
    ConnectLink,
    Credential,
)

if TYPE_CHECKING:
    from reflex_build_sdk._async._client import AsyncReflexBuild

# Names whose connection a request acts on: absent, a route acts on the app's own.
_END_USER_HEADER = "X-End-User"
# Proves the person is signed in to the app now: a token traded for connections.
_END_USER_TOKEN_HEADER = "X-End-User-Token"

# RFC 8693 token exchange at the Reflex Build OpenID Connect provider.
_TOKEN_PATH = "oidc/token"
_TOKEN_EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"
_ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"
_CONNECTIONS_RESOURCE = "urn:reflex:resource:connections"
# A traded token is reused until this long before it expires.
_EXPIRY_MARGIN = 30.0
# Traded tokens kept at once; past it the expired ones go first, then the oldest.
_MAX_TRADED = 256


class AsyncConnections:
    """Call third-party services an app is connected to, without holding their keys.

    Reflex Build keeps the credentials and hands out a live one per call, so an app
    stores none. A connection belongs either to the app itself or to one of its
    users, named by ``end_user``. Pass ``end_user_token``, the signed-in person's
    access token, to prove that person is present: the client trades it for a
    short-lived token scoped to connections and sends that, never the sign-in.

    Every method needs the app's own access token, which a deployed app is started
    with, so a client built with no arguments inside a running app is already the
    right one. A personal token is refused with ``PermissionDeniedError``. While
    connections are switched off for a deployment, every method raises
    ``NotFoundError``.

    Refusals name their condition in ``APIStatusError.code``, e.g.
    ``"not_connected"``, ``"connection_gone"`` for a connection the provider no
    longer honours, or ``"unsupported_credential"``.
    """

    def __init__(self, client: AsyncReflexBuild) -> None:
        """Bind the resource to a client.

        Args:
            client: The client that sends the requests.
        """
        self._client = client
        # (app, sign-in token) -> (traded token, when to trade again, monotonic).
        self._traded: dict[tuple[str, str], tuple[str, float]] = {}

    async def _trade(self, app_id: uuid.UUID | str, end_user_token: str) -> str:
        """Trade a person's sign-in for a token good on connections alone.

        The app proves itself with its own access token and the person with their
        sign-in's; the traded token lasts minutes and is reused until shortly
        before it expires.

        Args:
            app_id: The app the person signed in to.
            end_user_token: The access token of the person's sign-in to the app.

        Returns:
            The traded token.

        Raises:
            MissingTokenError: If the client has no access token.
        """
        key = (str(app_id), end_user_token)
        now = time.monotonic()
        held = self._traded.get(key)
        if held is not None and held[1] > now:
            return held[0]
        secret = self._client.token
        if not secret:
            msg = (
                "No Reflex Build access token: pass token= or set REFLEX_ACCESS_TOKEN."
            )
            raise MissingTokenError(msg)
        traded = await self._client._request(
            "POST",
            _TOKEN_PATH,
            dict[str, Any],
            form={
                "grant_type": _TOKEN_EXCHANGE,
                "client_id": str(app_id),
                "client_secret": secret,
                "subject_token": end_user_token,
                "subject_token_type": _ACCESS_TOKEN_TYPE,
                "resource": _CONNECTIONS_RESOURCE,
            },
            authenticated=False,
            # A repeat only trades again, for another token as good.
            idempotent=True,
            from_root=True,
        )
        token = str(traded["access_token"])
        if len(self._traded) >= _MAX_TRADED:
            for stale in [k for k, (_, until) in self._traded.items() if until <= now]:
                del self._traded[stale]
            while len(self._traded) >= _MAX_TRADED:
                del self._traded[next(iter(self._traded))]
        self._traded[key] = (
            token,
            now + max(float(traded.get("expires_in", 0)) - _EXPIRY_MARGIN, 0.0),
        )
        return token

    async def _end_user_headers(
        self,
        app_id: uuid.UUID | str,
        end_user: str | None,
        end_user_token: str | None,
    ) -> dict[str, str] | None:
        """Build the headers naming whose connection to act on.

        Args:
            app_id: The app.
            end_user: The user, or None.
            end_user_token: The access token of the user's sign-in to the app, or
                None.

        Returns:
            The headers, or None to send none: the headers must be absent rather
            than empty, since the API reads absent ones as the app's own connection.
        """
        headers: dict[str, str] = {}
        if end_user is not None:
            headers[_END_USER_HEADER] = end_user
        if end_user_token is not None:
            headers[_END_USER_TOKEN_HEADER] = await self._trade(app_id, end_user_token)
        return headers or None

    def _path(self, app_id: uuid.UUID | str, provider: str, suffix: str = "") -> str:
        """Build the path of one provider's connection endpoint.

        Args:
            app_id: The app.
            provider: The provider.
            suffix: The rest of the path, e.g. ``"/credential"``.

        Returns:
            The path.
        """
        return (
            f"apps/{path_segment(app_id)}/connections/{path_segment(provider)}{suffix}"
        )

    async def providers(self) -> builtins.list[ConnectionProvider]:
        """List the third-party services apps can connect to.

        Returns:
            The providers.
        """
        return await self._client._request(
            "GET", "connections/providers", builtins.list[ConnectionProvider]
        )

    async def list(self, app_id: uuid.UUID | str) -> builtins.list[ConnectionStatus]:
        """List the providers an app itself is connected to.

        Args:
            app_id: The app.

        Returns:
            One status per provider the app has ever connected.
        """
        return await self._client._request(
            "GET",
            f"apps/{path_segment(app_id)}/connections",
            builtins.list[ConnectionStatus],
        )

    async def status(
        self,
        app_id: uuid.UUID | str,
        provider: str,
        *,
        end_user: str | None = None,
        end_user_token: str | None = None,
    ) -> ConnectionStatus:
        """Get whether an app, or one of its users, is connected to a provider.

        Args:
            app_id: The app.
            provider: The provider, from ``providers``.
            end_user: The user whose connection to read. Defaults to the app's own.
            end_user_token: The access token of the user's sign-in to the app, from
                ``rxe.AuthPlugin``, proving the user is signed in now. The user it
                proves is the one acted for, and ``end_user`` may be left out.

        Returns:
            The status.
        """
        return await self._client._request(
            "GET",
            self._path(app_id, provider, "/status"),
            ConnectionStatus,
            extra_headers=await self._end_user_headers(
                app_id, end_user, end_user_token
            ),
        )

    async def credential(
        self,
        app_id: uuid.UUID | str,
        provider: str,
        *,
        end_user: str | None = None,
        end_user_token: str | None = None,
    ) -> Credential:
        """Get a live credential to call a provider with.

        Read it for each call rather than storing it: it is refreshed as it is
        handed out, so a stored copy outlives what the provider accepts.

        Args:
            app_id: The app.
            provider: The provider.
            end_user: The user whose connection to use. Defaults to the app's own.
            end_user_token: The access token of the user's sign-in to the app, from
                ``rxe.AuthPlugin``, proving the user is signed in now. The user it
                proves is the one acted for, and ``end_user`` may be left out.

        Returns:
            The credential.
        """
        return await self._client._request(
            "GET",
            self._path(app_id, provider, "/credential"),
            Credential,
            extra_headers=await self._end_user_headers(
                app_id, end_user, end_user_token
            ),
        )

    async def connect_link(
        self,
        app_id: uuid.UUID | str,
        provider: str,
        *,
        end_user: str | None = None,
        end_user_token: str | None = None,
        return_to: str | None = None,
        scopes: builtins.list[str] | None = None,
    ) -> ConnectLink:
        """Start connecting a provider, and get the page to send someone to.

        Args:
            app_id: The app.
            provider: The provider.
            end_user: The user connecting their own account. Defaults to connecting
                the app's own.
            end_user_token: The access token of the user's sign-in to the app, from
                ``rxe.AuthPlugin``, proving the user is signed in now. The user it
                proves is the one connecting, and ``end_user`` may be left out.
            return_to: Where to send the browser once the provider is connected.
            scopes: The OAuth scopes the feature needs, e.g.
                ``["crm.objects.deals.write"]``; the narrowest permission level
                covering them is asked for. Defaults to the provider's default level.

        Returns:
            The link, which expires.
        """
        body: dict[str, Any] = {"return_to": return_to}
        # Left out rather than sent as null, so the request is unchanged without it.
        if scopes is not None:
            body["scopes"] = scopes
        # Two routes, one for the app's own connection and one for a user's.
        own = end_user is None and end_user_token is None
        suffix = "/authorize" if own else "/session"
        return await self._client._request(
            "POST",
            self._path(app_id, provider, suffix),
            ConnectLink,
            json=body,
            extra_headers=await self._end_user_headers(
                app_id, end_user, end_user_token
            ),
        )

    async def disconnect(
        self,
        app_id: uuid.UUID | str,
        provider: str,
        *,
        end_user: str | None = None,
        end_user_token: str | None = None,
    ) -> None:
        """Forget a connection, and end it at the provider.

        Args:
            app_id: The app.
            provider: The provider.
            end_user: The user whose connection to end. Defaults to the app's own.
            end_user_token: The access token of the user's sign-in to the app, from
                ``rxe.AuthPlugin``, proving the user is signed in now. The user it
                proves is the one acted for, and ``end_user`` may be left out.
        """
        if end_user is None and end_user_token is None:
            await self._client._request("DELETE", self._path(app_id, provider), None)
            return
        await self._client._request(
            "POST",
            self._path(app_id, provider, "/disconnect"),
            None,
            extra_headers=await self._end_user_headers(
                app_id, end_user, end_user_token
            ),
        )
