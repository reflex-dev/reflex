"""Scheduling runs from application code: starting them and advancing them."""

from __future__ import annotations

import dataclasses
import functools
import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from sqlalchemy import (
    Column,
    PrimaryKeyConstraint,
    Table,
    UniqueConstraint,
    and_,
    case,
    func,
    null,
    or_,
    select,
    update,
)
from sqlalchemy import true as sqlalchemy_true
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import BinaryExpression, BooleanClauseList, UnaryExpression

from reflex_workflow import otel
from reflex_workflow.engine import execute, notify, rows
from reflex_workflow.engine.runtime import current
from reflex_workflow.model import (
    PARENT_FAN_OUT,
    PARENT_TABLE,
    TAKEN_KEY,
    WORKFLOW_COLUMNS,
    Call,
    RunConflict,
    StepRef,
    Workflow,
    as_call,
    check_call,
    remember,
)

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement
    from sqlalchemy.orm import QueryableAttribute

W = TypeVar("W", bound=Workflow)

logger = logging.getLogger(__name__)

_UNIQUE_VIOLATION = "23505"

# The comparisons that address particular runs, which is what a handle is for
# and what an index on the column answers without reading the table.
_ADDRESSING = frozenset((operators.eq, operators.in_op))
# The comparisons an index on the column narrows a lookup by. Not whether the
# column is null: an index can answer that too, but it is asked of a column
# most rows agree on, as in "the run still going for this user", and it is the
# other column there that wants the index.
_INDEXABLE = _ADDRESSING | {
    operators.lt,
    operators.le,
    operators.gt,
    operators.ge,
    operators.between_op,
}
# How an index may say to order a column, which changes nothing about what it
# finds.
_ORDERING = frozenset((
    operators.asc_op,
    operators.desc_op,
    operators.nulls_first_op,
    operators.nulls_last_op,
))

# The lookups already warned about, by class and the columns they named, so a
# worker says each once however many times it is made.
_advised: set[tuple[type[Workflow], frozenset[str]]] = set()


@functools.cache
def leading_columns(cls: type[Workflow]) -> frozenset[str]:
    """Name the columns a lookup can be answered by, from the indexes a model declares.

    An index answers for its first column only: one on ``(team, seat)`` finds
    a team without reading the table, and not a seat.

    Read once per class, so an index added to the table after its first
    lookup in a process is not seen: declare indexes with the model.

    Args:
        cls: The workflow class.

    Returns:
        The name of the first column of each index, unique constraint and
        primary key the table declares.
    """
    table = rows.mapper(cls).local_table
    if not isinstance(table, Table):
        return frozenset()
    leading = {
        next(iter(constraint.columns)).name
        for constraint in table.constraints
        if isinstance(constraint, PrimaryKeyConstraint | UniqueConstraint)
        and len(constraint.columns)
    }
    for index in table.indexes:
        # An index on an expression leads with no column, and answers for none.
        first = next(iter(index.expressions), None)
        while isinstance(first, UnaryExpression) and first.modifier in _ORDERING:
            first = first.element
        if isinstance(first, Column):
            leading.add(first.name)
    return frozenset(leading)


def unindexed(cls: type[Workflow], where: Sequence[Any]) -> tuple[str, ...]:
    """Name the columns a handle looks runs up by, when no index answers for any.

    Judged from the model alone, so it costs no query, and only where the
    answer is plain: every condition compares one column of the table with a
    value, and all of them have to hold. Given anything else -- an OR, a
    function of a column, a condition on another table -- this names nothing
    rather than guess.

    Args:
        cls: The workflow class.
        where: The handle's conditions.

    Returns:
        The columns compared for equality, in the order given, when none of
        the handle's conditions can use an index; otherwise nothing.
    """
    table = rows.mapper(cls).local_table
    leading = leading_columns(cls)
    named: list[str] = []
    pending = list(where)
    while pending:
        condition = pending.pop()
        if (
            isinstance(condition, BooleanClauseList)
            and condition.operator is operators.and_
        ):
            pending.extend(condition.clauses)
            continue
        if not isinstance(condition, BinaryExpression):
            return ()
        column, value = condition.left, condition.right
        if getattr(column, "table", None) is not table or hasattr(value, "table"):
            return ()
        if condition.operator in _INDEXABLE and column.name in leading:
            return ()
        if condition.operator in _ADDRESSING:
            named.append(column.name)
    # Popped from the end, so back to the order the caller wrote them in.
    return tuple(reversed(named))


