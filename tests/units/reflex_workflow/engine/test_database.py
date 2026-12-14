"""Tests for reflex_workflow.engine.database: what a ``Database`` is handed and given back."""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import decimal
import enum
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Mapping, Sequence
from typing import Any

import pytest
from reflex_workflow import Workflow, step
from reflex_workflow.engine import database, notify, runner, runtime
from reflex_workflow.engine.handles import insertion
from reflex_workflow.model import REGISTRY, as_call
from sqlalchemy import (
    Enum,
    Float,
    LargeBinary,
    Numeric,
    String,
    Table,
    TypeDecorator,
    select,
    update,
)
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.dialects.postgresql import ARRAY, HSTORE, JSONB
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_scoped_session,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    class_mapper,
    mapped_column,
    reconstructor,
    sessionmaker,
)


class Base(DeclarativeBase):
    """Declarative base for the tables here, which are never created."""


class Color(enum.Enum):
    """A column stored as a Postgres enum."""

    RED = "r"
    BLUE = "b"


class Paint(Base, Workflow):
    """A run with columns whose types process what they send and read."""

    __tablename__ = "database_paint"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    color: Mapped[Color] = mapped_column(Enum(Color))
    price: Mapped[float] = mapped_column(Numeric(asdecimal=False))
    label: Mapped[str] = mapped_column(String, default="fresh")
    extra: Mapped[dict[str, Any] | None] = mapped_column(JSONB, default=None)

    @step
    async def mix(self):
        """Do nothing."""


class Recorded:
    """A ``Connection`` that answers with canned rows and keeps what it was sent."""

    def __init__(self, rows: Sequence[Sequence[Any]] = ()) -> None:
        """Keep the rows to answer with.

        Args:
            rows: What every statement returns.
        """
        self.rows = rows
        self.sent: list[tuple[str, dict[str, Any]]] = []

    async def execute(
        self, sql: str, params: Mapping[str, Any]
    ) -> Sequence[Sequence[Any]]:
        """Keep the statement and answer with the canned rows.

        Args:
            sql: The statement.
            params: Its parameters.

        Returns:
            The canned rows.
        """
        self.sent.append((sql, dict(params)))
        return self.rows


class Recording:
    """A ``Database`` whose every transaction is the same ``Recorded``."""

    def __init__(self, connection: Recorded) -> None:
        """Keep the connection.

        Args:
            connection: The connection every transaction yields.
        """
        self.connection = connection

    @contextlib.asynccontextmanager
    async def transaction(self) -> AsyncGenerator[Recorded, None]:
        """Yield the connection.

        Yields:
            The connection.
        """
        yield self.connection


@pytest.fixture(scope="module", autouse=True)
def _forget_paint():
    """Leave the registry without this module's table.

    Yields:
        Nothing.
    """
    yield
    REGISTRY.pop(Paint.__tablename__, None)
    REGISTRY.pop(Mixed.__tablename__, None)
    REGISTRY.pop(Spaced.__tablename__, None)


async def test_a_statement_is_sent_as_psycopg_text_with_its_values_processed():
    paint_id = uuid.UUID("12345678-1234-5678-1234-567812345678")
    statement = (
        update(Paint)
        .where(Paint.id.in_([paint_id]), Paint.extra["tone"].astext == "warm")
        .values(color=Color.BLUE, extra={"tone": "cool"}, label="100%")
        .returning(Paint.id)
    )
    connection = Recorded()

    await database.execute(connection, statement)

    assert connection.sent == [
        (
            (
                "UPDATE database_paint SET color=%(color)s, label=%(label)s::VARCHAR, "
                "extra=%(extra)s::JSONB WHERE database_paint.id IN (%(id_1_1)s::UUID) "
                "AND (database_paint.extra ->> %(extra_1)s::TEXT) = "
                "%(param_1)s::VARCHAR RETURNING database_paint.id"
            ),
            {
                "color": "BLUE",
                "label": "100%",
                "extra": '{"tone": "cool"}',
                "id_1_1": paint_id,
                "extra_1": "tone",
                "param_1": "warm",
            },
        )
    ]


async def test_a_statement_is_compiled_once_for_every_run_of_its_shape():
    cache = database._ENGINE._compiled_cache
    assert cache is not None
    connection = Recorded()

    await database.execute(connection, update(Paint).values(label="first"))
    compiled = len(cache)
    await database.execute(connection, update(Paint).values(label="second"))

    assert len(cache) == compiled
    assert connection.sent == [
        ("UPDATE database_paint SET label=%(label)s::VARCHAR", {"label": "first"}),
        ("UPDATE database_paint SET label=%(label)s::VARCHAR", {"label": "second"}),
    ]


