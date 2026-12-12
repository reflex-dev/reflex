"""Tests for starting a run keyed on one column, and for tracing the handles.

The starts run against a real Postgres: set REFLEX_TEST_POSTGRES to a
postgresql:// URL for a database the tests may wipe.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator, Iterator

import pytest
import pytest_asyncio
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode
from reflex_workflow import RunConflict, Workflow, connect_workflows, otel, step
from reflex_workflow.engine import handles
from reflex_workflow.model import as_call
from sqlalchemy import (
    Index,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    and_,
    func,
    or_,
    text,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from tests.units.conftest import metric_points

from .psycopg_database import PsycopgDatabase

URL = os.environ.get("REFLEX_TEST_POSTGRES", "")
ASYNC_URL = URL.replace("postgresql://", "postgresql+psycopg://", 1)

needs_postgres = pytest.mark.skipif(
    not URL, reason="set REFLEX_TEST_POSTGRES to test against Postgres"
)
in_module_loop = pytest.mark.asyncio(loop_scope="module")


class Base(DeclarativeBase):
    """The tables these tests declare."""


class Onboarding(Base, Workflow):
    """A run keyed on the event that started it, with other unique keys beside it."""

    __tablename__ = "handles_onboarding"
    __table_args__ = (
        UniqueConstraint("team", "seat", name="uq_handles_onboarding_seat"),
        Index("ix_handles_onboarding_note", "note"),
        Index("ix_handles_onboarding_ref", "ref", unique=True),
        Index("ix_handles_onboarding_lower", func.lower(text("email")), unique=True),
        Index(
            "ix_handles_onboarding_slot",
            "slot",
            unique=True,
            postgresql_where=text("slot <> ''"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String, unique=True)
    trigger_key: Mapped[str | None] = mapped_column(String, unique=True, default=None)
    team: Mapped[str] = mapped_column(String, default=lambda: uuid.uuid4().hex)
    seat: Mapped[int] = mapped_column(default=0)
    note: Mapped[str] = mapped_column(String, default="")
    ref: Mapped[str] = mapped_column(String, default=lambda: uuid.uuid4().hex)
    slot: Mapped[str] = mapped_column(String, default="")
    email: Mapped[str] = mapped_column(String, default=lambda: uuid.uuid4().hex)
    rank: Mapped[int] = mapped_column(default=0)
    score: Mapped[int] = mapped_column(default=0)
    code: Mapped[str] = mapped_column("referral_code", String, default="")

    @step
    async def welcome(self):
        """Do nothing; only the start is under test."""
        return

    @step
    async def answer(self, text: str):
        """Take a delivered event; only the delivery is under test.

        Args:
            text: The event's content.
        """
        return


# Declared in the order they are read in, as a leaderboard's would be.
Index("ix_handles_onboarding_rank", Onboarding.rank.desc())
Index("ix_handles_onboarding_score", Onboarding.score.desc().nulls_last())


class Deferred(Base, Workflow):
    """A run whose only unique constraint is deferrable."""

    __tablename__ = "handles_deferred"
    __table_args__ = (
        UniqueConstraint("later", name="uq_handles_deferred_later", deferrable=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    later: Mapped[str] = mapped_column(String)

    @step
    async def go(self):
        """Do nothing."""
        return


class DeferredKey(Base, Workflow):
    """A run whose primary key is deferrable."""

    __tablename__ = "handles_deferred_key"
    __table_args__ = (PrimaryKeyConstraint("id", deferrable=True),)

    id: Mapped[int] = mapped_column()

    @step
    async def go(self):
        """Do nothing."""
        return


class Seat(Base, Workflow):
    """A run with a composite primary key."""

    __tablename__ = "handles_seat"

    team: Mapped[str] = mapped_column(String, primary_key=True)
    seat: Mapped[int] = mapped_column(primary_key=True)

    @step
    async def go(self):
        """Do nothing."""
        return


@pytest_asyncio.fixture(
    scope="module", loop_scope="module", params=["on_sessions", "on_database"]
)
async def workflows(request) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Fresh tables, addressed without a worker.

    Each test runs with the engine on a SQLAlchemy session factory, and again on
    a ``Database`` that runs its statements through psycopg itself.

    Args:
        request: Which of the two this run is.

    Yields:
        A session factory for the test database.
    """
    engine = create_async_engine(ASYNC_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    database = PsycopgDatabase(URL) if request.param == "on_database" else None
    async with connect_workflows(database or factory):
        yield factory
    if database is not None:
        await database.close()
    await engine.dispose()


def _onboarding(**columns: object) -> Onboarding:
    """Make a row whose unique columns clash with no other unless given.

    Args:
        **columns: Columns to set, over a fresh user_id and trigger_key.

    Returns:
        The transient row.
    """
    columns.setdefault("user_id", f"u-{uuid.uuid4().hex}")
    columns.setdefault("trigger_key", uuid.uuid4().hex)
    return Onboarding(**columns)


KEYED = {"key": Onboarding.trigger_key}


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
async def test_a_repeat_of_the_key_returns_false():
    key = uuid.uuid4().hex
    first = _onboarding(trigger_key=key)
    assert await first.start(Onboarding.welcome, **KEYED) is True
    assert first.id is not None

    # A resend: the same key, whatever else the row says.
    resend = _onboarding(trigger_key=key)
    assert await resend.start(Onboarding.welcome, **KEYED) is False
    assert resend.id is None


async def _blocked_on_a_lock(factory: async_sessionmaker[AsyncSession]) -> None:
    """Wait until another connection is waiting on a lock.

    Args:
        factory: A session factory for the test database.
    """
    query = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE wait_event_type = 'Lock' AND datname = current_database()"
    )
    for _ in range(500):
        async with factory() as session:
            if (await session.execute(query)).scalar_one():
                return
        await asyncio.sleep(0.01)
    msg = "the start never waited on the other copy"
    raise AssertionError(msg)


