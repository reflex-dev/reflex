"""Tests for reflex_workflow.engine.claim, against a real Postgres.

Set REFLEX_TEST_POSTGRES to a postgresql:// URL for a database the tests may wipe.
"""

from __future__ import annotations

import asyncio
import collections
import datetime
import decimal
import enum
import os
import re
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from psycopg.sql import Literal
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Numeric,
    String,
    TypeDecorator,
    delete,
    event,
    func,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

URL = os.environ.get("REFLEX_TEST_POSTGRES", "")
ASYNC_URL = URL.replace("postgresql://", "postgresql+psycopg://", 1)

pytestmark = [
    pytest.mark.skipif(
        not URL, reason="set REFLEX_TEST_POSTGRES to test against Postgres"
    ),
    pytest.mark.asyncio(loop_scope="module"),
]

from reflex_workflow import Limit, Workflow, model, step  # noqa: E402
from reflex_workflow.engine import claim as claim_module  # noqa: E402
from reflex_workflow.engine.claim import claim  # noqa: E402
from reflex_workflow.engine.execute import Lease, execute  # noqa: E402
from reflex_workflow.engine.runtime import Runtime  # noqa: E402

from tests.units.conftest import metric_points  # noqa: E402

from .psycopg_database import PsycopgDatabase  # noqa: E402

ROWS = 200


class Base(DeclarativeBase):
    """Declarative base for the claim tests' tables."""


