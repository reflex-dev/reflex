"""Store client state in PostgreSQL and serialize updates with row locks."""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import dataclasses
import logging
import pickle
from collections.abc import AsyncIterator
from hashlib import sha256
from typing import TYPE_CHECKING, cast

from reflex_base.state.token import TOKEN_TYPE, BaseStateToken, StateToken
from reflex_base.utils.exceptions import ConfigError, StateSchemaMismatchError
from sqlalchemy import exc, make_url, text
from sqlalchemy.ext.asyncio import create_async_engine
from typing_extensions import Unpack, override

from reflex.istate.manager import (
    StateManager,
    StateModificationContext,
    _dev_hot_reload_active,
    _drop_cached_var_values,
    _save_after_failure,
)
from reflex.state import BaseState

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncConnection

logger = logging.getLogger(__name__)


@dataclasses.dataclass
class _Transaction:
    """The connection shared by nested state operations in one event task."""

    manager: StateManagerPostgres
    task: asyncio.Task | None
    connection: AsyncConnection
    save_after_failure: bool = False
    locked_entries: dict[str, dict[str, bytes]] = dataclasses.field(
        default_factory=dict
    )


_transaction: contextvars.ContextVar[_Transaction | None] = contextvars.ContextVar(
    "postgres_state_transaction", default=None
)


def _restore_tree(
    state_cls: type[BaseState], entries: dict[str, bytes], drop_cached_vars: bool
) -> BaseState:
    """Restore the current state tree, defaulting absent or incompatible nodes.

    Args:
        state_cls: The root class of the subtree to restore.
        entries: Serialized state nodes for the token.
        drop_cached_vars: Whether cached computed values may come from older code.

    Returns:
        The restored subtree.
    """
    state = None
    if payload := entries.get(f"state:{state_cls.get_full_name()}"):
        with contextlib.suppress(StateSchemaMismatchError):
            state = BaseStateToken.deserialize(data=payload)
    if state is None:
        state = state_cls(init_substates=False, _reflex_internal_init=True)
    elif drop_cached_vars:
        _drop_cached_var_values(state)
    for child_cls in state_cls.get_substates():
        child = _restore_tree(child_cls, entries, drop_cached_vars)
        state.substates[child.get_name()] = child
        child.parent_state = state
    return state


def _store_tree(state: BaseState, entries: dict[str, bytes], replace: bool) -> None:
    """Serialize changed nodes without overwriting any other state in the row.

    Args:
        state: The root of the subtree being saved.
        entries: Existing serialized nodes for the token.
        replace: Whether to persist every node, including untouched replacements.
    """
    if BaseStateToken.get_and_reset_touched_state(state) or replace:
        entries[f"state:{state.get_full_name()}"] = BaseStateToken.serialize(state)
    for child in state.substates.values():
        _store_tree(child, entries, replace)


