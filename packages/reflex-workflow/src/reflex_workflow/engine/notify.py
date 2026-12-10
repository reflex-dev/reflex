"""Telling other processes that a row is ready, instead of waiting to be asked."""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Collection
from typing import NamedTuple, TypeAlias

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_scoped_session,
    async_sessionmaker,
)
from sqlalchemy.pool import QueuePool

from reflex_workflow.engine import database
from reflex_workflow.engine.database import Connection, Database, Listening, Transaction
from reflex_workflow.engine.runtime import Runtime

logger = logging.getLogger(__name__)

# The one channel every worker listens on; the payload names the table.
CHANNEL = "reflex_workflow"

# How long to wait before listening again after the connection breaks, and the
# longest that wait grows to while it keeps breaking.
RECONNECT = datetime.timedelta(seconds=1)
MAX_RECONNECT = datetime.timedelta(seconds=30)


async def announce(
    connection: AsyncSession
    | async_scoped_session[AsyncSession]
    | AsyncConnection
    | Connection
    | Transaction,
    table: str,
) -> None:
    """Say that a table has work ready, when this transaction commits.

    Postgres holds the notification until commit and drops it if the transaction
    rolls back, so a run that was never written is never announced.

    Args:
        connection: The transaction doing the writing: a SQLAlchemy session or
            connection, or a ``Database``'s connection.
        table: The table that now has work.
    """
    await database.execute(connection, select(func.pg_notify(CHANNEL, table)))


class CannotListenError(Exception):
    """Raised by an ear whose connection has no way to hear notifications."""


# Opens a connection listening on CHANNEL, yielding each payload it hears.
Ear: TypeAlias = Callable[
    [], contextlib.AbstractAsyncContextManager[AsyncIterator[str]]
]


def session_ear(sessions: async_sessionmaker[AsyncSession]) -> Ear:
    """Listen on a connection of a SQLAlchemy session factory.

    Args:
        sessions: Where the listening connection comes from.

    Returns:
        The ear.
    """

    @contextlib.asynccontextmanager
    async def ear() -> AsyncGenerator[AsyncIterator[str], None]:
        async with sessions() as session:
            connection = await session.connection(
                execution_options={"isolation_level": "AUTOCOMMIT"}
            )
            await connection.exec_driver_sql(f"LISTEN {CHANNEL}")
            raw = await connection.get_raw_connection()
            driver = raw.driver_connection
            notifies = getattr(driver, "notifies", None)
            if notifies is None:
                msg = f"reflex_workflow cannot listen with {type(driver).__name__}"
                raise CannotListenError(msg)

            async def payloads() -> AsyncIterator[str]:
                async for notice in notifies():
                    yield notice.payload

            yield payloads()

    return ear


def database_ear(listening: Listening) -> Ear:
    """Listen through a ``Database`` that can hold a ``LISTEN`` itself.

    Args:
        listening: The database.

    Returns:
        The ear.
    """
    return lambda: listening.listen(CHANNEL)


class Attempt(NamedTuple):
    """How one attempt at listening ended.

    Attributes:
        again: Whether listening is worth trying again at all.
        heard: Whether this attempt had the connection up before it ended. A
            connection that worked and then broke says nothing about the next
            one; a connection that never opened says the database is not
            answering.
    """

    again: bool
    heard: bool