@needs_postgres
@in_module_loop
async def test_a_resend_racing_the_original_returns_false(
    workflows: async_sessionmaker[AsyncSession],
):
    # Postgres checks only the key's index before inserting. A copy committed
    # after that check is found first on user_id, which raises 23505 on a row
    # that is the same event.
    user, key = f"u-{uuid.uuid4().hex}", uuid.uuid4().hex
    async with workflows() as original, original.begin():
        await original.execute(
            handles.insertion(
                _onboarding(user_id=user, trigger_key=None), as_call(Onboarding.welcome)
            )
        )
        resend = asyncio.ensure_future(
            _onboarding(user_id=user, trigger_key=key).start(
                Onboarding.welcome, **KEYED
            )
        )
        await _blocked_on_a_lock(workflows)
        await original.execute(
            update(Onboarding).where(Onboarding.user_id == user).values(trigger_key=key)
        )
    assert await resend is False


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
async def test_a_clash_on_another_unique_column_raises_run_conflict():
    user = f"u-{uuid.uuid4().hex}"
    assert await _onboarding(user_id=user).start(Onboarding.welcome, **KEYED)

    late = _onboarding(user_id=user)
    with pytest.raises(RunConflict) as raised:
        await late.start(Onboarding.welcome, **KEYED)
    assert raised.value.constraint == "handles_onboarding_user_id_key"
    assert str(raised.value) == (
        "the row clashes with an existing one on handles_onboarding_user_id_key"
    )
    assert late.id is None


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
async def test_a_clash_on_a_multi_column_constraint_names_it():
    team = uuid.uuid4().hex
    assert await _onboarding(team=team).start(Onboarding.welcome, **KEYED)

    with pytest.raises(RunConflict) as raised:
        await _onboarding(team=team).start(Onboarding.welcome, **KEYED)
    assert raised.value.constraint == "uq_handles_onboarding_seat"


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
async def test_an_empty_nullable_key_never_counts_as_a_repeat():
    assert await _onboarding(trigger_key=None).start(Onboarding.welcome, **KEYED)
    assert await _onboarding(trigger_key=None).start(Onboarding.welcome, **KEYED)


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
async def test_without_key_any_clash_returns_false():
    user = f"u-{uuid.uuid4().hex}"
    assert await _onboarding(user_id=user).start(Onboarding.welcome) is True
    assert await _onboarding(user_id=user).start(Onboarding.welcome) is False


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
async def test_a_single_column_primary_key_is_a_key():
    row = _onboarding()
    assert await row.start(Onboarding.welcome, key=Onboarding.id) is True
    again = _onboarding(id=row.id)
    assert await again.start(Onboarding.welcome, key=Onboarding.id) is False


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
async def test_a_unique_index_is_a_key():
    ref = uuid.uuid4().hex
    assert await _onboarding(ref=ref).start(Onboarding.welcome, key=Onboarding.ref)
    repeat = _onboarding(ref=ref)
    assert await repeat.start(Onboarding.welcome, key=Onboarding.ref) is False

    # The trigger key is then just another unique column.
    clash = _onboarding(trigger_key=repeat.trigger_key)
    assert await clash.start(Onboarding.welcome, **KEYED)
    with pytest.raises(RunConflict) as raised:
        await _onboarding(trigger_key=repeat.trigger_key).start(
            Onboarding.welcome, key=Onboarding.ref
        )
    assert raised.value.constraint == "handles_onboarding_trigger_key_key"


