---
title: Browser Sessions
---

# Browser Sessions

Reflex binds each tab's state to a signed browser session. Two values identify
a tab:

- The **session cookie** is an HTTP-only cookie that the backend signs. Page
  scripts cannot read it.
- The **client token** (`client_token`) identifies one tab of that session. It
  alone does not give access to the tab's state.

A session establishes ownership of state, not a user identity or login.
Application authentication and authorization still belong in your app or
AuthPlugin.

## Modes

```md alert warning
# Keep `enforce` in production.

Only `enforce` stops a client that knows a client token from reading and
changing that tab's state. `warn` and `off` turn that protection off. Use one
only to keep a broken deployment running while you fix the code that fails
under `enforce`, then remove it.
```

Set the mode with `REFLEX_SESSION_TOKEN_MODE` in the environment of every
backend worker and replica.

| Mode | Behavior |
| --- | --- |
| `enforce` (default) | Requires session ownership for event contexts and uploads. A socket presenting a client token that its session does not own receives a new client token and fresh state. |
| `warn` | Escape hatch. Issues sessions, but allows state access that the session does not own and logs a warning that names the call site. A tab keeps a client token that its session does not own. |
| `off` | Escape hatch. Disables ownership checks. Fresh tabs receive a client token; existing legacy tokens remain usable. |

## Settings