def advise_index(cls: type[Workflow], where: Sequence[Any]) -> None:
    """Warn, once per process, about a handle that reads the whole table each call.

    ``Order.by(Order.reference == ref)`` on a column with no index is a scan
    of every run the table has ever held, made again by each statement of each
    call: ``deliver`` makes two. Nothing fails, so nothing says so, and it
    costs more every day the table grows.

    Args:
        cls: The workflow class.
        where: The handle's conditions.
    """
    columns = unindexed(cls, where)
    # Whatever order the conditions were written in.
    lookup = (cls, frozenset(columns))
    if not columns or lookup in _advised:
        return
    _advised.add(lookup)
    # Named as the model names them: a column can be mapped under another name,
    # and one the model does not map keeps its own.
    keys = {prop.columns[0].name: prop.key for prop in rows.mapper(cls).column_attrs}
    names = [keys.get(column, column) for column in columns]
    logger.warning(
        "%s.by(...) looks up runs by %s, which no index on %s leads with, so "
        "every call reads the whole table. Give %s index=True (or "
        "unique=True) and migrate.",
        cls.__qualname__,
        " and ".join(names),
        cls.__tablename__,
        " or ".join(names),
    )


def key_column(cls: type[Workflow], key: QueryableAttribute[Any]) -> Column[Any]:
    """Resolve the ``key=`` given to ``start`` into the one column it names.

    Args:
        cls: The workflow class the run is a row of.
        key: A mapped attribute of ``cls``, such as ``Onboarding.trigger_key``.

    Returns:
        The table's column.

    Raises:
        TypeError: If ``key`` is not a single column of ``cls``'s table.
        ValueError: If that column is not unique on its own.
    """
    table = rows.mapper(cls).local_table
    if not isinstance(table, Table):
        msg = f"{cls.__qualname__} is not mapped to a table."
        raise TypeError(msg)
    expression = getattr(key, "expression", None)
    columns = getattr(expression, "base_columns", None) or ()
    column = next(iter(columns)) if len(columns) == 1 else None
    if column is None or column.table is not table:
        msg = f"key= must be one column of {cls.__qualname__}, not {key!r}."
        raise TypeError(msg)
    # unique=True and a primary key are constraints here too. Postgres can't
    # infer ON CONFLICT from a deferrable constraint, an expression index or a
    # partial one.
    for constraint in table.constraints:
        if (
            isinstance(constraint, PrimaryKeyConstraint | UniqueConstraint)
            and not constraint.deferrable
            and list(constraint.columns) == [column]
        ):
            return column
    for index in table.indexes:
        if (
            index.unique
            and list(index.expressions) == [column]
            and index.dialect_options["postgresql"].get("where") is None
        ):
            return column
    msg = (
        f"key= names {cls.__qualname__}.{column.key}, which is not unique on its "
        "own; give it unique=True."
    )
    raise ValueError(msg)


def _unended_lease(cls: type[Workflow]) -> ColumnElement[Any]:
    """The lease a row keeps when ``run``, ``deliver`` or ``cancel`` moves it on.

    A live lease stays, so the step it covers is not run beside. An ended one
    goes: the step it covered was replaced rather than left to repeat, so the
    next claim does not read it as taken over.

    Judged by ``clock_timestamp()`` rather than ``now()``, which is when the
    transaction began: an update that waited on the row while a drain ended
    its lease reads that lease after the drain committed, so a later one than
    its own ``now()``.

    Args:
        cls: The workflow class.

    Returns:
        The value to write to ``claimed_until``.
    """
    return case(
        (cls.claimed_until <= func.clock_timestamp(), null()),
        else_=cls.claimed_until,
    )


def _unique_violation(error: Exception) -> tuple[bool, str | None]:
    """Tell whether a failed insert broke a unique constraint, and which.

    Args:
        error: What the insert raised: SQLAlchemy's wrapper of the driver's
            error, or the driver's own, from a ``Database``.

    Returns:
        Whether it was a unique violation, and the constraint's name when the
        driver reported one.
    """
    orig = error.orig if isinstance(error, DBAPIError) else error
    if orig is None or getattr(orig, "sqlstate", None) != _UNIQUE_VIOLATION:
        return False, None
    # psycopg names it on diag, asyncpg on the error itself, and SQLAlchemy's
    # asyncpg adapter chains asyncpg's error.
    return True, (
        getattr(getattr(orig, "diag", None), "constraint_name", None)
        or getattr(orig, "constraint_name", None)
        or getattr(orig.__cause__, "constraint_name", None)
    )


