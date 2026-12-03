"""Where the engine's statements run: a SQLAlchemy session factory, or any driver.

The engine builds every statement with SQLAlchemy Core, against the workflow
tables the application maps. Given an ``async_sessionmaker`` it runs them on its
sessions, as it always has. Given a ``Database`` instead -- an object with a
``transaction()`` that yields a ``Connection`` -- it compiles each statement to
SQL text and parameters and hands that to the connection, so an application
whose connections SQLAlchemy cannot drive runs the engine on its own pool.
"""

from __future__ import annotations

import abc
import contextlib
import json
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Protocol, TypeVar, cast, runtime_checkable

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSON, JSONB
from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import class_mapper, undefer
from sqlalchemy.orm.attributes import instance_state, set_committed_value
from sqlalchemy.sql import sqltypes

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement
    from sqlalchemy.sql.base import Executable
    from sqlalchemy.sql.compiler import SQLCompiler
    from sqlalchemy.sql.elements import ClauseElement

T = TypeVar("T")

# The type OIDs a numeric column's result processor decides by, which a driver
# gives SQLAlchemy in its cursor description and this has to name itself.
_FLOAT8_OID = 701
_NUMERIC_OID = 1700


class Connection(Protocol):
    """One open transaction on the workflow database, as a driver holds it.

    The engine runs every statement of a step, a claim or a start through one
    of these, inside the transaction the ``Database`` opened for it.
    """

    async def execute(
        self, sql: str, params: Mapping[str, Any], /
    ) -> Sequence[Sequence[Any]]:
        """Run one statement and return the rows it produced.

        Args:
            sql: PostgreSQL text with psycopg's ``%(name)s`` placeholders, and
                ``%%`` for a literal percent sign. A placeholder the server
                cannot type from where it stands carries a cast, as
                SQLAlchemy's psycopg dialect writes them, so a driver that
                sends strings untyped still lets the server type them.
            params: The value for each placeholder: Python values as psycopg
                adapts them, with json and jsonb values given as json text.

        Returns:
            Every row, each a sequence of column values in the order the
            statement names them, and nothing for a statement that returns
            no rows. Values are what psycopg returns: json decoded, uuids as
            ``uuid.UUID``, timestamps as ``datetime``.
        """
        ...


class Database(Protocol):
    """A database the engine runs on through a driver of the application's choosing.

    Pass one to ``run_workflows`` or ``connect_workflows`` in place of a
    SQLAlchemy session factory. An object that also has ``listen`` (see
    ``Listening``) lets workers hear new work at once instead of polling for it.
    """

    def transaction(self) -> contextlib.AbstractAsyncContextManager[Connection]:
        """Open a transaction, committed when the block ends and rolled back if it raises.

        Returns:
            A context manager yielding the transaction's connection.
        """
        ...


@runtime_checkable
class Listening(Protocol):
    """A ``Database`` that can hold a ``LISTEN`` for the workers."""

    def listen(
        self, channel: str, /
    ) -> contextlib.AbstractAsyncContextManager[AsyncIterator[str]]:
        """Listen on one channel for as long as the block runs.

        Args:
            channel: The channel to ``LISTEN`` on.

        Returns:
            A context manager that is listening once entered, yielding the
            payload of each notification as it arrives. A connection that
            breaks ends the iteration or raises, and the engine listens again.
        """
        ...


class Rows:
    """The rows one statement returned, read the ways the engine reads them."""

    __slots__ = ("rows",)

    def __init__(self, rows: Sequence[Sequence[Any]]) -> None:
        """Hold the rows.

        Args:
            rows: Each row's column values, in the statement's order.
        """
        self.rows = rows

    def all(self) -> Sequence[Sequence[Any]]:
        """Return every row.

        Returns:
            The rows.
        """
        return self.rows

    def first(self) -> Sequence[Any] | None:
        """Return the first row.

        Returns:
            The first row, or None when there is none.
        """
        return self.rows[0] if self.rows else None

    def one_or_none(self) -> Sequence[Any] | None:
        """Return the only row.

        Returns:
            The row, or None when there is none.

        Raises:
            LookupError: If there is more than one.
        """
        if len(self.rows) > 1:
            msg = f"expected at most one row, got {len(self.rows)}"
            raise LookupError(msg)
        return self.first()

    def scalar_one_or_none(self) -> Any:
        """Return the first column of the only row.

        Returns:
            The value, or None when there is no row.
        """
        row = self.one_or_none()
        return row[0] if row is not None else None

    def scalar_one(self) -> Any:
        """Return the first column of the only row, which must be there.

        Returns:
            The value.

        Raises:
            LookupError: If there is not exactly one row.
        """
        row = self.one_or_none()
        if row is None:
            msg = "expected one row, got none"
            raise LookupError(msg)
        return row[0]

    def scalars(self) -> list[Any]:
        """Return the first column of every row.

        Returns:
            The values.
        """
        return [row[0] for row in self.rows]


