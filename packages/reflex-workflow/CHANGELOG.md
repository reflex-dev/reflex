## v0.2.1 (2026-12-16)

### Features

- `Workflow.by(...)` logs a warning, once per process, when it looks up runs by a column the model declares no index on, naming the column to give `index=True`. ([#8207](https://github.com/reflex-dev/reflex/issues/8207))

### Performance

- Claiming work no longer slows down as a backlog builds: a claim reads about as many rows as it takes instead of sorting everything that is due, and a worker running all the steps it may no longer queries the database each time it is woken. With tens of thousands of runs waiting, workers put a small fraction of the previous load on the database. Each workflow table gains two indexes, `ix_<table>_held_due` for runs holding a delivered event and `ix_<table>_on_time` for runs due on a schedule; generate and apply a migration to create them. ([#8201](https://github.com/reflex-dev/reflex/issues/8201))
- A step now costs the database three round trips instead of seven: the claim reads the runs it took, so a step no longer opens a transaction of its own to load its row, and a step that returns the next one announces it in the statement that commits it. A claim costs two more round trips than before for all the runs it takes together, or two more for each group it takes from under a `Limit`. A workflow with a relationship loaded along with its rows, such as `lazy="joined"`, is not read back: its claims cost what they did, and each step still reads its own run. ([#8204](https://github.com/reflex-dev/reflex/issues/8204))

### Miscellaneous

- With telemetry on, a worker running all the steps it may refreshes the `reflex.workflow.next_due` gauge once per `poll_interval`, so work that arrives while its steps run still reads as due. ([#8206](https://github.com/reflex-dev/reflex/issues/8206))


## v0.2.0 (2026-12-07)

### Features

- `run_workflows` and `connect_workflows` take a `Database` as well as a SQLAlchemy session factory: an object whose `transaction()` yields a connection that runs SQL text, so the engine runs on whatever driver and pool the application already has. SQLAlchemy still compiles the statements and loads the rows, so a step sees the same row on either. A `Database` with a `listen(channel)` method lets workers hear new work at once instead of polling. `reflex_workflow.execute(connection, insertion(...))` starts a run in a transaction the application holds, on either kind, and `announce` tells the workers. Passing a session factory works as before, including as `session_factory=`. ([#8099](https://github.com/reflex-dev/reflex/issues/8099))
- Each `start`, `run`, `deliver` and `cancel` is traced as a span named `<operation> <table>` after the OpenTelemetry messaging conventions, carrying the `messaging.*` attributes, whether the run was started, how many runs matched or accepted the event, and whether a delivery restarts finished runs. Every call is counted on a `reflex.workflow.operations` counter by its result, with a result of `error` and an `error.type` for a call that raised. A step's span now links to the call that scheduled it rather than to the whole handler around that call. ([#8111](https://github.com/reflex-dev/reflex/issues/8111))
- With OpenTelemetry enabled, workers record how long each claimed step had been due (the `reflex.workflow.claim.delay` histogram, also on the attempt's span) and count claims by outcome (`reflex.workflow.claims`); `reflex_workflow.otel.enable()` takes a `meter_provider`. See the reflex-otel README for details. ([#8112](https://github.com/reflex-dev/reflex/issues/8112))
- A step attempt's span now says what the run was left to do next: run another step, wake after a delay, wait for an event, repeat on a schedule, fan out, retry, or stop, along with the step, delay or time, schedule, and child count. A wait whose event had already arrived is recorded as running that event's step, since the run is due at once. The README's "Tracing" section is now "Telemetry" and lists every attribute, as does the "Inspecting runs" page. ([#8113](https://github.com/reflex-dev/reflex/issues/8113))
- With reflex-otel instrumented, workers record metrics on the `reflex_workflow` meter: `reflex.workflow.step.duration` per step attempt, `reflex.workflow.step.active` for the step attempts in progress, and `reflex.workflow.next_due` for how long until the next run comes due. `reflex_workflow.otel.enable()` takes a `meter_provider`, and a stopping worker exports its spans and metrics before it returns. ([#8114](https://github.com/reflex-dev/reflex/issues/8114))
- With reflex-otel instrumented, workers report `reflex.workflow.run.count`: each workflow table's unfinished runs counted by state (running, due, waiting, scheduled, parked; each run in one), in the background once per `max_idle_interval`, or ten seconds after a step started or finished. Every worker reports the whole table, so combine instances with max, not sum. Finished runs are not counted. ([#8116](https://github.com/reflex-dev/reflex/issues/8116))
- Every step attempt whose result landed writes one `INFO` record on the `reflex_workflow.attempts` logger, `<table>.<step> attempt <n>: <outcome>`, with the event name `reflex.workflow.attempt` and, as extras, the attributes the attempt's span ends with, built once for both: its identity, outcome, `error.type`, what it left the run to do next, and with identifiers on, its run, parent and event key. A log pipeline can follow a workflow without tracing. The reflex CLI's terminal shows it only at `--loglevel debug`; the reflex-otel log bridge exports it at `INFO`. A span, logging filter or handler that raises on it is logged and never fails the attempt. ([#8117](https://github.com/reflex-dev/reflex/issues/8117))
- Step attempt spans can now name the run they belong to (`reflex.workflow.run`), the run that fanned it out (`reflex.workflow.parent.table` and `reflex.workflow.parent.run`), and the key of the event they run (`reflex.workflow.event.key`). These are off by default; turn them on with `reflex_workflow.otel.enable(identifiers=True)`, which `reflex-otel` does for you when asked. With identifiers on in the process that calls `deliver`, an event applied straight to a waiting run stores its key with the step's arguments so the worker's span can name it; with them off, nothing more is stored than before. ([#8118](https://github.com/reflex-dev/reflex/issues/8118))
- With OpenTelemetry enabled, an attempt whose claim took the row over from a lease whose step did not finish (an expired lease, or a step cancelled at shutdown, which now ends its lease instead of clearing it) carries `reflex.workflow.reclaimed=true` on its span, and the claim delay counts from when that lease ended. See the reflex-otel README for the cases it also marks. ([#8119](https://github.com/reflex-dev/reflex/issues/8119))

### Bug Fixes

- A worker no longer counts the leases on the steps it is running when it works out how long to sleep, so it stops waking early for a lease it renews itself and `on_idle` no longer reports that lease's expiry. Other workers still wait for it. ([#8114](https://github.com/reflex-dev/reflex/issues/8114))


## v0.1.1 (2026-11-23)

### Features

- `start(first, key=Model.column)` keys a run on one unique column: `False` then means exactly "a run with this key already exists", and a clash on any other unique column raises `RunConflict`, which names the constraint when the database driver reports it. Without `key=`, `start` behaves as before. ([#7925](https://github.com/reflex-dev/reflex/issues/7925))


## v0.1.0 (2026-11-17)

First release. `reflex-workflow` runs durable workflows on Postgres: each workflow is a SQLAlchemy table, each row is a run, and workers in your app claim due rows and run their steps. Requires Python 3.11 or newer and SQLAlchemy 2.0.20 or newer. The [documentation](https://reflex.dev/docs/workflows/overview/) covers defining workflows, running workers, and how the engine works.

### Features

- Define a workflow by mixing `Workflow` into a SQLAlchemy model and marking methods with `@step`. A step returns what runs next: another step, `wake_in(step, delay)`, `wait_for(step, ...)`, `every(step, schedule)`, `fan_out(children, then=step)`, or `None` to stop. `@step(retries=N, backoff=...)` retries a failing step with doubling backoff.
- Start and control runs with `await Model(...).start(step)`, `Model.by(...).run(step)`, `.deliver(event)`, and `.cancel()`. Starting a row that hits a unique constraint starts nothing, so a key never starts two runs.
- Wait for outside events: a step returns `wait_for(step, timeout=..., on_timeout=...)` and `deliver(step(args), key=...)` hands the event to every matching run that is waiting for it. A `key` makes delivery idempotent, and `restart=True` lets a finished run take the event by starting again.
- Run a step on a schedule with `every(step, interval)` or `every(step, Cron("0 9 * * MON-FRI", "America/Los_Angeles"))`.
- Fan out with `fan_out(children, then=step)`: the children run as ordinary runs with their own retries, the parent continues when the last one finishes, and `self.children(Child)` reads them back.
- Cap concurrency and rate per group with `__workflow_limit__ = Limit(by="customer", at_most=3, rate=60, per=timedelta(minutes=1))`, counted across every worker. Rates use a table the application maps with `RateBucket`.
- Pin steps to dedicated workers with `@step(lane="media")` and `run_workflows(..., lanes=["media"])`.
- Record what each step attempt did by mapping `AttemptLog`, then read it with `await run.history()`.
- Set up a process that starts runs and delivers events without running steps with `connect_workflows(Session)`.
- Workers pick up new runs and events at once through Postgres `LISTEN`/`NOTIFY`, with polling as the fallback. `run_workflows(on_idle=...)` and `reflex_workflow.wake(timeout)` let a platform wake a deployment that suspends when idle, and `run_workflows(suspends_when_idle=True)` keeps an idle worker from holding a database such as Neon awake.
- Models on a `MappedAsDataclass` base import `Workflow`, `AttemptLog`, and `RateBucket` from `reflex_workflow.dataclass` instead.
- Trace every step attempt with OpenTelemetry when `reflex-otel` is instrumented. Step arguments and row columns are never recorded.
