"""Where the engine's statements run: a SQLAlchemy session factory, or any driver.

The engine builds every statement with SQLAlchemy, against the workflow tables
the application maps. Given a session factory it runs them on its sessions, as
it always has. Given a ``Database`` instead -- an object with a
``transaction()`` that yields a ``Connection`` -- it runs them through a
SQLAlchemy engine whose DBAPI connection hands each statement's SQL text and
parameters to that ``Connection``. SQLAlchemy still compiles the statements,
processes their values and loads ORM rows, so an application whose connections
SQLAlchemy cannot drive gets the same rows on its own pool.
"""

from __future__ import annotations

import abc
import contextlib
import contextvars
import json
from collections.abc import (
    AsyncGenerator,
    AsyncIterator,
    Callable,
    Generator,
    Mapping,
    Sequence,
)
from typing import TYPE_CHECKING, Any, Protocol, TypeVar, runtime_checkable

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import HSTORE, JSON, JSONB
from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncSession,
    async_scoped_session,
    async_sessionmaker,
)
from sqlalchemy.orm import Session, undefer
from sqlalchemy.pool import NullPool
from sqlalchemy.sql import sqltypes
from sqlalchemy.util import await_only, greenlet_spawn

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement, Select
    from sqlalchemy.engine import Connection as BoundConnection
    from sqlalchemy.engine.interfaces import ExecutionContext
    from sqlalchemy.sql.base import Executable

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


@runtime_checkable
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
        return self._make_bind_processor(None, json.dumps)  # ty:ignore[missing-attribute]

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


class _HStoreText(HSTORE):
    """Hstore, sent as its text and read back from its text or a driver's dict."""

    render_bind_cast = True

    def result_processor(self, dialect: Any, coltype: Any) -> Callable[[Any], Any]:
        """Parse a value the driver left as text, and keep one it decoded.

        Args:
            dialect: The dialect.
            coltype: The column's type code.

        Returns:
            The processor.
        """
        parse = super().result_processor(dialect, coltype)
        return lambda value: parse(value) if isinstance(value, str) else value


class _DBAPI:
    """The DBAPI module the bridge's dialect names, for the errors it tells apart.

    A driver's own errors are none of these, so SQLAlchemy raises them as they
    are rather than wrapping them.
    """

    paramstyle = "pyformat"
    # What SQLAlchemy wraps a ``LargeBinary`` value in before sending it.
    Binary = bytes

    class Error(Exception):
        """Never raised: no driver error is one of SQLAlchemy's to wrap."""


class _Dialect(PGDialect_psycopg):
    """psycopg's dialect, running each statement on a ``Database``'s connection.

    The dialect writes the cast the server needs to type each parameter, so a
    driver can send strings untyped, as psycopg does. Json goes as its text
    rather than in psycopg's wrapper, and hstore as its text form, so no driver
    has to know how to adapt either.
    """

    colspecs = {
        **PGDialect_psycopg.colspecs,
        sqltypes.JSON: _JSONText,
        JSON: _JSONText,
        JSONB: _JSONBText,
        HSTORE: _HStoreText,
    }
    supports_statement_cache = True
    # Never initialised against a server, so it cannot know the server has
    # jsonb subscripting (Postgres 14); the -> operator works on every version.
    _supports_jsonb_subscripting = False

    def __init__(self) -> None:
        """Set up without psycopg, which a ``Database`` need not have installed.

        Range types are the exception: SQLAlchemy sends them as psycopg's own
        ``Range``, so a model with a range column needs psycopg importable.
        """
        super().__init__()
        self.dbapi = _DBAPI  # ty:ignore[invalid-assignment]

    def do_execute(
        self,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: ExecutionContext | None = None,
    ) -> None:
        """Run a statement on the bridge's cursor, which needs its context.

        Args:
            cursor: The bridge's cursor.
            statement: The SQL.
            parameters: Its parameters.
            context: The execution, whose compiled statement names the columns.
        """
        cursor.run(statement, parameters, context)

    def do_execute_no_params(
        self, cursor: Any, statement: str, context: ExecutionContext | None = None
    ) -> None:
        """Run a statement that has no parameters.

        Args:
            cursor: The bridge's cursor.
            statement: The SQL.
            context: The execution.
        """
        cursor.run(statement, {}, context)


DIALECT = _Dialect()


def _type_code(type_: Any) -> int | None:
    """Name the type OID SQLAlchemy reads a column's values by, where it needs one.

    Only numbers need one: psycopg's dialect converts between floats and
    decimals by the type the server sent, which a driver does not report.

    Args:
        type_: The column's SQLAlchemy type.

    Returns:
        The OID, or None for a type whose values need none.
    """
    while True:
        if isinstance(type_, sqltypes.TypeDecorator):
            type_ = type_.impl_instance
        elif isinstance(type_, sqltypes.ARRAY):
            type_ = type_.item_type
        else:
            break
    if isinstance(type_, sqltypes.Float):
        return _FLOAT8_OID
    if isinstance(type_, sqltypes.Numeric):
        return _NUMERIC_OID
    return None