class _AsText:
    """Json bound as its text, and taken back as the driver decoded it."""

    render_bind_cast = True

    def bind_processor(self, dialect: Any) -> Callable[[Any], Any]:
        """Send a value as its json text.

        Args:
            dialect: The dialect.

        Returns:
            The processor.
        """
        return self._make_bind_processor(None, json.dumps)  # pyright: ignore[reportAttributeAccessIssue]

    def result_processor(self, dialect: Any, coltype: Any) -> None:
        """Leave a value the driver already decoded alone.

        Args:
            dialect: The dialect.
            coltype: The column's type code.
        """


class _JSONText(_AsText, JSON):
    """Json, as text."""


class _JSONBText(_AsText, JSONB):
    """Jsonb, as text."""


class _Dialect(PGDialect_psycopg):
    """psycopg's dialect, with json sent as text rather than in psycopg's wrapper.

    The dialect writes the cast the server needs to type each parameter, so a
    driver can send strings untyped, as psycopg does. Its json wrapper is the
    one thing only psycopg can send.
    """

    colspecs = {
        **PGDialect_psycopg.colspecs,
        sqltypes.JSON: _JSONText,
        JSON: _JSONText,
        JSONB: _JSONBText,
    }


DIALECT = _Dialect()


def _result_processor(column: Any) -> Callable[[Any], Any] | None:
    impl = column.type.dialect_impl(DIALECT)
    if isinstance(impl, sqltypes.Float):
        coltype = _FLOAT8_OID
    elif isinstance(impl, sqltypes.Numeric):
        coltype = _NUMERIC_OID
    else:
        coltype = None
    return impl.result_processor(DIALECT, coltype)


def compile_statement(statement: Executable) -> tuple[str, dict[str, Any]]:
    """Turn a statement into the text and parameters a ``Connection`` runs.

    Args:
        statement: A SQLAlchemy Core statement.

    Returns:
        The SQL and its parameters, each already processed by its column type.
    """
    compiled = cast(
        "SQLCompiler", cast("ClauseElement", statement).compile(dialect=DIALECT)
    )
    expanded = compiled.construct_expanded_state()
    # The expanded state processes only the parameters it expanded, an IN
    # list's members; every other parameter is processed by its own type.
    processors = {
        name: process
        for bind, name in compiled.bind_names.items()
        if (process := bind.type.dialect_impl(DIALECT).bind_processor(DIALECT))
        is not None
    }
    processors.update(expanded.processors)
    values = dict(expanded.parameters)
    # A column default or onupdate worked out in Python is SQLAlchemy's to
    # fill in as it executes, which this does instead.
    for column in compiled.insert_prefetch:
        values[column.key] = _python_default(column.default, values)
    for column in compiled.update_prefetch:
        values[column.key] = _python_default(column.onupdate, values)
    params = {
        name: processors[name](value) if name in processors else value
        for name, value in values.items()
    }
    return expanded.statement, params


class _DefaultContext:
    """What a context-sensitive default is given: the row's other values."""

    __slots__ = ("current_parameters",)

    def __init__(self, parameters: dict[str, Any]) -> None:
        self.current_parameters = parameters

    def get_current_parameters(self, isolate_multiinsert_groups: bool = True) -> dict:
        """Return the statement's values, as SQLAlchemy's context does.

        Args:
            isolate_multiinsert_groups: Ignored: the engine inserts one row at a time.

        Returns:
            The values.
        """
        return self.current_parameters


def _python_default(default: Any, values: dict[str, Any]) -> Any:
    if default.is_scalar:
        return default.arg
    return default.arg(_DefaultContext(values))


async def run(connection: Connection, statement: Executable) -> Rows:
    """Run one statement on a driver's connection, reading back what it returns.

    Args:
        connection: The driver's open transaction.
        statement: A SQLAlchemy Core statement.

    Returns:
        Its rows, each value processed by its column type.
    """
    sql, params = compile_statement(statement)
    raw = await connection.execute(sql, params)
    if not raw:
        return Rows(())
    columns = _columns(statement)
    processors = [_result_processor(column) for column in columns]
    if not any(processors):
        return Rows(raw)
    return Rows([
        tuple(
            process(value) if process is not None else value
            for process, value in zip(processors, row, strict=True)
        )
        for row in raw
    ])


async def execute(
    connection: AsyncSession | Connection | Transaction, statement: Executable
) -> Rows:
    """Run one of the engine's statements in a transaction the caller holds.

    For writing a run in the same transaction as the application's own rows:
    ``insertion(...)`` builds the statement that starts one, and
    ``notify.announce`` tells the workers once it commits.

    Args:
        connection: A SQLAlchemy session, or a driver's open transaction.
        statement: The statement.

    Returns:
        Its rows.
    """
    if isinstance(connection, Transaction):
        return await connection.execute(statement)
    if isinstance(connection, AsyncSession):
        return await _on_session(connection, statement)
    return await run(connection, statement)


async def _on_session(session: AsyncSession, statement: Executable) -> Rows:
    result = await session.execute(statement)
    # A statement that names no columns -- DML without RETURNING -- has no
    # rows to read, and reading them would raise.
    return Rows(result.all() if _columns(statement) else ())


