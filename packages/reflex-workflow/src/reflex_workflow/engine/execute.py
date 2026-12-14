"""Running a claimed step and committing its result."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import datetime
import functools
import logging
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Literal

from sqlalchemy import String, case, func, insert, literal, null, select, update
from sqlalchemy.dialects.postgresql import JSONB

from reflex_workflow import model, otel
from reflex_workflow.engine import handles, notify, rows
from reflex_workflow.engine.database import Transaction
from reflex_workflow.engine.runtime import Runtime
from reflex_workflow.model import (
    PARENT_FAN_OUT,
    PARENT_KEY,
    PARENT_TABLE,
    REGISTRY,
    TAKEN_KEY,
    Call,
    Child,
    Every,
    FanOut,
    Schedule,
    Step,
    Wait,
    WakeIn,
    Workflow,
    as_call,
    check_call,
    remember,
)

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement

logger = logging.getLogger(__name__)

# A step that returns another step runs it straight away.
NO_DELAY = datetime.timedelta()

# What a step's return value leaves the run to do.
TransitionKind = Literal["step", "wake", "wait", "repeat", "fan_out", "stop"]


class _Fenced(Exception):  # noqa: N818
    """Raised to roll back a commit another worker's claim has fenced."""


def _fence_unless(landed: bool) -> None:
    """Roll back the transaction a fenced commit is in.

    Args:
        landed: Whether the commit landed.

    Raises:
        _Fenced: If it did not.
    """
    if not landed:
        raise _Fenced


@dataclasses.dataclass(frozen=True, slots=True)
class Scheduled:
    """What a step's return value means for the row.

    Attributes:
        kind: Which transition the step returned.
        call: The step to run when the delay passes, or on timeout while waiting.
        delay: How long until that step runs; None means never on its own.
        waiting_for: The step a delivered event runs, when the row is waiting.
        repeat: The schedule the step repeats on, if it does.
        children: The runs to start, when the step fanned out to them.
    """

    kind: TransitionKind
    call: Call[Any] | None
    delay: datetime.timedelta | None
    waiting_for: str | None = None
    repeat: Schedule | None = None
    children: tuple[Child, ...] | None = None


def resolve(cls: type[Workflow], transition: object) -> Scheduled:
    """Turn a step's return value into what the row should do next.

    Args:
        cls: The workflow class.
        transition: What the step returned.

    Returns:
        The scheduling the transition asks for.

    Raises:
        TypeError: If the return value is not a valid transition.
    """
    if transition is None:
        return Scheduled("stop", None, None)
    if isinstance(transition, Wait):
        if transition.on_timeout is not None:
            check_call(cls, transition.on_timeout)
        if cls.__workflow_steps__.get(transition.then.name) is not transition.then:
            msg = f"{transition.then!r} is not a step of {cls.__qualname__}."
            raise TypeError(msg)
        return Scheduled(
            "wait", transition.on_timeout, transition.timeout, transition.then.name
        )
    if isinstance(transition, FanOut):
        check_call(cls, transition.then)
        # No delay parks the row: next_step is set, but nothing wakes it until
        # the last child does.
        return Scheduled(
            "fan_out", transition.then, None, None, None, transition.children
        )
    if isinstance(transition, Every):
        check_call(cls, transition.call)
        return Scheduled("repeat", transition.call, None, None, transition.schedule)
    if isinstance(transition, WakeIn):
        call, delay = transition.call, transition.delay
    elif isinstance(transition, (Call, Step)):
        call, delay = as_call(transition), datetime.timedelta()
    else:
        msg = (
            "A step must return a step call, wake_in(...), wait_for(...), "
            f"every(...), or None; got {transition!r}."
        )
        raise TypeError(msg)
    check_call(cls, call)
    return Scheduled("step" if delay == NO_DELAY else "wake", call, delay)