def insertion(
    row: Workflow, first: Call[Any], *, key: QueryableAttribute[Any] | None = None
):
    """Build the statement that starts one run.

    Args:
        row: A transient instance of a workflow class.
        first: The first step call.
        key: The unique column whose clash alone means the run already exists.

    Returns:
        An insert that does nothing if the row is already there, returning its key.
    """
    return child_insertion(row, first, None, key=key)


def child_insertion(
    row: Workflow,
    first: Call[Any],
    parent: dict[str, Any] | None,
    *,
    key: QueryableAttribute[Any] | None = None,
):
    """Build the statement that starts one run, fanned out by another.

    Args:
        row: A transient instance of a workflow class.
        first: The first step call.
        parent: The run fanning this one out, or None for a run of its own.
        key: The unique column whose clash alone means the run already exists.

    Returns:
        An insert that does nothing if the row is already there, returning its key.
    """
    cls = type(row)
    check_call(cls, first)
    mapper = rows.mapper(cls)
    # What the caller set, rather than what reads as None: an attribute never
    # assigned is left out so its column default applies, and one assigned None
    # is written as None, which is what the caller asked for and what adding the
    # row to a session would have stored.
    assigned = row.__dict__
    values: dict[str, Any] = {
        attr.columns[0].key: assigned[attr.key]
        for attr in mapper.column_attrs
        if attr.key not in WORKFLOW_COLUMNS and attr.key in assigned
    }
    values.update(
        next_step=first.step.name,
        next_args=first.encode(),
        wake_at=func.now(),
        attempts=0,
        last_error=None,
        claimed_until=None,
        parent=parent,
        wf_version=0,
    )
    stmt = pg_insert(cls).values(values)
    if key is None:
        stmt = stmt.on_conflict_do_nothing()
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=[key_column(cls, key)])
    return stmt.returning(*mapper.primary_key)


async def start(
    row: W, first: Call[W], *, key: QueryableAttribute[Any] | None = None
) -> bool:
    """Insert a row and schedule its first step, unless it already exists.

    A row the database keyed itself is given its key here, so the caller can
    address the run it just started without a key of its own to look it up by.

    Args:
        row: A transient instance of a workflow class.
        first: The first step call.
        key: The unique column whose clash alone means the run already exists.

    Returns:
        Whether a new run was started.

    Raises:
        RunConflict: With ``key``, if the row clashes on another unique column.
    """
    with otel.operation("start", type(row).__tablename__, first.step.name) as op:
        started = await _start(row, first, key=key)
        op.record("started" if started else "exists", otel.ATTR_STARTED, started)
        if started:
            op.identify(row=row)
    return started


async def _start(
    row: W, first: Call[W], *, key: QueryableAttribute[Any] | None
) -> bool:
    """Insert a row and schedule its first step, inside :func:`start`'s span.

    Args:
        row: A transient instance of a workflow class.
        first: The first step call.
        key: The unique column whose clash alone means the run already exists.

    Returns:
        Whether a new run was started.

    Raises:
        RunConflict: With ``key``, if the row clashes on another unique column.
    """
    runtime = current()
    stmt = insertion(row, first, key=key)
    # Postgres checks only the key's index before inserting, so a copy of this
    # event committed after that check clashes on another unique column. Once
    # it has committed, a second attempt finds it on the key and does nothing.
    inserted = None
    for last in (False, True):
        try:
            async with runtime.store.writing() as tx:
                inserted = (await tx.execute(stmt)).first()
                if inserted is not None:
                    await notify.announce(tx, type(row).__tablename__)
            break
        except Exception as error:
            unique, constraint = _unique_violation(error)
            if key is None or not unique:
                raise
            if last:
                raise RunConflict(constraint) from error
    if inserted is None:
        return False
    for name, value in zip(rows.pk_keys(type(row)), inserted, strict=True):
        setattr(row, name, value)
    runtime.wake.set()
    return True