async def test_an_insert_fills_in_the_defaults_sqlalchemy_would():
    paint = Paint(color=Color.RED, price=2.5)
    connection = Recorded()

    await database.execute(connection, insertion(paint, as_call(Paint.mix)))

    [(sql, params)] = connection.sent
    assert sql == (
        "INSERT INTO database_paint (id, color, price, label, next_step, "
        "next_args, wake_at, attempts, last_error, claimed_until, parent, "
        "wf_version) VALUES (%(id)s::UUID, %(color)s, %(price)s, "
        "%(label)s::VARCHAR, %(next_step)s::VARCHAR, "
        "%(next_args)s::JSONB, now(), %(attempts)s::INTEGER, "
        "%(last_error)s::VARCHAR, %(claimed_until)s::TIMESTAMP WITH TIME ZONE, "
        "%(parent)s::JSONB, %(wf_version)s::INTEGER) ON CONFLICT DO NOTHING "
        "RETURNING database_paint.id"
    )
    assert isinstance(params["id"], uuid.UUID)
    assert params == {
        "id": params["id"],
        "color": "RED",
        "price": 2.5,
        "label": "fresh",
        "next_step": "mix",
        "next_args": '{"args": [], "kwargs": {}}',
        "attempts": 0,
        "last_error": None,
        "claimed_until": None,
        "parent": None,
        "wf_version": 0,
    }


class Spaced(Base, Workflow):
    """A run whose column names SQLAlchemy has to escape as bind names."""

    __tablename__ = "database_spaced"

    id: Mapped[int] = mapped_column(primary_key=True)
    note: Mapped[str] = mapped_column("my note", String, default="dflt")
    shade: Mapped[Color] = mapped_column("my.enum", Enum(Color))

    @step
    async def mix(self):
        """Do nothing."""


async def test_a_column_whose_name_is_escaped_still_gets_its_default_and_type():
    connection = Recorded()

    await database.execute(
        connection, insertion(Spaced(id=1, shade=Color.RED), as_call(Spaced.mix))
    )

    [(sql, params)] = connection.sent
    assert sql == (
        'INSERT INTO database_spaced (id, "my note", "my.enum", next_step, '
        "next_args, wake_at, attempts, last_error, claimed_until, parent, "
        "wf_version) VALUES (%(id)s::INTEGER, %(my_note)s::VARCHAR, "
        "%(my_enum)s, %(next_step)s::VARCHAR, %(next_args)s::JSONB, now(), "
        "%(attempts)s::INTEGER, %(last_error)s::VARCHAR, "
        "%(claimed_until)s::TIMESTAMP WITH TIME ZONE, %(parent)s::JSONB, "
        "%(wf_version)s::INTEGER) ON CONFLICT DO NOTHING RETURNING "
        "database_spaced.id"
    )
    assert params == {
        "id": 1,
        "my_note": "dflt",
        "my_enum": "RED",
        "next_step": "mix",
        "next_args": '{"args": [], "kwargs": {}}',
        "attempts": 0,
        "last_error": None,
        "claimed_until": None,
        "parent": None,
        "wf_version": 0,
    }


class Grams(TypeDecorator):
    """A number stored as numeric and read as a float."""

    impl = Numeric(asdecimal=False)
    cache_ok = True


class Measured(Base):
    """Numbers inside a decorated type and inside arrays."""

    __tablename__ = "database_measured"

    id: Mapped[int] = mapped_column(primary_key=True)
    weight: Mapped[float] = mapped_column(Grams)
    scores: Mapped[list[float]] = mapped_column(ARRAY(Numeric(asdecimal=False)))
    ratios: Mapped[list[float]] = mapped_column(ARRAY(Float))
    exact: Mapped[list[decimal.Decimal]] = mapped_column(ARRAY(Float(asdecimal=True)))


class Blob(Base, Workflow):
    """A run with a bytes column, which SQLAlchemy wraps in the DBAPI's ``Binary``."""

    __tablename__ = "database_blob"

    id: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)

    @step
    async def go(self):
        """Do nothing."""


async def test_bytes_are_sent_as_bytes():
    connection = Recorded()

    await database.execute(connection, update(Blob).values(data=b"\xff"))

    assert connection.sent == [
        ("UPDATE database_blob SET data=%(data)s", {"data": b"\xff"})
    ]


async def test_a_jsonb_key_is_read_with_the_operator_every_postgres_has():
    connection = Recorded()

    await database.execute(connection, update(Paint).values(extra=Paint.extra["k"]))

    # Subscripting (extra[...]) only exists from Postgres 14.
    assert connection.sent == [
        (
            "UPDATE database_paint SET extra=(database_paint.extra -> %(extra_1)s::TEXT)",
            {"extra_1": "k"},
        )
    ]