async def invoke(
    row: Workflow, current: str, stored: dict[str, Any] | None
) -> Scheduled:
    """Call the row's scheduled step with its stored arguments.

    Args:
        row: The detached row.
        current: Name of the step to call.
        stored: The step's arguments as stored in ``next_args``.

    Returns:
        The scheduling its return value asks for.

    Raises:
        LookupError: If the row names a step its class no longer has.
    """
    cls = type(row)
    step = cls.__workflow_steps__.get(current)
    if step is None:
        msg = f"{current!r} is not a step of {cls.__qualname__}."
        raise LookupError(msg)
    stored = stored or {}
    result = await step.fn(row, *stored.get("args", ()), **stored.get("kwargs", {}))
    return resolve(cls, result)


def repeats(cls: type[Workflow], interval: datetime.timedelta) -> ColumnElement[Any]:
    """Build the next time on a fixed schedule, counting from the last one.

    Counting from ``wake_at`` rather than from now keeps the schedule on its grid
    however long the step took. Occurrences missed while nothing ran collapse into
    one, because the count skips ahead to the first time still in the future.

    Args:
        cls: The workflow class.
        interval: How long between runs.

    Returns:
        The next time to run.
    """
    anchor = func.coalesce(cls.wake_at, func.now())
    seconds = interval.total_seconds()
    elapsed = func.extract("epoch", func.now() - anchor) / seconds
    # Built from seconds rather than multiplying an interval by a number, which
    # SQLAlchemy 2.1 deprecates and a later release refuses outright.
    return anchor + func.make_interval(
        0, 0, 0, 0, 0, 0, seconds * func.greatest(1, func.ceil(elapsed))
    )


def schedule(cls: type[Workflow], scheduled: Scheduled) -> dict[str, Any]:
    """Turn scheduling into the row columns that express it.

    Args:
        cls: The workflow class.
        scheduled: What the step asked for.

    Returns:
        Values for the scheduling columns; a schedule the database cannot work out
        on its own leaves ``wake_at`` for the caller to fill in.
    """
    call, delay, repeat = scheduled.call, scheduled.delay, scheduled.repeat
    if scheduled.children is not None:
        # Filled in once the children are in, because how many were actually
        # started is what the row waits for.
        wake_at = None
    elif isinstance(repeat, datetime.timedelta):
        wake_at = repeats(cls, repeat)
    elif repeat is not None:
        wake_at = None
    else:
        wake_at = func.now() + delay if call is not None and delay is not None else None
    return {
        "next_step": call.step.name if call is not None else None,
        "next_args": call.encode() if call is not None else None,
        "wake_at": wake_at,
        "waiting_for": scheduled.waiting_for,
    }


def stop() -> dict[str, Any]:
    """Build the columns that leave a row doing nothing.

    Returns:
        Values that clear everything scheduled.
    """
    return {
        "next_step": None,
        "next_args": None,
        "wake_at": None,
        "waiting_for": None,
    }


def backoff_for(spec: Step[Any, Any], attempts: int) -> datetime.timedelta:
    """Return how long to put off an attempt that failed.

    Each retry waits twice as long as the one before it, up to the step's cap.
    Doubling without one passes what a timestamp can hold, and what a timedelta
    can hold before that, so a step with many retries would stop being retried
    and start failing to record that it had.

    Args:
        spec: The step being retried.
        attempts: How many attempts have failed, this one included.

    Returns:
        The delay before the next attempt.
    """
    limit = spec.max_backoff
    if spec.backoff <= NO_DELAY or spec.backoff >= limit:
        return min(spec.backoff, limit)
    # Held to what fits inside the cap rather than to a count of doublings: the
    # doubling that passes a cap near the largest timedelta would overflow on
    # its way to being capped.
    fits = limit // spec.backoff
    return spec.backoff * min(2 ** min(attempts - 1, fits.bit_length()), fits)


