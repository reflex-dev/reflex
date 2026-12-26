---
meta_description: Self-host a Reflex Python app on your own cloud or behind a company VPN. Compare managed hosting, configure production, export the frontend, and run containers.
---

```python exec
import reflex as rx
```

# Self Hosting

Self-host a Reflex app when you need to operate the frontend and backend on your own infrastructure, such as an on-premises server or a private network behind a company VPN.

If you want Reflex to manage releases, use [Deploy from the CLI](/docs/hosting/deploy-quick-start/). To run in a Google Cloud project, compare [managed and standalone Cloud Run deployments](/docs/hosting/bring-your-own-cloud/).

## Key takeaways

- Deploy the same Reflex project to managed hosting or infrastructure you control; configure each environment's URLs, secrets, and data services.
- Serve the app from a single production server, or export a static frontend and run the Python backend separately.
- For a private deployment, make both frontend and backend reachable on the intended network and configure WebSocket proxying.
- Moving from managed hosting also requires transferring persistent data, secrets, domains, and any external service configuration.
- You operate the servers, TLS, monitoring, backups, and updates in a self-hosted environment.

For multiple backend replicas, regional state, durable jobs, and recovery tests,
see [Scaling Reflex Apps](/docs/hosting/scaling/).

## Managed vs. self-hosted

| Deployment choice | Managed (`reflex deploy`) | Self-hosted |
| --- | --- | --- |
| Setup | Deploy with `reflex deploy` | Provision and configure your environment |
| Infrastructure | Reflex-managed hosting | Your cloud account, private network, or on-premise servers |
| Operations | Managed app deployment and hosting tools | Your team manages processes, networking, updates, and backups |
| Best fit | Teams that want managed hosting | Teams that need control over infrastructure and network access |
| Migration | Start with a standard Reflex project | Deploy the project and migrate its configuration and data |

## Before you start

Clone your code to a server and install the [requirements](/docs/getting-started/installation/).

## Production Mode