class Queued(Base, Workflow):
    """A workflow claimed a batch at a time."""

    __tablename__ = "wf_claim_queued"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer: Mapped[str] = mapped_column(String, index=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


class Capped(Base, Workflow):
    """A workflow claimed a group at a time, no more than two of a group at once."""

    __tablename__ = "wf_claim_capped"
    __workflow_limit__ = Limit(by="customer", at_most=2)

    id: Mapped[int] = mapped_column(primary_key=True)
    customer: Mapped[str] = mapped_column(String, index=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def runtime() -> AsyncIterator[Runtime]:
    """Fresh tables, and a runtime whose planner cannot hash or merge a join.

    Yields:
        A runtime to claim with.
    """
    engine = create_async_engine(ASYNC_URL)

    @event.listens_for(engine.sync_engine, "connect")
    def nested_loops_only(dbapi_connection, _record):
        """Keep a new connection's planner to nested loops.

        Args:
            dbapi_connection: The new connection.
            _record: Its pool record.
        """
        cursor = dbapi_connection.cursor()
        cursor.execute("SET enable_hashjoin = off")
        cursor.execute("SET enable_mergejoin = off")
        cursor.close()
        dbapi_connection.commit()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        # The tests keep statistics stale on purpose; autovacuum would fix them.
        for table in Base.metadata.sorted_tables:
            await conn.exec_driver_sql(
                f"ALTER TABLE {table.name} SET (autovacuum_enabled = false)"
            )
    yield Runtime(
        async_sessionmaker(engine, expire_on_commit=False),
        asyncio.Event(),
        datetime.timedelta(seconds=30),
    )
    await engine.dispose()


async def due_behind_the_planners_back(
    runtime: Runtime, cls: type[Queued | Capped], customers: int
) -> None:
    """Fill a table with due rows the planner believes are not due yet.

    The rows are analyzed while they are due in an hour and then made due now, so
    the statistics say almost nothing is due. That is the state a worker polling a
    freshly seeded table is in, and it makes the planner rescan the subquery that
    picks rows once per candidate row.

    Args:
        runtime: The runtime whose database to write.
        cls: The workflow class.
        customers: How many customers to spread the rows over.
    """
    later = datetime.datetime.now(datetime.UTC) + datetime.timedelta(hours=1)
    async with runtime.session_factory() as session, session.begin():
        await session.execute(
            insert(cls),
            [
                {
                    "customer": f"customer-{index % customers}",
                    "next_step": "work",
                    "wake_at": later,
                    "attempts": 0,
                    "wf_version": 0,
                }
                for index in range(ROWS)
            ],
        )
    async with runtime.session_factory() as session, session.begin():
        await (await session.connection()).exec_driver_sql(
            f"ANALYZE {cls.__tablename__}"
        )
        await session.execute(
            update(cls)
            .where(cls.next_step.is_not(None))
            .values(wake_at=func.now() - datetime.timedelta(seconds=1))
        )


async def test_a_claim_takes_no_more_than_its_limit(runtime):
    await due_behind_the_planners_back(runtime, Queued, customers=1)
    claimed = await claim(runtime, Queued, 8)
    # Each claim bumps the row's version, which fences whoever held it before.
    assert [taken.version for taken in claimed] == [1] * 8


async def test_a_group_claim_takes_no_more_than_the_group_allows(runtime):
    await due_behind_the_planners_back(runtime, Capped, customers=4)
    claimed = await claim(runtime, Capped, 8)
    async with runtime.session_factory() as session:
        taken = dict(
            (
                await session.execute(
                    select(Capped.id, Capped.customer).where(
                        Capped.claimed_until.is_not(None)
                    )
                )
            )
            .tuples()
            .all()
        )
    assert sorted(claim_.pk[0] for claim_ in claimed) == sorted(taken)
    assert {claim_.version for claim_ in claimed} == {1}
    assert collections.Counter(taken.values()) == {
        f"customer-{index}": 2 for index in range(4)
    }


class Fetched(Base, Workflow):
    """A workflow limited by a column the application fills with anything."""

    __tablename__ = "wf_claim_fetched"
    __workflow_limit__ = Limit(by="domain", at_most=4)

    id: Mapped[int] = mapped_column(primary_key=True)
    domain: Mapped[str] = mapped_column(String, index=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


async def test_a_group_that_cannot_be_claimed_does_not_stop_the_table(
    runtime, monkeypatch
):
    bad, good = "x" * 300 + ".com", "a.com"
    due = datetime.datetime.now(datetime.UTC) - datetime.timedelta(seconds=1)
    async with runtime.session_factory() as session, session.begin():
        await session.execute(
            insert(Fetched),
            [
                {
                    "domain": domain,
                    "next_step": "work",
                    "wake_at": due,
                    "attempts": 0,
                    "wf_version": 0,
                }
                for domain in (bad, good)
            ],
        )

    real = claim_module.claim_group

    async def refuse_one(runtime, cls, spec, group, value, free, steps):
        """Fail for one group the way a bucket its key does not fit would.

        Args:
            runtime: The running engine.
            cls: The workflow class.
            spec: The workflow's limit.
            group: The column the limit groups by.
            value: The group being claimed.
            free: How many rows the pass still wants.
            steps: The steps this worker may run.

        Returns:
            What was claimed for a group that can be claimed.

        Raises:
            RuntimeError: For the group that cannot.
        """
        if value == bad:
            msg = "value too long for type character varying(256)"
            raise RuntimeError(msg)
        return await real(runtime, cls, spec, group, value, free, steps)

    monkeypatch.setattr(claim_module, "claim_group", refuse_one)
    claimed = await claim(runtime, Fetched, 8)

    async with runtime.session_factory() as session:
        domains = set(
            (
                await session.execute(
                    select(Fetched.domain).where(
                        Fetched.id.in_([taken.pk[0] for taken in claimed])
                    )
                )
            ).scalars()
        )
    # One group that cannot be claimed used to come out of claim() for the whole
    # table, so the groups behind it never ran either.
    assert domains == {good}


class Late(Base, Workflow):
    """A workflow whose rows come due at times the tests choose."""

    __tablename__ = "wf_claim_late"

    id: Mapped[int] = mapped_column(primary_key=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


async def test_a_claim_says_how_long_the_row_was_due(runtime):
    async with runtime.session_factory() as session, session.begin():
        await session.execute(
            insert(Late).values(
                next_step="work",
                wake_at=func.now() - datetime.timedelta(minutes=5),
                attempts=0,
                wf_version=0,
            )
        )
    async with runtime.session_factory() as session:
        before = (await session.execute(select(func.clock_timestamp()))).scalar_one()
    [taken] = await claim(runtime, Late, 1)
    async with runtime.session_factory() as session:
        wake_at, after = (
            await session.execute(
                select(Late.wake_at, func.clock_timestamp()).where(
                    Late.id == taken.pk[0]
                )
            )
        ).one()
    assert taken.late is not None
    assert before - wake_at <= taken.late <= after - wake_at


async def test_a_claim_that_takes_a_held_event_reads_no_delay(runtime):
    async with runtime.session_factory() as session, session.begin():
        await session.execute(
            insert(Late).values(
                next_step="work",
                # The wait's deadline, which the event beats.
                wake_at=func.now() + datetime.timedelta(hours=1),
                waiting_for="work",
                pending_event={"step": "work", "args": {}, "key": None},
                attempts=0,
                wf_version=0,
            )
        )
    [taken] = await claim(runtime, Late, 1)
    assert taken.late == datetime.timedelta(0)


async def test_a_claim_records_its_delay(runtime):
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader
    from reflex_workflow import otel

    async with runtime.session_factory() as session, session.begin():
        now = (await session.execute(select(func.now()))).scalar_one()
        await session.execute(
            insert(Late),
            [
                {
                    "next_step": "work",
                    "wake_at": now - datetime.timedelta(seconds=seconds),
                    "attempts": 0,
                    "wf_version": 0,
                }
                for seconds in (10, 20)
            ],
        )
    reader = InMemoryMetricReader()
    otel.enable(meter_provider=MeterProvider(metric_readers=[reader]))
    try:
        claimed = await claim(runtime, Late, 2)
    finally:
        otel.disable()
    [point] = metric_points(reader, otel.METRIC_CLAIM_DELAY)
    assert point.attributes == {otel.ATTR_TABLE: Late.__tablename__}
    assert point.count == 2
    delays = [taken.late.total_seconds() for taken in claimed if taken.late]
    assert len(delays) == 2
    assert point.sum == sum(delays)
    assert point.min == min(delays)
    assert point.max == max(delays)


class Abandoned(Base, Workflow):
    """A workflow whose rows the tests leave leased, as a worker that died would."""

    __tablename__ = "wf_claim_abandoned"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer: Mapped[str] = mapped_column(String)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


async def test_a_claim_says_whether_it_took_over_an_expired_lease(runtime):
    async with runtime.session_factory() as session, session.begin():
        # On the database clock, so the rows are due and the lease past
        # whatever the test's clock says.
        for customer, claimed_until in (
            ("fresh", None),
            ("abandoned", func.now() - datetime.timedelta(seconds=1)),
        ):
            await session.execute(
                insert(Abandoned).values(
                    customer=customer,
                    next_step="work",
                    wake_at=func.now(),
                    claimed_until=claimed_until,
                    attempts=0,
                    wf_version=0,
                )
            )
        ids = dict(
            (await session.execute(select(Abandoned.customer, Abandoned.id))).all()
        )
    claimed = {taken.pk[0]: taken for taken in await claim(runtime, Abandoned, 2)}
    assert claimed[ids["abandoned"]].reclaimed is True
    assert claimed[ids["fresh"]].reclaimed is False
    # The lease returned is still the one the claim wrote, not the one it replaced.
    assert claimed[ids["abandoned"]].until == claimed[ids["fresh"]].until


class AbandonedGroup(Base, Workflow):
    """Abandoned rows claimed a group at a time, so through claim_group()."""

    __tablename__ = "wf_claim_abandoned_group"
    __workflow_limit__ = Limit(by="customer", at_most=2)

    id: Mapped[int] = mapped_column(primary_key=True)
    customer: Mapped[str] = mapped_column(String, index=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


@pytest.mark.parametrize("cls", [Abandoned, AbandonedGroup])
async def test_a_claim_after_an_expired_lease_counts_its_delay_from_the_lease(
    runtime, cls
):
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(cls))
        await session.execute(
            insert(cls).values(
                customer="abandoned",
                next_step="work",
                # Due long before the worker that died took it.
                wake_at=func.now() - datetime.timedelta(minutes=10),
                claimed_until=func.now() - datetime.timedelta(minutes=1),
                attempts=0,
                wf_version=0,
            )
        )
        expired = (await session.execute(select(cls.claimed_until))).scalar_one()
    async with runtime.session_factory() as session:
        before = (await session.execute(select(func.clock_timestamp()))).scalar_one()
    [taken] = await claim(runtime, cls, 1)
    async with runtime.session_factory() as session:
        after = (await session.execute(select(func.clock_timestamp()))).scalar_one()
    assert taken.reclaimed is True
    assert taken.late is not None
    # Unheld since the lease ran out, not due since wake_at: the dead worker's
    # run is not delay.
    assert before - expired <= taken.late <= after - expired


class Backlog(Base, Workflow):
    """A workflow with far more due than one claim takes."""

    __tablename__ = "wf_claim_backlog"

    id: Mapped[int] = mapped_column(primary_key=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


def most_rows(plan: dict) -> int:
    """Return the most rows any node of an executed plan handled.

    Args:
        plan: One node of an EXPLAIN (ANALYZE, FORMAT JSON) plan.

    Returns:
        The largest count of rows a node produced or filtered out, over all
        of its loops.
    """
    handled = (plan["Actual Rows"] + plan.get("Rows Removed by Filter", 0)) * plan[
        "Actual Loops"
    ]
    return max([handled, *(most_rows(node) for node in plan.get("Plans", ()))])


HELD = {"step": "work", "args": {"args": [], "kwargs": {}}}


@pytest.mark.parametrize(
    "due",
    [
        pytest.param(
            {"next_step": "work", "waiting_for": None, "pending_event": None},
            id="on-time",
        ),
        pytest.param(
            {"next_step": None, "waiting_for": "work", "pending_event": HELD},
            id="holding-an-event",
        ),
        # A wait armed with its event already there: next_step is its timeout
        # step and wake_at the time it was armed, where on-time runs are found.
        pytest.param(
            {"next_step": "work", "waiting_for": "work", "pending_event": HELD},
            id="holding-an-event-past-a-timeout",
        ),
    ],
)
# A prepared statement may run on a generic plan, which sees each bind
# parameter as an unknown $n: a partial index whose condition names a value
# the claim sends as a parameter cannot be proven to cover the rows then.
@pytest.mark.parametrize("plan_cache_mode", ["force_custom_plan", "force_generic_plan"])
async def test_a_claim_reads_no_more_of_a_backlog_than_it_takes(
    runtime, due, plan_cache_mode
):
    backlog, leased, limit = 2000, 4, 8
    now = datetime.datetime.now(datetime.UTC)
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(Backlog))
        await session.execute(
            insert(Backlog),
            [
                due
                | {
                    "wake_at": now - datetime.timedelta(seconds=index + 1),
                    # The longest due are the ones other workers are running.
                    "claimed_until": now + datetime.timedelta(minutes=5)
                    if index >= backlog - leased
                    else None,
                    "attempts": 0,
                    "wf_version": 0,
                }
                for index in range(backlog)
            ],
        )
    stmt = claim_module.lease(runtime, Backlog, claim_module.due(Backlog, limit, None))
    async with runtime.session_factory() as session:
        conn = await session.connection()
        await conn.exec_driver_sql(f"ANALYZE {Backlog.__tablename__}")
        compiled = stmt.compile(dialect=conn.dialect)
        # Prepared with $n placeholders, as a driver that prepares it sends it.
        names = list(dict.fromkeys(re.findall(r"%\((\w+)\)s", str(compiled))))
        prepared = re.sub(
            r"%\((\w+)\)s", lambda found: f"${names.index(found[1]) + 1}", str(compiled)
        )
        await conn.exec_driver_sql(f"PREPARE claim AS {prepared}")
        await conn.exec_driver_sql(f"SET LOCAL plan_cache_mode = {plan_cache_mode}")
        driver = (await conn.get_raw_connection()).driver_connection
        values = ", ".join(
            Literal(compiled.params[name]).as_string(driver) for name in names
        )
        ((plan,),) = (
            await conn.exec_driver_sql(
                f"EXPLAIN (ANALYZE, FORMAT JSON) EXECUTE claim({values})"
            )
        ).all()
        # A prepared statement outlives the transaction; the plan mode does not.
        await conn.exec_driver_sql("DEALLOCATE claim")
        await session.rollback()
    # The pick walks its index past the leased rows and stops: what a
    # claim costs must not grow with how much is waiting behind it.
    assert most_rows(plan[0]["Plan"]) == limit + leased


class Mixed(Base, Workflow):
    """A workflow with runs due on time and runs holding the event they wait for."""

    __tablename__ = "wf_claim_mixed"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


async def test_a_claim_takes_the_longest_due_however_they_came_due(runtime):
    now = datetime.datetime.now(datetime.UTC)
    ahead = now + datetime.timedelta(hours=1)

    def ago(minutes: int) -> datetime.datetime:
        return now - datetime.timedelta(minutes=minutes)

    quiet = {
        "next_step": None,
        "wake_at": None,
        "waiting_for": None,
        "pending_event": None,
    }
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(Mixed))
        await session.execute(
            insert(Mixed),
            [
                quiet | row | {"attempts": 0, "wf_version": 0}
                for row in (
                    {"name": "timed-4m", "next_step": "work", "wake_at": ago(4)},
                    {"name": "timed-1m", "next_step": "work", "wake_at": ago(1)},
                    # Holding its answer: due whatever its wake_at reads, and
                    # first where it has none.
                    {"name": "held", "waiting_for": "work", "pending_event": HELD},
                    {
                        "name": "held-3m",
                        "waiting_for": "work",
                        "pending_event": HELD,
                        "wake_at": ago(3),
                    },
                    {
                        "name": "held-2m",
                        "next_step": "work",
                        "waiting_for": "work",
                        "pending_event": HELD,
                        "wake_at": ago(2),
                    },
                    {"name": "later", "next_step": "work", "wake_at": ahead},
                    {"name": "waiting", "waiting_for": "work", "wake_at": ahead},
                    {"name": "parked", "next_step": "work"},
                    {"name": "finished"},
                )
            ],
        )

    async def names(claimed: list[claim_module.Claimed]) -> list[str]:
        async with runtime.session_factory() as session:
            found = await session.execute(
                select(Mixed.name)
                .where(Mixed.id.in_([taken.pk[0] for taken in claimed]))
                .order_by(Mixed.wake_at, Mixed.id)
            )
            return list(found.scalars())

    # A held event's claim makes the row due as it takes it, so those sort last.
    assert await names(await claim(runtime, Mixed, 3)) == [
        "timed-4m",
        "held",
        "held-3m",
    ]
    assert await names(await claim(runtime, Mixed, 8)) == ["timed-1m", "held-2m"]
    assert await claim(runtime, Mixed, 8) == []


class Carried(Base, Workflow):
    """A workflow whose claim hands its run to the step."""

    __tablename__ = "wf_claim_carried"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Deferred, so only a load that asks for every column reads it.
    note: Mapped[str] = mapped_column(String, deferred=True)

    @step
    async def work(self):
        """Take a note and go straight on.

        Returns:
            The next step.
        """
        self.note = f"{self.note}, worked"
        return Carried.finish

    @step
    async def finish(self):
        """Stop."""


async def one_carried(runtime: Runtime) -> None:
    """Leave one due Carried row.

    Args:
        runtime: The runtime whose database to write.
    """
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(Carried))
        await session.execute(
            insert(Carried).values(
                note="kept",
                next_step="work",
                wake_at=func.now(),
                attempts=0,
                wf_version=0,
            )
        )


async def test_a_claim_hands_over_the_run_it_took(runtime):
    await one_carried(runtime)
    # A factory left to expire what it commits, as one is unless told not to:
    # the run has to be readable after the claim's own commit all the same.
    expiring = Runtime(
        async_sessionmaker(runtime.session_factory.kw["bind"]),
        asyncio.Event(),
        runtime.lease,
    )
    [taken] = await claim(expiring, Carried, 1)
    run = taken.run
    assert isinstance(run, Carried)
    assert (run.id, run.note, run.next_step, run.wf_version, run.claimed_until) == (
        taken.pk[0],
        "kept",
        "work",
        taken.version,
        taken.until,
    )


async def test_a_step_costs_one_statement_after_its_claim(runtime, monkeypatch):
    await one_carried(runtime)
    # No history table here, whatever another module's tests have mapped.
    monkeypatch.setattr(model, "ATTEMPTS", None)
    kinds: list[str] = []
    sync_engine = runtime.session_factory.kw["bind"].sync_engine

    def note_kind(_conn, _cursor, statement, *_rest) -> None:
        """Record the word a statement starts with.

        Args:
            _conn: The connection it runs on.
            _cursor: Its cursor.
            statement: The statement.
            *_rest: Its parameters and context.
        """
        kinds.append(statement.split(maxsplit=1)[0])

    event.listen(sync_engine, "before_cursor_execute", note_kind)
    try:
        [taken] = await claim(runtime, Carried, 1)
        # The lease, and the runs read back in the same transaction behind a
        # savepoint that its commit releases.
        assert kinds == ["WITH", "SAVEPOINT", "SELECT"]
        kinds.clear()
        outcome = await execute(
            runtime,
            Carried,
            taken.pk,
            taken.version,
            Lease(taken.until),
            row=taken.run,
        )
        # The step's commit, which also announces the step it left due.
        assert (outcome, kinds) == ("ok", ["UPDATE"])
    finally:
        event.remove(sync_engine, "before_cursor_execute", note_kind)
    async with runtime.session_factory() as session:
        left = (
            await session.execute(
                select(Carried.note, Carried.next_step, Carried.claimed_until)
            )
        ).all()
    assert left == [("kept, worked", "finish", None)]


class Legible(TypeDecorator[str]):
    """A string column that cannot be read back once it says ``illegible``."""

    impl = String
    cache_ok = True

    def process_result_value(self, value, dialect):
        """Refuse the one value no reader can make sense of.

        Args:
            value: What the database holds.
            dialect: The dialect reading it.

        Returns:
            The value.

        Raises:
            ValueError: If the value is ``illegible``.
        """
        if value == "illegible":
            msg = "cannot read this note"
            raise ValueError(msg)
        return value


class Smudged(Base, Workflow):
    """A workflow one of whose runs cannot be loaded."""

    __tablename__ = "wf_claim_smudged"

    id: Mapped[int] = mapped_column(primary_key=True)
    note: Mapped[str] = mapped_column(Legible)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


async def test_a_run_that_cannot_be_read_does_not_stop_the_claim_it_is_in(
    runtime, caplog
):
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(Smudged))
        await session.execute(
            insert(Smudged),
            [
                {
                    "note": note,
                    "next_step": "work",
                    "wake_at": datetime.datetime.now(datetime.UTC),
                    "attempts": 0,
                    "wf_version": 0,
                }
                for note in ("illegible", "plain")
            ],
        )
    claimed = await claim(runtime, Smudged, 2)
    # Both are leased, and each step is left to read its own run: the one that
    # cannot fails alone, where failing here would roll the whole claim back
    # and every later claim would pick the same run and fail the same way.
    assert [taken.run for taken in claimed] == [None, None]
    async with runtime.session_factory() as session:
        leased = await session.execute(
            select(func.count()).where(Smudged.claimed_until.is_not(None))
        )
        assert leased.scalar_one() == 2
    unread = (
        "reflex_workflow could not read back the Smudged runs it claimed; "
        "each step will read its own"
    )
    assert [record.getMessage() for record in caplog.records] == [unread]


class Unmigrated(Base, Workflow):
    """A workflow deployed before the migration that adds its newest column."""

    __tablename__ = "wf_claim_unmigrated"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Dropped from the table by the test, so reading it fails in the database.
    note: Mapped[str | None] = mapped_column(String)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


@pytest.mark.parametrize("on_database", [False, True], ids=["sessions", "database"])
async def test_a_claim_the_database_cannot_read_back_still_leases_its_runs(
    runtime, caplog, on_database
):
    async with runtime.session_factory() as session, session.begin():
        await session.execute(
            text(f"ALTER TABLE {Unmigrated.__tablename__} DROP COLUMN IF EXISTS note")
        )
        await session.execute(delete(Unmigrated))
        await session.execute(
            insert(Unmigrated),
            [
                {
                    "next_step": "work",
                    "wake_at": datetime.datetime.now(datetime.UTC),
                    "attempts": 0,
                    "wf_version": 0,
                }
            ]
            * 2,
        )
    database = PsycopgDatabase(URL) if on_database else None
    try:
        claimed = await claim(
            Runtime(database, asyncio.Event(), runtime.lease) if database else runtime,
            Unmigrated,
            2,
        )
    finally:
        if database is not None:
            await database.close()
    # A failed statement aborts a Postgres transaction, so the read must not
    # take the leases down with it: a claim that commits nothing while saying
    # it took both would have every pass take them again at once.
    assert [(taken.version, taken.run) for taken in claimed] == [(1, None)] * 2
    async with runtime.session_factory() as session:
        leased = await session.execute(
            select(Unmigrated.wf_version, Unmigrated.claimed_until.is_not(None))
        )
        assert leased.all() == [(1, True)] * 2
    unread = (
        "reflex_workflow could not read back the Unmigrated runs it claimed; "
        "each step will read its own"
    )
    assert [record.getMessage() for record in caplog.records] == [unread]


class Account(Base):
    """What several runs belong to."""

    __tablename__ = "wf_claim_account"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String)