def after_failure(
    spec: Step[Any, Any] | None,
    current: str,
    stored: dict[str, Any] | None,
    attempts: int,
) -> tuple[dict[str, Any], str]:
    """Build the columns that record an attempt having failed.

    Args:
        spec: The step that failed, when its class still declares it.
        current: The step's name.
        stored: The arguments it was called with.
        attempts: How many attempts have failed, this one included.

    Returns:
        The scheduling columns, and the outcome to record.
    """
    if spec is not None and attempts <= spec.retries:
        next_args = stored
        if otel.enabled:
            # The retry links to this attempt.
            next_args = otel.stamp(dict(stored or {}))
        return {
            "next_step": current,
            "next_args": next_args,
            "wake_at": func.now() + backoff_for(spec, attempts),
            "waiting_for": None,
        }, "retry"
    return stop(), "failed"


def settle_event(
    cls: type[Workflow],
    values: dict[str, Any],
    taken: str | None = None,
    repeating: bool = False,
) -> None:
    """Decide what becomes of an event held for a wait, as the commit finds it.

    The event a step was run for left the column when its claim took it, so
    whatever the column holds now arrived while the step ran, for the run's next
    wait. It stays only while the row can still take it: it is for the wait this
    step just armed, or the row is still stepping toward one. Judged against the
    column rather than what was read, since a delivery may have landed while the
    step ran.

    A run going round a schedule is not stepping toward a wait, and an event left
    held on one is held for good: it never runs, and it refuses every event after
    it. Such a run keeps no event, so a caller told the delivery was refused can
    send it again.

    The key of the event this attempt ran, if its claim took one, is remembered
    here, as this attempt commits: an event moved past before its step ran was
    never taken, and a resend of it has to be allowed.

    Args:
        cls: The workflow class.
        values: The columns being written, which this adds ``pending_event`` to.
        taken: The key of the event this attempt ran, if it ran one with a key.
        repeating: Whether the step asked to run again on a schedule.
    """
    if taken is not None:
        values["recent_event_keys"] = remember(cls, taken)
    waiting = values["waiting_for"]
    if waiting is None and (values["next_step"] is None or repeating):
        values["pending_event"] = null()
    elif waiting is not None:
        values["pending_event"] = case(
            (cls.pending_event["step"].astext == waiting, cls.pending_event),
            else_=null(),
        )
        # An event already held for the wait being armed makes the row due now,
        # rather than leaving it behind every run with a nearer deadline.
        values["wake_at"] = case(
            (cls.pending_event["step"].astext == waiting, func.now()),
            else_=values["wake_at"],
        )


def is_finished(values: dict[str, Any]) -> bool:
    """Report whether the columns a step committed leave the run with nothing to do.

    Args:
        values: The scheduling columns being written.

    Returns:
        Whether the run is over.
    """
    return values["next_step"] is None and values["waiting_for"] is None


async def start_children(
    tx: Transaction, row: Workflow, children: tuple[Child, ...], fan_out: int
) -> int:
    """Start a run's children, skipping the ones that are already there.

    Args:
        tx: The transaction the parent is committing in.
        row: The parent row.
        children: The runs to start.
        fan_out: The version the parent commits this fan-out at. A child counts
            toward its parent only while the parent is still at that version,
            so one that finishes after the parent moved on is not counted.

    Returns:
        How many were started by this call.
    """
    parent = {**row.as_parent(), PARENT_FAN_OUT: fan_out}
    started = 0
    tables: set[str] = set()
    for entry in children:
        stmt = handles.child_insertion(entry.row, entry.first, parent)
        if (await tx.execute(stmt)).first() is not None:
            started += 1
            tables.add(type(entry.row).__tablename__)
    for table in sorted(tables):
        await notify.announce(tx, table)
    return started