async def listen_once(runtime: Runtime, tables: frozenset[str], ear: Ear) -> Attempt:
    """Listen on one connection until it breaks, waking the worker as it goes.

    Args:
        runtime: The running engine, whose wake event this sets.
        tables: The tables to wake for; empty wakes for everything.
        ear: Opens the listening connection.

    Returns:
        How the attempt ended.
    """
    heard = False
    try:
        async with ear() as payloads:
            heard = True
            runtime.listening.set()
            async for payload in payloads:
                if not tables or payload in tables:
                    runtime.wake.set()
    except asyncio.CancelledError:
        raise
    except CannotListenError as err:
        logger.info("%s; workers will poll", err)
        return Attempt(False, heard)
    except Exception:
        logger.exception("reflex_workflow lost its listening connection")
    finally:
        # Deaf again until the next connection is up, and a worker that cannot
        # hear has to keep asking. Woken as well as told, but only where this
        # attempt is what lost the ear: whatever was announced while it was
        # gone went unheard, and the sleep the worker planned was planned
        # without it. Every retry after that finds a worker that already knows,
        # and waking it each time would be the traffic the backoff is there to
        # avoid.
        if runtime.listening.is_set():
            runtime.listening.clear()
            runtime.wake.set()
    return Attempt(True, heard)


def can_spare_a_connection(sessions: async_sessionmaker[AsyncSession]) -> bool:
    """Tell whether the pool can hold a connection open to listen on.

    Listening keeps one connection for as long as the worker runs. A pool that
    can only ever hand out one would give it to the listener and leave the claims
    waiting on it forever.

    Args:
        sessions: The session factory the steps run on.

    Returns:
        Whether the pool has room for the listener and the work beside it.
    """
    # A scoped session keeps its settings on the factory it wraps.
    factory = getattr(sessions, "session_factory", sessions)
    bind = factory.kw.get("bind")
    pool = getattr(getattr(bind, "sync_engine", None), "pool", None)
    if not isinstance(pool, QueuePool):
        return True
    overflow = pool._max_overflow
    return overflow < 0 or pool.size() + overflow >= 2


async def wake_on_notify(
    runtime: Runtime,
    tables: Collection[str],
    listen_engine: AsyncEngine | None = None,
    backoff_cap: datetime.timedelta = MAX_RECONNECT,
) -> None:
    """Wake this worker whenever another process says one of its tables is ready.

    The worker still polls: this only shortens the wait from the poll interval to
    the round trip. A driver with no way to listen, or a connection that keeps
    breaking, therefore costs latency rather than correctness.

    Args:
        runtime: The running engine, whose wake event this sets.
        tables: The tables this worker runs; notifications about others are
            ignored rather than starting a pass that would find nothing.
        listen_engine: Where to listen, when it cannot be where the steps run.
            A pooler in transaction mode -- Neon's pooled endpoint, PgBouncer --
            hands a different connection back with every statement, so it never
            delivers what a ``LISTEN`` on it would have heard; point this at the
            direct endpoint and the steps keep the pool.
        backoff_cap: The longest to wait between attempts once they keep
            failing.
    """
    ear: Ear
    if listen_engine is not None:
        ear = session_ear(async_sessionmaker(listen_engine, expire_on_commit=False))
    elif isinstance(runtime.database, Listening):
        ear = database_ear(runtime.database)
    elif isinstance(runtime.database, Database):
        logger.info("reflex_workflow's database has no listen(); workers will poll")
        return
    elif can_spare_a_connection(runtime.database):
        ear = session_ear(runtime.database)
    else:
        logger.info(
            "reflex_workflow's connection pool has no room to listen; workers will poll"
        )
        return
    wanted = frozenset(tables)
    # Backing off before reconnecting, rather than waiting on a condition: what
    # this waits for is a database that is not answering.
    #
    # Doubling, because a database that suspends itself when nothing is asking
    # closes this connection on the way down, and a listener that came straight
    # back would wake it again -- every time, for as long as the app is idle.
    # Losing the ear costs latency, so backing off costs latency too, and that
    # is the cheaper of the two.
    first = min(RECONNECT, backoff_cap)
    wait = first
    while (attempt := await listen_once(runtime, wanted, ear)).again:
        await asyncio.sleep(wait.total_seconds())
        # A connection that was up and then broke starts from the short wait
        # again: what it says about the next attempt is nothing. The long wait
        # is for a database that will not answer at all, which is what an idle
        # one that has suspended itself looks like.
        wait = first if attempt.heard else min(wait * 2, backoff_cap)
