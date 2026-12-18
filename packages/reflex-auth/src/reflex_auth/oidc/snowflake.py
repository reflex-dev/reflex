"""Sign in with a Snowflake account.

The signed-in user's access token queries Snowflake as that user, under their
default role, so an app reads only what its user may read::

    reflex_auth.AuthPlugin(
        auth=True,
        auth_providers=["reflex_auth.oidc.snowflake.SnowflakeAuthState"],
    )

    token = await SnowflakeAuthState.current_access_token()

Configured by ``SNOWFLAKE_HOST`` (``<account>.snowflakecomputing.com``) and
``SNOWFLAKE_OAUTH_CLIENT_ID`` / ``SNOWFLAKE_OAUTH_CLIENT_SECRET`` (a custom
OAuth security integration whose ``OAUTH_REDIRECT_URI`` is the app's
``/callback``). Not ``SNOWFLAKE_CLIENT_ID``: that names a client-credentials
service account elsewhere.

Snowflake OAuth is not OpenID Connect: no discovery document, no ID token, no
userinfo endpoint. The endpoints are fixed under ``/oauth``, and the identity is
the user and role the token runs as, asked of the SQL API. Request a role other
than the user's default with ``AuthPlugin(extra_scopes=["session:role:<ROLE>"])``.

With no signed ID token to prove a session, the access token is the only
credential, and Snowflake accepts any token issued to any OAuth client in the
account. So the server signs each token it gets from Snowflake, with its
expiry, using ``REFLEX_SECRET_KEY`` (``reflex_auth.oidc.token_signing``),
and a token counts as valid only while that signature verifies and the signed
expiry has not passed: one handed in through the cookie jar or the popup
handoff is refused unless this server got it from Snowflake itself.

The user's ``sub`` is ``<USER>@<ORG>-<ACCOUNT>``. Snowflake exposes no
immutable user id to a session, so it is the login name, qualified by the
account so another account's user of the same name is someone else. A renamed
user gets a new ``sub``, and a new user given a dropped user's name gets the old
one: deactivate app data keyed on ``sub`` when dropping users.
"""

import json
import time
from typing import ClassVar

import reflex as rx
from reflex_auth.oidc._vendor import env_host
from reflex_auth.oidc.state import (
    MissingAccessTokenError,
    OIDCAuthState,
    UserinfoFetchError,
)
from reflex_auth.oidc.types import OIDCUserInfo, is_ok

_ENDPOINTS = {
    "authorization_endpoint": "authorize",
    "token_endpoint": "token-request",
}

# The org-qualified account name is Snowflake's preferred account identifier;
# an account outside an organization falls back to its locator.
_WHOAMI = (
    "SELECT CURRENT_USER(), CURRENT_ROLE(), "
    "COALESCE(CURRENT_ORGANIZATION_NAME() || '-' || CURRENT_ACCOUNT_NAME(), "
    "CURRENT_ACCOUNT())"
)


class SnowflakeAuthState(OIDCAuthState, rx.State):
    """OAuth provider for a Snowflake account."""

    __provider__ = "snowflake"
    _issues_id_token = False
    # Seconds Snowflake may spend on the identity query, which runs inside the
    # sign-in event and the userinfo lookup and so holds the user's state lock.
    # CURRENT_USER() needs no warehouse, so it answers well within this.
    _identity_query_timeout: ClassVar[int] = 10
    # Snowflake rejects the OIDC scopes; refresh_token asks for a refresh token.
    _requested_scopes: str = "refresh_token"

    class UserInfo(OIDCUserInfo, total=False):
        """The identity a Snowflake token runs as."""

        name: str
        preferred_username: str
        role: str
        account: str

    @classmethod
    def _env_keys(cls, key: str) -> tuple[str, str]:
        """Name the environment variables that configure ``key``.

        Args:
            key: The configuration key.

        Returns:
            The Snowflake variable for the key, twice: this provider has no
            shared ``OIDC_*`` fallback.
        """
        # No OIDC_* fallback: those belong to a separate sign-in provider.
        own = f"SNOWFLAKE_OAUTH_{key.upper()}"
        return own, own

    @staticmethod
    def _account_host() -> str:
        """Resolve the Snowflake account's host name.

        Returns:
            ``SNOWFLAKE_HOST``, or the host built from ``SNOWFLAKE_ACCOUNT``.

        Raises:
            ValueError: If ``SNOWFLAKE_ACCOUNT`` is not an account identifier.
            RuntimeError: If neither variable is configured.
        """
        if host := env_host("SNOWFLAKE_HOST"):
            return host
        if account := env_host("SNOWFLAKE_ACCOUNT"):
            if ":" in account:
                msg = (
                    f"SNOWFLAKE_ACCOUNT must be an account identifier; got {account!r}"
                )
                raise ValueError(msg)
            return f"{account}.snowflakecomputing.com"
        msg = "SNOWFLAKE_HOST is not configured"
        raise RuntimeError(msg)

    async def _issuer_uri(self) -> str:
        """Resolve the issuer URI, by default the account's OAuth endpoint.

        Returns:
            The issuer URI, without a trailing slash.
        """
        if issuer := await self._get_config_value("issuer_uri"):
            return issuer.rstrip("/")
        return f"https://{self._account_host()}/oauth"

    async def _issuer_endpoint(self, service: str) -> str:
        """Build the URL of one of the issuer's OAuth endpoints.

        Args:
            service: The endpoint's name in the OIDC metadata.

        Returns:
            The endpoint URL, or an empty string if Snowflake has no such endpoint.
        """
        if (suffix := _ENDPOINTS.get(service)) is None:
            return ""
        return f"{await self._issuer_uri()}/{suffix}"

    async def _validate_tokens(self) -> bool:
        """Whether the access token is one this server signed and has not expired.

        Returns:
            True if the token is still valid.
        """
        # Only a token this server signed, by the expiry Snowflake reported.
        expiry = self._issued_access_token_expiry()
        return expiry is not None and expiry > time.time()

    async def _fetch_userinfo(self) -> OIDCUserInfo:
        """Ask Snowflake who the access token belongs to.

        Returns:
            The user's claims, built from the current user, role and account.

        Raises:
            MissingAccessTokenError: If there is no access token.
            UserinfoFetchError: If the identity query fails or returns no user.
        """
        if not (access_token := await self._access_token):
            msg = "No access token available to fetch userinfo"
            raise MissingAccessTokenError(msg)
        async with self._http_client().post(
            f"https://{self._account_host()}/api/v2/statements",
            headers={
                "Authorization": f"Bearer {access_token}",
                "X-Snowflake-Authorization-Token-Type": "OAUTH",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            data=json.dumps({
                "statement": _WHOAMI,
                "timeout": self._identity_query_timeout,
            }),
        ) as resp:
            if not is_ok(resp):
                msg = (
                    f"Snowflake identity query failed with status {resp.status}: "
                    f"{await resp.text()}"
                )
                raise UserinfoFetchError(
                    msg,
                    status=resp.status,
                )
            body = await resp.json()
        try:
            username, role, account = body["data"][0]
        except (KeyError, IndexError, TypeError, ValueError) as err:
            msg = f"Snowflake identity query returned no row: {body!r}"
            raise UserinfoFetchError(
                msg,
                status=resp.status,
            ) from err
        if not username or not account:
            msg = f"Snowflake identity query returned no user or account: {body!r}"
            raise UserinfoFetchError(
                msg,
                status=resp.status,
            )
        return {  # pyright: ignore[reportReturnType]
            "sub": f"{username}@{account}",
            "name": username,
            "preferred_username": username,
            "role": role,
            "account": account,
        }