async def finish_child(tx: Transaction, parent: dict[str, Any]) -> None:
    """Count one child as done, and wake the parent when it was the last.

    The count and the wake-up are one statement, so two children finishing at
    the same moment cannot both read "one left" and leave the parent asleep.

    Args:
        tx: The transaction the child is committing in.
        parent: The table and primary key the child points at.

    Raises:
        LookupError: If the parent's table is no longer a workflow.
    """
    cls = REGISTRY.get(parent[PARENT_TABLE])
    if cls is None:
        msg = f"{parent['table']!r} is not a workflow table."
        raise LookupError(msg)
    remaining = cls.children_left - 1
    await tx.execute(
        update(cls)
        .where(
            *rows.pk_filter(cls, parent[PARENT_KEY]),
            # Still joining the fan-out this child belongs to, and still owed a
            # child: a child run again after it finished, or one whose parent was
            # moved on and may have fanned out again, counts for nothing. The
            # version is left alone so every child of the fan-out still matches;
            # nothing else can touch a parked parent, and its claim bumps it.
            # A pointer without the fan-out's version predates children naming
            # it, and no longer knows which join it counts toward: it counts
            # toward none, rather than possibly toward the wrong one.
            cls.wf_version == parent.get(PARENT_FAN_OUT),
            cls.children_left > 0,
        )
        .values(
            children_left=remaining,
            # The last one to finish is the one that makes the parent due.
            wake_at=case((remaining <= 0, func.now()), else_=cls.wake_at),
        )
        .execution_options(synchronize_session=False)
    )


async def record_attempt(
    tx: Transaction,
    cls: type[Workflow],
    pk: list[Any],
    attempt: dict[str, Any],
) -> None:
    """Write what this attempt did, in the transaction that commits it.

    An attempt and its record land together, so history never shows a step that
    did not happen and never misses one that did.

    Args:
        tx: The transaction the step is committing in.
        cls: The workflow class.
        pk: The row's primary key values.
        attempt: The step, number, outcome, error and duration.
    """
    if model.ATTEMPTS is None:
        return
    await tx.execute(
        insert(model.ATTEMPTS).values(
            workflow=cls.__tablename__,
            run=rows.json_pk(pk),
            finished_at=func.now(),
            **attempt,
        )
    )


@dataclasses.dataclass(slots=True)
class Lease:
    """The lease a running step holds on its row, as it last wrote it.

    Attributes:
        until: When it runs out; the value is also what identifies it, since
            every claim and renewal writes a new one.
    """

    until: datetime.datetime | None


async def release(
    runtime: Runtime,
    cls: type[Workflow],
    pk: list[Any],
    lease: Lease,
    *,
    interrupted: int | None = None,
) -> None:
    """Give back the lease of a step whose commit was fenced.

    An event applied while a step runs moves the run on but leaves the step's
    lease in place, so nothing else runs the row while the step might still be
    acting. Once it is done the lease is its own to give back, and only its own:
    a worker that took the row over has written a lease of its own.

    Args:
        runtime: The running engine.
        cls: The workflow class.
        pk: The row's primary key values.
        lease: The lease the step held.
        interrupted: The version the claim wrote, when the step was cancelled
            before it finished. If the row is still at it, its lease is ended
            now rather than cleared: the row is claimable either way, and the
            next claim reads the step as taken over and counts its delay from
            here. A row ``run``, ``deliver`` or ``cancel`` moved on meanwhile
            is not that step's to repeat, so its lease is cleared as usual.
    """
    ended = (
        null()
        if interrupted is None
        else case((cls.wf_version == interrupted, func.now()), else_=null())
    )
    async with runtime.store.writing() as tx:
        released = (
            await tx.execute(
                update(cls)
                .where(*rows.pk_filter(cls, pk), cls.claimed_until == lease.until)
                .values(claimed_until=ended)
                .returning(cls.wf_version)
                .execution_options(synchronize_session=False)
            )
        ).first()
        if released is not None:
            await notify.announce(tx, cls.__tablename__)
    if released is not None:
        runtime.wake.set()