class Billed(Base, Workflow):
    """A workflow that loads the account it belongs to along with each run."""

    __tablename__ = "wf_claim_billed"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey(Account.id))
    account: Mapped[Account] = relationship(lazy="joined")

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


class Owned(Base, Workflow):
    """A workflow whose account is only loaded when asked for."""

    __tablename__ = "wf_claim_owned"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey(Account.id))
    account: Mapped[Account] = relationship()

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


@pytest.mark.parametrize(
    ("cls", "handed_over"),
    [
        # Read together, both runs would hold the same Account, and steps that
        # run side by side would see what each other did to it.
        pytest.param(Billed, False, id="loaded-with-the-run"),
        pytest.param(Owned, True, id="loaded-when-asked"),
    ],
)
async def test_runs_that_would_share_what_they_load_are_read_by_their_own_steps(
    runtime, cls, handed_over
):
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(cls))
        await session.execute(delete(Account).where(Account.name == cls.__name__))
        account = (
            await session.execute(
                insert(Account).values(name=cls.__name__).returning(Account.id)
            )
        ).scalar_one()
        await session.execute(
            insert(cls),
            [
                {
                    "account_id": account,
                    "next_step": "work",
                    "wake_at": datetime.datetime.now(datetime.UTC),
                    "attempts": 0,
                    "wf_version": 0,
                }
            ]
            * 2,
        )
    claimed = await claim(runtime, cls, 2)
    assert [taken.run is not None for taken in claimed] == [handed_over] * 2


