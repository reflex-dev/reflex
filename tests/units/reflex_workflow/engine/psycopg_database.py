"""A ``reflex_workflow.Database`` on psycopg's own connections, for the tests.

It is what an application that does not hand the engine SQLAlchemy sessions
writes: a transaction yields a connection that runs SQL text, and ``listen``
holds a ``LISTEN`` on a connection of its own.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncGenerator, AsyncIterator, Mapping, Sequence
from typing import Any, LiteralString, cast

import psycopg
from psycopg import sql as psql


class PsycopgConnection:
    """One transaction on a psycopg connection."""

    def __init__(self, connection: psycopg.AsyncConnection[Any]) -> None:
        """Keep the connection.

        Args:
            connection: The connection, inside its transaction.
        """
        self.connection = connection

    async def execute(
        self, sql: str, params: Mapping[str, Any]
    ) -> Sequence[Sequence[Any]]:
        """Run one statement.

        Args:
            sql: The statement.
            params: Its parameters.

        Returns:
            Its rows.
        """
        cursor = await self.connection.execute(cast("LiteralString", sql), params)
        return await cursor.fetchall() if cursor.description is not None else []


class PsycopgDatabase:
    """A small pool of psycopg connections the engine runs on."""

    def __init__(self, url: str, size: int = 20) -> None:
        """Set up the pool; nothing connects until a transaction needs it.

        Args:
            url: The database's ``postgresql://`` URL.
            size: The most connections to hold at once.
        """
        self.url = url
        self.idle: list[psycopg.AsyncConnection[Any]] = []
        self.slots = asyncio.Semaphore(size)
        self.transactions = 0

    @contextlib.asynccontextmanager
    async def transaction(self) -> AsyncGenerator[PsycopgConnection, None]:
        """Open a transaction, committed when the block ends.

        Yields:
            Its connection.
        """
        async with self.slots:
            connection = (
                self.idle.pop()
                if self.idle
                else await psycopg.AsyncConnection.connect(self.url, autocommit=True)
            )
            try:
                async with connection.transaction():
                    self.transactions += 1
                    yield PsycopgConnection(connection)
            finally:
                # Back to the pool unless the transaction broke the connection.
                if (
                    not connection.closed
                    and connection.info.transaction_status
                    == psycopg.pq.TransactionStatus.IDLE
                ):
                    self.idle.append(connection)
                else:
                    await connection.close()

    @contextlib.asynccontextmanager
    async def listen(self, channel: str) -> AsyncGenerator[AsyncIterator[str], None]:
        """Listen on a connection of its own.

        Args:
            channel: The channel.

        Yields:
            Each notification's payload.
        """
        async with await psycopg.AsyncConnection.connect(
            self.url, autocommit=True
        ) as connection:
            await connection.execute(
                psql.SQL("LISTEN {}").format(psql.Identifier(channel))
            )

            async def payloads() -> AsyncIterator[str]:
                async for notice in connection.notifies():
                    yield notice.payload

            yield payloads()

    async def close(self) -> None:
        """Close every idle connection."""
        while self.idle:
            await self.idle.pop().close()