async def test_numbers_inside_decorated_and_array_types_are_read_by_their_item_type():
    connection = Recorded([
        (decimal.Decimal("1.5"), [decimal.Decimal("2.5")], [0.5], [0.25])
    ])

    rows = await database.execute(
        connection,
        select(Measured.weight, Measured.scores, Measured.ratios, Measured.exact),
    )

    assert rows.all() == [(1.5, [2.5], [0.5], [decimal.Decimal("0.25")])]


class Tagged(Base):
    """An hstore column, which travels as its text."""

    __tablename__ = "database_tagged"

    id: Mapped[int] = mapped_column(primary_key=True)
    tags: Mapped[dict[str, str]] = mapped_column(HSTORE)


async def test_hstore_is_sent_as_text_and_read_from_text_or_a_dict():
    connection = Recorded([('"a"=>"1"',), ({"b": "2"},)])

    table = Tagged.__table__
    assert isinstance(table, Table)
    rows = await database.execute(
        connection, update(table).values(tags={"a": "1"}).returning(table.c.tags)
    )

    assert rows.all() == [({"a": "1"},), ({"b": "2"},)]
    assert connection.sent == [
        (
            (
                "UPDATE database_tagged SET tags=%(tags)s::HSTORE "
                "RETURNING database_tagged.tags"
            ),
            {"tags": '"a"=>"1"'},
        )
    ]


async def test_a_database_is_told_from_a_session_factory_by_its_shape():
    engine = create_async_engine("postgresql+psycopg://nobody@127.0.0.1:1/none")
    factories = [
        async_sessionmaker(engine),
        sessionmaker(engine, class_=AsyncSession),  # ty:ignore[no-matching-overload]
        async_scoped_session(async_sessionmaker(engine), asyncio.current_task),
    ]

    stores = [database.store_for(factory) for factory in factories]  # ty:ignore[invalid-argument-type]

    assert [type(store) for store in stores] == [database.SessionStore] * 3
    assert type(database.store_for(Recording(Recorded()))) is database.DriverStore
    for factory in factories:
        assert (
            runtime.Runtime(factory, asyncio.Event(), MINUTE).session_factory  # ty:ignore[invalid-argument-type]
            is factory
        )
    await engine.dispose()


async def test_a_scoped_session_on_a_pool_of_one_has_no_connection_to_listen_on():
    engine = create_async_engine(
        "postgresql+psycopg://nobody@127.0.0.1:1/none", pool_size=1, max_overflow=0
    )
    scoped = async_scoped_session(async_sessionmaker(engine), asyncio.current_task)

    assert notify.can_spare_a_connection(scoped) is False  # ty:ignore[invalid-argument-type]
    await engine.dispose()


async def test_rows_come_back_processed_by_their_column_types():
    connection = Recorded([("BLUE", decimal.Decimal("1.50"), {"tone": "cool"})])

    rows = await database.execute(
        connection, select(Paint.color, Paint.price, Paint.extra)
    )

    assert rows.all() == [(Color.BLUE, 1.5, {"tone": "cool"})]
    assert connection.sent == [
        (
            (
                "SELECT database_paint.color, database_paint.price, "
                "database_paint.extra \nFROM database_paint"
            ),
            {},
        )
    ]


async def test_a_statement_with_no_rows_reads_as_none():
    rows = await database.execute(Recorded(), update(Paint).values(label="x"))

    assert rows.all() == ()
    assert rows.first() is None
    assert rows.scalar_one_or_none() is None
    assert rows.scalars() == []


def test_rows_read_the_ways_the_engine_reads_them():
    rows = database.Rows([(1, "a"), (2, "b")])

    assert rows.first() == (1, "a")
    assert rows.scalars() == [1, 2]
    with pytest.raises(LookupError) as raised:
        rows.one_or_none()
    assert str(raised.value) == "expected at most one row, got 2"
    with pytest.raises(LookupError) as empty:
        database.Rows(()).scalar_one()
    assert str(empty.value) == "expected one row, got none"
    assert database.Rows([(7,)]).scalar_one() == 7


async def test_a_load_builds_detached_rows_from_what_the_driver_returns():
    paint_id = uuid.uuid4()
    later = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
    connection = Recorded([
        (
            paint_id,
            "RED",
            decimal.Decimal(3),
            "fresh",
            None,
            "mix",
            {"args": [], "kwargs": {}},
            later,
            0,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            4,
        )
    ])
    store = database.DriverStore(Recording(connection))

    async with store.reading() as tx:
        [paint] = await tx.load(Paint, (Paint.id == paint_id,))

    assert (paint.id, paint.color, paint.price, paint.label, paint.next_step) == (
        paint_id,
        Color.RED,
        3.0,
        "fresh",
        "mix",
    )
    assert (paint.wake_at, paint.wf_version) == (later, 4)
    # Loaded the way a session loads it: detached, and known by its key, so a
    # session it is added to updates the row rather than inserting it again.
    state = sa_inspect(paint)
    assert (state.detached, state.identity) == (True, (paint_id,))