def test_key_names_the_column_it_resolves_to():
    table = Onboarding.__table__
    assert handles.key_column(Onboarding, Onboarding.trigger_key) is table.c.trigger_key
    assert handles.key_column(Onboarding, Onboarding.id) is table.c.id
    assert handles.key_column(Onboarding, Onboarding.ref) is table.c.ref


def _refusal(cls: type[Workflow], key: object) -> str:
    """Describe how key_column refuses a key.

    Args:
        cls: The workflow class.
        key: What was passed as key=.

    Returns:
        The exception's type and message.
    """
    with pytest.raises((TypeError, ValueError)) as raised:
        handles.key_column(cls, key)  # pyright: ignore[reportArgumentType]
    return f"{type(raised.value).__name__}: {raised.value}"


def test_key_must_be_one_unique_column_of_the_row():
    not_unique = "which is not unique on its own; give it unique=True."
    assert _refusal(Onboarding, Onboarding.note) == (
        f"ValueError: key= names Onboarding.note, {not_unique}"
    )
    assert _refusal(Onboarding, Onboarding.team) == (
        f"ValueError: key= names Onboarding.team, {not_unique}"
    )
    assert _refusal(Onboarding, Onboarding.slot) == (
        f"ValueError: key= names Onboarding.slot, {not_unique}"
    )
    assert _refusal(Deferred, Deferred.later) == (
        f"ValueError: key= names Deferred.later, {not_unique}"
    )
    assert _refusal(Onboarding, Onboarding.email) == (
        f"ValueError: key= names Onboarding.email, {not_unique}"
    )
    assert _refusal(DeferredKey, DeferredKey.id) == (
        f"ValueError: key= names DeferredKey.id, {not_unique}"
    )
    assert _refusal(Seat, Seat.team) == (
        f"ValueError: key= names Seat.team, {not_unique}"
    )
    assert _refusal(Onboarding, "trigger_key") == (
        "TypeError: key= must be one column of Onboarding, not 'trigger_key'."
    )
    assert _refusal(Onboarding, Seat.team) == (
        f"TypeError: key= must be one column of Onboarding, not {Seat.team!r}."
    )


