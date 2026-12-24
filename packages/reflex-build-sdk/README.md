# reflex-build-sdk

Python client for the [Reflex Build](https://build.reflex.dev) API, with synchronous and asynchronous interfaces.

Install it with the HTTP library the client should send requests with:

```bash
pip install "reflex-build-sdk[httpx2]"   # ReflexBuild and AsyncReflexBuild
pip install "reflex-build-sdk[aiohttp]"  # AsyncReflexBuild only
pip install "reflex-build-sdk[httpx]"    # ReflexBuild and AsyncReflexBuild
```

Without any of them, pass the client a [transport](#transports) of your own.

```python
from reflex_build_sdk import ReflexBuild

with ReflexBuild() as client:
    me = client.auth.me()
    print(me.email, me.tier)
```

```python
from reflex_build_sdk import AsyncReflexBuild

async with AsyncReflexBuild() as client:
    me = await client.auth.me()
```

## Apps and projects

```python
from reflex_build_sdk import ReflexBuild

with ReflexBuild() as client:
    projects = client.projects.search("default")
    project = projects[0] if projects else client.projects.create("default")
    app = client.apps.create("dashboard", project_id=project.id)
    client.apps.secrets.set(app.id, {"OPENAI_API_KEY": "sk-..."})

    for deployment in client.apps.history(app.id):
        print(deployment.status, deployment.url)

    for record in client.apps.logs(app.id, search="error"):
        print(record.timestamp, record.message)
```

`client.apps` lists, creates, renames, moves, starts, stops, pauses, scales, rolls back and deletes apps, changes their settings, and reads their status, running deployment, deployment history and runtime logs; `client.apps.secrets` manages their secrets. `client.projects` lists, searches, creates, renames and deletes projects and reads their audit logs, with `projects.roles` (including custom roles), `projects.members` and `projects.teams` for access control. `AsyncReflexBuild` has the same methods as coroutines, with `logs` as an async iterator.

### Custom domains

```python
for record in client.apps.domains.add(app.id, "app.example.com").values():
    print(record.type, record.name, record.value)

domain = client.apps.domains.get(app.id)
print(domain.status, domain.status_detail)
```

`domains.add` returns the DNS records to create, and `domains.get` checks them and reports whether the domain is ready to serve the app. Custom domains need the Pro or Enterprise plan.

## Deploying

```python
from reflex_build_sdk import DeploymentFailedError, ReflexBuild

with ReflexBuild() as client:
    urls = client.apps.reserve_hostname(app.id, app.name)
    # Export the app against urls.frontend_url and urls.backend_url, e.g. with
    # `reflex export`, producing backend.zip and frontend.zip.
    deployment_id = client.deployments.create(
        app.id,
        backend="backend.zip",
        frontend="frontend.zip",
        regions={"sjc": 1},
        on_upload_progress=lambda sent, total: print(f"{sent}/{total} bytes"),
    )
    try:
        report = client.deployments.wait(deployment_id, on_status=print, timeout=900)
    except DeploymentFailedError as error:
        print(error.report.reason, error.report.guidance)
        print(error.report.build_log_excerpt)
        raise
```

`deployments.create` streams the archives straight to storage, then submits the deployment. `deployments.wait` returns the deployment's report once it is running, or awaiting approval (`report.status == "AwaitingApproval"`), and raises `DeploymentFailedError` if it fails. `deployments.status`, `report` and `build_logs` read a deployment's progress, and `regions` and `vm_types` list what can be deployed to.

### Environments

Give an app a pipeline of a dev and a production environment:

```python
pipeline = client.apps.environments.enable(app.id)
production_id = pipeline.production_environment_id
```

An app that has a pipeline already is read rather than enabled again, which fails:

```python
dev, production = client.apps.environments.list(app.id)
production_id = production.id
```

Deployments go to the first environment, and later ones run a version promoted from the one before:

```python
deployment_id = client.deployments.create(
    app.id, backend="backend.zip", frontend="frontend.zip"
)
client.deployments.wait(deployment_id)
promotion = client.apps.environments.promote(app.id, production_id)
client.deployments.wait(promotion.deployment_id)
```

Each environment has its own secrets and URL, and production keeps the app's own id and history. `environments.create`, `update`, `reorder`, `copy_missing_secrets` and `delete` manage the rest of the pipeline. Pipelines need the Enterprise plan.

### Managed database

```python
database = client.apps.database.create(app.id)
print(database.masked_connection_string)
```

`client.apps.database` creates a Postgres database for an app, shared by all of its environments, and sets its connection strings as secrets, `DATABASE_URL` among them, which each environment picks up on its next deployment. Creating or deleting a database needs a token with full access, which `reflex login` tokens are not, and an app with its own `DATABASE_URL` secret is refused.

### Signing users in

```python
client.apps.sign_in.enable(app.id)
client.apps.sign_in.set_audience(app.id, "invited")
client.apps.sign_in.invite(app.id, "someone@example.com")
```

`client.apps.sign_in` lets an app's users sign in with their Reflex accounts, through `rxe.AuthPlugin` from `reflex-enterprise`. It sets the app's sign-in settings as secrets, which take effect when the app is next deployed with `rxe.AuthPlugin`, chooses who may sign in, and lists, exports and blocks the app's users. Restricting who may sign in and inviting addresses need the Pro or Enterprise plan. Changing sign-in needs a token with full access; tokens from `reflex login` are refused.

### Third-party connections

```python
# Inside a deployed app, which is started with its own access token.
with ReflexBuild() as client:
    token = client.apps.connections.credential(app_id, "openai").access_token
    # ... and for one of the app's users:
    token = client.apps.connections.credential(
        app_id, "openai", end_user=user_id
    ).access_token
```

`client.apps.connections` calls third-party services an app is connected to without the app holding their keys: Reflex Build stores the credentials and hands out a live one per call, so read one for each call rather than storing it. `connect_link` starts a connection and returns the page to send someone to, `status` and `list` report what is connected, and `disconnect` ends it. A connection belongs either to the app or to one of its users, named with `end_user`. These need the app's own token, so a client built with no arguments inside a deployed app is already the right one.

### User feedback

```python
# Inside a deployed app, which is started with its own access token.
async with AsyncReflexBuild() as client:
    recording_id = await client.apps.feedback.send(
        app_id, submission, {"video-1.webm": video, "comment-1.webp": frame}
    )
```

`client.apps.feedback` sends a recording an app's user made with `reflex-feedback` to the app's owner: it reserves the recording, uploads each file it names straight to storage, and completes it. It needs the app's own token, and Reflex Build refuses it unless the app's owner turned feedback on. `reflex-feedback` sends feedback this way by default in an app Reflex Build deploys or previews.

## Managed agents in workflows

In an app with managed agents enabled, install `reflex-build-sdk[agents,httpx]` alongside `reflex-workflow`. The helper reads `REFLEX_APP_ID` and the app's `REFLEX_ACCESS_TOKEN`. Only tool descriptions and schemas go into the agent definition. Handlers run in the app.

This step looks up a product, uses its SKU to check stock, then saves a typed answer. Use simple Pydantic object models with required fields. The service accepts a restricted JSON schema without references, patterns, formats or combinators. Represent timestamps as strings.

```python
from datetime import timedelta
from uuid import UUID

from pydantic import BaseModel
from reflex_build_sdk.agents import Agent, Tool
from reflex_workflow import step, wake_in


class Item(BaseModel):
    item_id: str


class StockQuery(BaseModel):
    sku: str


class Answer(BaseModel):
    product: str
    available: int


async def lookup_product(args: Item, call_id: UUID):
    return {"42": {"product": "Canvas backpack", "sku": "BP42"}}[args.item_id]


async def check_stock(args: StockQuery, call_id: UUID):
    return {"available": {"BP42": 7}[args.sku]}


inventory = Agent(
    name="inventory",
    instructions="Look up the item, then check stock using its SKU.",
    input_type=Item,
    output_type=Answer,
    tools=(
        Tool(
            name="lookup_product",
            description="Find an item and its SKU.",
            parameters=Item,
            handler=lookup_product,
        ),
        Tool(
            name="check_stock",
            description="Read the available quantity.",
            parameters=StockQuery,
            handler=check_stock,
        ),
    ),
    max_turns=8,
)
```

In an existing `InventoryCheck` workflow with persisted `item_id`, `answer` and `error` fields, the step runs as follows.

```python
@step
async def find(self):
    run = await inventory.advance(self, step="find", input=Item(item_id=self.item_id))
    if not run.done:
        return wake_in(InventoryCheck.find, timedelta(seconds=3))
    if run.status != "completed":
        self.error = run.error or run.status
        return None
    self.answer = inventory.result(run).model_dump(mode="json")
    return InventoryCheck.save_answer
```

Every wake supplies the same workflow table, primary key, step, iteration, input and agent definition. The server returns the existing run. A changed request for the same identity raises `ConflictError`. Increment `iteration` for a deliberate repeat. Pass an opaque `end_user` identifier for the initiating user when known.

Each call to `advance` handles at most one pending tool. The service records the result before the next model turn. The default budget is eight turns, with the last reserved for the answer. A workflow can resume after a restart, including during a tool wait. A handler can be called again if the app stops after a write and before delivering the result. **Deduplicate side effects by the UUID passed to the handler.** Return a JSON value or a Pydantic model of at most 16 KiB. A handler exception fails the call without forwarding the exception text.

For an approval, omit the tool's handler. When `run.pending` is present, persist the run and call IDs and wait for an authorized decision. The wait counts toward `timeout_seconds` (600 by default). An approval step can submit the validated result explicitly.

```python
import os

from reflex_build_sdk import AsyncReflexBuild


async def answer_tool(run_id, call_id, approved, result):
    async with AsyncReflexBuild() as client:
        agents = client.apps.agents
        app_id = os.environ["REFLEX_APP_ID"]
        if approved:
            return await agents.submit(app_id, run_id, call_id, output=result)
        return await agents.submit(app_id, run_id, call_id, failed=True)
```

Retrying an identical reply is safe. A different answer for the same call raises `ConflictError`. Call `get(app_id, run_id)` to check progress or `cancel(app_id, run_id)` to stop future turns. A turn in flight can still incur usage.

Both `ReflexBuild` and `AsyncReflexBuild` expose `client.apps.agents`. To supply JSON schemas directly, use `start(app_id, request)` with an `AgentRequest` from `reflex_build_sdk.types`. These resource methods work without Pydantic.

## Receiving trigger deliveries

A trigger in a Reflex Build project feeds events to entry points an app declares. The platform POSTs them in batches to the app's `/_triggers` route, signed in the [Standard Webhooks](https://www.standardwebhooks.com/) format, and reads one result per event from the reply. It signs with an Ed25519 key of the app's own (`v1a`) and ships the app only its public half, in `REFLEX_TRIGGER_PUBLIC_KEY`, so nothing the app holds can sign a delivery another app, or another environment of the same app, would accept. It can also sign with an ML-DSA-65 key (`v1m65`), designed to resist quantum attacks, and ship that public half in `REFLEX_TRIGGER_MLDSA_PUBLIC_KEY`. `reflex_build_sdk.triggers` is that protocol. Verifying needs `cryptography` 48 or later, which the `triggers` extra installs (`reflex-build-sdk[triggers]`):

```python
from reflex_build_sdk import triggers

entry_points = triggers.EntryPoints()


@entry_points.add(event=NewUser, start=Onboarding.welcome)
def onboard_new_user(event: NewUser) -> Onboarding | None:
    return Onboarding(user_id=event.user_id, email=event.email)
```

- `parse_delivery(body, headers)` verifies the signature (five minutes of clock tolerance, any of several signatures while a key rotates) and returns a `Delivery` whose `events` each carry `id`, `trigger_id`, `entry_point`, `payload` and `key` (`"{trigger_id}:{id}"`, for the workflow's unique `trigger_key` column). It raises `InvalidSignature` for a request the platform did not sign (answer 401), and `InvalidDelivery`, its base class, for a signed body this SDK version cannot read (answer 400). Each variable holds keys of its own kind, several separated by spaces while one rotates, and any one key of a kind verifies for that kind. Each kind the app holds must match: with both variables set, a delivery must carry a `v1a` signature matching a key in `REFLEX_TRIGGER_PUBLIC_KEY` and a `v1m65` signature matching a key in `REFLEX_TRIGGER_MLDSA_PUBLIC_KEY`, so an Ed25519 signature alone is refused. A key of the wrong kind in either variable is refused as an invalid key. Only `v1a` and `v1m65` signatures are accepted; an HMAC (`v1`) signature is refused.
- `entry_points.get(event.entry_point)` returns `None` for an entry point the app no longer declares, such as one renamed since the trigger was set up. Answer `triggers.Invalid(reason)` for that event: a retry would fail the same way.
- `entry_points.get(name).build(payload)` validates the payload against the event class (anything with pydantic's `model_validate` and `model_json_schema`) and calls the function. It raises `InvalidPayload`, and a function returning `None` skips the event. The function only builds a row: side effects belong in workflow steps, since a resent event runs it again. `InvalidPayload.reason` names where the payload failed and how (`email: missing; age: int_parsing`) and never quotes a value from it: a dict key reads `*` (`totals.*: int_parsing`), since only field names, aliases and list indices come from the code, so answer `triggers.Invalid(error.reason)`; `str(error)` is the validation error as raised and can quote the payload.
- `delivery.reply({event.id: triggers.Result.STARTED, ...})` is the response body. The platform retries only `ERROR`; `STARTED`, `DUPLICATE`, `SKIPPED` and `INVALID` are final. An `Invalid(reason)` is sent with its reason (at most 500 characters), which the platform shows in the trigger's event log, when the delivery asked for reasons, and as a bare `INVALID` otherwise. `reply(results)` always answers bare results.
- `GET /_triggers` answers `entry_points.manifest()` after `verify(b"", headers)`, so the platform can offer the entry points, and their event schemas, to a trigger.

The manifest names each entry point's workflow from the qualified name of its `start` step's function, so declare the step on the workflow class itself rather than on a shared base. Starting the run is `await row.start(entry.start, key=type(row).trigger_key)`, which needs a reflex-workflow newer than 0.1.0. It returns `False` for a resend (`DUPLICATE`) and raises `RunConflict` for a clash on another unique column.

## Authentication

The client uses the `token` argument, or the `REFLEX_ACCESS_TOKEN` environment variable when none is passed.

To log in through the browser:

```python
import webbrowser

from reflex_build_sdk import ReflexBuild

with ReflexBuild() as client:
    login = client.auth.begin_login()
    print(f"Approve the login at {login.url}")
    print(f"Your login code is {login.code}. Enter it on that page to approve.")
    webbrowser.open(login.url)
    token = client.auth.finish_login(login, timeout=600)

with ReflexBuild(token=token) as client:
    print(client.auth.me().email)
```

`client.auth.tokens.revoke_self()` revokes the client's own token, which any token may do. Create a token for CI with `client.auth.tokens.create("ci", expires_in_days=30)`, whose `.token` holds the value, and rotate or revoke one with `client.auth.tokens.refresh(token)`, whose `.token` holds the new value, and `client.auth.tokens.revoke(token)`. If a refresh answers `previous_revoked=False`, the old token is still live and needs revoking. Managing other tokens needs a token with full access, which `reflex login` tokens are not.

`client.usage.balance()` reports how much of the organization's plan allowance is used, and `client.usage.history()` iterates over its charges and credits.

### Pointing at another deployment

The client sends its requests to `https://build.reflex.dev`, or to the `base_url` argument, the `REFLEX_BUILD_BACKEND_URL` environment variable or `REFLEX_CLOUD_BACKEND_URL`, in that order. `begin_login` builds its approval URL the same way, from `ui_url`, `REFLEX_BUILD_URL` or `REFLEX_CLOUD_URL`, and falls back to the client's `base_url`. `reflex-hosting-cli` reads only the `REFLEX_CLOUD_*` names, so set those too for `reflex deploy` to reach the same deployment.

## Security reviews

```python
review_id = client.security_reviews.submit("source.zip")
result = client.security_reviews.wait(review_id, timeout=600)
for violation in result.violations:
    print(violation.severity, violation.file_path, violation.line, violation.message)
```

Security reviews need the Pro or Enterprise plan.

## Google Cloud

Apps can run on an organization's own Google Cloud instead of Reflex Build:

```python
status = client.providers.gcp_status(client.auth.me().org_id)
if status.configured and status.allowed:
    client.apps.set_provider(app.id, "gcp")
    client.apps.set_instance_bounds(app.id, min_instances=1, max_instances=10)
```

Running on Google Cloud needs the Enterprise plan. `client.apps.set_full_deploy` also serves an app's frontend from Google Cloud, and `client.providers.cloud_run_manifest()` returns the Dockerfile and script to deploy to Cloud Run yourself.

Organization admins connect Google Cloud projects with a service account key:

```python
with open("key.json") as key_file:
    client.providers.connect_gcp(
        client.auth.me().org_id,
        service_account_key=key_file.read(),
        project_number="123456789012",
        region="us-central1",
    )
```

`client.providers.gcp_connections` adds, updates, verifies and removes further projects, rotates their keys and chooses the default, and `client.providers.disconnect_gcp` removes them all. These need a token with full access.

## Errors

Every exception derives from `reflex_build_sdk.ReflexBuildError`. Error responses raise a subclass of `APIStatusError` matching the status code (`AuthenticationError`, `NotFoundError`, ...), carrying `status_code`, the server's `detail`, the `code` naming the condition where the API names one (e.g. `"not_connected"`), and the `request_id` to quote to support. Failed requests are retried up to `max_retries` times when repeating them cannot apply them twice: requests that never reached the server or were turned away with 408 or 429, and requests that are harmless to repeat (`GET`, `HEAD`, `OPTIONS` and `PUT` requests, and calls such as `apps.environments.update` that settle on the same result) that timed out, lost their connection, or got a 500, 502, 503 or 504 response.

## Transports

`AsyncReflexBuild` sends requests with the first installed of [aiohttp](https://docs.aiohttp.org), [httpx2](https://github.com/pydantic/httpx2) and [httpx](https://www.python-httpx.org), and `ReflexBuild` with httpx2, or httpx if httpx2 is not installed. Pass a transport from `reflex_build_sdk.transports` to configure the HTTP client, e.g. for proxies, or to pick the HTTP library:

```python
import aiohttp
import httpx2
from reflex_build_sdk import AsyncReflexBuild, ReflexBuild
from reflex_build_sdk.transports import (
    AiohttpTransport,
    AsyncHttpx2Transport,
    Httpx2Transport,
)

# Reads HTTP_PROXY, HTTPS_PROXY and NO_PROXY from the environment.
async with aiohttp.ClientSession(trust_env=True) as session:
    async with AsyncReflexBuild(transport=AiohttpTransport(session)) as client:
        ...

client = AsyncReflexBuild(transport=AsyncHttpx2Transport())
client = ReflexBuild(
    transport=Httpx2Transport(httpx2.Client(proxy="http://proxy:8080"))
)
```

To use another HTTP library, implement the `Transport` or `AsyncTransport` protocol.

To wrap the synchronous SDK's default transport without choosing an HTTP library,
call `reflex_build_sdk.transports.default_transport()`. It selects httpx2 when
installed, otherwise httpx. Close the returned transport when finished; clients
leave explicitly supplied transports open.