async def keep_lease(
    runtime: Runtime, cls: type[Workflow], pk: list[Any], version: int, lease: Lease
) -> None:
    """Extend a claim while its step runs, so a slow step isn't claimed twice.

    Args:
        runtime: The running engine.
        cls: The workflow class.
        pk: The row's primary key values.
        version: The row version the claim is for.
        lease: The lease the step holds, updated with each renewal.
    """
    # Most steps are done before the first renewal is due, so the statement is
    # built only once one is.
    await asyncio.sleep(runtime.lease.total_seconds() / 3)
    stmt = (
        update(cls)
        .where(*rows.pk_filter(cls, pk), cls.wf_version == version)
        .values(claimed_until=func.now() + runtime.lease)
        .returning(cls.claimed_until)
        .execution_options(synchronize_session=False)
    )
    while True:
        try:
            async with runtime.store.writing() as tx:
                renewed = (await tx.execute(stmt)).scalar_one_or_none()
            if renewed is not None:
                lease.until = renewed
        except Exception:
            logger.exception(
                "reflex_workflow could not extend a lease on %s", cls.__qualname__
            )
        await asyncio.sleep(runtime.lease.total_seconds() / 3)


def unjoin(cls: type[Workflow]) -> ColumnElement[Any]:
    """Build the parent pointer a child keeps once it has been counted.

    The pointer stops naming the fan-out it counted toward, while still naming
    the run it belongs to, which is all ``children()`` reads it for.

    Args:
        cls: The child's workflow class.

    Returns:
        The new value for ``parent``.
    """
    return cls.parent.op("-", return_type=JSONB)(literal(PARENT_FAN_OUT, String))


async def wake_on_schedule(
    tx: Transaction,
    repeat: Callable[[datetime.datetime], datetime.datetime],
    values: dict[str, Any],
) -> Exception | None:
    """Fill in a wake time only Python can work out, against the database clock.

    A schedule the database cannot express -- a cron, or anything else that
    answers with the next time to run -- is asked here, so every time the engine
    writes still comes from the database's clock rather than the worker's.

    Args:
        tx: The open transaction, which the clock is read through.
        repeat: The schedule to ask.
        values: The columns being written, which this fills ``wake_at`` in; a
            schedule that raises stops the run instead.

    Returns:
        What the schedule raised, recorded in ``values["last_error"]``, or None
        if it answered.
    """
    now = (await tx.execute(select(func.now()))).scalar_one()
    try:
        values["wake_at"] = repeat(now)
    except Exception as err:
        otel.record_failure(err)
        error = f"{type(err).__name__}: {err}"[:2000]
        values |= stop() | {"last_error": error, "pending_event": null()}
        return err
    return None


async def commit_attempt(
    tx: Transaction,
    cls: type[Workflow],
    pk: list[Any],
    version: int,
    values: dict[str, Any],
    attempt: dict[str, Any],
    releasing: dict[str, Any] | None,
    announcing: bool = False,
) -> bool | None:
    """Write a finished attempt: the row, its history, and the parent it releases.

    Fenced on the version the attempt claimed, so a row another worker has taken
    over is left as that worker left it. The lease goes back with the same write.

    Args:
        tx: The open transaction; all of this lands together or not at all.
        cls: The workflow class.
        pk: The row's primary key values.
        version: The version the attempt claimed.
        values: The columns the attempt leaves behind.
        attempt: The history row to record for it.
        releasing: The parent to count this run against, when it is over and was
            fanned out by one.
        announcing: Whether to tell the workers this table has work ready. Said
            by the statement that writes the row rather than one after it, which
            would be a round trip of its own for every step: it is said only if
            the row is written, and heard only if that commits.

    Returns:
        None when another worker's claim fenced the commit; otherwise whether
        the row it left holds an event, which for a wait it armed means the
        event that wait was for has already arrived.
    """
    told = (func.pg_notify(notify.CHANNEL, cls.__tablename__),) if announcing else ()
    committed = (
        await tx.execute(
            update(cls)
            .where(*rows.pk_filter(cls, pk), cls.wf_version == version)
            .values(**values, claimed_until=None, wf_version=version + 1)
            .returning(cls.pending_event.is_not(None), *told)
            .execution_options(synchronize_session=False)
        )
    ).first()
    if committed is None:
        return None
    await record_attempt(tx, cls, pk, attempt)
    # Being over is what a parent counts, so it is part of the same commit: a
    # child cannot be done without its parent hearing of it. A run that gave up
    # is as done as one that finished.
    if releasing is not None:
        await finish_child(tx, releasing)
        await notify.announce(tx, releasing[PARENT_TABLE])
    return bool(committed[0])


