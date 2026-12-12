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
Authentication and authorization still belong in your app or AuthPlugin.

## Modes

```md alert warning
# Keep `enforce` in production.

Only `enforce` stops a client that knows a client token from reading and
changing that tab's state. `warn` and `off` turn that protection off. Use one
only to keep a broken deployment running while you fix the code that fails
under `enforce`, then remove it.
```

| Mode | Behavior |
| --- | --- |
| `enforce` (default) | State access and uploads need the session that owns the client token. A tab that presents a client token its session does not own gets a new one and fresh state. |
| `warn` | Escape hatch. Allows state access that the session does not own and logs a warning that names the call site. |
| `off` | Escape hatch. Disables ownership checks. |

## Settings

| Setting | Default | What it controls |
| --- | --- | --- |
| `REFLEX_SECRET_KEY` (environment) | A temporary key for each `reflex run` | The keys that sign session cookies. See [Signing keys](#signing-keys). |
| `REFLEX_SESSION_TOKEN_MODE` (environment) | `enforce` | See [Modes](#modes). Set it on every backend worker and replica. |
| `session_token_ttl` | Seven days | How long one session cookie is valid. The browser renews it while the tab is open. |
| `session_token_max_age` | Seven days | The maximum age of a session. Renewal cannot extend a session past it. |
| `session_token_refresh_interval` | Half of `session_token_ttl` | When the browser renews the cookie. |

The `session_token_*` settings are `rx.Config` options, in seconds. Set
`session_token_ttl` below `session_token_max_age` to end idle sessions sooner
while active ones last up to the maximum age.

Under `enforce`, a session that reaches its maximum age ends: at the next
renewal the tab gets a new session, a new client token, and fresh state.
Uploads before that renewal return 403, and the page shows "Your session has
expired. Reload the page and try again."

## Upgrading

Before you deploy the upgrade:

- Set `REFLEX_SECRET_KEY` on every backend (see [Signing keys](#signing-keys)).
  Without it, every restart resets the state of all tabs, and replicas reject
  each other's sessions.
- Route every path under `/_reflex/` to the backend in your reverse proxy, as
  you route `/_event`, `/_event/*` and `/_upload`. Without `/_reflex/session`,
  the browser never stores the session cookie, so the tab starts with fresh
  state on every reload and every time its connection to the backend
  reconnects. The prefix also covers the routes reflex-enterprise serves there, such as
  `/_reflex/cookies/sync` and `/_reflex/mcp`, and the backend routes that later
  releases add under it.
- In development behind a forwarder that serves each port on its own hostname,
  such as Gitpod, VS Code dev tunnels, Coder, or one ngrok tunnel per port, set
  `deploy_url` to the frontend's forwarded URL, the one in the browser's
  address bar. The development backend trusts a page on any port of its own
  host, but not on another hostname. Without `deploy_url`, the session exchange
  returns 403, so the tab loses its state on every reload and reconnect, and
  uploads return 403. Such a forwarder also needs `api_url` set to the
  backend's forwarded URL, and the forwarded frontend hostname in
  `vite_allowed_hosts`, or the development server answers
  `403 Blocked request. This host is not allowed.`

After the upgrade:

- Tabs that were open during the upgrade get a new client token and lose their
  state once.
- Server code that changes the state of another client, such as a broadcast
  or a webhook that calls `app.modify_state`, raises
  `SessionAuthorizationError`. Pass `session_token=SessionToken.SYSTEM` (see
  [Server-side state access](#server-side-state-access)). This includes
  `app.modify_state` with the token of an `rx.SharedState`, and code that
  runs in a plain thread or an executor.
- A client that is not a browser must use the client token that the backend
  sends (see [Clients that are not browsers](#clients-that-are-not-browsers)).

Test the upgrade under `enforce` and fix your code before you deploy. If a
deployment breaks on code that you cannot fix at once, `warn` keeps it running
and logs each call site that needs a fix. Return to `enforce` as soon as you
can.

[Upgrading to Reflex 0.12](/docs/changelog/upgrading/upgrading-to-0-12/) covers
the 0.12 changes most likely to need a fix, these steps among them.

## Signing keys

```md alert warning
# Set one `REFLEX_SECRET_KEY` on every backend.

Give every replica and every deployment the same key. A server with a
different key rejects the sessions that the other servers issued.
```

Set `REFLEX_SECRET_KEY` to a random value of at least 32 bytes. Store it in
your deployment's secret manager or environment. Never put it in
`rxconfig.py`, and keep any `.env` file that holds it out of version control.
To generate a key:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Without `REFLEX_SECRET_KEY`, `reflex run` generates a temporary key and logs a
warning. All sessions reset when `reflex run` restarts. A backend started
another way, such as by an ASGI server with several workers, generates a key
in each worker, and the workers reject each other's sessions.

### Changing the key

```md alert warning
# Keep the old key when you add a new one.

If you replace the old key with the new key, every session resets at once.
```

A backend signs cookies with the first key in `REFLEX_SECRET_KEY` and accepts
cookies signed with any of its keys. While backends restart one at a time,
every backend must accept the key that the others sign with. So change the key
in three steps, and finish each step on every backend before you start the
next:

1. Add the new key after the old key, separated by a comma:
   `REFLEX_SECRET_KEY=<old key>,<new key>`. Restart every backend. They still
   sign with the old key, and now accept the new one.
2. Put the new key first: `REFLEX_SECRET_KEY=<new key>,<old key>`. Restart
   every backend. Active sessions move to the new key as their cookies renew.
3. Wait at least `session_token_max_age` after step 2. Then remove the old
   key: `REFLEX_SECRET_KEY=<new key>`, and restart every backend. If you use
   the reflex-enterprise Event Handler API or MCP, wait for the longer
   lifetimes that [Signing key](/docs/enterprise/mcp/deployment/#signing-key)
   lists.

If all your backends restart at the same time, as a single server does, you
can skip step 1.

If the old key leaked, set only the new key at once. Every session resets, and
cookies signed with the leaked key stop working. Backends reject each other's
sessions until all of them run the new key, so restart them all at once
instead of one at a time.

## Origins, cookies, and embedding

- A single-port deployment behind a TLS-terminating proxy that keeps the
  `Host` header needs no `api_url`: the backend trusts an `https` page on the
  host that a request names, also when the proxy forwards the request over
  plain HTTP. A proxy that rewrites `Host` and sends the original host as
  `X-Forwarded-Host`, such as Azure Front Door or nginx with
  `proxy_set_header X-Forwarded-Host $host;`, works when `trusted_proxy_hops`
  is set, as for the event WebSocket. Since a page can set that header on a
  fetch, the session endpoint reads it only from requests that the browser
  marks `Sec-Fetch-Site: same-origin`. Browsers send that header only over
  HTTPS and to `localhost`, so behind such a proxy a page served over plain
  HTTP needs `deploy_url` set to its origin. When the frontend is served from
  another origin, set `api_url` to the public backend URL and `deploy_url` to
  the frontend's URL.
- When `api_url` is an `https://` URL, redirect plain HTTP to HTTPS in your
  proxy. A page loaded over `http://` sends its session requests and uploads
  to that `https://` backend, which is another origin. Unless `deploy_url` or
  `cors_allowed_origins` names the `http://` origin, both fail in the CORS
  preflight, the backend logs nothing, and the page loses its state on every
  reload and reconnect. To serve the app over both, list
  both origins in `cors_allowed_origins`, such as
  `["http://app.example.com", "https://app.example.com"]`.
- Apps on the same host must have different `app_name` values, because
  cookies are not scoped by port.
- The frontend gets its session cookie only from an origin that the backend
  trusts: the backend's own origin, `deploy_url`, `api_url`, explicit
  `cors_allowed_origins`, and the local development origins.
  `cors_allowed_origins=["*"]` does not count. List the host origins of an
  EmbedPlugin explicitly.
- Browsers keep a `Secure` cookie only over HTTPS, or on `localhost` in
  browsers other than Safari. So a page served over plain HTTP gets two
  session cookies: the `Secure` one, and a plain one without `Secure` or the
  `__Host-` prefix, with `SameSite=Lax`. The browser keeps the ones it can,
  and on a host other than `localhost` its developer tools report that it
  rejected the `__Host-` cookie. The backend reads the plain cookie only when
  the `Secure` one is missing, and only on requests with an `http://`
  `Origin` header, such as the event WebSocket, uploads, and cross-origin or
  non-`GET` fetches, so a cookie set over plain HTTP never takes over the
  session of an HTTPS page. A request that arrives over HTTPS, as the server
  running the backend or a proxy trusted through `trusted_proxy_hops` reports
  it, gets and reads only the `Secure` cookie, whatever its `Origin` says. The
  first time a page on a host other than a loopback address, such as a LAN
  address, sends only the plain cookie, each backend worker logs a warning.
  Serve production apps over HTTPS.
- Cross-site iframes served over HTTPS keep their session in browsers that
  support partitioned cookies. The session belongs to the top-level site.
  Browsers do not send the plain HTTP cookie to cross-site iframes.

The session cookie is removed from request headers before they reach app code.
Use `rx.Cookie` for cookies that browser JavaScript must read.

## Server-side state access

`EventContext.session_token` holds the validated `SessionToken` of the event,
with a non-secret `id`, `issued_at`, `expires_at`, and
`authorizes(client_token)`. It does not mean that the client is logged in.

`app.modify_state`, event enqueueing, and chained events use the session of
the current event or request. Under `enforce`, a handler cannot change the
state of another session.

Shared states are stored apart from client states: `_link_to` never reaches the
state of a client, and in every mode a client token that starts with
`reflex-shared/` is replaced on connect and rejected elsewhere. To change a
shared state from server code, pass `SharedState.shared_state_token(token)`
and `SessionToken.SYSTEM` to `app.modify_state`.

Code outside any request or event has no session, so under `enforce` it raises
`SessionAuthorizationError` for a client token. That is code in a plain
`threading.Thread` or in `loop.run_in_executor`, including a coroutine that
such a thread schedules with `asyncio.run_coroutine_threadsafe` or
`loop.call_soon_threadsafe`, and code in a process that does not run the
server, such as a worker script. `asyncio.create_task`, `asyncio.to_thread`,
and a thread that runs in `contextvars.copy_context()` keep the session of the
code that started them.

This holds on a free-threaded Python build too, and with
`PYTHON_THREAD_INHERIT_CONTEXT=1`, where a new thread starts with a copy of the
context of the code that starts it. Reflex leaves the session out of that copy,
so a thread, or an executor's worker thread, that starts during a request or a
lifespan task has no session either. A thread started with
`context=contextvars.copy_context()` keeps it.

Lifespan tasks run with `SessionToken.SYSTEM`, and so do the tasks they start
with `asyncio.create_task` or `asyncio.to_thread`. For other trusted
server-side work, pass it explicitly:

```python
from reflex_base.session import SessionToken

async with app.modify_state(
    rx.BaseStateToken(ident=client_token, cls=MyState),
    session_token=SessionToken.SYSTEM,
) as root_state:
    state = await root_state.get_state(MyState)
    state.message = "Server maintenance starts soon"
```

Never use `SYSTEM` for a client token that a request supplies. A custom
endpoint that calls the state manager directly must do its own authorization.
Rate-limit `/_reflex/session` in your reverse proxy or `api_transformer`.

## Clients that are not browsers

To create a session, send a JSON `POST` with an empty object to
`/_reflex/session` (under `backend_path`, if you set one). The response sets
the session cookie and returns `client_token`, `expires_in`, and `refresh_in`.
Send that cookie and client token on later requests. To keep an existing
client token, send it in the `Reflex-Client-Token` header.

The event socket reads the session cookie from the request that opens it: the
WebSocket upgrade, or the first polling request with `transport="polling"`.
The client sends the client token as `token` in the auth payload of its
connection. The backend does not read a token from the URL, where request logs
would record it. Where the socket listens depends on the transport, under
`backend_path` if you set one:

- `transport="websocket"` (the default) serves a plain WebSocket at `/_event/`,
  for example `wss://api.example.com/_event/`. Its messages are JSON arrays
  such as `["new_token", "<client_token>"]`. The first message a client sends,
  `["_connect", {"token": "<client_token>"}]`, carries the auth payload.
- `transport="socketio"` and `"polling"` serve Socket.IO with the path
  `/_event` and the namespace `/_event`. With a `backend_path` of `/api`, both
  are `/api/_event`:

  ```python
  await sio.connect(
      "https://api.example.com",
      socketio_path="/_event",
      namespaces=["/_event"],
      headers={"Cookie": session_cookie},
      auth={"token": client_token},
  )
  ```

Under `enforce`, on both transports, a socket whose session does not own the
client token gets a `new_token` message with a token that the session owns,
before the backend acknowledges the connect. Use that token from then on.

## Troubleshooting

**Every reload or reconnect starts with fresh state.** The browser has no
session cookie. When the cookie exchange fails, the
browser console logs the failure, such as `Session request failed: 405`. In
development, it also says what to check. In production, the backend log names
the setup problems that the next items describe. A 404 or 405 means that the
request did not reach the session route: check that your proxy forwards every
path under `/_reflex/` (under `backend_path`, if you set one), including `POST`
requests for `/_reflex/session`, to the backend. For a page on `http://`
whose `api_url` is `https://`, see
[Origins, cookies, and embedding](#origins,-cookies,-and-embedding).

**All tabs lose their state after a restart or deploy.** `REFLEX_SECRET_KEY`
is not set, or the backends do not share it.

**The backend logs `Unrecognized session signing key`.** A backend could not
verify a session that another backend signed, so reloads lose their state.
Set the same key on every backend, and change it as
[Changing the key](#changing-the-key) describes.

**The backend logs that it rejected a session credential, and that backend
clocks may be out of sync.** The clocks of your backends differ by about a
minute or more, so a backend rejects the sessions that a backend with another
clock issued, and reloads and uploads fail. Synchronize the clocks of every backend host, for example with
NTP.

**The backend logs that it refused a browser session to a page whose origin it
does not trust.** Add that origin to `deploy_url` or `cors_allowed_origins`.
If the origin is the public host of a reverse proxy that rewrites `Host` and
sends the original host as `X-Forwarded-Host`, set `trusted_proxy_hops` instead
(see
[Origins, cookies, and embedding](#origins,-cookies,-and-embedding)).

**Uploads return 403.** The session expired or the browser has no session
cookie. Reload the page; if that does not help, see the first item.

**Server code raises `SessionAuthorizationError`.** It changes the state of
another session, or it runs outside any request or event, such as in a plain
thread or an executor. Pass `session_token=SessionToken.SYSTEM` if the code is
trusted.
