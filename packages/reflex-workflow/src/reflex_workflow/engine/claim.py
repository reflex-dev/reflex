"""Claiming due rows so exactly one worker runs each step at a time."""

from __future__ import annotations

import datetime
import functools
import hashlib
import logging
from collections.abc import Collection, Iterator
from typing import TYPE_CHECKING, Any, NamedTuple

from sqlalchemy import (
    BIGINT,
    BOOLEAN,
    DATE,
    INTEGER,
    SMALLINT,
    TEXT,
    VARCHAR,
    BigInteger,
    Boolean,
    Date,
    Integer,
    SmallInteger,
    String,
    Text,
    Unicode,
    UnicodeText,
    Update,
    Uuid,
    and_,
    case,
    cast,
    func,
    literal_column,
    null,
    or_,
    select,
    text,
    union_all,
    update,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import aliased

from reflex_workflow import model, otel
from reflex_workflow.engine import rows
from reflex_workflow.engine.database import Transaction
from reflex_workflow.engine.runtime import Runtime
from reflex_workflow.model import BUCKET_KEY_LENGTH, Limit, Workflow

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement

# How many groups one pass considers, as a multiple of the rows it wants. Groups
# are taken longest-waiting first, so one passed over this time is nearer the
# front of the next pass.
logger = logging.getLogger(__name__)

GROUPS_PER_PASS = 4

# What is left of the key column for the group once the table name and its
# separator are in, and the length and alphabet of the digest a group too long
# for that is named by instead.
BUCKET_KEY_ROOM = BUCKET_KEY_LENGTH - 1
DIGEST_LENGTH = 64
HEX_DIGITS = frozenset("0123456789abcdef")

# The columns a claim's pick carries the row's previous lease in, and the
# wake_at the claim is ordered by: when a timed row came due, but for a row
# holding an event, the deadline of the wait it is parked on.
PRIOR_LEASE = "wf_prior_lease"
DUE_AT = "wf_due_at"


class Claimed(NamedTuple):
    """A row a worker has taken, and what its claim holds it with.

    Attributes:
        pk: The row's primary key values.
        version: The version the claim wrote, which fences the step's commit.
        until: The lease the claim wrote. It identifies the claim as well as
            timing it, so a step can give back its own lease and no other.
        late: How long the row had been due with no worker holding it, by
            the database clock, or None when it had no ``wake_at``: from the
            later of its ``wake_at`` and the end of the lease this claim
            replaced. A row claimed for an event it held is made due by the
            claim, so it reads zero.
        reclaimed: Whether the claim took the row over from a lease whose
            step did not finish under it: one that expired, because the
            worker died or overran it, or one a worker ended when it cancelled
            the step on its way out. Usually the step runs again under the
            same attempt number. ``run``, ``cancel``, and a ``deliver`` that
            applies its event or restarts a finished run drop a lease that
            has already ended; a ``deliver`` that holds its event keeps it,
            since that step still repeats. A live lease is kept, and the
            running step then stops renewing it: a step that outlives it
            marks the next claim as reclaimed while it is still running, and
            is fenced when it commits.
        run: The run as the claim left it, every column loaded and detached,
            for the step to be called on. None when the claim could not read
            it back, and the step then loads it itself.
    """

    pk: list[Any]
    version: int
    until: datetime.datetime
    late: datetime.timedelta | None = None
    reclaimed: bool = False
    run: Workflow | None = None

    @classmethod
    def from_row(cls, row: Any, run: Workflow | None = None) -> Claimed:
        """Read one row the lease update returned.

        Args:
            row: The primary key values, then the version, the lease, the
                row's ``wake_at``, the time the claim ran at and the lease the
                row had before the claim.
            run: The run itself, as the claim's transaction read it back.

        Returns:
            The claim.
        """
        *pk, version, until, wake_at, claimed_at, before = row
        late = None
        if wake_at is not None:
            due = wake_at if before is None else max(wake_at, before)
            late = claimed_at - due
        # Only an ended lease is claimable, and a step that finishes clears
        # its lease, so one still there is a step that did not.
        return cls(list(pk), version, until, late, before is not None, run)


def claimable(
    cls: type[Workflow], steps: Collection[str] | None = None
) -> tuple[ColumnElement[bool], ...]:
    """Build the condition that selects rows a worker may take.

    Args:
        cls: The workflow class.
        steps: The steps this worker may run, when it serves only some lanes.

    Returns:
        The conditions: due or holding an event, runnable here, and not leased.
    """
    return (
        or_(and_(timed(cls, steps), cls.wake_at <= func.now()), answering(cls, steps)),
        or_(cls.claimed_until.is_(None), cls.claimed_until < func.now()),
    )


def timed(
    cls: type[Workflow], steps: Collection[str] | None = None
) -> ColumnElement[bool]:
    """Build the condition that a row's next_step is this worker's to run on time.

    Not while the row holds an event for its wait: next_step is then the timeout,
    which the event beats, and it may be in another lane than the event's step.

    Args:
        cls: The workflow class.
        steps: The steps this worker may run, when it serves only some lanes.

    Returns:
        The condition, which says nothing about when.
    """
    condition = and_(
        cls.next_step.is_not(None),
        or_(
            cls.waiting_for.is_(None),
            held_step(cls).is_distinct_from(cls.waiting_for),
        ),
    )
    return and_(condition, cls.next_step.in_(steps)) if steps is not None else condition


def answering(
    cls: type[Workflow], steps: Collection[str] | None = None
) -> ColumnElement[bool]:
    """Build the condition that a row holds an event this worker can run now.

    What it runs then is the step it waits on, not the one in next_step.

    Args:
        cls: The workflow class.
        steps: The steps this worker may run, when it serves only some lanes.

    Returns:
        The condition.
    """
    condition = holding(cls)
    return (
        and_(condition, cls.waiting_for.in_(steps)) if steps is not None else condition
    )


def due(
    cls: type[Workflow],
    limit: int,
    steps: Collection[str] | None,
    *only: ColumnElement[bool],
):
    """Select the oldest due rows, locking them against other workers.

    Rows come due two ways, and each is picked through the index that finds it:
    the ones whose time has come by walking ``wake_at`` from the oldest, which
    stops as soon as it has enough, and the ones holding the event they wait
    for through the index on held events, which covers only those. Asked as
    one question instead, the two are joined by an OR no index answers in
    order, and every claim reads and sorts everything that is due: a claim
    then costs more the further behind the workers are, which is when it is
    made most often.

    Each pick locks as many rows as the claim wants, since either may supply
    all of them. The ones not taken stay locked until this transaction ends,
    and a worker claiming meanwhile passes over them for the ones behind.

    Args:
        cls: The workflow class.
        limit: Most rows to take.
        steps: The steps this worker may run, or None for all of them.
        *only: Further conditions the rows must meet.

    Returns:
        A select of primary keys, each with the lease the row had and the
        wake_at the rows are ordered by.
    """
    pk_cols = rows.mapper(cls).primary_key
    free = or_(cls.claimed_until.is_(None), cls.claimed_until < func.now())

    def oldest(name: str, ready: ColumnElement[bool], order: Any) -> Any:
        """Pick the oldest rows that are ready one way, as a CTE that runs once.

        Args:
            name: What to call the CTE.
            ready: The condition that makes a row due this way.
            order: What oldest means for these rows.

        Returns:
            The CTE, of each row's key, its lease and its wake_at.
        """
        return (
            select(
                *pk_cols,
                cls.claimed_until.label(PRIOR_LEASE),
                cls.wake_at.label(DUE_AT),
            )
            .where(ready, free, *only)
            .order_by(order)
            .limit(limit)
            .with_for_update(skip_locked=True)
            .cte(name)
            .prefix_with("MATERIALIZED")
        )

    on_time = oldest(
        "on_time", and_(timed(cls, steps), cls.wake_at <= func.now()), cls.wake_at
    )
    # A row holding its answer is due whatever its wake_at reads, and first
    # where it has none.
    answered = oldest("answered", answering(cls, steps), cls.wake_at.nullsfirst())
    either = union_all(select(on_time), select(answered)).subquery()
    return select(either).order_by(either.c[DUE_AT].nullsfirst()).limit(limit)


def holding(cls: type[Workflow]) -> ColumnElement[bool]:
    """Build the condition that a row holds an event for the wait it is in.

    Args:
        cls: The workflow class.

    Returns:
        The condition.
    """
    return and_(cls.waiting_for.is_not(None), held_step(cls) == cls.waiting_for)


def held_step(cls: type[Workflow]) -> ColumnElement[Any]:
    """Build the step a row's held event is for.

    Args:
        cls: The workflow class.

    Returns:
        The expression.
    """
    # The key as a literal, as the conditions of the indexes a claim walks have
    # it: sent as a parameter, a generic plan for a prepared claim cannot match
    # the two.
    return cls.pending_event.op("->>")(literal_column("'step'"))


def taking(cls: type[Workflow], lease_for: datetime.timedelta) -> dict[str, Any]:
    """Build the columns a claim writes on the rows it takes.

    Besides the lease, a claim takes the event a row holds for its wait: the
    event's step and arguments become the row's next step and the wait is over.
    The event's key goes with the arguments, and is remembered when that step's
    attempt commits rather than now, so a run moved on before the step ran
    still takes a resend of the event. Left held while its step ran instead, it
    would refuse every delivery that arrived meanwhile, when those are for the
    wait the step goes on to arm and nothing else would deliver them again. An
    event for a wait whose answer has not been taken yet is still refused, so a
    wait still ends once.

    Args:
        cls: The workflow class.
        lease_for: How long the claim lasts.

    Returns:
        The values for the claiming update.
    """
    held = holding(cls)
    taken = cls.pending_event["args"].op("||")(
        func.jsonb_build_object(model.TAKEN_KEY, cls.pending_event["key"])
    )
    return {
        "claimed_until": func.now() + lease_for,
        "wf_version": cls.wf_version + 1,
        "next_step": case((held, cls.waiting_for), else_=cls.next_step),
        "next_args": case((held, taken), else_=cls.next_args),
        # Due now, so a worker that dies mid-step leaves the row to be claimed
        # again once its lease is up, rather than at the wait's deadline. The
        # statement's clock rather than the transaction's, which is the one a
        # claim's delay is read on: a held event's delay is then zero.
        "wake_at": case((held, func.statement_timestamp()), else_=cls.wake_at),
        "waiting_for": case((held, null()), else_=cls.waiting_for),
        "pending_event": case((held, null()), else_=cls.pending_event),
    }


def lease(
    runtime: Runtime,
    cls: type[Workflow],
    picked: Any,
) -> Update:
    """Build the update that leases the picked rows.

    Args:
        runtime: The running engine; its lease is how long the claim lasts.
        cls: The workflow class.
        picked: The rows to claim, as ``due`` selects them.

    Returns:
        The update, returning each claimed key, its new version, its lease,
        its wake_at, the time it was claimed at and the lease it had before.
    """
    pk_cols = rows.mapper(cls).primary_key
    # Materialized so the pick runs exactly once. Inlined as `pk IN (...)`, the
    # planner may rescan it for every candidate row, and each rescan skips the
    # rows the update has already taken and locks the next ones: a stale estimate
    # of how much is due then claims the whole table, whatever the limit says.
    # The pick also reads the lease each row had, which RETURNING cannot: it
    # sees only the values the update wrote. Read under the pick's row lock, so
    # it is the lease this claim replaces.
    chosen = picked.cte("chosen").prefix_with("MATERIALIZED")
    # Joined by key alone. The pick locked each row and judged the version it
    # locked, so nothing can have claimed or advanced one since, and asking
    # again here whether the row is due gives the planner a second way to find
    # the rows: by reading everything that is due, which it prefers whenever it
    # guesses that is little.
    return (
        update(cls)
        .where(*(column == chosen.c[column.key] for column in pk_cols))
        .values(taking(cls, runtime.lease))
        # When the claim ran: now() is when its transaction began, which for a
        # group claim is before it waited on the group's lock.
        .returning(
            *pk_cols,
            cls.wf_version,
            cls.claimed_until,
            cls.wake_at,
            func.statement_timestamp(),
            chosen.c[PRIOR_LEASE],
        )
        .execution_options(synchronize_session=False)
    )


# The ways a relationship is loaded along with the row that has it.
_EAGER = frozenset(("joined", "selectin", "subquery", "immediate", False))


@functools.cache
def read_together(cls: type[Workflow]) -> bool:
    """Say whether the runs of one claim can be read back in one load.

    Not when a run brings other rows with it. Loaded together, two runs that
    belong to the same row, or to each other, are handed the one instance of
    it, and steps that run side by side would each see what the other did to
    it before either committed.

    Args:
        cls: The workflow class.

    Returns:
        Whether no relationship of the class is loaded along with its rows.
    """
    return all(
        relationship.lazy not in _EAGER
        for relationship in rows.mapper(cls).relationships
    )


# Released by the claim's commit, so a read that succeeds costs one statement.
_READ_BACK = text("SAVEPOINT reflex_workflow_read_back")
_READ_BACK_FAILED = text("ROLLBACK TO SAVEPOINT reflex_workflow_read_back")


async def take(tx: Transaction, cls: type[Workflow], leasing: Update) -> list[Claimed]:
    """Lease the picked rows and read them back, in the claim's own transaction.

    The runs are read here, once for the whole claim, rather than by each step
    as it starts: a step would open a transaction of its own to do it, which is
    three round trips to the database for every step, where this is one for
    every claim. Read after the lease is written and before it commits, so each
    is the row exactly as its claim left it, and nothing can have moved it on.

    Args:
        tx: The transaction the claim is happening in.
        cls: The workflow class.
        leasing: The update that leases the rows, as ``lease`` builds it.

    Returns:
        What was claimed, each with its run where the runs could be read
        together; a step given none reads its own.
    """
    claimed = (await tx.execute(leasing)).all()
    if not claimed:
        return []
    keys = len(rows.mapper(cls).primary_key)
    runs: dict[tuple[Any, ...], Workflow] = {}
    if read_together(cls):
        # A statement that fails in the database aborts the whole transaction,
        # leases and all; the savepoint keeps that failure to the read alone.
        await tx.execute(_READ_BACK)
        try:
            # Every column, deferred ones too: a step runs on a detached row,
            # which cannot load one it reads later.
            loaded = await tx.load(
                cls,
                [rows.pk_among(cls, [row[:keys] for row in claimed])],
                every_column=True,
            )
        except Exception:
            await tx.execute(_READ_BACK_FAILED)
            # One run that cannot be read must not undo the claim of the rest:
            # the next claim would pick it again and fail the same way, and
            # nothing behind it would ever start. Left to its own step, it
            # fails alone.
            logger.exception(
                "reflex_workflow could not read back the %s runs it claimed; "
                "each step will read its own",
                cls.__qualname__,
            )
        else:
            runs = {tuple(rows.pk_of(run)): run for run in loaded}
    return [Claimed.from_row(row, runs.get(tuple(row[:keys]))) for row in claimed]


# Column types whose SQL representation matches Python's ``str(value)`` exactly
# (with Boolean and Date formatted explicitly in ``_bucket_key_sql``). Everything
# else -- including Float, DateTime, Numeric, Enum, CHAR, and TypeDecorator --
# matches against exhausted bucket keys in Python via ``bucket_key``.
_SQL_TEXT_KEY_TYPES: frozenset[type[Any]] = frozenset((
    BigInteger,
    BIGINT,
    Integer,
    INTEGER,
    PG_UUID,
    SmallInteger,
    SMALLINT,
    String,
    Text,
    TEXT,
    Unicode,
    UnicodeText,
    VARCHAR,
))
_SQL_BOOL_KEY_TYPES: frozenset[type[Any]] = frozenset((Boolean, BOOLEAN))
_SQL_DATE_KEY_TYPES: frozenset[type[Any]] = frozenset((Date, DATE))


def _supports_sql_bucket_key(col_type: Any) -> bool:
    """Return whether SQL matches :func:`bucket_key` for ``col_type`` exactly.

    Args:
        col_type: The SQLAlchemy type of the group column.

    Returns:
        Whether the SQL expression produces the exact same key string as
        :func:`bucket_key` for every value of ``col_type``.
    """
    kind = type(col_type)
    if (
        kind in _SQL_TEXT_KEY_TYPES
        or kind in _SQL_BOOL_KEY_TYPES
        or kind in _SQL_DATE_KEY_TYPES
    ):
        return True
    return kind is Uuid and bool(col_type.native_uuid)


async def _pick_eligible_groups(
    tx: Transaction,
    cls: type[Workflow],
    stmt: Any,
    exhausted: set[str],
    most: int,
) -> list[Any]:
    """Return up to ``most`` waiting groups whose bucket key is not exhausted.

    Matching in Python delegates to :func:`bucket_key` on the column values
    SQLAlchemy produced, so types whose SQL text differs from Python's
    ``str()`` (floats, datetimes, enums, decimals, ``TypeDecorator`` values)
    match their buckets exactly.

    Args:
        tx: The open reading transaction.
        cls: The workflow class.
        stmt: The waiting-groups select ordered longest-waiting first.
        exhausted: Bucket keys for this table with fewer than one token.
        most: Maximum number of groups to return.

    Returns:
        Up to ``most`` eligible group values in their original order.
    """
    page = most + len(exhausted)
    while True:
        # tx.execute() returns database.Rows, whose scalars() is a list.
        batch = (await tx.execute(stmt.limit(page))).scalars()
        eligible: list[Any] = []
        for value in batch:
            if bucket_key(cls, value) not in exhausted:
                eligible.append(value)
                if len(eligible) == most:
                    return eligible
        if len(batch) < page:
            return eligible
        page *= 2


async def waiting_groups(
    runtime: Runtime,
    cls: type[Workflow],
    spec: Limit,
    group: Any,
    most: int,
    steps: Collection[str] | None,
) -> list[Any]:
    """Return the groups with work a pass could take, the longest-waiting first.

    A group already running all it may is left out rather than counted against
    the handful of groups a pass considers: it would take nothing anyway, and
    passing it over here is what lets the worker reach the group behind it.

    Args:
        runtime: The running engine.
        cls: The workflow class.
        spec: The workflow's limit.
        group: The column that says which group a row belongs to.
        most: How many groups to return.
        steps: The steps this worker may run, or None for all of them.

    Returns:
        The group values to try this pass.
    """
    if most <= 0:
        return []
    waiting = (
        select(group.label("grp"), func.min(cls.wake_at).label("soonest"))
        .where(*claimable(cls, steps))
        .group_by(group)
        .subquery()
    )
    stmt = select(waiting.c.grp).order_by(waiting.c.soonest.nullsfirst())
    from_clause: Any = waiting
    conditions: list[ColumnElement[bool]] = []
    if spec.at_most is not None:
        running = aliased(cls)
        # Counted once for the whole table and then joined, not asked again for
        # every group: a correlated count here is one scan of the table per
        # group, and it is paid before the limit can leave most of them out.
        # Only leased rows are counted, which is a small set beside the table.
        leased = (
            select(
                getattr(running, spec.by).label("grp"),
                func.count().label("held"),
            )
            .where(running.claimed_until > func.now())
            .group_by(getattr(running, spec.by))
            .subquery()
        )
        # Not ``==``: a nullable column groups its NULLs together, and
        # equality matches none of them. Here it joins one row per group
        # rather than reading the table, so it costs nothing.
        from_clause = from_clause.outerjoin(
            leased, waiting.c.grp.is_not_distinct_from(leased.c.grp)
        )
        conditions.append(func.coalesce(leased.c.held, 0) < spec.at_most)
    check_rate_in_python = False
    bucket = model.BUCKET
    if spec.rate is not None and spec.per is not None and bucket is not None:
        if _supports_sql_bucket_key(waiting.c.grp.type):
            from_clause = from_clause.outerjoin(
                bucket, bucket.key == _bucket_key_sql(cls, waiting.c.grp)
            )
            conditions.append(
                or_(
                    bucket.key.is_(None),
                    _refilled_tokens(bucket, spec.rate, spec.per) >= 1.0,
                )
            )
        else:
            check_rate_in_python = True
    if conditions:
        stmt = stmt.select_from(from_clause).where(*conditions)
    async with runtime.store.reading() as tx:
        if (
            not check_rate_in_python
            or bucket is None
            or spec.rate is None
            or spec.per is None
        ):
            return (await tx.execute(stmt.limit(most))).scalars()
        prefix = f"{cls.__tablename__}:"
        exhausted = set(
            (
                await tx.execute(
                    select(bucket.key).where(
                        bucket.key.startswith(prefix, autoescape=True),
                        _refilled_tokens(bucket, spec.rate, spec.per) < 1.0,
                    )
                )
            ).scalars()
        )
        if not exhausted:
            return (await tx.execute(stmt.limit(most))).scalars()
        return await _pick_eligible_groups(tx, cls, stmt, exhausted, most)


def _bucket_key_sql(
    cls: type[Workflow], value: ColumnElement[Any]
) -> ColumnElement[str]:
    """Build the SQL expression matching :func:`bucket_key` for a group column.

    Args:
        cls: The workflow class.
        value: The group column expression.

    Returns:
        The rate bucket key expression.
    """
    kind = type(value.type)
    if kind in _SQL_BOOL_KEY_TYPES:
        named = case(
            (value.is_(None), "None"),
            (value.is_(True), "True"),
            else_="False",
        )
    elif kind in _SQL_DATE_KEY_TYPES:
        named = func.coalesce(func.to_char(value, "YYYY-MM-DD"), "None")
    else:
        named = func.coalesce(cast(value, String), "None")
    needs_hash = or_(
        func.length(named) > BUCKET_KEY_ROOM - len(cls.__tablename__),
        and_(
            func.length(named) == DIGEST_LENGTH,
            named.op("~")("^[0-9a-f]{64}$"),
        ),
    )
    digest = func.encode(func.sha256(func.convert_to(named, "UTF8")), "hex")
    return func.concat(f"{cls.__tablename__}:", case((needs_hash, digest), else_=named))


def _refilled_tokens(
    bucket: Any, rate: int, per: datetime.timedelta
) -> ColumnElement[Any]:
    """Build the SQL expression for a bucket's refilled token count.

    Args:
        bucket: The mapped rate bucket table.
        rate: Maximum tokens allowed per ``per`` window.
        per: Duration of the refill window.

    Returns:
        SQL expression capped at ``rate`` using the database clock.
    """
    a_second = rate / per.total_seconds()
    return func.least(
        float(rate),
        bucket.tokens
        + func.extract("epoch", func.now() - bucket.updated_at) * a_second,
    )


def bucket_key(cls: type[Workflow], value: Any) -> str:
    """Name the rate bucket of one group of one workflow.

    The group is spelled out, so a bucket says which group it is for, unless it
    is too long for the column that holds it -- a group value is the
    application's, and can be any length -- in which case it is a digest of
    itself. A value that could be read as a digest is hashed too, so the two
    forms never name the same bucket.

    Args:
        cls: The workflow class.
        value: The group.

    Returns:
        The bucket's key.
    """
    named = str(value)
    if len(named) > BUCKET_KEY_ROOM - len(cls.__tablename__) or looks_hashed(named):
        named = hashlib.sha256(named.encode()).hexdigest()
    return f"{cls.__tablename__}:{named}"


def looks_hashed(named: str) -> bool:
    """Report whether a group reads as one of the digests this hashes to.

    Args:
        named: The group, as it would be spelled out.

    Returns:
        Whether it has a digest's exact length and alphabet.
    """
    return len(named) == DIGEST_LENGTH and all(c in HEX_DIGITS for c in named)


async def take_tokens(
    tx: Transaction, cls: type[Workflow], spec: Limit, value: Any, want: int
) -> int:
    """Refill a group's bucket and take up to ``want`` tokens from it.

    The bucket fills continuously at the declared rate and holds at most one
    period's worth, so a group that has been quiet may start a burst, and one
    that has been busy waits. The refill, the read and the spend are one
    transaction, which the caller has already locked this group against.

    Args:
        tx: The transaction the claim is happening in.
        cls: The workflow class.
        spec: The workflow's limit, whose rate and period size the bucket.
        value: Which group to spend for.
        want: Most tokens to take.

    Returns:
        How many tokens were taken, which is how many rows may be claimed.

    Raises:
        TypeError: If nothing has mapped a table for the buckets to live in.
    """
    bucket, rate, per = model.BUCKET, spec.rate, spec.per
    if rate is None or per is None:
        return want
    if bucket is None:
        msg = (
            f"{cls.__qualname__} declares a rate, so a rate bucket table must be "
            "mapped: class WorkflowRate(Base, RateBucket): __tablename__ = ..."
        )
        raise TypeError(msg)
    key = bucket_key(cls, value)
    refilled = _refilled_tokens(bucket, rate, per)
    # A group first seen now starts with a full period's worth.
    stmt = (
        pg_insert(bucket)
        .values(key=key, tokens=float(rate), updated_at=func.now())
        .on_conflict_do_update(
            index_elements=[bucket.key],
            set_={"tokens": refilled, "updated_at": func.now()},
        )
        .returning(bucket.tokens)
    )
    available = int((await tx.execute(stmt)).scalar_one())
    spend = max(0, min(want, available))
    if spend:
        await tx.execute(
            update(bucket)
            .where(bucket.key == key)
            .values(tokens=bucket.tokens - spend)
            .execution_options(synchronize_session=False)
        )
    return spend


async def refund_tokens(
    tx: Transaction, cls: type[Workflow], value: Any, unused: int
) -> None:
    """Give back tokens a claim took but found no rows to spend on.

    Args:
        tx: The transaction the claim is happening in, which already holds
            the group's lock.
        cls: The workflow class.
        value: Which group the tokens were taken for.
        unused: How many to give back.
    """
    bucket = model.BUCKET
    if bucket is None:
        return
    await tx.execute(
        update(bucket)
        .where(bucket.key == bucket_key(cls, value))
        .values(tokens=bucket.tokens + unused)
        .execution_options(synchronize_session=False)
    )


async def claim_group(
    runtime: Runtime,
    cls: type[Workflow],
    spec: Limit,
    group: Any,
    value: Any,
    limit: int,
    steps: Collection[str] | None,
) -> list[Claimed]:
    """Claim one group's due rows, within what it may run and how often it may start.

    Claimers of the same group take the same advisory lock first, so neither the
    count of what is already running nor the group's tokens are read while another
    worker is committing its own claim. The lock is held for the length of this
    transaction only, and two different groups do not wait for each other.

    Args:
        runtime: The running engine.
        cls: The workflow class.
        spec: The workflow's limit.
        group: The column that says which group a row belongs to.
        value: Which group to claim for.
        limit: Most rows to claim.
        steps: The steps this worker may run, or None for all of them.

    Returns:
        What was claimed of the group.
    """
    gate = func.hashtext(bucket_key(cls, value))
    running = (
        select(func.count())
        .select_from(cls)
        .where(group == value, cls.claimed_until > func.now())
    )
    async with runtime.store.writing() as tx:
        await tx.execute(select(func.pg_advisory_xact_lock(gate)))
        free = limit
        if spec.at_most is not None:
            busy = (await tx.execute(running)).scalar_one()
            free = min(free, spec.at_most - busy)
        if free > 0:
            free = await take_tokens(tx, cls, spec, value, free)
        if free <= 0:
            return []
        picked = due(cls, free, steps, group == value)
        claimed = await take(tx, cls, lease(runtime, cls, picked))
        # Tokens were taken before the claim knew how many rows it would find;
        # the ones it could not use go back rather than throttling later work.
        if spec.rate is not None and len(claimed) < free:
            await refund_tokens(tx, cls, value, free - len(claimed))
    return claimed


async def claim(
    runtime: Runtime,
    cls: type[Workflow],
    limit: int,
    steps: Collection[str] | None = None,
) -> list[Claimed]:
    """Claim up to ``limit`` due rows of one workflow table.

    A claim is a lease: ``claimed_until`` is set, and the row can't be claimed again
    until it passes. Each claim also bumps ``wf_version``, so a worker whose lease
    was taken over can neither renew nor commit with the version it claimed. All
    times come from the database clock.

    A workflow that declares a limit is claimed a group at a time, longest-waiting
    group first, so no group runs more at once than it is allowed however many
    workers are asking, and a group at its limit does not spend the pass.

    Args:
        runtime: The running engine; its lease is how long the claim lasts.
        cls: The workflow class.
        limit: Most rows to claim.
        steps: The steps this worker may run, when it serves only some lanes.

    Returns:
        What was claimed, each with the version and lease this claim wrote.

    Raises:
        TypeError: If the workflow's limit names a column it does not have.
    """
    taken = await _claim(runtime, cls, limit, steps)
    if otel.enabled:
        for claimed in taken:
            otel.record_claim_delay(cls.__tablename__, claimed.late)
    return taken


async def _claim(
    runtime: Runtime,
    cls: type[Workflow],
    limit: int,
    steps: Collection[str] | None,
) -> list[Claimed]:
    """Claim up to ``limit`` due rows of one workflow table; see :func:`claim`.

    Args:
        runtime: The running engine.
        cls: The workflow class.
        limit: Most rows to claim.
        steps: The steps this worker may run, when it serves only some lanes.

    Returns:
        What was claimed.

    Raises:
        TypeError: If the workflow's limit names a column it does not have.
    """
    spec = cls.__workflow_limit__
    if spec is None:
        async with runtime.store.writing() as tx:
            return await take(tx, cls, lease(runtime, cls, due(cls, limit, steps)))

    group = getattr(cls, spec.by, None)
    if group is None:
        msg = f"{cls.__qualname__} has no column {spec.by!r} to limit by."
        raise TypeError(msg)
    taken: list[Claimed] = []
    groups = await waiting_groups(
        runtime, cls, spec, group, limit * GROUPS_PER_PASS, steps
    )
    for value in groups:
        free = limit - len(taken)
        if free <= 0:
            break
        try:
            taken += await claim_group(runtime, cls, spec, group, value, free, steps)
        except Exception:
            # One group that cannot be claimed -- whatever is wrong is about its
            # own rows or its own bucket -- must not decide the pass for the
            # rest of the table, which is what letting this out would do.
            logger.exception(
                "reflex_workflow could not claim group %r of %s",
                value,
                cls.__qualname__,
            )
    return taken


class UnansweredError(Exception):
    """Raised when no workflow table could say when its next run comes due."""


class _Refused(Exception):  # noqa: N818
    """Raised to end a transaction that a table's question aborted."""


class Due(NamedTuple):
    """When a worker's next run comes due, by both clocks that matter.

    Attributes:
        at: The instant itself, on the database's clock. Stable between polls,
            which is what lets a caller registering it elsewhere tell a new
            answer from the same one asked again.
        away: How long until then, which is what a worker sleeps for. Negative
            or zero when something is due already.
    """

    at: datetime.datetime
    away: datetime.timedelta


def soonest(
    cls: type[Workflow],
    steps: Collection[str] | None,
    mine: Collection[list[Any]] = (),
):
    """Select when this table's next run comes due, and how long until then.

    Args:
        cls: The workflow class.
        steps: The steps this worker may run, or None for all of them.
        mine: The primary keys of the rows this worker is running, whose leases
            it renews itself and so never comes to take over.

    Returns:
        A select of the instant and the wait, both null when the table has
        nothing scheduled.
    """
    # The same conditions claimable() takes by, so this never names a time for a
    # row this worker could not then claim.
    on_time, answer = timed(cls, steps), answering(cls, steps)
    runnable = or_(on_time, answer)
    held = or_(cls.claimed_until.is_(None), cls.claimed_until <= func.now())
    # Asked as three narrow questions rather than one min() over a case: each
    # of these reads an index and stops, where the case has to look at every
    # parked run to find the few that say anything. This is the idle path, paid
    # every time a pass finds nothing, so it is the one that must stay cheap.
    #
    # No time at all is not the same as now. A run parked on a wait with no
    # deadline, or a parent waiting on its children, comes due when something
    # happens rather than when a clock says so, and what happens announces
    # itself. Those rows say nothing here -- least() passes over the nulls --
    # so a worker with only such rows sleeps instead of asking after them
    # forever.
    scheduled = (
        select(func.min(cls.wake_at))
        .where(on_time, cls.wake_at.is_not(None), held)
        .scalar_subquery()
    )
    # A leased row comes due when the lease runs out, whatever its wake_at says:
    # the worker holding it may be gone, and this is when to find out. Not when
    # that worker is this one: even a lease it stopped renewing, because an
    # event moved the run on, still covers a step it is running, and the step
    # gives the lease back and wakes the worker as it ends. Other workers still
    # wait for it.
    others = (~rows.pk_among(cls, list(mine)),) if mine else ()
    expiring = (
        select(func.min(cls.claimed_until))
        .where(cls.claimed_until > func.now(), runnable, *others)
        .scalar_subquery()
    )
    # Holding the answer it was waiting for, which is claimable now however its
    # wake_at reads: what this says has to agree with what claimable() takes,
    # or a worker sleeps on a run it could already be running.
    answered = select(func.now()).where(answer, held).limit(1).scalar_subquery()
    # Both from one query, so the instant and the wait cannot disagree about
    # what "now" was.
    due = func.least(scheduled, expiring, answered)
    return select(due, due - func.now())


async def _ask_until_refused(
    runtime: Runtime,
    tables: Iterator[type[Workflow]],
    runnable: dict[type[Workflow], list[str] | None],
    known: list[Due],
    mine: dict[type[Workflow], list[list[Any]]],
) -> tuple[int, bool]:
    """Ask tables when their next run is due, in one transaction, until one refuses.

    One table that cannot be asked -- not migrated yet, say -- must not decide
    the wait for all the others, which is what taking none of their answers
    would do. Its own rows wait for the next pass, as they do when the claim
    cannot read it either.

    Args:
        runtime: The running engine.
        tables: The tables to ask, taken from as each is asked.
        runnable: What the worker may run of each, by class.
        known: Where each answer goes.
        mine: The rows this worker is running, by class.

    Returns:
        How many tables were asked, and whether the last of them refused.
    """
    asked = 0
    try:
        async with runtime.store.reading() as tx:
            for cls in tables:
                asked += 1
                try:
                    found = (
                        await tx.execute(soonest(cls, runnable[cls], mine.get(cls, ())))
                    ).one_or_none()
                except Exception as err:
                    logger.exception(
                        "reflex_workflow could not ask when %s is next due",
                        cls.__qualname__,
                    )
                    raise _Refused from err
                if found is not None and found[0] is not None:
                    known.append(Due(*found))
    except _Refused:
        return asked, True
    return asked, False


async def next_due(
    runtime: Runtime,
    workflows: Collection[type[Workflow]],
    runnable: dict[type[Workflow], list[str] | None],
    mine: dict[type[Workflow], list[list[Any]]] | None = None,
) -> Due | None:
    """Return when the soonest run this worker could take comes due.

    Args:
        runtime: The running engine.
        workflows: The tables this worker runs.
        runnable: What it may run of each, by class.
        mine: The rows this worker is running, by class: their leases are its
            own to renew, so they say nothing about when it could take them.

    Returns:
        The soonest across the tables, or None when this worker has nothing
        scheduled anywhere.

    Raises:
        UnansweredError: If no table could be asked at all, which is not the same
            answer as nothing being due.
    """
    known: list[Due] = []
    asked = refused = 0
    tables = iter(workflows)
    # One transaction for every table, and a fresh one after a table refuses,
    # since the statement that failed has aborted the one it ran in.
    while True:
        more, stopped = await _ask_until_refused(
            runtime, tables, runnable, known, mine or {}
        )
        asked += more
        if not stopped:
            break
        refused += 1
    if refused and refused == asked:
        # Every table refused, which is a database that is not answering rather
        # than a table that is not there. Told apart because the caller waits
        # very differently: it looks again at once for one, and sleeps out the
        # idle interval for the other.
        msg = f"no table of {refused} could say when work is next due"
        raise UnansweredError(msg)
    # By the instant rather than the wait: each table was asked in its own
    # statement, so each has its own now() to have measured from.
    return min(known, key=lambda due: due.at) if known else None