def _columns(statement: Executable) -> Sequence[Any]:
    return getattr(statement, "exported_columns", ())


class Transaction(abc.ABC):
    """The engine's view of one transaction, whichever way it runs."""

    @abc.abstractmethod
    async def execute(self, statement: Executable) -> Rows:
        """Run one statement.

        Args:
            statement: The statement.

        Returns:
            Its rows.
        """

    @abc.abstractmethod
    async def load(
        self,
        cls: type[T],
        where: Sequence[ColumnElement[bool]],
        *,
        order_by: Sequence[Any] = (),
        limit: int | None = None,
    ) -> list[T]:
        """Load matching rows of a mapped class, every column read.

        The instances are detached once the transaction ends: a step runs on
        one and the engine diffs what it changed, so nothing loads later.

        Args:
            cls: The mapped class.
            where: The conditions.
            order_by: The order to return them in.
            limit: The most to return.

        Returns:
            The instances.
        """


class _SessionTransaction(Transaction):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def execute(self, statement: Executable) -> Rows:
        return await _on_session(self.session, statement)

    async def load(
        self,
        cls: type[T],
        where: Sequence[ColumnElement[bool]],
        *,
        order_by: Sequence[Any] = (),
        limit: int | None = None,
    ) -> list[T]:
        stmt = select(cls).where(*where).order_by(*order_by).options(undefer("*"))
        if limit is not None:
            stmt = stmt.limit(limit)
        return list((await self.session.execute(stmt)).scalars().all())


class _DriverTransaction(Transaction):
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    async def execute(self, statement: Executable) -> Rows:
        return await run(self.connection, statement)

    async def load(
        self,
        cls: type[T],
        where: Sequence[ColumnElement[bool]],
        *,
        order_by: Sequence[Any] = (),
        limit: int | None = None,
    ) -> list[T]:
        mapper = class_mapper(cls)
        attrs = list(mapper.column_attrs)
        stmt = (
            select(*(attr.columns[0] for attr in attrs))
            .where(*where)
            .order_by(*order_by)
        )
        if limit is not None:
            stmt = stmt.limit(limit)
        load_hooks = mapper.class_manager.dispatch.load
        loaded = []
        for row in (await self.execute(stmt)).all():
            # Built as a load builds it, without calling the class's __init__,
            # and with every value committed, so nothing reads as changed.
            instance = mapper.class_manager.new_instance()
            for attr, value in zip(attrs, row, strict=True):
                set_committed_value(instance, attr.key, value)
            # The class's load hooks, ``@reconstructor`` among them, run as a
            # session's load would run them.
            if load_hooks:
                load_hooks(instance_state(instance), None)
            loaded.append(instance)
        return loaded


class Store(abc.ABC):
    """Where the engine opens its transactions."""

    @abc.abstractmethod
    def reading(self) -> contextlib.AbstractAsyncContextManager[Transaction]:
        """Open a transaction for reads, which writes nothing worth keeping.

        Returns:
            A context manager yielding the transaction.
        """

    @abc.abstractmethod
    def writing(self) -> contextlib.AbstractAsyncContextManager[Transaction]:
        """Open a transaction committed when the block ends, rolled back if it raises.

        Returns:
            A context manager yielding the transaction.
        """


class SessionStore(Store):
    """Transactions on a SQLAlchemy session factory's sessions."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        """Keep the factory.

        Args:
            sessions: The session factory.
        """
        self.sessions = sessions

    @contextlib.asynccontextmanager
    async def reading(self) -> AsyncIterator[Transaction]:
        """Open a session, rolled back when it closes.

        Yields:
            The transaction.
        """
        async with self.sessions() as session:
            yield _SessionTransaction(session)

    @contextlib.asynccontextmanager
    async def writing(self) -> AsyncIterator[Transaction]:
        """Open a session in a transaction it commits.

        Yields:
            The transaction.
        """
        async with self.sessions() as session, session.begin():
            yield _SessionTransaction(session)


class DriverStore(Store):
    """Transactions on an application's own ``Database``."""

    def __init__(self, database: Database) -> None:
        """Keep the database.

        Args:
            database: The database.
        """
        self.database = database

    @contextlib.asynccontextmanager
    async def reading(self) -> AsyncIterator[Transaction]:
        """Open one of the database's transactions.

        Yields:
            The transaction.
        """
        async with self.database.transaction() as connection:
            yield _DriverTransaction(connection)

    def writing(self) -> contextlib.AbstractAsyncContextManager[Transaction]:
        """Open one of the database's transactions.

        Returns:
            A context manager yielding the transaction.
        """
        return self.reading()


def store_for(database: Database | async_sessionmaker[AsyncSession]) -> Store:
    """Return where the engine runs, for what the application gave it.

    Args:
        database: A SQLAlchemy session factory, or a ``Database``.

    Returns:
        The store.
    """
    if isinstance(database, async_sessionmaker):
        return SessionStore(database)
    return DriverStore(database)