class ClaimRateBucket(Base):
    """Rate bucket table local to this module, avoiding the global RateBucket check."""

    __tablename__ = "wf_claim_rate_bucket"

    key: Mapped[str] = mapped_column(String(model.BUCKET_KEY_LENGTH), primary_key=True)
    tokens: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))


class RateLimited(Base, Workflow):
    """A workflow limited by rate per customer."""

    __tablename__ = "wf_claim_rate_limited"
    __workflow_limit__ = Limit(by="customer", rate=1, per=datetime.timedelta(hours=1))

    id: Mapped[int] = mapped_column(primary_key=True)
    customer: Mapped[str] = mapped_column(String, index=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


class CappedAndRated(Base, Workflow):
    """A workflow limited by both concurrency and rate per customer."""

    __tablename__ = "wf_claim_capped_and_rated"
    __workflow_limit__ = Limit(
        by="customer", at_most=1, rate=1, per=datetime.timedelta(hours=1)
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer: Mapped[str] = mapped_column(String, index=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


async def test_a_rate_limited_group_out_of_quota_does_not_hide_another_group(
    runtime, monkeypatch
):
    monkeypatch.setattr(model, "BUCKET", ClaimRateBucket)
    now = datetime.datetime.now(datetime.UTC)
    long_customer = "x" * 300
    hex_customer = "a" * 64
    exhausted = [
        *[f"exhausted-{i}" for i in range(claim_module.GROUPS_PER_PASS)],
        long_customer,
        hex_customer,
    ]
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(RateLimited))
        await session.execute(delete(ClaimRateBucket))
        for offset, customer in enumerate(exhausted):
            await session.execute(
                insert(RateLimited).values(
                    customer=customer,
                    next_step="work",
                    wake_at=now - datetime.timedelta(minutes=20 - offset),
                    attempts=0,
                    wf_version=0,
                )
            )
            await session.execute(
                insert(ClaimRateBucket).values(
                    key=claim_module.bucket_key(RateLimited, customer),
                    tokens=0.0,
                    updated_at=now,
                )
            )
        await session.execute(
            insert(RateLimited).values(
                customer="fresh",
                next_step="work",
                wake_at=now - datetime.timedelta(minutes=2),
                attempts=0,
                wf_version=0,
            )
        )
        await session.execute(
            insert(RateLimited).values(
                customer="refilled",
                next_step="work",
                wake_at=now - datetime.timedelta(minutes=1),
                attempts=0,
                wf_version=0,
            )
        )
        await session.execute(
            insert(ClaimRateBucket).values(
                key=claim_module.bucket_key(RateLimited, "refilled"),
                tokens=0.0,
                updated_at=now - datetime.timedelta(hours=2),
            )
        )

    spec = RateLimited.__workflow_limit__
    assert spec is not None
    eligible = await claim_module.waiting_groups(
        runtime,
        RateLimited,
        spec,
        RateLimited.customer,
        2 * claim_module.GROUPS_PER_PASS,
        None,
    )
    assert eligible == ["fresh", "refilled"]

    claimed = await claim(runtime, RateLimited, 2)
    async with runtime.session_factory() as session:
        customers = list(
            (
                await session.execute(
                    select(RateLimited.customer)
                    .where(RateLimited.id.in_([taken.pk[0] for taken in claimed]))
                    .order_by(RateLimited.wake_at)
                )
            ).scalars()
        )
    assert customers == ["fresh", "refilled"]


async def test_waiting_groups_applies_both_at_most_and_rate_limits(
    runtime, monkeypatch
):
    monkeypatch.setattr(model, "BUCKET", ClaimRateBucket)
    now = datetime.datetime.now(datetime.UTC)
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(CappedAndRated))
        await session.execute(delete(ClaimRateBucket))
        await session.execute(
            insert(CappedAndRated).values(
                customer="at-cap",
                next_step="work",
                wake_at=now - datetime.timedelta(minutes=10),
                claimed_until=now + datetime.timedelta(minutes=5),
                attempts=0,
                wf_version=0,
            )
        )
        await session.execute(
            insert(CappedAndRated).values(
                customer="at-cap",
                next_step="work",
                wake_at=now - datetime.timedelta(minutes=9),
                attempts=0,
                wf_version=0,
            )
        )
        await session.execute(
            insert(CappedAndRated).values(
                customer="out-of-quota",
                next_step="work",
                wake_at=now - datetime.timedelta(minutes=8),
                attempts=0,
                wf_version=0,
            )
        )
        await session.execute(
            insert(ClaimRateBucket).values(
                key=claim_module.bucket_key(CappedAndRated, "out-of-quota"),
                tokens=0.0,
                updated_at=now,
            )
        )
        await session.execute(
            insert(CappedAndRated).values(
                customer="ready",
                next_step="work",
                wake_at=now - datetime.timedelta(minutes=1),
                attempts=0,
                wf_version=0,
            )
        )

    spec = CappedAndRated.__workflow_limit__
    assert spec is not None
    eligible = await claim_module.waiting_groups(
        runtime, CappedAndRated, spec, CappedAndRated.customer, 10, None
    )
    assert eligible == ["ready"]


async def test_workflow_without_rate_limit_ignores_empty_rate_bucket(
    runtime, monkeypatch
):
    monkeypatch.setattr(model, "BUCKET", ClaimRateBucket)
    now = datetime.datetime.now(datetime.UTC)
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(Capped))
        await session.execute(delete(ClaimRateBucket))
        await session.execute(
            insert(Capped).values(
                customer="capped-only",
                next_step="work",
                wake_at=now - datetime.timedelta(minutes=1),
                attempts=0,
                wf_version=0,
            )
        )
        await session.execute(
            insert(ClaimRateBucket).values(
                key=claim_module.bucket_key(Capped, "capped-only"),
                tokens=0.0,
                updated_at=now,
            )
        )

    spec = Capped.__workflow_limit__
    assert spec is not None
    eligible = await claim_module.waiting_groups(
        runtime, Capped, spec, Capped.customer, 10, None
    )
    assert eligible == ["capped-only"]