class StateManagerPostgres(StateManager):
    """A shared state manager using one PostgreSQL row per app and token."""

    def __init__(self, url: str | None, app_name: str, token_expiration: int):
        """Configure the PostgreSQL connection pool without connecting yet.

        Args:
            url: PostgreSQL URL for this state store.
            app_name: Namespace for independent Reflex apps in the same database.
            token_expiration: Time in seconds to retain idle state.

        Raises:
            ConfigError: If the URL, driver or expiration is invalid.
        """
        if not url or token_expiration <= 0:
            msg = "The postgres state manager requires a database URL and a positive expiration."
            raise ConfigError(msg)
        try:
            parsed = make_url(url)
        except exc.ArgumentError:
            msg = "The postgres state manager requires a valid PostgreSQL URL."
            raise ConfigError(msg) from None
        if parsed.drivername not in {"postgresql", "postgresql+psycopg"}:
            msg = "Use a postgresql:// or postgresql+psycopg:// state database URL."
            raise ConfigError(msg)

        try:
            self._engine = create_async_engine(
                parsed.set(drivername="postgresql+psycopg"),
                isolation_level="READ COMMITTED",
                pool_pre_ping=True,
                hide_parameters=True,
            )
        except ImportError as err:
            msg = "Install psycopg to use the postgres state manager."
            raise ConfigError(msg) from err

        self.app_name = app_name
        self.token_expiration = token_expiration
        self._drop_stale_cached_vars = _dev_hot_reload_active()
        self._schema_lock = asyncio.Lock()
        self._cleanup_task: asyncio.Task | None = None

    async def _start(self) -> None:
        """Initialize the table once and start the idle-state cleanup task."""
        if self._cleanup_task is not None:
            return
        async with self._schema_lock:
            if self._cleanup_task is not None:
                return
            async with self._engine.begin() as connection:
                # IF NOT EXISTS alone doesn't serialize concurrent first-time DDL.
                await connection.execute(
                    text(
                        "SELECT pg_advisory_xact_lock(hashtext('reflex_client_state_schema'))"
                    )
                )
                await connection.execute(
                    text("""
                    CREATE TABLE IF NOT EXISTS reflex_client_state (
                        app TEXT NOT NULL,
                        token_key BYTEA NOT NULL,
                        payload BYTEA,
                        expires_at TIMESTAMPTZ NOT NULL,
                        PRIMARY KEY (app, token_key)
                    )
                """)
                )
                await connection.execute(
                    text("""
                    CREATE INDEX IF NOT EXISTS reflex_client_state_expiration
                    ON reflex_client_state (app, expires_at)
                """)
                )
            self._cleanup_task = asyncio.create_task(
                self._cleanup_loop(), name="StateManagerPostgres|Cleanup"
            )

    @contextlib.asynccontextmanager
    async def _connect(self) -> AsyncIterator[_Transaction]:
        """Reuse a transaction for linked state operations in the same task.

        Yields:
            The transaction for the current operation.
        """
        task = asyncio.current_task()
        active = _transaction.get()
        if active is not None and active.manager is self and active.task is task:
            yield active
            return

        await self._start()
        async with self._engine.begin() as connection:
            active = _Transaction(self, task, connection)
            reset = _transaction.set(active)
            try:
                yield active
                if active.save_after_failure:
                    await _save_after_failure(connection.commit())
            finally:
                _transaction.reset(reset)

    def _row_key(self, token: StateToken) -> dict[str, str | bytes]:
        """Build a fixed-width row key for the token's complete lock group.

        Args:
            token: The state token being accessed.

        Returns:
            The primary-key parameters for the row.
        """
        return {
            "app": self.app_name,
            "token_key": sha256(
                token.lock_key.encode("utf-8", "surrogatepass")
            ).digest(),
        }

    async def _lock_row(
        self, transaction: _Transaction, token: StateToken
    ) -> dict[str, bytes]:
        """Create or lock the row in one statement, even for a new or expired token.

        Args:
            transaction: The transaction that will hold the row lock.
            token: The token whose row is being locked.

        Returns:
            The unexpired serialized entries for the locked token.
        """
        lock_key = token.lock_key
        if (entries := transaction.locked_entries.get(lock_key)) is not None:
            return entries
        payload = await transaction.connection.scalar(
            text("""
                INSERT INTO reflex_client_state (app, token_key, expires_at)
                VALUES (:app, :token_key, clock_timestamp())
                ON CONFLICT (app, token_key) DO UPDATE SET
                    payload = CASE WHEN reflex_client_state.expires_at > clock_timestamp()
                                   THEN reflex_client_state.payload END
                RETURNING payload
            """),
            self._row_key(token),
        )
        entries = pickle.loads(payload) if payload is not None else {}
        transaction.locked_entries[lock_key] = entries
        return entries

    def _restore(
        self, token: StateToken[TOKEN_TYPE], entries: dict[str, bytes]
    ) -> TOKEN_TYPE:
        """Restore a generic token value or a complete Reflex state tree.

        Args:
            token: The token identifying the requested state.
            entries: Stored payloads in its lock group.

        Returns:
            The current token value or its default.
        """
        if isinstance(token, BaseStateToken):
            return cast(
                "TOKEN_TYPE",
                _restore_tree(
                    token.cls.get_root_state(), entries, self._drop_stale_cached_vars
                ),
            )
        payload = entries.get(f"value:{token.cache_key}")
        return token.cls() if payload is None else token.deserialize(data=payload)

    async def _save(
        self,
        connection: AsyncConnection,
        token: StateToken[TOKEN_TYPE],
        state: TOKEN_TYPE,
        entries: dict[str, bytes],
        *,
        replace: bool = False,
    ) -> None:
        """Save the token's state and renew its expiration in the locked row.

        Args:
            connection: Connection holding the row lock.
            token: The token being saved.
            state: The value to persist.
            entries: Payloads previously loaded while locking the row.
            replace: Whether to persist every node of a replacement tree.
        """
        if isinstance(token, BaseStateToken):
            _store_tree(cast("BaseState", state), entries, replace)
        else:
            entries[f"value:{token.cache_key}"] = token.serialize(state)
        await connection.execute(
            text("""
                UPDATE reflex_client_state
                SET payload = :payload, expires_at = clock_timestamp() + :ttl * interval '1 second'
                WHERE app = :app AND token_key = :token_key
            """),
            {
                **self._row_key(token),
                "payload": pickle.dumps(entries),
                "ttl": self.token_expiration,
            },
        )

    @override
    async def get_state(self, token: StateToken[TOKEN_TYPE] | str) -> TOKEN_TYPE:
        """Read unexpired state without taking an exclusive row lock.

        Args:
            token: The token to read.

        Returns:
            The state value, or its default when absent.
        """
        token = self._coerce_token(token)
        async with self._connect() as transaction:
            payload = await transaction.connection.scalar(
                text("""
                    SELECT payload FROM reflex_client_state
                    WHERE app = :app AND token_key = :token_key
                      AND expires_at > clock_timestamp()
                """),
                self._row_key(token),
            )
        return self._restore(
            token, pickle.loads(payload) if payload is not None else {}
        )

    @override
    async def set_state(
        self,
        token: StateToken[TOKEN_TYPE] | str,
        state: TOKEN_TYPE,
        **context: Unpack[StateModificationContext],
    ) -> None:
        """Replace the requested state under its row lock.

        Args:
            token: The token to write.
            state: The replacement value.
            context: The state modification context.
        """
        token = self._coerce_token(token)
        async with self._connect() as transaction:
            connection = transaction.connection
            entries = await self._lock_row(transaction, token)
            await self._save(connection, token, state, entries, replace=True)

    @override
    @contextlib.asynccontextmanager
    async def modify_state(
        self,
        token: StateToken[TOKEN_TYPE] | str,
        **context: Unpack[StateModificationContext],
    ) -> AsyncIterator[TOKEN_TYPE]:
        """Hold the row lock until the handler's writes are committed.

        Args:
            token: The token to modify.
            context: The state modification context.

        Yields:
            The locked state value.
        """
        failure = None
        token = self._coerce_token(token)
        async with self._connect() as transaction:
            connection = transaction.connection
            entries = await self._lock_row(transaction, token)
            state = self._restore(token, entries)
            try:
                yield state
            except (Exception, asyncio.CancelledError) as err:
                # The handler may already have yielded these changes to the client.
                failure = err
                transaction.save_after_failure = True
                await _save_after_failure(self._save(connection, token, state, entries))
            else:
                await self._save(connection, token, state, entries)
        if failure is not None:
            raise failure

    async def _purge_expired(self) -> None:
        """Delete a batch of expired rows without waiting on active handlers."""
        async with self._engine.begin() as connection:
            await connection.execute(
                text("""
                    DELETE FROM reflex_client_state WHERE app = :app AND token_key IN (
                        SELECT token_key FROM reflex_client_state
                        WHERE app = :app AND expires_at <= statement_timestamp()
                        ORDER BY expires_at LIMIT 1000 FOR UPDATE SKIP LOCKED
                    )
                """),
                {"app": self.app_name},
            )

    async def _cleanup_loop(self) -> None:
        """Run periodic cleanup while the manager is in use."""
        while True:
            try:
                await self._purge_expired()
            except exc.SQLAlchemyError:
                logger.exception("Could not purge expired PostgreSQL state.")
            await asyncio.sleep(min(60, self.token_expiration))

    @override
    async def close(self) -> None:
        """Stop the expiry worker and dispose of idle database connections."""
        if self._cleanup_task is not None:
            task, self._cleanup_task = self._cleanup_task, None
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await self._engine.dispose()