UNINDEXED = [
    # The second column of a constraint, which an index on the pair cannot find.
    (Onboarding, (Onboarding.seat == 1,), ("seat",)),
    (Onboarding, (Onboarding.seat.in_([1, 2]),), ("seat",)),
    # Indexed only as lower(email), which a comparison of the column cannot use.
    (Onboarding, (Onboarding.email == "a@b.c",), ("email",)),
    (
        Onboarding,
        (Onboarding.seat == 1, Onboarding.email == "a@b.c"),
        ("seat", "email"),
    ),
    (
        Onboarding,
        (and_(Onboarding.seat == 1, Onboarding.email == "a@b.c"),),
        ("seat", "email"),
    ),
    (Seat, (Seat.seat == 1,), ("seat",)),
    (Onboarding, (Onboarding.code == "c",), ("referral_code",)),
    # Whether an indexed column is null narrows little: most rows agree.
    (Onboarding, (Onboarding.seat == 1, Onboarding.next_step.is_not(None)), ("seat",)),
    (Onboarding, (Onboarding.seat == 1, Onboarding.waiting_for.is_(None)), ("seat",)),
    # Whatever leads an index, a constraint or the key answers for the lookup.
    (Onboarding, (Onboarding.id == 1,), ()),
    (Onboarding, (Onboarding.user_id == "u",), ()),
    (Onboarding, (Onboarding.note == "n",), ()),
    (Onboarding, (Onboarding.ref == "r",), ()),
    (Onboarding, (Onboarding.slot == "s",), ()),
    (Onboarding, (Onboarding.team == "t",), ()),
    # In whatever order the index keeps it.
    (Onboarding, (Onboarding.rank == 1,), ()),
    (Onboarding, (Onboarding.score == 1,), ()),
    (Seat, (Seat.team == "t",), ()),
    # As it does when it is only one of the conditions, or bounds a range.
    (Onboarding, (Onboarding.seat == 1, Onboarding.team == "t"), ()),
    (Onboarding, (Onboarding.seat == 1, Onboarding.note > "n"), ()),
    # A range on its own addresses no run in particular.
    (Onboarding, (Onboarding.seat > 1,), ()),
    (Onboarding, (Onboarding.seat != 1,), ()),
    # Nothing is said of what cannot be judged from the model.
    (Onboarding, (or_(Onboarding.seat == 1, Onboarding.email == "a@b.c"),), ()),
    (Onboarding, (func.lower(Onboarding.email) == "a@b.c",), ()),
    (Onboarding, (Onboarding.seat == Seat.seat,), ()),
    (Onboarding, (Onboarding.seat == 1, func.lower(Onboarding.email) == "a@b.c"), ()),
    (Onboarding, (), ()),
]


@pytest.mark.parametrize(("cls", "where", "columns"), UNINDEXED)
def test_a_lookup_no_index_answers_names_its_columns(cls, where, columns):
    assert handles.unindexed(cls, where) == columns


def test_a_fan_outs_children_are_not_a_lookup_to_warn_about():
    parent = Onboarding(id=7)
    assert handles.unindexed(Onboarding, parent.children(Onboarding).where) == ()


def advice(*columns: str) -> str:
    """The warning for a lookup by these columns of Onboarding.

    Args:
        *columns: The columns it names, in the order written.

    Returns:
        The message, word for word.
    """
    return (
        f"Onboarding.by(...) looks up runs by {' and '.join(columns)}, which no "
        "index on handles_onboarding leads with, so every call reads the whole "
        f"table. Give {' or '.join(columns)} index=True (or unique=True) and "
        "migrate."
    )


def test_an_unindexed_lookup_is_warned_about_once(monkeypatch, caplog):
    monkeypatch.setattr(handles, "_advised", set())
    with caplog.at_level("WARNING", logger=handles.logger.name):
        for _ in range(3):
            handles.advise_index(Onboarding, (Onboarding.seat == 1,))
        handles.advise_index(Onboarding, (Onboarding.user_id == "u",))
        handles.advise_index(Onboarding, (Onboarding.email == "a@b.c",))
        # The same lookup, whichever way round it is written.
        handles.advise_index(
            Onboarding, (Onboarding.seat == 1, Onboarding.email == "a@b.c")
        )
        handles.advise_index(
            Onboarding, (Onboarding.email == "a@b.c", Onboarding.seat == 1)
        )
        # Named as the model names it, not as the database does.
        handles.advise_index(Onboarding, (Onboarding.code == "c",))
    assert [record.getMessage() for record in caplog.records] == [
        advice("seat"),
        advice("email"),
        advice("seat", "email"),
        advice("code"),
    ]