async def abandon(
    runtime: Runtime,
    cls: type[Workflow],
    pk: list[Any],
    version: int,
    spec: Step[Any, Any] | None,
    current: str,
    stored: dict[str, Any] | None,
    attempts: int,
    parent: dict[str, Any] | None,
    taken: str | None,
    began: float,
    err: Exception,
    identity: otel.Attempt,
) -> str:
    """Record an attempt whose step ran but whose commit could not land.

    A step's body can finish and its commit still be refused: an argument json
    cannot hold, a value too long for its column, a child that breaks a
    constraint. That commit is rolled back, so none of the step's own changes
    are kept and the row is still at the version this attempt claimed. The
    failure is then written on its own, fenced the same way the commit would
    have been. Without it nothing counts the attempt: the row keeps its
    schedule, is claimed again once the lease runs out, and runs the step's
    body again after every lease for good.

    Args:
        runtime: The running engine.
        cls: The workflow class.
        pk: The row's primary key values.
        version: The row version the attempt claimed.
        spec: The step that was running, when its class still declares it.
        current: The step's name.
        stored: The arguments it was called with.
        attempts: How many attempts had failed before this one.
        parent: The run this one was fanned out by, when it was.
        taken: The key of the event this attempt ran, if it ran one with a key.
        began: When the attempt started, on the monotonic clock.
        err: What stopped the commit.
        identity: The attempt, as its span and its record identify it.

    Returns:
        The outcome: retry, failed, or fenced.
    """
    attempts += 1
    error = f"{type(err).__name__}: {err}"[:2000]
    values, outcome = after_failure(spec, current, stored, attempts)
    values |= {"attempts": attempts, "last_error": error}
    settle_event(cls, values, taken)
    joining = parent is not None and parent.get(PARENT_FAN_OUT) is not None
    done = is_finished(values)
    if joining and done:
        values["parent"] = unjoin(cls)
    async with runtime.store.writing() as tx:
        holding = await commit_attempt(
            tx,
            cls,
            pk,
            version,
            values,
            {
                "step": current,
                "attempt": attempts,
                "outcome": outcome,
                "error": error,
                "took_ms": int((time.monotonic() - began) * 1000),
            },
            parent if joining and done else None,
        )
        if holding is None:
            return "fenced"
    runtime.wake.set()
    otel.record_landed(
        identity,
        outcome,
        type(err).__qualname__,
        transition=functools.partial(
            otel.transition_attributes, outcome, None, values, None, False, spec
        ),
    )
    return outcome