class FlaggedRateLimited(Base, Workflow):
    """A workflow rate-limited by a nullable Boolean column."""

    __tablename__ = "wf_claim_flagged_rate_limited"
    __workflow_limit__ = Limit(
        by="is_priority", rate=1, per=datetime.timedelta(hours=1)
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    is_priority: Mapped[bool | None] = mapped_column(Boolean, index=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


async def test_boolean_rate_limited_group_out_of_quota_is_skipped(runtime, monkeypatch):
    monkeypatch.setattr(model, "BUCKET", ClaimRateBucket)
    now = datetime.datetime.now(datetime.UTC)
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(FlaggedRateLimited))
        await session.execute(delete(ClaimRateBucket))
        for flag, minutes_ago, tokens in (
            (True, 10, 0.0),
            (None, 5, 0.0),
            (False, 1, 1.0),
        ):
            await session.execute(
                insert(FlaggedRateLimited).values(
                    is_priority=flag,
                    next_step="work",
                    wake_at=now - datetime.timedelta(minutes=minutes_ago),
                    attempts=0,
                    wf_version=0,
                )
            )
            await session.execute(
                insert(ClaimRateBucket).values(
                    key=claim_module.bucket_key(FlaggedRateLimited, flag),
                    tokens=tokens,
                    updated_at=now,
                )
            )

    spec = FlaggedRateLimited.__workflow_limit__
    assert spec is not None
    eligible = await claim_module.waiting_groups(
        runtime,
        FlaggedRateLimited,
        spec,
        FlaggedRateLimited.is_priority,
        10,
        None,
    )
    assert eligible == [False]


class Color(enum.Enum):
    """Sample non-str enum whose Python ``str()`` differs from its SQL label."""

    m0 = "m0"
    m1 = "m1"
    m2 = "m2"
    m3 = "m3"
    ready = "ready"


class Tag:
    """Unhashable wrapper whose ``str()`` differs from its stored SQL value."""

    def __init__(self, code: str) -> None:
        """Store the raw tag code.

        Args:
            code: Raw code persisted in the database.
        """
        self.code = code

    def __str__(self) -> str:
        """Return a prefixed representation distinct from the SQL text.

        Returns:
            Prefixed tag string.
        """
        return f"tag:{self.code}"

    def __eq__(self, other: object) -> bool:
        """Compare tags by code.

        Args:
            other: Object to compare against.

        Returns:
            Whether ``other`` is a ``Tag`` with the same code.
        """
        return isinstance(other, Tag) and self.code == other.code

    def __repr__(self) -> str:
        """Return a debug representation.

        Returns:
            Debug string for the tag.
        """
        return f"Tag({self.code!r})"


class TagColumn(TypeDecorator[Tag]):
    """Store :class:`Tag` values as their raw code string."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value: Tag | None, dialect) -> str | None:
        """Convert a :class:`Tag` to its stored string.

        Args:
            value: Tag to store, or None.
            dialect: Active SQLAlchemy dialect.

        Returns:
            Raw code string, or None.
        """
        return value.code if value is not None else None

    def process_result_value(self, value: str | None, dialect) -> Tag | None:
        """Wrap a stored string back into a :class:`Tag`.

        Args:
            value: Raw code read from the database, or None.
            dialect: Active SQLAlchemy dialect.

        Returns:
            Wrapped tag, or None.
        """
        return Tag(value) if value is not None else None


class TimestampRateLimited(Base, Workflow):
    """A workflow rate-limited by a nullable timezone-aware DateTime column."""

    __tablename__ = "wf_claim_timestamp_rate_limited"
    __workflow_limit__ = Limit(by="slot", rate=1, per=datetime.timedelta(hours=1))

    id: Mapped[int] = mapped_column(primary_key=True)
    slot: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


class FloatRateLimited(Base, Workflow):
    """A workflow rate-limited by a nullable Float column."""

    __tablename__ = "wf_claim_float_rate_limited"
    __workflow_limit__ = Limit(by="score", rate=1, per=datetime.timedelta(hours=1))

    id: Mapped[int] = mapped_column(primary_key=True)
    score: Mapped[float | None] = mapped_column(Float, index=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


class ColoredRateLimited(Base, Workflow):
    """A workflow rate-limited by a nullable Enum column."""

    __tablename__ = "wf_claim_colored_rate_limited"
    __workflow_limit__ = Limit(by="color", rate=1, per=datetime.timedelta(hours=1))

    id: Mapped[int] = mapped_column(primary_key=True)
    color: Mapped[Color | None] = mapped_column(
        Enum(Color, name="wf_claim_color"), index=True
    )

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


class TaggedRateLimited(Base, Workflow):
    """A workflow rate-limited by a nullable custom TypeDecorator column."""

    __tablename__ = "wf_claim_tagged_rate_limited"
    __workflow_limit__ = Limit(by="tag", rate=1, per=datetime.timedelta(hours=1))

    id: Mapped[int] = mapped_column(primary_key=True)
    tag: Mapped[Tag | None] = mapped_column(TagColumn, index=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


class DecimalRateLimited(Base, Workflow):
    """A workflow rate-limited by a nullable Numeric column."""

    __tablename__ = "wf_claim_decimal_rate_limited"
    __workflow_limit__ = Limit(by="amount", rate=1, per=datetime.timedelta(hours=1))

    id: Mapped[int] = mapped_column(primary_key=True)
    amount: Mapped[decimal.Decimal | None] = mapped_column(Numeric, index=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


class DateRateLimited(Base, Workflow):
    """A workflow rate-limited by a nullable Date column."""

    __tablename__ = "wf_claim_date_rate_limited"
    __workflow_limit__ = Limit(by="day", rate=1, per=datetime.timedelta(hours=1))

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[datetime.date | None] = mapped_column(Date, index=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


@pytest.mark.parametrize(
    ("cls", "column_name", "exhausted", "ready"),
    [
        pytest.param(
            TimestampRateLimited,
            "slot",
            [
                datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC),
                datetime.datetime(2026, 1, 2, 3, 4, 5, 100000, tzinfo=datetime.UTC),
                datetime.datetime(2026, 1, 2, 3, 4, 6, tzinfo=datetime.UTC),
                datetime.datetime(2026, 1, 2, 3, 4, 7, tzinfo=datetime.UTC),
                None,
            ],
            datetime.datetime(2026, 1, 2, 3, 5, 0, tzinfo=datetime.UTC),
            id="datetime",
        ),
        pytest.param(
            FloatRateLimited,
            "score",
            [0.0, 1.0, 1e15, float("nan"), None],
            2.0,
            id="float",
        ),
        pytest.param(
            ColoredRateLimited,
            "color",
            [Color.m0, Color.m1, Color.m2, Color.m3, None],
            Color.ready,
            id="enum",
        ),
        pytest.param(
            TaggedRateLimited,
            "tag",
            [Tag("g0"), Tag("g1"), Tag("g2"), Tag("g3"), None],
            Tag("ready"),
            id="type-decorator",
        ),
        pytest.param(
            DecimalRateLimited,
            "amount",
            [
                decimal.Decimal("1.20"),
                decimal.Decimal("0.0000001"),
                decimal.Decimal(0),
                decimal.Decimal("NaN"),
                None,
            ],
            decimal.Decimal("2.50"),
            id="decimal",
        ),
        pytest.param(
            DateRateLimited,
            "day",
            [
                datetime.date(2026, 1, 1),
                datetime.date(2026, 1, 2),
                datetime.date(2026, 1, 3),
                datetime.date(2026, 1, 4),
                None,
            ],
            datetime.date(2026, 1, 5),
            id="date",
        ),
    ],
)
async def test_typed_rate_limited_groups_out_of_quota_are_skipped(
    runtime, monkeypatch, cls, column_name, exhausted, ready
):
    monkeypatch.setattr(model, "BUCKET", ClaimRateBucket)
    now = datetime.datetime.now(datetime.UTC)
    column = getattr(cls, column_name)
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(cls))
        await session.execute(delete(ClaimRateBucket))
        for offset, value in enumerate(exhausted):
            await session.execute(
                insert(cls).values(**{
                    column_name: value,
                    "next_step": "work",
                    "wake_at": now - datetime.timedelta(minutes=20 - offset),
                    "attempts": 0,
                    "wf_version": 0,
                })
            )
            await session.execute(
                insert(ClaimRateBucket).values(
                    key=claim_module.bucket_key(cls, value),
                    tokens=0.0,
                    updated_at=now,
                )
            )
        await session.execute(
            insert(cls).values(**{
                column_name: ready,
                "next_step": "work",
                "wake_at": now - datetime.timedelta(minutes=1),
                "attempts": 0,
                "wf_version": 0,
            })
        )

    spec = cls.__workflow_limit__
    assert spec is not None
    eligible = await claim_module.waiting_groups(
        runtime,
        cls,
        spec,
        column,
        claim_module.GROUPS_PER_PASS,
        None,
    )
    assert eligible == [ready]

    claimed = await claim(runtime, cls, 1)
    assert len(claimed) == 1
    async with runtime.session_factory() as session:
        values = list(
            (
                await session.execute(select(column).where(cls.id == claimed[0].pk[0]))
            ).scalars()
        )
    assert values == [ready]


class FoldedTagColumn(TypeDecorator[Tag]):
    """Store raw strings that collapse to one :class:`Tag` when read back."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value: Tag | str | None, dialect) -> str | None:
        """Persist raw strings or :class:`Tag` codes directly.

        Args:
            value: Raw string, tag, or None.
            dialect: Active SQLAlchemy dialect.

        Returns:
            Raw code string, or None.
        """
        if value is None:
            return None
        return value.code if isinstance(value, Tag) else value

    def process_result_value(self, value: str | None, dialect) -> Tag | None:
        """Collapse any ``dup*`` string onto ``Tag("dup")``.

        Args:
            value: Raw code read from the database, or None.
            dialect: Active SQLAlchemy dialect.

        Returns:
            Folded tag, or None.
        """
        if value is None:
            return None
        return Tag("dup") if value.startswith("dup") else Tag(value)


class FoldedTagRateLimited(Base, Workflow):
    """A workflow whose TypeDecorator can map distinct DB values to one bucket."""

    __tablename__ = "wf_claim_folded_tag_rate_limited"
    __workflow_limit__ = Limit(by="tag", rate=1, per=datetime.timedelta(hours=1))

    id: Mapped[int] = mapped_column(primary_key=True)
    tag: Mapped[Tag | None] = mapped_column(FoldedTagColumn, index=True)

    @step
    async def work(self):
        """Never run: these tests claim rows and stop there."""


async def test_pick_eligible_groups_expands_past_colliding_keys_and_handles_all_exhausted(
    runtime, monkeypatch
):
    monkeypatch.setattr(model, "BUCKET", ClaimRateBucket)
    now = datetime.datetime.now(datetime.UTC)
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(FoldedTagRateLimited))
        await session.execute(delete(ClaimRateBucket))
        # Four distinct DB strings fold to the same exhausted Tag("dup") bucket
        # key, so initial page = most (2) + len(exhausted) (1) = 3 is too small
        # and _pick_eligible_groups must expand its limit window to reach ready rows.
        for raw in ("dup1", "dup2", "dup3", "dup4"):
            await session.execute(
                insert(FoldedTagRateLimited).values(
                    tag=raw,
                    next_step="work",
                    wake_at=now - datetime.timedelta(minutes=10),
                    attempts=0,
                    wf_version=0,
                )
            )
        await session.execute(
            insert(ClaimRateBucket).values(
                key=claim_module.bucket_key(FoldedTagRateLimited, Tag("dup")),
                tokens=0.0,
                updated_at=now,
            )
        )

    spec = FoldedTagRateLimited.__workflow_limit__
    assert spec is not None
    # All waiting groups exhausted returns an empty list cleanly.
    assert (
        await claim_module.waiting_groups(
            runtime,
            FoldedTagRateLimited,
            spec,
            FoldedTagRateLimited.tag,
            2,
            None,
        )
        == []
    )

    async with runtime.session_factory() as session, session.begin():
        for offset, raw in enumerate(("r1", "r2")):
            await session.execute(
                insert(FoldedTagRateLimited).values(
                    tag=raw,
                    next_step="work",
                    wake_at=now - datetime.timedelta(minutes=5 - offset),
                    attempts=0,
                    wf_version=0,
                )
            )

    eligible = await claim_module.waiting_groups(
        runtime,
        FoldedTagRateLimited,
        spec,
        FoldedTagRateLimited.tag,
        2,
        None,
    )
    assert eligible == [Tag("r1"), Tag("r2")]