OPERATIONS = {
    "get": lambda handle: handle.get(),
    "all": lambda handle: handle.all(),
    "run": lambda handle: handle.run(Onboarding.welcome),
    "deliver": lambda handle: handle.deliver(Onboarding.answer("hello")),
    "cancel": lambda handle: handle.cancel(),
}


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
@pytest.mark.parametrize("operation", list(OPERATIONS))
async def test_every_handle_operation_warns_of_an_unindexed_lookup(
    operation: str, monkeypatch, caplog
):
    monkeypatch.setattr(handles, "_advised", set())
    with caplog.at_level("WARNING", logger=handles.logger.name):
        await OPERATIONS[operation](Onboarding.by(Onboarding.seat == -1))
        await OPERATIONS[operation](Onboarding.by(Onboarding.user_id == "nobody"))
    assert [record.getMessage() for record in caplog.records] == [
        advice("seat"),
    ]


class UniqueViolation(Exception):
    """A unique violation the way asyncpg raises it, naming its constraint itself."""

    sqlstate = "23505"
    constraint_name = "uq_handles_onboarding_seat"


def test_a_drivers_own_unique_violation_names_its_constraint():
    assert handles._unique_violation(UniqueViolation()) == (
        True,
        "uq_handles_onboarding_seat",
    )


@pytest.fixture
def telemetry() -> Iterator[tuple[InMemorySpanExporter, InMemoryMetricReader]]:
    """Enable the engine's trace points against in-memory sinks.

    Yields:
        The span exporter and the metric reader.
    """
    exporter = InMemorySpanExporter()
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(exporter))
    reader = InMemoryMetricReader()
    otel.enable(
        tracer_provider=tracer_provider,
        meter_provider=MeterProvider(metric_readers=[reader]),
    )
    try:
        yield exporter, reader
    finally:
        otel.disable()


def _operation_spans(exporter: InMemorySpanExporter) -> list[ReadableSpan]:
    """The finished spans of the handles, in the order they ended.

    Args:
        exporter: The enabled exporter.

    Returns:
        The spans named for an operation.
    """
    return [
        span
        for span in exporter.get_finished_spans()
        if (span.attributes or {}).get(otel.ATTR_MESSAGING_SYSTEM)
        == otel.MESSAGING_SYSTEM
    ]