async def execute(
    runtime: Runtime,
    cls: type[Workflow],
    pk: list[Any],
    version: int,
    held: Lease | None = None,
    *,
    late: datetime.timedelta | None = None,
    reclaimed: bool = False,
    row: Workflow | None = None,
) -> str:
    """Run a claimed row's step and commit its result if the row hasn't moved.

    Args:
        runtime: The running engine.
        cls: The workflow class.
        pk: The row's primary key values.
        version: The row version that was claimed.
        held: The lease the claim wrote, which renewals keep up to date. Given
            it, a claim moved on before its step started gives that lease back
            at once rather than leaving the row held until it runs out, and
            whoever holds this can give it back on the step's behalf.
        late: How long the row had been due when it was claimed, for the
            attempt's span.
        reclaimed: Whether the claim took the row over from a lease whose step
            did not finish under it, for the attempt's span.
        row: The run as the claim read it back, detached with every column
            loaded. Without it the row is loaded here, and a claim found to
            have been moved on since is not run.

    Returns:
        The outcome: ok, retry, failed, stale, fenced, or missing.
    """
    table = cls.__tablename__
    until = held.until if held is not None else None
    held = held if held is not None else Lease(None)
    if row is None:
        async with runtime.store.reading() as tx:
            # Every column, deferred ones too: the step runs on a detached row,
            # which cannot load one it reads later.
            loaded = await tx.load(cls, rows.pk_filter(cls, pk), every_column=True)
        if not loaded:
            otel.record_claim(table, otel.CLAIM_MISSING)
            return "missing"
        row = loaded[0]
        if row.wf_version != version:
            # Moved on before the step started, so nothing of this claim will
            # run and nothing will come back to give its lease up. Given back
            # out here, once the connection that read the row is back in the
            # pool: a pool that can only ever hand out one would otherwise be
            # waiting on itself. Only its own lease: a worker that took the row
            # over has written one of its own, which this leaves alone.
            if until is not None:
                await release(runtime, cls, pk, held)
            otel.record_claim(table, otel.CLAIM_STALE)
            return "stale"
        if until is None:
            held.until = row.claimed_until
    columns = rows.user_columns(cls)
    before = rows.snapshot(row, columns)

    # An event held for the row's wait was moved into next_step by the claim.
    current = row.next_step
    if current is None:
        otel.record_claim(table, otel.CLAIM_STALE)
        return "stale"
    # A claim that took a held event left its key among the arguments, and the
    # scheduling that stored them may have left its trace context; neither is
    # one of the step's, and a retry of the step does not take the event again.
    # The key of the event the step runs stays for its retries' spans: a step is
    # called with only the arguments' args and kwargs.
    stored = row.next_args
    taken = traceparent = None
    if stored is not None and (TAKEN_KEY in stored or otel.TRACE_KEY in stored):
        stored = dict(stored)
        taken = stored.pop(TAKEN_KEY, None)
        traceparent = stored.pop(otel.TRACE_KEY, None)
        if taken is not None:
            otel.stamp_event(stored, taken)
    event_key = taken if taken is not None else (stored or {}).get(otel.EVENT_KEY)
    spec = cls.__workflow_steps__.get(current)
    lane = spec.lane if spec is not None else None
    otel.record_claim(table, otel.CLAIM_EXECUTED)
    identity = otel.Attempt(
        table,
        current,
        row.attempts + 1,
        lane,
        pk,
        row.parent,
        event_key,
        claim_delay=late,
        reclaimed=reclaimed,
    )
    with (
        otel.step_span(identity, traceparent),
        otel.measuring(table, current, lane) as measured,
    ):
        outcome = await run_attempt(
            runtime,
            cls,
            row,
            pk=pk,
            version=version,
            held=held,
            current=current,
            spec=spec,
            stored=stored,
            taken=taken,
            identity=identity,
            before=before,
            columns=columns,
            measured=measured,
        )
        measured.outcome = outcome
        otel.record_outcome(outcome)
        return outcome


