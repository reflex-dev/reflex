---
meta_description: Tell where a reflex-workflow run is from its row, find failed and waiting runs with SQL, keep a history of each run's step attempts, and trace them with OpenTelemetry.
---

# Inspecting Runs

To diagnose a stalled run, query its row first. Check for a pending event or unfinished children before interpreting an empty `next_step`. For past failures, [record an attempt history](#keep-an-attempt-history) or [trace individual attempts](#trace-step-attempts).

## Read a run's state

The [columns the mixin adds](/docs/workflows/defining-workflows/#columns-the-mixin-adds) tell you where a run is:

| The run is | When |
| --- | --- |
| Scheduled | `next_step` is set and `wake_at` is in the future. |
| Due | `next_step` is set and `wake_at` has passed. |
| Running | `claimed_until` is in the future. |
| Retrying | `next_step` is set and `attempts` is above zero. `last_error` holds the latest error. |
| Waiting for an event | `waiting_for` is set. `wake_at` is the deadline, if there is one. |
| Waiting for its children | `children_left` is above zero. |
| Finished | `next_step` and `waiting_for` are both `NULL`, and `last_error` is `NULL`. |
| Failed | `next_step` and `waiting_for` are both `NULL`, and `last_error` is set. |

````md guide-callout tip
### Check pending waits first

When `waiting_for` is set, `next_step` may refer to the timeout handler. When `children_left` is positive, `next_step` names the join step, but the parent waits for its children to finish before running it.
````

These columns describe the engine's view of the run. For your app's view, such as "awaiting approval" or "shipped", keep a status column of your own and set it in your steps. It reads better in your UI, and it can tell apart outcomes that look the same to the engine, such as a run that was cancelled and one that finished.

## Find runs that need attention

Query the mixin's columns with `Workflow.by` or with your own sessions.

Runs that gave up after their last retry:

```python
failed = await Invoice.by(
    Invoice.next_step.is_(None),
    Invoice.waiting_for.is_(None),
    Invoice.last_error.is_not(None),
).all()
```

Runs that are failing right now and will retry:

```python
retrying = await Invoice.by(Invoice.attempts > 0, Invoice.next_step.is_not(None)).all()
```

Runs that have been due for more than ten minutes without a worker taking them:

```python
from datetime import timedelta

from sqlalchemy import func, or_

stuck = await Invoice.by(
    Invoice.next_step.is_not(None),
    Invoice.wake_at < func.now() - timedelta(minutes=10),
    or_(Invoice.claimed_until.is_(None), Invoice.claimed_until < func.now()),
).all()
```

A due run that no worker takes usually means its step is in a [lane](/docs/workflows/concurrency/#route-steps-to-dedicated-workers) that no running worker serves, its group is at its [limit](/docs/workflows/concurrency/), or no worker is running at all.

To retry failed runs once you have fixed the cause, use [`run`](/docs/workflows/runs/#run-a-step-now).

## Keep an attempt history

The row shows where a run is now. To see how it got there, map an attempt history table onto your base:

```python
from reflex_workflow import AttemptLog


class WorkflowAttempt(Base, AttemptLog):
    __tablename__ = "workflow_attempt"
```

Generate a migration, and the engine writes a row for each attempt whose result it commits, in every workflow. Read a run's history, most recent first, with `history`:

```python
for attempt in await invoice.history():
    print(
        attempt.step, attempt.attempt, attempt.outcome, attempt.error, attempt.took_ms
    )
```

`history` returns the 50 most recent attempts by default; pass `limit` to change that. Each row has these columns:

| Column | Holds |
| --- | --- |
| `workflow` | The workflow's table name. |
| `run` | The run's primary key, as a JSON list. |
| `step` | The step that ran. |
| `attempt` | Which attempt of that step it was, starting at 1. |
| `outcome` | `ok`, `retry` if the step failed and will be retried, or `failed` if it failed for the last time. |
| `error` | The error, for an attempt that failed. |
| `took_ms` | How long the step took, in milliseconds. |
| `finished_at` | When the attempt finished. |

The engine writes each history row in the same transaction as the step's result, so the history records exactly the outcomes that changed the run. It isn't a log of every execution: an attempt whose result was discarded, because the run had moved on or its worker stopped before committing, leaves no row, even if its step ran and called other services.

The engine never reads this table, so you can prune it on any schedule, for example with a [scheduled](/docs/workflows/schedules/) workflow that deletes old rows. An app can map one history table, and if you don't map one, the engine writes no history and `history` returns an empty list.

## Trace step attempts

With [`reflex-otel`](/docs/api-reference/observability/) installed and instrumented, every attempt of a step is an OpenTelemetry span. There is nothing to configure in `reflex-workflow`: `ReflexInstrumentor().instrument()` turns the spans on, and without it the engine doesn't import `opentelemetry` at all.

Each span is named `<table>.<step>`, such as `invoice.charge`, and starts a new trace, because a step runs on whichever worker claims it, possibly long after it was scheduled. Instead of nesting under the code that scheduled the step, the span links to it: the `start`, `run`, or `deliver` call that scheduled it, or the step that returned it. That call is a span of its own inside your event handler's or request's span, so your tracing backend can follow the links from a button click to every step it led to.

A span carries these attributes:

| Attribute | Holds |
| --- | --- |
| `reflex.workflow.table` | The workflow's table name. |
| `reflex.workflow.step` | The step that ran. |
| `reflex.workflow.attempt` | Which attempt of that step it was, starting at 1. |
| `reflex.workflow.lane` | The step's [lane](/docs/workflows/concurrency/#route-steps-to-dedicated-workers), if it has one. |
| `reflex.workflow.outcome` | `ok`, `retry`, or `failed`, as in the attempt history, or `fenced` if the result was discarded because the run had moved on. |
| `reflex.workflow.claim.delay` | Seconds the row had been due with no worker holding it before this claim: from the later of its due time and the end of the lease the claim replaced. A row claimed for an event it held reads 0. |
| `reflex.workflow.reclaimed` | `true` when the claim took the row over from a lease whose step did not finish: the worker died, overran its lease, or cancelled the step while shutting down. The step usually runs again under the same attempt number, though a `run`, `deliver`, or `cancel` while that lease was still live can also set it on a step's first run. |
| `error.type` | The exception's type, for an attempt that raised. |
| `reflex.workflow.next.kind` | What the attempt left the run to do next: `step` (runs now), `wake` (runs after a delay), `wait` (for an event), `repeat` (on a schedule), `fan_out` (waits for children), `retry`, or `stop`. A wait whose event was already held is `step`, since the run is due at once and runs the event's step. |
| `reflex.workflow.next.step` | The step that runs next: the one returned, the event's step for a wait that already has its event, the timeout step of a wait, the step that joins a fan-out, or the step being retried. |
| `reflex.workflow.next.delay` | Seconds until it runs: the delay, the wait's timeout, the schedule's interval, or the retry's backoff. |
| `reflex.workflow.next.at` | When a cron or custom schedule runs next, in ISO 8601 and in UTC. A naive time from a custom schedule is given as returned, without a timezone, and a value that is not a time as its string. |
| `reflex.workflow.wait.step` | The step a delivered event runs, for an attempt that returned a wait, including one whose event was already held (recorded alongside `next.kind` `step`). |
| `reflex.workflow.schedule.kind` | `interval`, `cron`, or `custom`, for a repeat. |
| `reflex.workflow.schedule.expression` | The cron expression, for a cron schedule. |
| `reflex.workflow.children` | How many children a fan-out started. |
| `reflex.workflow.run` | The run's primary key as a JSON array in column order, with identifiers on. |
| `reflex.workflow.parent.table`, `reflex.workflow.parent.run` | The run that fanned this one out, with identifiers on: its table name as a string, and its primary key as a JSON array in column order. |
| `reflex.workflow.event.key` | The key of the event the attempt runs, when it was delivered with one, with identifiers on. |

The `next.*`, `wait.step`, `schedule.*` and `children` attributes are recorded once the attempt's result has been committed, so a `fenced` attempt has none of them. An attempt that raised also records the exception on its span, and a `retry` or `failed` outcome marks the span as an error. Unlike the attempt history, spans also cover attempts whose result was discarded. Step arguments and row columns are never recorded, beyond what an exception's message quotes, unless you turn on identifiers with `ReflexInstrumentor().instrument(workflow_identifiers=True)` or `OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS=true`, which adds the `run`, `parent.*` and `event.key` attributes above. With identifiers on in the process that calls `deliver`, an event applied to a waiting run keeps its key with the step's stored arguments, so the worker's span can name it.

Workers also record the `reflex.workflow.claim.delay` histogram (seconds, by `reflex.workflow.table`) and the `reflex.workflow.claims` counter, by `reflex.workflow.table` and `reflex.workflow.result`: `executed` when the claimed step started, `stale` when the row moved on after the claim (a `run`, `deliver` or `cancel`, or another worker reclaiming it after the lease expired), or `missing` when the row was deleted.

## Trace and count starts, deliveries and cancels

Each call to `start`, `run`, `deliver`, or `cancel` is also a span, inside the span of the handler or request that made it. Following the OpenTelemetry messaging conventions, where a scheduled step is the message, it is named `<operation> <table>`, such as `deliver invoice`, and carries:

| Attribute | Holds |
| --- | --- |
| `messaging.system` | `reflex_workflow`. |
| `messaging.operation.name` | `start`, `run`, `deliver`, or `cancel`. |
| `messaging.operation.type` | `send`, for the three that schedule a step. A `cancel` schedules nothing and has none. |
| `messaging.destination.name`, `reflex.workflow.table` | The workflow's table name. |
| `reflex.workflow.step` | The step the call schedules. A `cancel` has none. |
| `reflex.workflow.started` | For `start`, whether a new run was started, or false if it already existed. |
| `reflex.workflow.rows` | For `run`, `deliver`, and `cancel`, how many runs matched or accepted the event. |
| `reflex.workflow.restart` | For `deliver`, its `restart` argument. |
| `reflex.workflow.run` | For a `start` that created its run, the run's primary key, with identifiers on in the calling process. |
| `reflex.workflow.event.key` | For a `deliver` given a `key`, that key, with identifiers on in the calling process. |
| `error.type` | The exception's type, for a call that raised. |

The `reflex.workflow.operations` counter counts every call by `messaging.operation.name`, `reflex.workflow.table`, `reflex.workflow.step`, and `reflex.workflow.result`: `started` or `exists`, `matched` or `none`, `accepted` or `refused`, or `error` for a call that raised, which also carries `error.type`. It records through the `meter_provider` you pass to `ReflexInstrumentor().instrument()`.
