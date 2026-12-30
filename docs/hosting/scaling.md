---
title: Scaling Reflex Apps
meta_description: Horizontal scaling for Reflex apps, durable jobs, regional state, Redis failover, database read routing, OpenTelemetry compatibility, Redis spikes, and scale-down recovery.
---

# Scaling Reflex Apps

Scale the interactive backend by adding small, replaceable replicas behind a load balancer. Keep UI events quick and give long-running jobs their own workers and durable storage.

For a hosted app, start with [machine size](/docs/hosting/machine-types/) and [regions](/docs/hosting/regions/). If the app runs in a connected Google Cloud project, you can also adjust [Cloud Run instance bounds](/docs/hosting/cloud-providers/#what-runs-where). Check CPU and memory in [Usage](/docs/ai/organization/usage/#cloud-usage) before and after changing capacity.

For an architecture you operate yourself, this guide follows a report export from request to download. A user starts a report, leaves the page, and later retrieves the result through any healthy backend. Choose capacity and recovery settings from production-mode tests of your exact versions.

## Reference production architecture

This is an illustrative deployment, not a list of required components. Start with the request path and stores your app needs. Add read replicas for lag-tolerant read load, a separate cache for expensive repeatable reads, and a queue when jobs must outlive a backend.

```python exec
import reflex as rx
```

```python eval notest
rx.el.figure(
    rx.el.div(
        rx.image(
            src=rx.asset("hosting/scaling-architecture.svg"),
            alt="Production architecture: browser and frontend, load balancer, backend replicas, databases, separate Redis roles, provider-managed failover endpoint, queue and workers. Text description follows.",
            width="100%",
            min_width="760px",
            height="auto",
        ),
        overflow_x="auto",
        width="100%",
        tab_index=0,
        role="region",
        custom_attrs={
            "aria-label": "Production architecture; scroll horizontally on narrow screens"
        },
    ),
    rx.el.figcaption(
        rx.el.a(
            "Open architecture diagram at full size",
            href="/hosting/scaling-architecture.svg",
            target="_blank",
            rel="noopener noreferrer",
            text_decoration="underline",
        ),
    ),
    width="100%",
    margin_y="1.5em",
)
```

### Architecture text alternative

The labeled arrows distinguish traffic types. On narrow screens, scroll the diagram or open it at full size.

- **Request/response:** browser ↔ static frontend/CDN for assets; browser frontend ↔ load balancer ↔ one healthy backend replica for events and state updates over WebSockets. Backends share the same application build.
- **Application data:** backend replicas ↔ regional Redis session state; optional application cache uses a separate Redis service. Backends and workers write durable records to the primary database. Only lag-tolerant reads go to read replicas; read-after-write and other freshness-critical reads use the primary.
- **Asynchronous jobs:** backend → durable job record/outbox → task queue → independent workers. Workers save status and results in shared storage; any authorized backend can read them. The job lifecycle below explains confirmation, retry and acknowledgement boundaries.
- **Replication:** primary database → read replica databases; Redis primary → Redis replica. These arrows copy data, not application requests. Asynchronous replication can lag and can lose recent writes on failover.
- **Redis failover:** backends reach the current Redis primary through a provider-managed failover endpoint with an ordinary Redis URL, or ask Redis Sentinel for it with a `redis+sentinel://` URL. Test connection recovery and the persistence behavior during failover.

## Serve requests with replaceable backends

Host the exported frontend independently, for example on a CDN. Configure its API URL for the WebSocket-capable load balancer in front of the Python backends, and set `REFLEX_DEPLOY_URL` on the backends to the frontend's public URL so they accept its WebSocket connections. Each region's replicas share that region's session Redis; durable records, files and jobs live outside individual processes and local disks.

Give every replica the same `REFLEX_SECRET_KEY` from your platform's secret store, and keep it across deploys. It signs the browser session cookies. Replicas with different keys reject each other's sessions. Replicas without a key each generate their own key, so they also reject each other's sessions. Reloads then lose their state, and uploads return 403. Keep the replicas' clocks synchronized too, for example with NTP. See [browser sessions](/docs/api-routes/sessions/#signing-keys).

Start with deliberate process counts so adding replicas does not multiply oversized database or Redis connection pools. One Granian process per small instance is a measurement starting point:

```bash
# REFLEX_SECRET_KEY comes from your secret store, the same on every replica.
REFLEX_DEPLOY_URL=https://app.example.com GRANIAN_WORKERS=1 reflex run --env prod \
    --backend-only --backend-port 8000
```

This command assumes Granian. If the environment also includes Uvicorn and Gunicorn, set `REFLEX_USE_GRANIAN=true` explicitly. The deployment platform controls replica count. See [self-hosting](/docs/hosting/self-hosting/) for production commands and networking.

More replicas do not shorten one oversized event or remove contention within one session. Paginate results, keep session state small, and measure handler duration separately from state acquisition. Use async database/API clients in [background events](/docs/events/background-events/), holding the state lock only briefly to update UI state. For unavoidable blocking I/O, use `await rx.run_in_thread(...)` from a background event; use process workers or a process executor for CPU-heavy Python work. See [performance and execution](/docs/advanced-onboarding/performance-and-execution/).

## Let jobs outlive a backend

A report export may take minutes. The UI needs a job ID and progress, while the worker needs to finish even if the accepting backend is scaled down. Use an independent queue/worker system such as [Taskiq](https://taskiq-python.github.io/guide/architecture-overview.html) or [Celery](https://docs.celeryq.dev/en/stable/userguide/tasks.html) for that requirement. Reflex background events run inside a backend and end with that process.

```python eval notest
rx.el.figure(
    rx.el.div(
        rx.image(
            src=rx.asset("hosting/scaling-job-lifecycle.svg"),
            alt="Job lifecycle: commit a job and outbox, confirm queue publication, process idempotently, save results before acknowledgement, and recover through bounded retries. Text description follows.",
            width="100%",
            min_width="760px",
            height="auto",
        ),
        overflow_x="auto",
        width="100%",
        tab_index=0,
        role="region",
        custom_attrs={
            "aria-label": "Job lifecycle; scroll horizontally on narrow screens"
        },
    ),
    rx.el.figcaption(
        rx.el.a(
            "Open job lifecycle diagram at full size",
            href="/hosting/scaling-job-lifecycle.svg",
            target="_blank",
            rel="noopener noreferrer",
            text_decoration="underline",
        ),
    ),
    width="100%",
    margin_y="1.5em",
)
```

### Job lifecycle text alternative

1. **Accept and record.** Authorize the request, validate inputs, and commit a job record and enqueue intent together, such as an outbox entry in the same database transaction. Store a stable job ID, owner/tenant, input reference and status. A tenant-scoped idempotency key with a uniqueness constraint handles repeated submissions.
2. **Return and dispatch.** Return the job ID after the transaction commits. A dispatcher publishes pending outbox entries, marks them delivered only after broker confirmation, and retries with the same job ID. Monitor pending entries: an accepted record does not itself prove the broker received it.
3. **Process independently.** Workers load authorized inputs from shared storage. They must not need the original backend's memory, local files or WebSocket. A crash after publication can cause duplicate delivery, so worker effects must be idempotent or transactionally deduplicated by job ID.
4. **Save, then acknowledge.** Persist progress, completion/failure and result references in shared durable storage before acknowledging success to the broker. Keep large outputs in object storage. For external effects that cannot commit atomically with the outcome, use the service's idempotency support or reconciliation; there is no general exactly-once guarantee.
5. **Recover and read.** Configure broker acknowledgements and redelivery, timeouts and bounded retries. Expose permanent failures. Any healthy backend can authorize access and read the job by ID; reopening the app can recover outstanding jobs from durable records.

A queue library alone does not guarantee durability. Select broker persistence and worker-loss behavior, then test them. Taskiq needs an actual result backend or application job store; Celery acknowledgement and worker-loss settings affect redelivery. Define result retention, backups and expiry independently of queue delivery. Avoid process-local queues and in-memory-only results for jobs that must survive scale-down. Scale workers by backlog and oldest-job age, independently of backend replicas.

### Connect a report job to Reflex state

The handler below awaits an application service outside the state lock, then applies its result only if the signed-in session and selected request are still current. `report_app.auth.AuthState` is your own authentication state, not a Reflex API: its backend-only `_owner_id` comes from verified authentication, and `_session_revision` changes on every login/logout, including signing back in as the same owner. Report selection is bound to that identity and cleared when it changes. Your logout handler also clears the visible report UI immediately.

Supply asynchronous `report_app.reports` adapters backed by your database and broker:

- `accept_report(owner, request_key, report)` validates access and inputs, atomically commits the job and outbox, and returns only after commit. Enforce `UNIQUE(owner, request_key)`: the same key and inputs return the existing job; the same key with different inputs is rejected.
- `read_report(owner, job_id, request_key)` reads from the **primary**, filtering by owner and the selected job ID, or by owner and request key when no ID exists. Only when both are empty does it recover that owner's latest job for this report type. Return `None` for no match, without falling back to an older job for a selected key. Both adapters return a record with `id`, `status` and `request_key`; service failures raise your `ReportServiceError`.

```python
from uuid import uuid4

import reflex as rx
from report_app.auth import AuthState
from report_app.reports import ReportServiceError, accept_report, read_report


class ReportState(rx.State):
    job_id: str = ""
    status: str = ""
    error: str = ""
    _request_key: str = ""
    _identity: tuple[str, int] = ("", 0)
    _generation: int = 0

    @rx.event
    async def new_report(self):
        auth = await self.get_state(AuthState)
        self._identity = (auth._owner_id, auth._session_revision)
        self._request_key = uuid4().hex
        self._generation += 1
        self.job_id = self.status = self.error = ""

    @rx.event(background=True)
    async def sync_report(self, submit: bool = False):
        async with self:
            auth = await self.get_state(AuthState)
            identity = (auth._owner_id, auth._session_revision)
            if identity != self._identity or not identity[0]:
                self._identity = identity
                self.job_id = self.status = self.error = self._request_key = ""
            self._generation += 1
            generation = self._generation
            if not identity[0]:
                return
            request_key, job_id = self._request_key, self.job_id

        job, error = None, ""
        try:
            if submit and request_key:
                job = await accept_report(identity[0], request_key, "monthly-sales")
            else:
                job = await read_report(identity[0], job_id, request_key)
        except ReportServiceError:
            error = "Request not confirmed. Retry or refresh before starting anew."

        async with self:
            auth = await self.get_state(AuthState)
            if identity != (auth._owner_id, auth._session_revision):
                return
            if generation != self._generation:
                return
            self.error = error
            if not error:
                self.job_id = job.id if job else ""
                self.status = job.status if job else ""
                if job:
                    self._request_key = job.request_key
                elif submit and not request_key:
                    self.error = "Choose New report to start a report."


def report_panel():
    return rx.vstack(
        rx.button("New report", on_click=ReportState.new_report),
        rx.button("Submit / retry", on_click=ReportState.sync_report(True)),
        rx.button("Refresh / recover", on_click=ReportState.sync_report(False)),
        rx.text(ReportState.job_id, ": ", ReportState.status),
        rx.text(ReportState.error),
    )
```

Choose **New report**, then **Submit / retry** to start a report. Only **New report** creates a new request key. Without a selected key, **Submit / retry** only recovers an existing job; if none exists, it prompts you to choose **New report**. Recovered jobs keep their original key for retries. Run `ReportState.sync_report` on page load and after authentication changes to recover from durable records. A key held only in lost session state cannot deduplicate a new key. For multiple outstanding jobs, provide an authorized list/selection view instead of a latest-job lookup.

These adapters and the worker must implement the lifecycle above; a background event alone does not make the job durable.

## Keep regional state and durable data separate

Keep frequent session-state access close to the backends: each region uses its own Redis session store, and active sessions are routed consistently to that region. Business records, preferences and jobs belong in stores with explicit write ownership, consistency, replication and recovery policies.

Moving a user to another region may create a fresh UI session. Rebuild useful state from durable records rather than promising transfer of regional Redis state. For example, after an export starts in Region A, a backend in Region B can authorize the user and read its job/result without the original session. A globally reachable Redis endpoint alone does not make data durable; review its [persistence and recovery tradeoffs](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/).

### Use the primary for writes and fresh reads

Read replicas are useful when nearby, read-only copies reduce latency or primary load. Make routing explicit in the data-access layer:

| Operation | Destination |
| --- | --- |
| Writes, migrations, locking reads and read-write transactions | Current primary; keep each transaction on its owning connection. |
| Read-after-write or other freshness-critical reads | Primary unless a replica is verified to have caught up. Confirm a newly submitted job here. |
| Read-only queries that tolerate replication lag | Healthy read replica; a locking `SELECT` is not eligible. |
| Replica unavailable or too far behind | Another healthy replica or bounded primary fallback, with capacity protection. |

Test lag and outages before relying on regional routing. Never send writes to a replica outside a controlled promotion process. See [PostgreSQL replication tradeoffs](https://www.postgresql.org/docs/current/high-availability.html).

### Add a separate cache only for a measured need

For example, cache an expensive, repeatable lookup when bounded staleness is acceptable. Use a separate Redis service so cache churn, eviction and refill bursts do not compete with Reflex session state. Key prefixes or logical database numbers on one server do not isolate resources or failures.

`REFLEX_REDIS_URL` configures Reflex state. Application caching uses your own client/configuration, with bounded TTLs, reused clients and limits on cache-miss database work. Keep cache clients outside serialized session state. No cache is required by this architecture.

### Fail over Redis

Point `REFLEX_REDIS_URL` at a highly available Redis in one of three ways:

- **A failover endpoint:** an ordinary `redis://` or `rediss://` URL for a provider-managed endpoint or proxy that routes to the current primary.
- **Redis Sentinel:** a `redis+sentinel://` URL naming the Sentinels that monitor the primary. Reflex asks them for the primary and follows it through a failover, without a proxy in between. This works the same with Valkey.
- **Redis Cluster:** a `redis+cluster://` URL naming nodes of the cluster, described [below](#use-redis-cluster). This works the same with Valkey Cluster.

```bash
REFLEX_REDIS_URL='redis+sentinel://:data-password@sentinel-0:26379,sentinel-1:26379,sentinel-2:26379/mymaster/0?sentinel_password=sentinel-password'
```

The URL has the form `redis+sentinel://[[username]:password@]host[:port][,host[:port]...]/master-set[/db][?options]`; `rediss+sentinel://` reaches the Sentinels and the primary over TLS. A host without a port uses 26379. The credentials and database number belong to the primary and its replicas, and URL-encoding applies to special characters in them and in the master-set name. The Sentinels have options of their own:

| Option | Meaning |
| --- | --- |
| `sentinel_username`, `sentinel_password` | Credentials for Sentinels that require them (`requirepass` in the Sentinel configuration). |
| `sentinel_socket_timeout` | Seconds to wait for a Sentinel to connect and answer before asking the next one. Defaults to 1. |
| `min_other_sentinels` | Ignore a Sentinel that sees fewer other Sentinels, such as one cut off from the rest. Defaults to 0. |
| Any other option | A connection option for the primary, as in a `redis://` URL, for example `protocol=3`, `health_check_interval=10` or the `ssl_*` options. |

During a failover:

- Commands fail until the Sentinels promote a replica: for a primary that crashed, their `down-after-milliseconds` plus a few seconds to elect a leader and promote. A command that fails with a connection error, a timeout or a read-only reply is retried up to 8 times, waiting a jittered backoff of at most a second between attempts, about 3 to 6 seconds in all. Event handlers still waiting when the retries run out fail, and the states they had locked stay locked until `REFLEX_REDIS_LOCK_EXPIRATION` runs out.
- Reflex asks the Sentinels for the primary when it connects and about once per second per active client in each worker. Each subscription also checks once per second. Once they name a new primary, it closes its connections to the old one and retries their commands on the new one, including commands waiting for a primary that hangs or dropped off the network.
- The subscriptions that wake waiting event handlers and pass events between backends move to the new primary. Reflex sets `notify-keyspace-events` on each primary it subscribes on, since a promoted replica may lack it. Where `CONFIG SET` is disabled, set `notify-keyspace-events` to include `K$sgxe` on every node and `REFLEX_IGNORE_REDIS_CONFIG_ERROR=true`.

Redis Sentinel switchovers are uncoordinated. For planned switchovers on Valkey, such as rolling updates of the Redis nodes, use a coordinated failover (`SENTINEL FAILOVER <master-set> COORDINATED` in Valkey 9 and later): the primary stops taking writes until a replica has caught up and taken over, so no writes are lost. It still closes its client connections as it steps down, so commands can fail as described above, though only for about a second. In an uncoordinated failover, such as a plain `SENTINEL FAILOVER` or a network partition, the old primary keeps taking writes until the Sentinels demote it. Writes that Reflex sends there before it learns of the new primary are lost, about one to two seconds of them, and a state locked on the old primary at the time stays locked on the new one until its lock expires. `min-replicas-to-write` on the primary limits how long a primary cut off from its replicas accepts writes.

`REFLEX_REDIS_MAX_CONNECTIONS` caps the connections for commands. Each subscription holds one more connection to the primary, and each Sentinel client keeps connections to the Sentinels. Setting the pool's `max_connections` or `timeout` in a `redis+sentinel://` URL is an error: use `REFLEX_REDIS_MAX_CONNECTIONS` and `REFLEX_REDIS_POOL_TIMEOUT`.

### Use Redis Cluster

A Redis Cluster or Valkey Cluster spreads the keys over several primaries, each with its own replicas, and fails a primary over to one of them.

```bash
REFLEX_REDIS_URL='redis+cluster://:data-password@redis-0:6379,redis-1:6379,redis-2:6379'
```

The URL has the form `redis+cluster://[[username]:password@]host[:port][,host[:port]...][/0][?options]`; `rediss+cluster://` reaches the nodes over TLS. A host without a port uses 6379. Any listed node is enough to discover the cluster; list several so that Reflex can start while one is down. A host name that resolves to the nodes, such as a Kubernetes headless Service, stays where Reflex asks for the cluster's topology, so it finds the cluster even after every node got a new address. Reflex replaces the listed hosts with the nodes it discovers only when all of them are IP addresses; if any is a name, all of them stay. The credentials and options apply to every node, as in a `redis://` URL. A cluster has only database 0. Setting `REFLEX_REDIS_MAX_CONNECTIONS` or a `max_connections` option is an error: the cluster client cannot wait for a free connection, so a cap would fail the commands beyond it. It opens as many connections to a node as commands run there at once, and `REFLEX_REDIS_POOL_TIMEOUT` is ignored. Reflex connects to the addresses the nodes announce (`cluster-announce-ip` or `cluster-announce-hostname`), so they must be reachable from the backends.

Every key of a client token starts with the token in braces, a hash tag (`{token}_state.name`, `{token}_lock`), so that all of them are in one slot and the scripts and transactions that touch several of them run on one node. With a single server or Sentinel, the keys keep their names; moving an app between those and a cluster starts every session anew.

During a failover:

- Commands for the failed primary's slots fail until the cluster promotes a replica: its `cluster-node-timeout` plus about a second to elect one. A command that fails with a connection error or a timeout, or because the cluster reports it is down, is retried up to 8 times, waiting a jittered backoff of at most a second between attempts, about 3 to 6 seconds in all; with redis-py before 8.2, a pipeline that is no transaction waits a quarter second instead. Event handlers still waiting when the retries run out fail, and the states they had locked stay locked until `REFLEX_REDIS_LOCK_EXPIRATION` runs out.
- While commands are in flight, Reflex asks the cluster for its primaries about once a second. Commands waiting on a node that is no longer a primary and does not answer, such as one that hangs or dropped off the network, are retried on the new primary. A query for the topology through a listed host name that names no node, such as a Service's, is given up when it gets no answer for about two seconds, and asked of the nodes Reflex knows.
- The subscriptions that wake waiting event handlers listen on every primary, since each publishes the notifications of its own keys only, and follow failovers and primaries that join or leave. Reflex sets `notify-keyspace-events` on each primary it subscribes on; where `CONFIG SET` is disabled, set it to include `K$sgxe` on every node and `REFLEX_IGNORE_REDIS_CONFIG_ERROR=true`.

For planned switchovers, such as rolling updates of the nodes, run `CLUSTER FAILOVER` on a replica: its primary stops taking writes until the replica has caught up and taken over, so no writes are lost. A rolling restart that brings nodes back at new addresses, as in Kubernetes, needs redis-py 8.2.1 or later: earlier versions fail the first command of a client that was idle meanwhile, and Reflex warns once when a cluster client starts with one. Resharding moves the keys of a token with its slot; commands follow the redirects while the slot moves.

## Keep builds and state versions compatible

Use `uv` or another locking package manager to freeze dependencies across builds. Replicas sharing a state store must run compatible application code and state schemas.

- Compatible framework upgrades can preserve saved state; plan for session reset on downgrade/rollback and read the release notes for migration instructions.
- Changing stored base-variable names/types makes saved state incompatible. Changing defaults or method bodies does not change the saved-state schema hash.
- Rebuild and deploy the frontend alongside changes to fields, frontend computed-variable names/types or handler names. The frontend compatibility hash includes frontend computed variables and handler names; the saved-state schema hash does not.

See [self-hosting compatibility guidance](/docs/hosting/self-hosting/) for release-specific migration constraints.

## Use telemetry to choose the next change

Enable the optional `reflex-otel` instrumentor with a compatible SDK/exporter and verify data reaches the collector. Trace points and metrics remain inactive until configured. Start with the question you need to answer:

| Question | Measure and act |
| --- | --- |
| Is one handler slow, or is it waiting for state? | Compare event spans/`reflex.event.duration` with `reflex.state.acquire.duration`; shorten the handler or its lock-held work. |
| Are connections or payloads driving load? | Correlate `reflex.websocket.connections` and `reflex.websocket.message.size` with latency and replica count; reduce unnecessary events/payloads. |
| Is the report waiting or computing? | Measure queue wait and worker execution separately; increase worker capacity only when that is the bottleneck. |

Use service, region, deployment version and database role to locate the slow boundary. Database queries, queue publication and external workers need their own instrumentation; propagate trace context through the broker. Reflex does not automatically create those external spans. Verify one event-to-worker-to-database trace, set sampling/redaction rules, and keep sensitive payloads and high-cardinality job IDs out of metric labels. See [Reflex OpenTelemetry](/docs/api-reference/observability/) and [context propagation](https://opentelemetry.io/docs/languages/python/propagation/).

### Pin the telemetry combination

| Instrumentor release | Declared dependency floors |
| --- | --- |
| `reflex-otel==0.2.0` | Python >=3.11; `reflex-base >=0.10.0`. |

This release declares `opentelemetry-api >=1.30.0,<2.0` and instrumentation/ASGI instrumentation >=0.49b0,<1.0. These are dependency constraints, not certification of arbitrary SDK/exporter combinations. Lock the exact framework, instrumentor, SDK and exporter; verify backend and optional browser export together.

## Validate recovery under load

When scaling down, stop routing new connections to retiring backends, drain bounded work, and test reconnects to another healthy replica. Allow time for worker drain and recovery separately. There is no universal sessions-per-instance figure.

Here are example validation tasks for the components you choose to deploy. Run realistic sessions in production mode and record p50/p95 latency, errors, resource use, event rate, payload sizes, instance/process counts, queue delay and job completion:

- Add backends under load; check whether the database or Redis becomes the bottleneck.
- Remove the backend that accepted a report; reconnect elsewhere and retrieve the job/result.
- Restart a worker mid-job; verify redelivery/retry behavior and absence of duplicate side effects.
- Repeat a submission and interrupt queue publication; verify idempotency and recovery of pending outbox entries.
- Fail over Redis, through the provider-managed endpoint, Sentinel or Cluster; exercise locks, active sessions and reconnects, and check which writes survive under its persistence policy.
- Move a user between regions; verify session reset, authorization and recovery of durable jobs.
- Delay or disable a read replica; verify primary routing for fresh reads and bounded fallback.

### Turn Redis spikes into an action

Compare session Redis and cache separately over the affected time window. Use provider metrics or bounded diagnostics such as `INFO memory`, `INFO clients`, `INFO commandstats` and `SLOWLOG GET 20` through authorized operator access.

| Signal | Next action |
| --- | --- |
| Memory, key count or evictions growing | Reduce per-session datasets/history; bound cache TTLs and monitor state eviction. |
| CPU/commands rise with event or polling rate | Reduce duplicate events/polling and limit cache refill concurrency before adding more clients. |
| Connections rise after scaling | Check process counts, pool limits, client reuse and reconnect backoff. |
| Latency tracks long-held state locks | Move slow work to the background/worker path; increasing timeouts does not add throughput. |

`SLOWLOG` excludes network latency and may expose private arguments; redact before sharing. A `noeviction` policy rejects new writes at the memory limit. See [Redis diagnostics](https://redis.io/docs/latest/commands/info/) and [eviction policies](https://redis.io/docs/latest/develop/reference/eviction/).