async def run_attempt(
    runtime: Runtime,
    cls: type[Workflow],
    row: Workflow,
    *,
    pk: list[Any],
    version: int,
    held: Lease,
    current: str,
    spec: Step[Any, Any] | None,
    stored: dict[str, Any] | None,
    taken: str | None,
    identity: otel.Attempt,
    before: dict[str, Any],
    columns: list[str],
    measured: otel.AttemptEnd,
) -> str:
    """Run the claimed row's step and commit its result if the row hasn't moved.

    Args:
        runtime: The running engine.
        cls: The workflow class.
        row: The detached row, as it was claimed.
        pk: The row's primary key values.
        version: The row version that was claimed.
        held: The lease the claim holds, kept up to date by renewals.
        current: The step's name.
        spec: The step, when its class still declares it.
        stored: The step's arguments.
        taken: The key of the event this attempt runs, if it runs one with a key.
        identity: The attempt, as its span and its record identify it.
        before: The row's user columns before the step ran.
        columns: The names of the row's user columns.
        measured: Where the attempt's duration point learns what failed it.

    Returns:
        The outcome: ok, retry, failed, or fenced.
    """
    claimed = attempts = row.attempts
    error_type: str | None = None
    repeat: Schedule | None = None
    scheduled: Scheduled | None = None
    started: int | None = None
    holding: bool | None = None
    began = time.monotonic()
    lease = asyncio.create_task(keep_lease(runtime, cls, pk, version, held))
    try:
        scheduled = await invoke(row, current, stored)
        # Inside the try with the step itself: what a step asks for can be as
        # wrong as what it did -- an argument json cannot hold, a step of
        # another class -- and either way it is this attempt that failed.
        repeat = scheduled.repeat
        after = rows.snapshot(row, columns)
        values: dict[str, Any] = {
            key: after[key] for key in columns if after[key] != before[key]
        }
        values |= schedule(cls, scheduled)
        values |= {"attempts": 0, "last_error": None}
        recorded = None
        outcome = "ok"
        attempt = attempts + 1
    except Exception as err:
        otel.record_failure(err)
        error_type = measured.error_type = type(err).__qualname__
        # Nothing the step asked for stands, so nothing it asked for is done.
        repeat, scheduled = None, None
        attempts += 1
        recorded = f"{type(err).__name__}: {err}"[:2000]
        values, outcome = after_failure(spec, current, stored, attempts)
        values |= {"attempts": attempts, "last_error": recorded}
        attempt = attempts
    finally:
        lease.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await lease

    settle_event(cls, values, taken, repeating=repeat is not None)
    parent = row.parent
    joining = parent is not None and parent.get(PARENT_FAN_OUT) is not None
    try:
        try:
            async with runtime.store.writing() as tx:
                # A schedule the database cannot express is worked out here,
                # against the database clock, so every time the engine writes
                # comes from one.
                if callable(repeat):
                    refused = await wake_on_schedule(tx, repeat, values)  # ty:ignore[invalid-argument-type]
                    if refused is not None:
                        outcome, recorded = "failed", values["last_error"]
                        error_type = measured.error_type = type(refused).__qualname__
                # The children go in first so the row can record how many of them
                # it is waiting for; a fenced parent rolls all of it back together.
                if scheduled is not None and scheduled.children is not None:
                    started = await start_children(
                        tx, row, scheduled.children, version + 1
                    )
                    values["children_left"] = started
                    if not started:
                        values["wake_at"] = func.now()
                done = is_finished(values)
                if joining and done:
                    # Counted once: the pointer stops naming the fan-out as this
                    # commit lands, so a child that is run again cannot release
                    # its parent a second time while its siblings are still going.
                    values["parent"] = unjoin(cls)
                holding = await commit_attempt(
                    tx,
                    cls,
                    pk,
                    version,
                    values,
                    {
                        "step": current,
                        "attempt": attempt,
                        "outcome": outcome,
                        "error": recorded,
                        "took_ms": int((time.monotonic() - began) * 1000),
                    },
                    parent if joining and done else None,
                    # A step that asked for the next one now leaves work
                    # another worker could take; one scheduled for later waits
                    # for a timer.
                    announcing=scheduled is not None and scheduled.delay == NO_DELAY,
                )
                # A fenced commit rolls back the children started for it too.
                _fence_unless(holding is not None)
        except _Fenced:
            await release(runtime, cls, pk, held)
            return "fenced"
    except Exception as err:
        otel.record_failure(err)
        measured.error_type = type(err).__qualname__
        logger.exception(
            "reflex_workflow could not commit a step of %s", cls.__qualname__
        )
        return await abandon(
            runtime,
            cls,
            pk,
            version,
            spec,
            current,
            stored,
            claimed,
            parent,
            taken,
            began=began,
            err=err,
            identity=identity,
        )
    runtime.wake.set()
    otel.record_landed(
        identity,
        outcome,
        error_type,
        transition=functools.partial(
            otel.transition_attributes,
            outcome,
            scheduled,
            values,
            started,
            bool(holding),
            spec,
        ),
    )
    return outcome