class _Cursor:
    """A DBAPI cursor that runs each statement on a ``Connection``."""

    arraysize = 1

    def __init__(self, connection: Connection) -> None:
        """Keep the connection.

        Args:
            connection: The driver's open transaction.
        """
        self.connection = connection
        self.description: list[tuple[Any, ...]] | None = None
        self.rowcount = -1
        self.rows: Sequence[Sequence[Any]] = ()
        self.at = 0

    def run(
        self,
        statement: str,
        parameters: Mapping[str, Any],
        context: ExecutionContext | None,
    ) -> None:
        """Run one statement, waiting for the driver from SQLAlchemy's greenlet.

        Args:
            statement: The SQL.
            parameters: Its parameters.
            context: The execution, whose compiled statement names the columns
                the rows hold.
        """
        rows = await_only(self.connection.execute(statement, parameters))
        compiled: Any = context.compiled if context is not None else None
        columns = compiled._result_columns if compiled is not None else ()
        self.description = [
            (name, _type_code(type_), None, None, None, None, None)
            for _, name, _, type_ in columns
        ] or None
        self.rows = rows or ()
        self.at = 0
        self.rowcount = len(self.rows)

    def fetchone(self) -> Sequence[Any] | None:
        """Return the next row.

        Returns:
            The row, or None when every row has been read.
        """
        if self.at >= len(self.rows):
            return None
        self.at += 1
        return self.rows[self.at - 1]

    def fetchmany(self, size: int | None = None) -> Sequence[Sequence[Any]]:
        """Return the next rows.

        Args:
            size: The most to return.

        Returns:
            The rows.
        """
        end = self.at + (size or self.arraysize)
        rows, self.at = self.rows[self.at : end], min(end, len(self.rows))
        return rows

    def fetchall(self) -> Sequence[Sequence[Any]]:
        """Return every row not yet read.

        Returns:
            The rows.
        """
        rows, self.at = self.rows[self.at :], len(self.rows)
        return rows

    def close(self) -> None:
        """Let the rows go."""
        self.rows = ()


class _DBAPIConnection:
    """A DBAPI connection over a ``Connection``, whose ``Database`` ends the transaction."""

    def __init__(self, connection: Connection) -> None:
        """Keep the connection.

        Args:
            connection: The driver's open transaction.
        """
        self.connection = connection

    def cursor(self) -> _Cursor:
        """Open a cursor.

        Returns:
            The cursor.
        """
        return _Cursor(self.connection)

    def commit(self) -> None:
        """Leave the commit to the ``Database``, when its transaction ends."""

    def rollback(self) -> None:
        """Leave the rollback to the ``Database``, when its transaction raises."""

    def close(self) -> None:
        """Leave the connection to the ``Database``."""


_OPENING: contextvars.ContextVar[Connection] = contextvars.ContextVar("_OPENING")


def _connect() -> Any:
    """Wrap the driver connection a SQLAlchemy connection is being opened over.

    Returns:
        The DBAPI connection.
    """
    return _DBAPIConnection(_OPENING.get())


# One engine for every Database, so a statement is compiled once per shape.
_ENGINE = Engine(
    NullPool(_connect),
    DIALECT,
    make_url("postgresql+psycopg://"),
)


@contextlib.contextmanager
def _bound(connection: Connection) -> Generator[BoundConnection, None, None]:
    """Open a SQLAlchemy connection whose statements run on a driver's.

    Args:
        connection: The driver's open transaction.

    Yields:
        The SQLAlchemy connection.
    """
    token = _OPENING.set(connection)
    try:
        bound = _ENGINE.connect()
    finally:
        _OPENING.reset(token)
    with bound:
        yield bound


def _rows(statement: Executable, result: Any) -> Rows:
    """Read a result's rows, the way the engine reads them.

    Args:
        statement: The statement that produced it.
        result: Its SQLAlchemy result.

    Returns:
        Its rows, and none for a statement that names no columns.
    """
    # DML without RETURNING has no rows to read, and reading them would raise.
    return Rows(result.all() if getattr(statement, "exported_columns", ()) else ())