Run your app in production mode. Once it starts, load the public URL and trigger a state change. If the page loads but the interaction fails, check [WebSocket forwarding](#reverse-proxy-and-websockets).

```bash
reflex run --env prod
```

Production mode compiles the app, builds an optimized static frontend, and
serves it together with the backend (event websocket, `/ping`, `/_upload`,
and the routes under `/_reflex/`)
from a single server on port `3000`. Pass `--frontend-port` or
`--backend-port` to listen on a different port. When redis is configured,
the server runs up to 8 backend workers by default (`2 * cpu_count + 1`, capped at 8).
When using Granian, set `GRANIAN_WORKERS` to override the default, including to use more workers.
Granian replaces a worker that dies; if a replaced worker dies again within a few
seconds, it stops the server. Set `GRANIAN_RESPAWN_FAILED_WORKERS=false` to stop the
server when any worker dies instead, for example when a process supervisor restarts it.
Only the worker's exit is logged by default; set `GRANIAN_LOG_LEVEL=info` to see the respawn too.

Set `REFLEX_SECRET_KEY` to the same random value on every backend, and keep it
across deploys. It signs the browser session cookies. Without it, each
`reflex run` generates a temporary key, so all browser sessions and their state
reset on every restart, and servers with different keys reject each other's
sessions. A backend started another way, for example by an ASGI server that
runs several workers, generates a key in each worker, so its own workers
reject each other's sessions. See
[browser sessions](/docs/api-routes/sessions/#signing-keys).

When using Granian on Linux, backend workers are forked from a supervisor
process that has already imported the app, so they share its memory instead of
each importing the app again. Set `REFLEX_BACKEND_START_METHOD=spawn` (or
`forkserver`) for apps that are not fork-safe, for example ones that open
database connections or start threads at import time. The same variable applies
to the Granian `reflex run` development backend, where `REFLEX_STRICT_HOT_RELOAD=1`
also switches to spawned workers (unless `REFLEX_BACKEND_START_METHOD` is set) so
environment variable changes are picked up on hot reload. Neither variable
affects the Uvicorn backend.

The frontend and backend can also run as separate processes, for example to
serve the frontend from a CDN and scale the backend independently. The
frontend-only server only serves static files, so tell it where the backend
is when compiling the frontend — otherwise it assumes its own port. The
backend accepts websocket connections only from its own origin and from
`deploy_url`, so tell it the frontend's public URL, scheme included:

```bash
REFLEX_DEPLOY_URL=http://localhost:3000 reflex run --env prod --backend-only --backend-port 8000
REFLEX_API_URL=http://localhost:8000 reflex run --env prod --frontend-only --frontend-port 3000
```

Alternatively, put a reverse proxy in front of both processes and route the
backend routes (`/_event`, `/ping`, `/_upload`, `/_health`, and every path
under `/_reflex/`) to the backend port, as the `Caddyfile`s in the container
examples below do. Forward the whole `/_reflex/` prefix rather than
`/_reflex/session` alone: reflex-enterprise already serves routes there, such
as `/_reflex/cookies/sync`, `/_reflex/auth/token`, `/_reflex/mcp` and
`/_reflex/event/...`, and a proxy that forwards the prefix needs no change for
the backend routes that later releases add under it.

An ASGI server can also start the backend directly, for example to manage its
own workers. This is a backend-only run: the workers serve the backend and
never compile or write the frontend, so build it with
`reflex export --frontend-only` and serve it separately, with the same
`REFLEX_API_URL` and `REFLEX_DEPLOY_URL` settings as above. Give all workers
the same `REFLEX_SECRET_KEY`, and Redis to share state between them.

An ASGI server has no `--env` option, so set `REFLEX_ENV_MODE=prod` yourself.
Only do this when the backend is started outside the `reflex` CLI: `reflex run`
and `reflex export` set the mode from their `--env` option, and setting the
variable alongside them is not supported.

```bash
# REFLEX_SECRET_KEY comes from your secret store, the same for every worker.
REFLEX_ENV_MODE=prod REFLEX_REDIS_URL=redis://localhost:6379 \
    uvicorn --factory --workers 3 --port 8000 your_app_name.your_app_name:app
```

With Granian, use the same environment variables:

```bash
REFLEX_ENV_MODE=prod REFLEX_REDIS_URL=redis://localhost:6379 \
    granian --interface asgi --factory --workers 3 --port 8000 \
    your_app_name.your_app_name:app
```

Each direct ASGI worker evaluates all pages once at startup to register
state classes, even if a previous deployment left build files in `.web`.
This does not compile the frontend or install frontend packages.

Instances of Reflex 0.9 and 0.10 cannot share a state store, whether Redis or
the disk state manager's directory. A 0.10 instance loads state saved by 0.9,
but a 0.9 instance discards state saved by 0.10, so a rolling deploy that runs
both versions, or a rollback to 0.9 against the same store, resets the sessions
that reach the older instance. Upgrade every instance of an app together, and
clear the store (or point the app at a fresh one) when rolling back.

### Share client state through PostgreSQL

Self-hosted apps can opt into storing Reflex's per-client state in PostgreSQL.
Install `reflex[db]` and `psycopg[binary]`, then set these environment variables
on every backend worker. Supply the URL from your secret store.

```bash
export REFLEX_STATE_MANAGER_MODE=postgres
export REFLEX_POSTGRES_STATE_URL=postgresql://user:password@db.example.com/reflex
```

Reflex uses the `reflex_client_state` table in the connection's default schema.
The database role needs permission to create the table and index on first use
and read, insert, update, and delete their state rows. Use the same URL and app
name across workers. Give deployments that should have independent client state
separate databases, schemas, or app names. Restrict writes to the state table to
trusted backend roles because Reflex deserializes Python state from it.

Updates to the same client state run in a transaction with a row lock. State
expires after an hour without a write by default. Change this with
`REFLEX_POSTGRES_TOKEN_EXPIRATION`, in seconds. Workers periodically remove
expired rows. Keep workers on the same app build so they can read each other's
serialized state.

This setting shares stored state between workers. Forwarding socket messages to
clients on other workers and detecting duplicate tabs across workers still use
Redis.

### Reverse Proxy and WebSockets

````md guide-callout warning
### Forward the WebSocket headers

Configure [nginx](https://nginx.org/en/docs/http/websocket.html) or [Apache](https://httpd.apache.org/docs/2.4/mod/mod_proxy.html#protoupgrade) to forward WebSocket upgrades to the backend. In the nginx WebSocket location block, set HTTP/1.1 explicitly for compatibility with versions before 1.29.7, then forward the upgrade headers.

```nginx
proxy_http_version 1.1;
proxy_set_header Upgrade $http_upgrade;
proxy_set_header Connection "upgrade";
```

The frontend also sends its Reflex version in the `Sec-WebSocket-Protocol`
header. nginx and Caddy pass it through. A proxy you write yourself must forward
this header to the backend and copy the backend's `Sec-WebSocket-Protocol` response header
into its `101 Switching Protocols` response. Otherwise Chrome rejects the connection and logs
`Error during WebSocket handshake: Sent non-empty 'Sec-WebSocket-Protocol' header but no response was received`.
````

In prod mode the backend accepts a websocket only from the origin named by the request's `Host` header, so the proxy must also pass the original `Host` (nginx rewrites it unless configured with `proxy_set_header Host $http_host;`). A proxy that sends the original host as `X-Forwarded-Host` instead works when the backend trusts it through [`trusted_proxy_hops`](/docs/advanced-onboarding/configuration/#client-ip-behind-proxies), and for browser sessions only when the app is served over HTTPS (see [Sessions](/docs/api-routes/sessions/#origins,-cookies,-and-embedding)). Otherwise set `REFLEX_DEPLOY_URL` on the backend to the public URL, e.g. `REFLEX_DEPLOY_URL=https://app.example.com`.

## API URL

The frontend connects to the backend at `api_url`. When `api_url` points at
`localhost` (the default), the frontend substitutes the hostname it was loaded
from. When the page is served over HTTPS, it also drops the port, so it connects
to the backend on port `443`. A single-port production deployment behind a
TLS-terminating proxy on port `443` that keeps the `Host` header needs no
`api_url` configuration. If the proxy serves HTTPS on another port, set
`api_url` to the public URL with that port, such as
`https://app.example.com:8443`.

Set `api_url` explicitly when the backend is reachable at a different address
than the frontend, for example when the frontend is exported to a static host
and the backend runs elsewhere. The backend then also needs the frontend's
origin as `deploy_url` (e.g. `REFLEX_DEPLOY_URL=https://example.com` where the
backend runs) to accept its websocket connections:

```python
config = rx.Config(
    app_name="your_app_name",
    api_url="https://api.example.com",
)
```

It is also possible to set the environment variable `REFLEX_API_URL` at run
time or export time to retain the default for local development.

## Proxying to a Subpath

If you want to serve the backend behind a reverse proxy at a subpath (e.g.
nginx routing `/api/*` to Reflex), set `backend_path` on the config instead of
baking the prefix into `api_url`. Every backend endpoint (event websocket,
`/ping`, `/_upload`, `/_health`, and the routes under
`/_reflex/`) is mounted under that prefix,
and the frontend baked into the export automatically calls the backend at the
prefixed URLs — no request rewriting in the proxy is required.

```python
config = rx.Config(
    app_name="your_app_name",
    api_url="http://app.example.com:8000",
    backend_path="/api",
)
```

`frontend_path` plays the analogous role for the frontend and the two are
independent.

Note: changing `backend_path` (or `frontend_path`) requires a full restart of
`reflex run` — routes and mount points are registered at startup, so hot
reload alone will not move them.

## Exporting a Static Build

Exporting a static build of the frontend allows the app to be served using a
static hosting provider, such as Netlify or GitHub Pages. Make sure `api_url` is set
to an accessible backend URL when the frontend is exported.

```bash
REFLEX_API_URL=https://api.example.com reflex export
```

Run the backend with `REFLEX_DEPLOY_URL` set to the URL the static frontend is
served from, as described under [API URL](#api-url).

This will create a `frontend.zip` file with your app's minified HTML,
Javascript, and CSS build that can be uploaded to your static hosting service.

It also creates a `backend.zip` file with your app's backend Python code to
upload to your server and run.

You can export only the frontend or backend by passing in the `--frontend-only`
or `--backend-only` flags.

It is also possible to export the components without zipping. To do
this, use the `--no-zip` parameter. This provides the frontend in the
`.web/build/client/` directory and the backend can be found in the root directory of
the project.

## Reusing a Production Frontend Build

For repeated deployments with deterministic frontend builds, you can opt in to a
local build cache:

```bash
REFLEX_FRONTEND_BUILD_CACHE=true reflex deploy
```

The same option works with `reflex export` and production-mode `reflex run`.
It is disabled by default. On a cache hit, Reflex prints
`Reusing cached production frontend build.`, restores the pristine JavaScript
build, then runs post-build plugins, fallback generation, compression, and frontend
path processing again. Python compilation and the normal dependency checks still run.
Only the most recent build is kept: alternating between two configurations from one
checkout, such as a staging and a production `api_url`, rebuilds every time.

Enable this option only when build output is determined by the tracked local inputs.
Prerendering, Vite plugins, and custom export scripts can read remote data, the clock,
or files outside `.web`; changes to those inputs require a fresh build. Source and
asset fingerprints cover file content, path, and mode but not modification times or
other filesystem metadata, so a custom build that reads those must also keep caching
disabled. When the workspace lock described below cannot be taken, the cache is
bypassed with a warning and a fresh build runs. Run with
`REFLEX_FRONTEND_BUILD_CACHE=false` to force one and discard the previous snapshot,
or remove `.web/reflex.build-cache`. Re-enabling the option then populates a new cache.

The cache checks generated frontend source, assets and configuration within `.web`,
the build environment, runtime identity, and installed dependency file metadata.
Every environment variable counts as a build input, including custom variables read
by export scripts, except the ones that identify a session rather than a build:
Reflex's own cache and log-level switches and the shell, terminal, SSH,
service-manager and CI-run variables (`SHLVL`, `OLDPWD`, `HOSTNAME`, `SSH_CLIENT`,
`SSH_AUTH_SOCK`, `TERM_SESSION_ID`, `TMUX`, `INVOCATION_ID`, `GITHUB_RUN_ID` and the
like). `REFLEX_SECRET_KEY` is not an input either, because Reflex does not pass the
backend's secret keys to the frontend build at all. Name further variables your build
does not read in `REFLEX_FRONTEND_BUILD_CACHE_IGNORE_ENV`, comma-separated, so
changing them does not force a rebuild; a custom build that reads an excluded variable
should keep caching disabled. On a miss against an existing snapshot, `--loglevel info` names the inputs
that changed, down to the environment variables. The snapshot records a digest of
each tracked variable's value, never the value itself.
The cache also verifies snapshot file contents before restoring them. Use it on a local
macOS or Linux filesystem that reports file modification and change timestamps
reliably; the cache is bypassed on Windows and when links lead outside tracked inputs.
Installed dependencies are identified by file metadata, so reinstalling `node_modules`,
or a package manager that hard-links package files from a shared cache (bun's default
on Linux), forces a rebuild. The cache serves repeated builds on one machine from one
install; build output baked into an image or shared across machines is out of scope.

Generated build output, `.react-router`, the dependency-install cache marker, and
the top-level `node_modules/.vite`, `.vite-temp`, and `.cache` directories are
excluded from the input fingerprint. The private `last_reflex_run_datetime`,
`last_version_check_datetime`, and `last_version_check_attempt_datetime` fields in
`reflex.json`, including their per-package timestamp variants, are also excluded. Custom code
that uses these excluded values or files to determine build output should keep the
cache disabled. Cache hits can retain the earlier private timestamps embedded in
bundles; the client framework uses the separately checked Reflex version value.

Cache misses perform a normal build and have extra fingerprinting and snapshot-copy
work, so this option is most useful when the same frontend is deployed repeatedly.
Deleting `.web` also deletes its cached build.

Production exports that share a `.web` directory wait for one another from
compilation through ZIP creation, on macOS, Linux, and Windows. Backend-only
exports wait too, since they archive `.web/backend`, but never create `.web`.
Production and preview startup hold the same lock while compiling and building
and release it before serving. The lock lives in Reflex's per-user data
directory (`REFLEX_DIR`), not in `.web`, so commands coordinate only when they
share that directory. Initialization, development hot reload, and other tools
writing to `.web` are outside this lock, so avoid running them during an
export.

The export also writes a pre-compressed `.gz` copy of the compressible text
assets (JS, CSS, HTML, JSON, SVG, and similar) and of WebAssembly modules, so
configure the static host to serve those directly where it supports it. Set the
`frontend_compression_formats` config option to also generate `brotli` or
`zstd` copies.

## Reflex Container Service

Another option is to run your Reflex service in a container. Several
`Dockerfile`s with additional documentation are available in the Reflex
project in the directory
[`docker-example`](https://github.com/reflex-dev/reflex/tree/main/docker-example),
ranging from a single container serving everything on one port to a full
compose stack with a TLS-terminating webserver, redis, and postgres. The
`production` example is the place to start.

Before building the image, add a `requirements.txt` to the project folder
that includes `reflex` and commit the `reflex.lock/` directory so the frontend
dependencies installed in the image match the ones you developed against.

The project structure should look like this:

```bash
hello
├── assets
├── hello
│   ├── __init__.py
│   └── hello.py
├── reflex.lock
├── rxconfig.py
├── Caddyfile
├── Dockerfile
└── requirements.txt
```

After all changes have been made, the container image can now be created as follows.

```bash
docker build -t reflex-project:latest .
```

Finally, you can start your Reflex container service as follows.

```bash
docker run -d -p 8080:8080 --name app reflex-project:latest
```

<!-- faqs-start -->
<!-- faqs-visible -->

## FAQ

### Can a Reflex app run entirely behind a company VPN?

Yes. Self-host both the frontend and backend on infrastructure reachable through your VPN or private network. Configure internal DNS, TLS, and WebSocket routing as needed. External APIs, authentication services, fonts, and other resources used by the app still need network access or local alternatives; self-hosting alone does not make an app air-gapped.

### Can I run separate development, staging, and production environments?

Yes. Use separate deployments with per-environment configuration, secrets, database URLs, and backend addresses. A self-hosted Reflex app can run as a production server or as a static frontend with a separate Python backend.

### Can I start on managed hosting and move to self-hosting later?

Yes. You can deploy the same Reflex project on your own infrastructure. Plan the transfer of persistent data, secrets, domains, and integrations, and update environment-specific configuration such as the API URL. Test the self-hosted deployment before switching traffic.

<!-- faqs-end -->