@dataclasses.dataclass(frozen=True, slots=True)
class RunHandle(Generic[W]):
    """Runs of one workflow class matching a SQL condition."""

    cls: type[W]
    where: tuple[ColumnElement[bool], ...]

    async def get(self) -> W | None:
        """Load the first matching row.

        Returns:
            The row, or None when nothing matches.
        """
        advise_index(self.cls, self.where)
        async with current().store.reading() as tx:
            found = await tx.load(self.cls, self.where, limit=1)
        return found[0] if found else None

    async def all(self) -> list[W]:
        """Load every matching row.

        Returns:
            The rows, in no particular order.
        """
        advise_index(self.cls, self.where)
        async with current().store.reading() as tx:
            return await tx.load(self.cls, self.where)

    async def run(self, call: StepRef[W]) -> int:
        """Run a step now on every matching row.

        This preempts whatever the row was scheduled to do: a step that hasn't run
        yet is replaced, one already in flight will not commit, a wait is
        abandoned along with any event held for it, and children of a fan-out it
        was joining no longer count toward it.

        A step already running keeps its lease, so the step asked for here waits
        for it rather than starting beside it, and starts as soon as it is done.
        A step that outlives its lease is the exception the engine makes
        everywhere: past it the row is claimable again, here as anywhere else.

        Args:
            call: The step call, e.g. ``Expense.decide("approve")``, or a step
                that takes no arguments.

        Returns:
            How many runs were scheduled.
        """
        call = as_call(call)
        with otel.operation("run", self.cls.__tablename__, call.step.name) as op:
            updated = await self._run(call)
            op.record("matched" if updated else "none", otel.ATTR_ROWS, updated)
        return updated

    async def _run(self, call: Call[W]) -> int:
        """Run a step now on every matching row, inside :meth:`run`'s span.

        Args:
            call: The step call.

        Returns:
            How many runs were scheduled.
        """
        advise_index(self.cls, self.where)
        runtime = current()
        cls = self.cls
        call = as_call(call)
        check_call(cls, call)
        stmt = (
            update(cls)
            .where(*self.where)
            .values(
                next_step=call.step.name,
                next_args=call.encode(),
                wake_at=func.now(),
                waiting_for=None,
                pending_event=None,
                children_left=None,
                attempts=0,
                last_error=None,
                claimed_until=_unended_lease(cls),
                wf_version=cls.wf_version + 1,
            )
            .returning(cls.wf_version)
            .execution_options(synchronize_session=False)
        )
        async with runtime.store.writing() as tx:
            updated = len((await tx.execute(stmt)).all())
            if updated:
                await notify.announce(tx, cls.__tablename__)
        if updated:
            runtime.wake.set()
        return updated

    async def deliver(
        self, call: Call[W], *, key: str | None = None, restart: bool = False
    ) -> int:
        """Deliver an event to matching runs.

        A run waiting for this step runs it now with the delivered arguments. A run that
        has not reached its wait yet keeps the event and applies it when the wait arms;
        if it ends up waiting for something else, or stops, the event is discarded. A
        run holds one event at a time: while it holds one its wait has not taken yet, a
        second is refused rather than replacing that answer. Once a worker takes the
        held event to run it, the next one is held again, for the wait that step arms
        next. A wait given a deadline stops accepting events once that deadline has
        passed, even where no worker has run the timeout step yet: a deadline is a
        promise about the clock rather than a race with the workers. Judged as this
        reaches the row rather than as it commits, so a delivery held up on a lock
        across the deadline is taken. A repeat of a ``key`` the run has already taken
        changes nothing, so a resent reply records one decision.

        Args:
            call: The step call the event carries, e.g. ``Expense.decide("approve")``.
            key: Identifies the event; repeats of it are ignored.
            restart: Whether a run that has finished takes the event too, by
                starting again with this step: for a run that lives as long as
                its events keep coming, such as a conversation that closed when
                it went quiet.

        Returns:
            How many runs accepted the event.
        """
        with otel.operation(
            "deliver", self.cls.__tablename__, call.step.name, restart=restart
        ) as op:
            accepted = await self._deliver(call, key=key, restart=restart)
            op.record("accepted" if accepted else "refused", otel.ATTR_ROWS, accepted)
            op.identify(event_key=key)
        return accepted

    async def _deliver(self, call: Call[W], *, key: str | None, restart: bool) -> int:
        """Deliver an event to matching runs, inside :meth:`deliver`'s span.

        Args:
            call: The step call the event carries.
            key: The event's idempotency key, if any.
            restart: Whether to restart finished runs.

        Returns:
            How many runs accepted the event.
        """
        advise_index(self.cls, self.where)
        runtime = current()
        cls = self.cls
        check_call(cls, call)
        fresh = (
            and_(
                or_(
                    cls.recent_event_keys.is_(None),
                    ~cls.recent_event_keys.contains([key]),
                ),
                # A key held in the buffer counts as taken while it is there,
                # so a resend does not queue behind itself. It is remembered
                # for good only once the run actually takes it.
                or_(
                    cls.pending_event.is_(None),
                    cls.pending_event["key"].astext.is_distinct_from(key),
                ),
                # As does one a claim took, while its step has yet to commit.
                cls.next_args[TAKEN_KEY].astext.is_distinct_from(key),
            )
            if key is not None
            else sqlalchemy_true()
        )
        remembered = (
            {"recent_event_keys": remember(cls, key)} if key is not None else {}
        )
        # Carried with the buffered event rather than remembered now: an event
        # held for a wait the run never arms is discarded, and remembering its
        # key here would refuse the resend that is the caller's only way back.
        buffering = {"step": call.step.name, "args": call.encode()}
        # Applied straight to a run, the event's key travels with the step for
        # its span when this process records identifiers. A held one is named
        # by the claim that takes it, whatever this process records.
        delivered = otel.stamp_event(call.encode(), key)
        if key is not None:
            buffering["key"] = key
        # Buffering must not bump the version: the step that is about to arm the
        # wait is still running, and its commit has to land. It runs first, so a
        # run the event is applied to below is not buffered as well.
        buffered = (
            update(cls)
            .where(
                *self.where,
                cls.waiting_for.is_(None),
                cls.pending_event.is_(None),
                cls.next_step.is_not(None),
                fresh,
            )
            .values(pending_event=buffering)
            .returning(cls.wf_version)
            .execution_options(synchronize_session=False)
        )
        applied = (
            update(cls)
            .where(
                *self.where,
                cls.waiting_for == call.step.name,
                # A wait ends once. An event already held for this one is on its
                # way to being run, so a second is neither applied over it nor
                # buffered behind it: the wait has its answer. Only until a
                # worker takes it, which clears the wait along with the event.
                cls.pending_event.is_(None),
                # And a deadline that has passed has ended it, whether or not a
                # worker has reached the timeout step yet. Taken here instead,
                # the deadline would belong to whichever of the two was quicker,
                # and a caller delivering faster than the workers pass could put
                # one off for as long as it kept delivering.
                #
                # clock_timestamp() rather than now(), which Postgres freezes at
                # the transaction's start -- and the buffering statement above
                # runs first, so now() here is from before this had looked at the
                # row at all. This is the statement's own time instead, which is
                # as close as one statement gets: Postgres evaluates a volatile
                # function once as the statement starts, and the re-check it
                # makes after waiting on a row lock reuses that value. So a
                # delivery that reaches the row inside the deadline and commits
                # outside it is taken, which is the bound the README states and
                # a test pins. Closing that needs the lock taken in a statement
                # of its own and the deadline read in the next.
                or_(cls.wake_at.is_(None), cls.wake_at > func.clock_timestamp()),
                fresh,
            )
            .values(
                next_step=call.step.name,
                next_args=delivered,
                wake_at=func.now(),
                waiting_for=None,
                pending_event=None,
                attempts=0,
                last_error=None,
                # A timeout step for this wait may still be running: the new
                # version fences its commit, and its lease stays, so the event's
                # step does not run beside it. It gives the lease back as soon
                # as it is done.
                claimed_until=_unended_lease(cls),
                wf_version=cls.wf_version + 1,
                **remembered,
            )
            .returning(cls.wf_version)
            .execution_options(synchronize_session=False)
        )
        async with runtime.store.writing() as tx:
            accepted = len((await tx.execute(buffered)).all())
            accepted += len((await tx.execute(applied)).all())
            if restart:
                # A finished run matches neither of the above: nothing is
                # scheduled and it waits for nothing.
                restarted = (
                    update(cls)
                    .where(
                        *self.where,
                        cls.next_step.is_(None),
                        cls.waiting_for.is_(None),
                        fresh,
                    )
                    .values(
                        next_step=call.step.name,
                        next_args=delivered,
                        wake_at=func.now(),
                        pending_event=None,
                        children_left=None,
                        attempts=0,
                        last_error=None,
                        # The lease is kept while it lasts, as ``run`` keeps
                        # it: a run whose step was cancelled mid-flight still
                        # holds the lease that keeps the step started here
                        # from running beside it.
                        claimed_until=_unended_lease(cls),
                        wf_version=cls.wf_version + 1,
                        **remembered,
                    )
                    .returning(cls.wf_version)
                    .execution_options(synchronize_session=False)
                )
                accepted += len((await tx.execute(restarted)).all())
            if accepted:
                await notify.announce(tx, cls.__tablename__)
        if accepted:
            runtime.wake.set()
        return accepted

    async def cancel(self) -> int:
        """Stop every matching run where it stands.

        A run that has not started its next step will not, one already running
        will not commit, a wait is abandoned along with any event held for it,
        and nothing is scheduled in their place. What the runs have already done
        stays; this ends them rather than undoing them.

        A step already running keeps its lease, as it does through ``run``, so a
        run started again straight afterwards waits for the cancelled step to be
        done rather than acting beside it.

        A cancelled run counts as finished to the run that fanned it out, as one
        that gave up does, so a parent waiting on it carries on rather than
        waiting for a child that will never report.

        Returns:
            How many runs were cancelled.
        """
        with otel.operation("cancel", self.cls.__tablename__, None) as op:
            stopped = await self._cancel()
            op.record("matched" if stopped else "none", otel.ATTR_ROWS, stopped)
        return stopped

    async def _cancel(self) -> int:
        """Stop every matching run where it stands, inside :meth:`cancel`'s span.

        Returns:
            How many runs were cancelled.
        """
        advise_index(self.cls, self.where)
        runtime = current()
        cls = self.cls
        pk_cols = rows.mapper(cls).primary_key
        # Locked as they are picked, so nothing finishes between being read and
        # being cancelled: a child that did would be counted by its own commit
        # and again by this one, and its parent would join early.
        #
        # Materialized, so the update writes the rows this locked rather than
        # whatever matches the predicate by the time it runs under a snapshot of
        # its own -- a run that started matching in between would be cancelled
        # without being read here, its parent never told, and that parent would
        # wait for a child that could no longer report. Joined rather than
        # listed back as keys: a backlog of more than about sixty-five thousand
        # rows is more parameters than a statement can carry.
        # Labelled once and read back by that label, so the two cannot drift.
        was = cls.parent.label("parent_was")
        stopping = (
            select(*pk_cols, was)
            .where(
                *self.where,
                or_(cls.next_step.is_not(None), cls.waiting_for.is_not(None)),
            )
            .with_for_update()
            .cte("stopping")
            .prefix_with("MATERIALIZED")
        )
        async with runtime.store.writing() as tx:
            stopped = (
                await tx.execute(
                    update(cls)
                    .where(
                        *(
                            column == picked
                            # Paired by position: the CTE selects the key
                            # columns first, in this order, and the pointer
                            # after them.
                            for column, picked in zip(pk_cols, stopping.c, strict=False)
                        )
                    )
                    .values(
                        next_step=None,
                        next_args=None,
                        wake_at=None,
                        waiting_for=None,
                        pending_event=None,
                        children_left=None,
                        # The parent stops being named, so a child cancelled
                        # here cannot also be counted when its step lands.
                        parent=execute.unjoin(cls),
                        claimed_until=_unended_lease(cls),
                        wf_version=cls.wf_version + 1,
                    )
                    # The pointer as it was before this cleared it, which is who
                    # to tell; what the row holds now no longer names anyone.
                    .returning(stopping.c[was.name])
                    .execution_options(synchronize_session=False)
                )
            ).all()
            woken = set()
            for (parent,) in stopped:
                if parent is None or parent.get(PARENT_FAN_OUT) is None:
                    continue
                await execute.finish_child(tx, parent)
                woken.add(parent[PARENT_TABLE])
            for table in sorted(woken):
                await notify.announce(tx, table)
        if stopped:
            runtime.wake.set()
        return len(stopped)