async def test_announce_runs_on_a_drivers_connection():
    connection = Recorded([("",)])

    await notify.announce(connection, "database_paint")

    assert connection.sent == [
        (
            (
                "SELECT pg_notify(%(pg_notify_2)s::VARCHAR, "
                "%(pg_notify_3)s::VARCHAR) AS pg_notify_1"
            ),
            {"pg_notify_2": "reflex_workflow", "pg_notify_3": "database_paint"},
        )
    ]


async def test_a_runtime_says_which_database_it_runs_on():
    on_driver = runtime.Runtime(Recording(Recorded()), asyncio.Event(), MINUTE)
    with pytest.raises(TypeError) as raised:
        _ = on_driver.session_factory
    assert str(raised.value) == (
        "reflex_workflow runs on a Database here, not a SQLAlchemy session "
        "factory; use the application's own connections."
    )
    assert isinstance(on_driver.store, database.DriverStore)

    engine = create_async_engine("postgresql+psycopg://nobody@127.0.0.1:1/none")
    sessions = async_sessionmaker(engine)
    on_sessions = runtime.Runtime(sessions, asyncio.Event(), MINUTE)
    assert on_sessions.session_factory is sessions
    assert isinstance(on_sessions.store, database.SessionStore)
    await engine.dispose()


async def test_a_driver_that_cannot_listen_leaves_the_worker_polling(caplog):
    rt = runtime.Runtime(Recording(Recorded()), asyncio.Event(), MINUTE)

    with caplog.at_level("INFO", logger=notify.__name__):
        await notify.wake_on_notify(rt, ["database_paint"])

    assert [record.getMessage() for record in caplog.records] == [
        "reflex_workflow's database has no listen(); workers will poll"
    ]


async def test_a_listening_database_wakes_the_worker_for_its_tables():
    heard: list[str] = []

    class Ears(Recording):
        """A database whose listener hears two notifications, then breaks."""

        @contextlib.asynccontextmanager
        async def listen(
            self, channel: str
        ) -> AsyncGenerator[AsyncIterator[str], None]:
            """Hear an unrelated table, then this worker's.

            Args:
                channel: The channel.

            Yields:
                The payloads.
            """
            heard.append(channel)

            async def payloads() -> AsyncIterator[str]:
                await asyncio.sleep(0)
                yield "someone_elses"
                assert not rt.wake.is_set()
                yield "database_paint"

            yield payloads()

    ears = Ears(Recorded())
    rt = runtime.Runtime(ears, asyncio.Event(), MINUTE)
    attempt = await notify.listen_once(
        rt, frozenset({"database_paint"}), notify.database_ear(ears)
    )

    assert heard == ["reflex_workflow"]
    assert attempt == notify.Attempt(True, True)
    assert rt.wake.is_set()


MINUTE = datetime.timedelta(minutes=1)


class Mixed(Base, Workflow):
    """A run that sets up what is not a column whenever it is loaded."""

    __tablename__ = "database_mixed"

    id: Mapped[int] = mapped_column(primary_key=True)

    @reconstructor
    def _shake(self):
        """Set up what a step reads besides the columns."""
        self.shaken = True

    @step
    async def stir(self):
        """Do nothing."""


async def test_a_load_runs_the_class_load_hooks():
    columns = len(class_mapper(Mixed).column_attrs)
    connection = Recorded([(1, *([None] * (columns - 1)))])

    async with database.DriverStore(Recording(connection)).reading() as tx:
        [mixed] = await tx.load(Mixed, (Mixed.id == 1,))

    assert (mixed.id, mixed.shaken) == (1, True)


async def test_a_database_is_given_under_one_name():
    on_driver = Recording(Recorded())
    sessions = async_sessionmaker()

    with pytest.raises(TypeError) as both:
        async with runner.connect_workflows(on_driver, session_factory=sessions):  # ty:ignore[invalid-argument-type]
            pass
    assert str(both.value) == (
        "give reflex_workflow its database as database or session_factory, not both."
    )
    with pytest.raises(TypeError) as neither:
        async with runner.connect_workflows():  # ty:ignore[no-matching-overload]
            pass
    assert str(neither.value) == (
        "reflex_workflow needs a database: a Database or a SQLAlchemy session factory."
    )
    async with runner.connect_workflows(session_factory=sessions):
        assert runtime.current().session_factory is sessions
