"""Sign in with a Databricks workspace account.

The signed-in user's access token calls Databricks as that user, so an app
reads only what its user may read::

    reflex_auth.AuthPlugin(
        auth=True,
        auth_providers=["reflex_auth.oidc.databricks.DatabricksAuthState"],
    )

    token = await DatabricksAuthState.current_access_token()

Configured by ``DATABRICKS_HOST`` (the workspace) and
``DATABRICKS_OAUTH_CLIENT_ID`` / ``DATABRICKS_OAUTH_CLIENT_SECRET`` (an account
OAuth app connection that lists the app's ``/callback`` as a redirect URL; the
secret is empty for a public client). Not ``DATABRICKS_CLIENT_ID``: that is a
service principal's, and the Databricks SDK signs in as it when it is set.
"""

import reflex as rx
from reflex_auth.oidc._vendor import env_host
from reflex_auth.oidc.state import OIDCAuthState
from reflex_auth.oidc.types import OIDCUserInfo


class DatabricksAuthState(OIDCAuthState, rx.State):
    """OIDC provider for a Databricks workspace."""

    __provider__ = "databricks"
    _requested_scopes: str = "all-apis offline_access openid email profile"

    class UserInfo(OIDCUserInfo, total=False):
        """Claims a Databricks workspace returns."""

        name: str
        email: str
        preferred_username: str

    @classmethod
    def _env_keys(cls, key: str) -> tuple[str, str]:
        """Name the environment variables that configure ``key``.

        Args:
            key: The configuration key.

        Returns:
            The Databricks variable for the key, twice: this provider has no
            shared ``OIDC_*`` fallback.
        """
        # No OIDC_* fallback: those belong to a separate sign-in provider.
        own = f"DATABRICKS_OAUTH_{key.upper()}"
        return own, own

    async def _issuer_uri(self) -> str:
        """Resolve the issuer URI, by default the workspace's OIDC endpoint.

        Returns:
            The issuer URI.

        Raises:
            RuntimeError: If neither an issuer nor ``DATABRICKS_HOST`` is configured.
        """
        if issuer := await self._get_config_value("issuer_uri"):
            return issuer
        if not (host := env_host("DATABRICKS_HOST")):
            msg = "DATABRICKS_HOST is not configured"
            raise RuntimeError(msg)
        return f"https://{host}/oidc"