async def test_typed_rate_limited_groups_work_through_driver_store(
    runtime, monkeypatch
):
    monkeypatch.setattr(model, "BUCKET", ClaimRateBucket)
    now = datetime.datetime.now(datetime.UTC)
    exhausted = [Tag("g0"), Tag("g1"), Tag("g2"), Tag("g3"), None]
    ready = Tag("ready")
    async with runtime.session_factory() as session, session.begin():
        await session.execute(delete(TaggedRateLimited))
        await session.execute(delete(ClaimRateBucket))
        for offset, value in enumerate(exhausted):
            await session.execute(
                insert(TaggedRateLimited).values(
                    tag=value,
                    next_step="work",
                    wake_at=now - datetime.timedelta(minutes=20 - offset),
                    attempts=0,
                    wf_version=0,
                )
            )
            await session.execute(
                insert(ClaimRateBucket).values(
                    key=claim_module.bucket_key(TaggedRateLimited, value),
                    tokens=0.0,
                    updated_at=now,
                )
            )
        await session.execute(
            insert(TaggedRateLimited).values(
                tag=ready,
                next_step="work",
                wake_at=now - datetime.timedelta(minutes=1),
                attempts=0,
                wf_version=0,
            )
        )

    database = PsycopgDatabase(URL)
    try:
        driver_runtime = Runtime(database, asyncio.Event(), runtime.lease)
        spec = TaggedRateLimited.__workflow_limit__
        assert spec is not None
        eligible = await claim_module.waiting_groups(
            driver_runtime,
            TaggedRateLimited,
            spec,
            TaggedRateLimited.tag,
            claim_module.GROUPS_PER_PASS,
            None,
        )
        assert eligible == [ready]
    finally:
        await database.close()