def _counted(reader: InMemoryMetricReader) -> dict[tuple[str, ...], int]:
    """The operations counter, by operation, step, result and error type.

    Args:
        reader: The enabled reader.

    Returns:
        Each recorded combination and how many times it was counted.
    """
    counted = {}
    for point in metric_points(reader, otel.OPERATIONS_METRIC):
        attributes = dict(point.attributes)
        assert attributes.pop(otel.ATTR_TABLE) == Onboarding.__tablename__
        key = (
            attributes.pop(otel.ATTR_OPERATION),
            attributes.pop(otel.ATTR_STEP, None),
            attributes.pop(otel.ATTR_RESULT),
            *(
                [attributes.pop(otel.ATTR_ERROR_TYPE)]
                if otel.ATTR_ERROR_TYPE in attributes
                else []
            ),
        )
        assert attributes == {}
        counted[key] = point.value
    return counted


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
async def test_each_handle_is_a_producer_span_carrying_what_it_returned(
    telemetry: tuple[InMemorySpanExporter, InMemoryMetricReader],
):
    exporter, reader = telemetry
    name = Onboarding.__tablename__
    table = {
        otel.ATTR_TABLE: name,
        otel.ATTR_MESSAGING_SYSTEM: otel.MESSAGING_SYSTEM,
        otel.ATTR_MESSAGING_DESTINATION: name,
    }
    sent = {**table, otel.ATTR_MESSAGING_OPERATION_TYPE: "send"}
    welcome = {**sent, otel.ATTR_STEP: "welcome"}
    answer = {**sent, otel.ATTR_STEP: "answer"}
    key = uuid.uuid4().hex
    row = _onboarding(trigger_key=key)
    with otel._tracer.start_as_current_span("handler") as handler:
        assert await row.start(Onboarding.welcome, **KEYED) is True
        assert (
            await _onboarding(trigger_key=key).start(Onboarding.welcome, **KEYED)
            is False
        )
        this, nothing = (
            Onboarding.by(Onboarding.id == row.id),
            Onboarding.by(Onboarding.id == -1),
        )
        assert await this.run(Onboarding.welcome) == 1
        assert await nothing.run(Onboarding.welcome) == 0
        # Held for the wait the scheduled step has yet to arm, then refused
        # while that one is held.
        assert await this.deliver(Onboarding.answer("yes")) == 1
        assert await this.deliver(Onboarding.answer("no")) == 0
        assert await this.cancel() == 1
        assert await this.cancel() == 0
        assert await this.deliver(Onboarding.answer("again"), restart=True) == 1

    spans = _operation_spans(exporter)
    assert [(span.name, dict(span.attributes or {})) for span in spans] == [
        (
            f"start {name}",
            {**welcome, otel.ATTR_OPERATION: "start", otel.ATTR_STARTED: True},
        ),
        (
            f"start {name}",
            {**welcome, otel.ATTR_OPERATION: "start", otel.ATTR_STARTED: False},
        ),
        (f"run {name}", {**welcome, otel.ATTR_OPERATION: "run", otel.ATTR_ROWS: 1}),
        (f"run {name}", {**welcome, otel.ATTR_OPERATION: "run", otel.ATTR_ROWS: 0}),
        (
            f"deliver {name}",
            {
                **answer,
                otel.ATTR_OPERATION: "deliver",
                otel.ATTR_RESTART: False,
                otel.ATTR_ROWS: 1,
            },
        ),
        (
            f"deliver {name}",
            {
                **answer,
                otel.ATTR_OPERATION: "deliver",
                otel.ATTR_RESTART: False,
                otel.ATTR_ROWS: 0,
            },
        ),
        (f"cancel {name}", {**table, otel.ATTR_OPERATION: "cancel", otel.ATTR_ROWS: 1}),
        (f"cancel {name}", {**table, otel.ATTR_OPERATION: "cancel", otel.ATTR_ROWS: 0}),
        (
            f"deliver {name}",
            {
                **answer,
                otel.ATTR_OPERATION: "deliver",
                otel.ATTR_RESTART: True,
                otel.ATTR_ROWS: 1,
            },
        ),
    ]
    # A cancel sends no message.
    assert [span.kind for span in spans] == [SpanKind.PRODUCER] * 6 + [
        SpanKind.CLIENT
    ] * 2 + [SpanKind.PRODUCER]
    handler_id = handler.get_span_context().span_id
    assert [span.parent and span.parent.span_id for span in spans] == [
        handler_id
    ] * len(spans)
    assert {span.status.status_code for span in spans} == {StatusCode.UNSET}
    assert _counted(reader) == {
        ("start", "welcome", "started"): 1,
        ("start", "welcome", "exists"): 1,
        ("run", "welcome", "matched"): 1,
        ("run", "welcome", "none"): 1,
        ("deliver", "answer", "accepted"): 2,
        ("deliver", "answer", "refused"): 1,
        ("cancel", None, "matched"): 1,
        ("cancel", None, "none"): 1,
    }


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
async def test_identifiers_name_the_started_run_and_the_delivered_event(
    telemetry: tuple[InMemorySpanExporter, InMemoryMetricReader],
):
    exporter, reader = telemetry
    otel.enable(identifiers=True)
    key = uuid.uuid4().hex
    row = _onboarding(trigger_key=key)
    assert await row.start(Onboarding.welcome, **KEYED) is True
    assert (
        await _onboarding(trigger_key=key).start(Onboarding.welcome, **KEYED) is False
    )
    this = Onboarding.by(Onboarding.id == row.id)
    assert await this.deliver(Onboarding.answer("yes"), key="evt-1") == 1
    assert await this.deliver(Onboarding.answer("no")) == 0
    assert await this.cancel() == 1

    identified = [
        (
            span.name.split()[0],
            (span.attributes or {}).get(otel.ATTR_RUN),
            (span.attributes or {}).get(otel.ATTR_EVENT_KEY),
        )
        for span in _operation_spans(exporter)
    ]
    assert identified == [
        ("start", f"[{row.id}]", None),
        # A run that already existed is not the one this call would have made.
        ("start", None, None),
        ("deliver", None, "evt-1"),
        ("deliver", None, None),
        ("cancel", None, None),
    ]
    # Keys are unbounded, so the counter never carries them.
    assert all(len(key) <= 4 for key in _counted(reader))


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
async def test_the_stored_traceparent_names_the_operation_span(
    telemetry: tuple[InMemorySpanExporter, InMemoryMetricReader],
):
    exporter, _ = telemetry
    row = _onboarding()
    assert await row.start(Onboarding.welcome, **KEYED)
    (start,) = _operation_spans(exporter)
    stored = await Onboarding.by(Onboarding.id == row.id).get()
    assert stored is not None
    assert stored.next_args is not None
    context = start.get_span_context()
    assert context is not None
    assert stored.next_args[otel.TRACE_KEY] == (
        f"00-{context.trace_id:032x}-{context.span_id:016x}-{context.trace_flags:02x}"
    )


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
async def test_a_start_that_raises_is_an_error_span_counted_by_error_type(
    telemetry: tuple[InMemorySpanExporter, InMemoryMetricReader],
):
    exporter, reader = telemetry
    user = f"u-{uuid.uuid4().hex}"
    assert await _onboarding(user_id=user).start(Onboarding.welcome, **KEYED)
    with pytest.raises(RunConflict):
        await _onboarding(user_id=user).start(Onboarding.welcome, **KEYED)
    _, failed = _operation_spans(exporter)
    name = Onboarding.__tablename__
    assert dict(failed.attributes or {}) == {
        otel.ATTR_TABLE: name,
        otel.ATTR_STEP: "welcome",
        otel.ATTR_OPERATION: "start",
        otel.ATTR_MESSAGING_SYSTEM: otel.MESSAGING_SYSTEM,
        otel.ATTR_MESSAGING_DESTINATION: name,
        otel.ATTR_MESSAGING_OPERATION_TYPE: "send",
        otel.ATTR_ERROR_TYPE: "RunConflict",
    }
    assert failed.status.status_code is StatusCode.ERROR
    assert [event.name for event in failed.events] == ["exception"]
    assert _counted(reader) == {
        ("start", "welcome", "started"): 1,
        ("start", "welcome", otel.RESULT_ERROR, "RunConflict"): 1,
    }


@needs_postgres
@in_module_loop
@pytest.mark.usefixtures("workflows")
async def test_a_call_its_step_refuses_is_an_error_span_counted_by_error_type(
    telemetry: tuple[InMemorySpanExporter, InMemoryMetricReader],
):
    exporter, reader = telemetry
    with pytest.raises(TypeError):
        await Onboarding.by(Onboarding.id == -1).deliver(Onboarding.answer())  # pyright: ignore[reportCallIssue]
    (refused,) = _operation_spans(exporter)
    assert refused.name == f"deliver {Onboarding.__tablename__}"
    assert refused.status.status_code is StatusCode.ERROR
    assert [event.name for event in refused.events] == ["exception"]
    # Counted while its span was current, so the count's exemplar names it.
    (point,) = metric_points(reader, otel.OPERATIONS_METRIC)
    context = refused.get_span_context()
    assert context is not None
    assert [exemplar.span_id for exemplar in point.exemplars] == [context.span_id]
    assert _counted(reader) == {
        ("deliver", "answer", otel.RESULT_ERROR, "TypeError"): 1
    }