| Setting | Default | What it controls |
| --- | --- | --- |
| `REFLEX_SECRET_KEY` (environment) | A temporary key for each `reflex run` | The keys that sign session cookies. See [Signing keys](#signing-keys). |
| `REFLEX_SESSION_TOKEN_MODE` (environment) | `enforce` | Whether state access needs session ownership. See [Modes](#modes). |
| `session_token_ttl` | Seven days | The lifetime of one session cookie. Renewal issues a new one. |
| `session_token_max_age` | Seven days | The maximum age of a session, counted from its first issue. Renewal cannot extend a session past it. |
| `session_token_refresh_interval` | Half of `session_token_ttl` | The cookie age at which the browser renews it. |

The `session_token_*` settings are `rx.Config` options, in seconds.

With both defaults, a session lasts seven days. Set `session_token_ttl` below
`session_token_max_age` to end an idle session sooner, while an active session
renews up to the maximum age.

At the maximum age the session ends. The next renewal gets a new session from
`POST /_reflex/session`, and under `enforce` the tab gets a new client token
and fresh state. Until that renewal, under `enforce`, uploads from that tab
return 403, and the page shows "Your session has expired. Reload the page and
try again." (development shows the status and the reason). `warn` and `off`
accept those uploads.

## Upgrading

Before you deploy the upgrade, do these two steps:

- Set `REFLEX_SECRET_KEY` on every backend (see [Signing keys](#signing-keys)).
  Without it, each `reflex run` generates its own key. Under `enforce`, every
  restart then resets the state of all tabs, and replicas reject the sessions
  of the other replicas.
- Route `/_reflex/session` to the backend in your reverse proxy, as you route
  `/_event` and `/_upload`. If the proxy does not forward it, the browser does
  not store the session cookie. Under `enforce`, each reload then starts with
  fresh state, and uploads return 403.

Under `enforce`, an app that upgrades can see these changes:

- A tab that was open during the upgrade holds a legacy token. Legacy tokens
  are not bound to a session on first use: doing so would let anyone who
  learned an old token claim its state. The tab therefore gets a new client
  token and its state resets once.
- Server code that reaches the state of another client, such as a broadcast
  from an event handler or a webhook route that calls `app.modify_state`,
  raises `SessionAuthorizationError`. Pass `session_token=SessionToken.SYSTEM`
  (see [Server-side state access](#server-side-state-access)). The same
  applies to `app.modify_state` with the token of an `rx.SharedState`: a shared
  token belongs to no browser session.
- A browser that does not store the session cookie gets fresh state on each
  new connection (see [Origins, cookies, and embedding](#origins-cookies-and-embedding)).
- A client that is not a browser must use the client token that the backend
  sends, not one that it made (see [Clients that are not browsers](#clients-that-are-not-browsers)).
- A cached old frontend cannot persist a session cookie, so it loses state on
  reconnect until the page reloads.

Test the upgrade under `enforce` and fix your server code and clients before
you deploy: pass `SessionToken.SYSTEM` from trusted server code, let
integration clients use the client token that the backend sends, and update
reflex-enterprise. If a deployment breaks on code that you cannot fix at once,
`warn` keeps it running and logs a warning that names the call site. It is an
escape hatch, not a migration step: until you return to `enforce`, a client
that knows a client token can use that tab's state.

## Signing keys

```md alert warning
# Set one `REFLEX_SECRET_KEY` on every backend.

Give every replica and every new deployment the same key. A server with a
different key rejects the sessions that the other servers issued.
```

Set `REFLEX_SECRET_KEY` to a random value of at least 32 bytes. Store it in
your deployment's secret manager or environment. Never put it in
`rxconfig.py`. If you load it from a local `.env` file, add that file to
`.gitignore`. To generate a key:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Without `REFLEX_SECRET_KEY`, `reflex run` generates a temporary key at startup
and shares it with its backend workers. The key is not saved, so all sessions
reset when `reflex run` restarts. Reflex logs a warning when it generates a key.

The signed audience binds each session cookie to `app_name`, so one app cannot
accept another app's session even when they share a signing key.

### Changing the key

```md alert warning
# Keep the old key when you add a new one.

If you replace the old key with the new key, every session resets at once.
```

1. Put the new key first and keep the old key after it, separated by a comma:
   `REFLEX_SECRET_KEY=<new key>,<old key>`. Restart or redeploy every backend,
   because a running backend reads the keys once. New cookies use the first key.
   Cookies signed with the old key stay valid.
2. Wait at least the maximum session age (`session_token_max_age`, seven days by
   default). Active sessions move to the new key when their cookie refreshes.
   Client tokens stay bound to their session.
3. Remove the old key: `REFLEX_SECRET_KEY=<new key>`.

If the old key leaked, do not keep it. Set only the new key. Anyone who has the
old key can sign valid cookies, so it must stop working at once, even though
all sessions reset. There is no per-session revocation mechanism in this
release.

## Origins, cookies, and embedding

Secure session cookies use `Secure; HttpOnly; SameSite=None; Partitioned; Path=/`,
no Domain, and an app-specific `__Host-` name. Non-loopback HTTP development
uses an insecure cookie without the `__Host-` prefix. Set `api_url` to the
public backend URL, including when TLS terminates at a reverse proxy. Cookies
are not scoped by port, so applications sharing a host must have distinct
`app_name` values.

The backend exchanges an exchange credential for a session cookie only for a
page whose Origin it trusts. Reflex trusts `deploy_url`, `api_url`, explicit `cors_allowed_origins`, the
development loopback frontend origins, and a page on the host that the request
reached when it uses the same scheme. Development accepts any port of that
host (for example a development server opened through a LAN address);
production accepts only the origin of the request itself.
`cors_allowed_origins=["*"]` does **not** authorize the exchange. Configure
`deploy_url` for the frontend and list any EmbedPlugin host origins
explicitly. This prevents another origin from installing a session it already
knows. A valid existing cookie always takes precedence over an exchange
credential.

Partitioned cookies allow cross-site iframes and separate frontend/backend
sites in browsers that support them. The session belongs to the top-level
site's partition. Browsers that block third-party cookies without supporting
partitioned cookies cannot persist sessions in those contexts. Plain HTTP on
a non-loopback development host uses a warning and an insecure `SameSite=Lax`
cookie; use HTTPS for embedding and production.

A browser stores a `Secure` cookie only from HTTPS or a loopback host. A
production app served over plain HTTP on another host, or a development server
opened through a LAN address while `api_url` is a loopback URL, therefore has
no persistent session. The default `enforce` mode gives the tab a new client
token and fresh state on each new connection, so use HTTPS, or set `api_url`
to the address that the browser uses.

All ports of the backend host share the cookie, because cookies are not scoped
by port. A page on another port of that host can therefore open a socket in
the same session and get its own client token, but only when the backend
accepts its WebSocket origin. Production accepts the `deploy_url` origin by
default; development and an explicit `cors_allowed_origins` can accept more.
Such a page cannot read the state of another tab without that tab's client
token. Do not treat the session alone as proof of who the user is.

Cookie headers remain readable on the server through `self.router.headers`.
They are omitted from frontend router data, and the session cookie itself is
stripped before request headers reach app code. Use `rx.Cookie` for cookies
that intentionally need to be readable in browser JavaScript.

## Server-side state access

`EventContext.session_token` contains a validated `SessionToken` with a
non-secret `id`, `issued_at`, `expires_at`, and `authorizes(client_token)`.
It does not imply that the client is logged in.

`app.modify_state`, event enqueueing, and chained events inherit the ambient
session. HTTP and custom WebSocket routes receive the requesting session, and
framework WebSocket events receive the socket's session. Explicit
`session_token=None` means anonymous access. A handler cannot modify another
session's state under `enforce`. The same check applies when a handler links
an `rx.SharedState` to a client token: only the session that owns that token
can make the link.

Lifespan work starts with `SessionToken.SYSTEM`. For intentional trusted
server-side fan-out, pass it explicitly:

```python
from reflex_base.session import SessionToken

async with app.modify_state(
    rx.BaseStateToken(ident=client_token, cls=MyState),
    session_token=SessionToken.SYSTEM,
) as root_state:
    state = await root_state.get_state(MyState)
    state.message = "Server maintenance starts soon"
```

Do not use `SYSTEM` to bypass checks on client-supplied tokens in HTTP routes.
The low-level state-manager APIs remain trusted internals; framework network
entry points perform their checks before loading state. Custom endpoints that
call state-manager APIs directly must provide their own authorization.
Apply rate limiting to `/_reflex/session` through your existing reverse proxy
or `api_transformer` middleware; do not trust arbitrary forwarded-IP headers.

## Clients that are not browsers

A client that is not a browser creates a session with a JSON POST to
`/_reflex/session` with no body fields. The response has `token_type`,
`expires_in`, `refresh_in`, and `client_token`, and sets the session cookie.
Send that cookie and client token on later requests. Pass an existing
`Reflex-Client-Token` header to keep a client token that the session owns.
The endpoint honors `backend_path`. Reflex-enterprise's bearer issuer at
`/_reflex/auth/token` is unchanged.

## How browser sessions work

The WebSocket connects first. If it has no valid session cookie, the backend
issues a session, a client token, and an exchange credential over the socket.
Hydration and `on_load` can run while the frontend exchanges that credential
for the session cookie at `POST /_reflex/session` in the background. Uploads
wait for this exchange to finish and remain cancellable while waiting.
Disconnecting cancels the pending exchange. The exchange credential is never
stored in localStorage or sessionStorage.

The exchange credential is a short-lived bearer credential. It is valid for up
to one minute and only at `POST /_reflex/session`. The backend does not accept
it as a cookie value, and it does not accept a cookie value for exchange.

A socket that connected with a valid session cookie never receives an exchange
credential; it renews the cookie over HTTP, so page scripts never see a value
that is in the cookie. Only a socket that connected without a valid cookie
receives an exchange credential.

A browser timer renews the cookie at `session_token_refresh_interval`, and a
tab that becomes visible after that age renews at once, so a suspended timer
does not end a session while the socket survives. Only `POST /_reflex/session`
renews the cookie, and its response is `no-store`, so a shared cache never
stores it. Renewal keeps the session ID and the client tokens bound to it. If
the cookie expired in the meantime, the endpoint issues a new session. A socket
keeps its validated session for its connected lifetime; cookie expiry is
checked on later HTTP requests and reconnections.

When an exchange fails:

- A `403` means the backend does not trust the origin of the page (see
  [Origins, cookies, and embedding](#origins-cookies-and-embedding)). The
  frontend logs the origin to the browser console once, does not retry, and
  releases waiting uploads. The app keeps working over the WebSocket, but the
  browser has no session cookie, so `enforce` resets the state of that tab on
  each new connection.
- Other failures retry with backoff while ordinary WebSocket events continue;
  waiting HTTP requests resume when the cookie is ready. If the exchange keeps
  failing, for example because a reverse proxy does not forward
  `/_reflex/session`, the frontend stops holding uploads after three attempts
  and keeps retrying. Under `enforce` those uploads return 403 until the
  exchange works.

Fresh browser tabs coordinate the first session cookie with Web Locks.
Browsers without Web Locks cannot guarantee that simultaneous first
connections share one session; if a competing cookie wins, the affected tab
reconnects with the server's replacement client token. Waiting HTTP requests
remain queued until that replacement connection is accepted. Browser storage
keys are scoped to the backend URL.