async def execute(
    connection: AsyncSession
    | async_scoped_session[AsyncSession]
    | AsyncConnection
    | Connection
    | Transaction,
    statement: Executable,
) -> Rows:
    """Run one of the engine's statements in a transaction the caller holds.

    For writing a run in the same transaction as the application's own rows:
    ``insertion(...)`` builds the statement that starts one, and ``announce``
    tells the workers once it commits.

    Args:
        connection: A SQLAlchemy session or connection, or a ``Database``'s
            connection.
        statement: The statement.

    Returns:
        Its rows.
    """
    if isinstance(connection, Transaction):
        return await connection.execute(statement)
    if isinstance(connection, (AsyncSession, AsyncConnection, async_scoped_session)):
        return _rows(statement, await connection.execute(statement))
    with _bound(connection) as bound:
        return await _DriverTransaction(bound).execute(statement)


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

    async def load(
        self,
        cls: type[T],
        where: Sequence[ColumnElement[bool]],
        *,
        order_by: Sequence[Any] = (),
        limit: int | None = None,
        every_column: bool = False,
    ) -> list[T]:
        """Load matching rows of a mapped class, as a session loads them.

        The instances are detached once the transaction ends.

        Args:
            cls: The mapped class.
            where: The conditions.
            order_by: The order to return them in.
            limit: The most to return.
            every_column: Read deferred columns too, for a row that is used
                detached and cannot load one later.

        Returns:
            The instances.
        """
        stmt = select(cls).where(*where).order_by(*order_by).limit(limit)
        if every_column:
            stmt = stmt.options(undefer("*"))
        return await self.load_statement(stmt)

    @abc.abstractmethod
    async def load_statement(self, statement: Select[Any]) -> list[Any]:
        """Load the instances an ORM select names.

        Args:
            statement: The select.

        Returns:
            The instances.
        """


class _SessionTransaction(Transaction):
    """A transaction on a SQLAlchemy session."""

    def __init__(self, session: AsyncSession) -> None:
        """Keep the session.

        Args:
            session: The session.
        """
        self.session = session

    async def execute(self, statement: Executable) -> Rows:
        """Run one statement on the session.

        Args:
            statement: The statement.

        Returns:
            Its rows.
        """
        return _rows(statement, await self.session.execute(statement))

    async def load_statement(self, statement: Select[Any]) -> list[Any]:
        """Load the instances an ORM select names, on the session.

        Detached as they are loaded rather than when the session closes: a
        session that commits first expires what it still holds, unless its
        factory was told not to, and an expired instance that is detached can
        no longer be read at all.

        Args:
            statement: The select.

        Returns:
            The instances.
        """
        loaded = list((await self.session.execute(statement)).unique().scalars())
        # Everything the select brought in, the rows its eager loads read too.
        self.session.expunge_all()
        return loaded


class _DriverTransaction(Transaction):
    """A transaction on a ``Database``'s connection, through the bridge's engine."""

    def __init__(self, bound: BoundConnection) -> None:
        """Keep the SQLAlchemy connection.

        Args:
            bound: The SQLAlchemy connection over the driver's.
        """
        self.bound = bound

    async def execute(self, statement: Executable) -> Rows:
        """Run one statement on the driver's connection.

        Args:
            statement: The statement.

        Returns:
            Its rows.
        """
        return await greenlet_spawn(
            lambda: _rows(statement, self.bound.execute(statement))
        )

    async def load_statement(self, statement: Select[Any]) -> list[Any]:
        """Load the instances an ORM select names, with a session on the bridge.

        Eager loads run their own statements on the same connection, and the
        instances are detached when the session closes, as a session's are.

        Args:
            statement: The select.

        Returns:
            The instances.
        """

        def load() -> list[Any]:
            with Session(self.bound) as session:
                return list(session.execute(statement).unique().scalars())

        return await greenlet_spawn(load)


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

    def __init__(self, sessions: Callable[[], AsyncSession]) -> None:
        """Keep the factory.

        Args:
            sessions: The session factory.
        """
        self.sessions = sessions

    @contextlib.asynccontextmanager
    async def reading(self) -> AsyncGenerator[Transaction, None]:
        """Open a session, rolled back when it closes.

        Yields:
            The transaction.
        """
        async with self.sessions() as session:
            yield _SessionTransaction(session)

    @contextlib.asynccontextmanager
    async def writing(self) -> AsyncGenerator[Transaction, None]:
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
    async def reading(self) -> AsyncGenerator[Transaction, None]:
        """Open one of the database's transactions.

        Yields:
            The transaction.
        """
        async with self.database.transaction() as connection:
            with _bound(connection) as bound:
                yield _DriverTransaction(bound)

    def writing(self) -> contextlib.AbstractAsyncContextManager[Transaction]:
        """Open one of the database's transactions.

        Returns:
            A context manager yielding the transaction.
        """
        return self.reading()


def store_for(database: Database | async_sessionmaker[AsyncSession]) -> Store:
    """Return where the engine runs, for what the application gave it.

    Args:
        database: A ``Database``, told apart by its ``transaction`` method, or
            anything that makes SQLAlchemy ``AsyncSession``s when called.

    Returns:
        The store.
    """
    if isinstance(database, Database):
        return DriverStore(database)
    return SessionStore(database)
