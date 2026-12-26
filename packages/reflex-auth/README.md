# reflex-auth

Secure-by-default OpenID Connect authentication for Reflex apps.

Add `AuthPlugin` to the config and build the app with `reflex_auth.App`:

```python
# rxconfig.py
import reflex as rx
import reflex_auth

config = rx.Config(
    app_name="my_app",
    plugins=[reflex_auth.AuthPlugin()],
)
```

```python
# my_app/my_app.py
import reflex as rx
import reflex_auth
from reflex_auth import AuthUserState


class State(rx.State):
    notes: list[str] = []  # only sent to signed-in users

    @reflex_auth.var(auth=False, initial_value="")
    def banner(self) -> str:
        return "Welcome"


@rx.page(route="/")
def index() -> rx.Component:
    return rx.vstack(rx.text(State.banner), rx.text(AuthUserState.name))


app = reflex_auth.App()
```

Point the default provider at your identity provider:

```bash
export OIDC_ISSUER_URI=https://idp.example.com
export OIDC_CLIENT_ID=...
export OIDC_CLIENT_SECRET=...
```

Register `<your app>/callback` as the redirect URI with the identity provider.

With the plugin configured:

- Every page redirects an anonymous visitor to `/login` and returns them to the
  page they asked for once they sign in.
- Every state field and computed var is withheld from anonymous clients, and
  every event handler rejects them.
- `/login`, `/logout`, `/callback` and `/forbidden` are added to the app.

Opt a surface out, or put a check on it, with `auth=`:

| Surface | How |
| --- | --- |
| Page | `app.add_page(..., auth=False)` or `@reflex_auth.page(auth=False)` |
| Field | `name: str = reflex_auth.field("", auth=False)` |
| Computed var | `@reflex_auth.var(auth=False)` |
| Event handler | `@reflex_auth.event(auth=False)` |

`auth=` on a field, var or event handler also takes a check, which runs after
the user is authenticated:

```python
def admins_only(ctx: reflex_auth.AuthContext) -> bool:
    return "admins" in (ctx.auth_user_state.userinfo or {}).get("groups", [])


class AdminState(rx.State):
    @reflex_auth.event(auth=admins_only)
    def delete_everything(self): ...
```

`AuthPlugin(auth=admins_only)` applies a check to everything that does not set
its own.

Set `REFLEX_SECRET_KEY` (a random value of at least 32 bytes, the same on every backend
process) wherever users sign in. The server signs each access token it obtains with it, and
accepts only those: Snowflake, whose sign-in has no ID token, depends on that check, and
`current_access_token()` returns only signed tokens. Without a shared key, it returns nothing
after a restart until the browser has refreshed the token, and workers with different keys do
not accept each other's tokens. To rotate, list the new key first
(`REFLEX_SECRET_KEY=new,old`) and drop the old one once the longest token lifetime has passed.

## Custom sign-in pages

Replace any of the four pages with a builder of your own. Decorate it with
`reflex_auth.auth_page` to set the page's title, description, image, meta tags
or `on_load`, as `rx.page` does for other pages:

```python
# my_app/my_app.py
@reflex_auth.auth_page(title="Sign in to Acme", description="Acme SSO")
def login(**context) -> rx.Component:
    return rx.center(reflex_auth.default_login_page(**context))
```

```python
# rxconfig.py
config = rx.Config(
    app_name="my_app",
    plugins=[reflex_auth.AuthPlugin(login_page="my_app.my_app.login")],
)
```

`logout_page`, `callback_page` and `forbidden_page` work the same way. An
`on_load` given to `auth_page` runs after the plugin's own. On the login and
callback pages, which load before the visitor has signed in, a state handler
there must be public (`@reflex_auth.event(auth=False)`).

## Providers

`AuthPlugin(auth_providers=[...])` takes provider classes or
`"module.ClassName"` import paths. Use import paths in `rxconfig.py`: a provider
module reads the config when it is imported. The default is
`reflex_auth.GenericOIDCAuthState`, which works with any OpenID Connect
provider.

To add a provider, subclass `reflex_auth.OIDCAuthState` and set `__provider__`.
It reads `<PROVIDER>_ISSUER_URI`, `<PROVIDER>_CLIENT_ID` and
`<PROVIDER>_CLIENT_SECRET`, and falls back to the `OIDC_*` variables:

```python
class OktaAuthState(reflex_auth.OIDCAuthState, rx.State):
    __provider__ = "okta"  # reads OKTA_ISSUER_URI, OKTA_CLIENT_ID, ...
```

Two vendor providers are included:

| Provider | Configured by |
| --- | --- |
| `reflex_auth.oidc.databricks.DatabricksAuthState` | `DATABRICKS_HOST`, `DATABRICKS_OAUTH_CLIENT_ID`, `DATABRICKS_OAUTH_CLIENT_SECRET` |
| `reflex_auth.oidc.snowflake.SnowflakeAuthState` | `SNOWFLAKE_HOST`, `SNOWFLAKE_OAUTH_CLIENT_ID`, `SNOWFLAKE_OAUTH_CLIENT_SECRET` |

## Testing without an identity provider

Set `REFLEX_MOCK_AUTH_SECRET` and sign the browser in with a
`reflex_auth.MOCK_AUTH_COOKIE` cookie minted by `reflex_auth.sign_mock_identity`.
An app refuses to start in prod mode while the secret is set.
