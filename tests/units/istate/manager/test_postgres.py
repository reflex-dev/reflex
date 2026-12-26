"""Tests for PostgreSQL-backed state persistence and locking."""

import asyncio
import os
from dataclasses import dataclass
from uuid import uuid4

import pytest
from reflex_base.config import Config
from reflex_base.state.token import BaseStateToken, StateToken
from reflex_base.utils.exceptions import ConfigError

from reflex.istate.manager import StateManager
from reflex.state import BaseState


class PostgresTestState(BaseState):
    """State with a root value to persist."""

    count: int = 0


class PostgresTestChild(PostgresTestState):
    """Child whose parent and inherited vars must be restored."""

    label: str = ""


@dataclass
class Counter:
    """An ordinary state token payload."""

    count: int = 0


@dataclass
class Label:
    """A second payload type that can share a token's lock."""

    text: str = ""


def test_postgres_requires_url(monkeypatch):
    """Selecting PostgreSQL requires an explicit state database URL."""
    monkeypatch.setenv("REFLEX_STATE_MANAGER_MODE", "postgres")
    monkeypatch.delenv("REFLEX_POSTGRES_STATE_URL", raising=False)
    with pytest.raises(ConfigError) as error:
        Config(app_name="test_state")
    assert str(error.value) == (
        "REFLEX_POSTGRES_STATE_URL is required when using the postgres state manager."
    )


@pytest.fixture
async def postgres_managers(monkeypatch):
    """Use two independent connection pools with one isolated app namespace.

    Args:
        monkeypatch: Fixture for overriding the active app configuration.

    Yields:
        Two state managers for the test app.
    """
    if not (url := os.environ.get("REFLEX_TEST_POSTGRES")):
        pytest.skip("set REFLEX_TEST_POSTGRES to test against Postgres")
    from sqlalchemy import text

    from reflex.istate.manager.postgres import StateManagerPostgres

    monkeypatch.setenv("REFLEX_STATE_MANAGER_MODE", "postgres")
    monkeypatch.setenv("REFLEX_POSTGRES_STATE_URL", url)
    config = Config(
        app_name=f"test_state_{uuid4().hex}",
    )
    monkeypatch.setattr("reflex.istate.manager.get_config", lambda: config)
    first, second = StateManager.create(), StateManager.create()
    assert isinstance(first, StateManagerPostgres)
    assert isinstance(second, StateManagerPostgres)
    try:
        yield first, second
    finally:
        try:
            async with first._engine.begin() as connection:
                await connection.execute(
                    text("DELETE FROM reflex_client_state WHERE app = :app"),
                    {"app": config.app_name},
                )
        finally:
            await asyncio.gather(first.close(), second.close())


async def test_postgres_restores_state_tree(postgres_managers):
    """Save root and child state through one worker and hydrate on another."""
    first, second = postgres_managers
    token = BaseStateToken(ident="client", cls=PostgresTestChild)
    async with first.modify_state(token) as root:
        child = await root.get_state(PostgresTestChild)
        child.count = 7
        child.label = "saved"

    await first.close()
    restored = await second.get_state(token)
    child = await restored.get_state(PostgresTestChild)
    assert (restored.count, child.count, child.label) == (7, 7, "saved")
    assert child.parent_state is restored


async def test_postgres_serializes_concurrent_updates(postgres_managers):
    """Concurrent read-modify-write operations on a new token lose no updates."""
    first, second = postgres_managers
    token = StateToken(ident="first-write", cls=Counter)

    async def increment(manager):
        async with manager.modify_state(token) as state:
            value = state.count
            await asyncio.sleep(0)
            state.count = value + 1

    async with asyncio.timeout(10):
        await asyncio.gather(*(increment(manager) for manager in (first, second) * 10))
    assert await second.get_state(token) == Counter(20)


async def test_postgres_nested_token_updates(postgres_managers):
    """Nested writes preserve every value sharing the same transaction and row."""
    first, second = postgres_managers
    counter_token = StateToken(ident="nested", cls=Counter)
    label_token = StateToken(ident="nested", cls=Label)
    async with asyncio.timeout(10), first.modify_state(counter_token) as state:
        state.count = 5
        async with first.modify_state(label_token) as label:
            label.text = "nested"

    assert await second.get_state(counter_token) == Counter(5)
    assert await second.get_state(label_token) == Label("nested")


async def test_postgres_preserves_cancelled_handler_writes(postgres_managers):
    """Cancellation preserves changes and releases the row for another worker."""
    first, second = postgres_managers
    token = StateToken(ident="cancelled", cls=Counter)
    modified = asyncio.Event()

    async def modify():
        async with first.modify_state(token) as state:
            state.count = 9
            modified.set()
            await asyncio.Future()

    async with asyncio.timeout(10):
        task = asyncio.create_task(modify())
        await modified.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        async with second.modify_state(token) as restored:
            assert restored == Counter(9)


async def test_postgres_discards_expired_rows(postgres_managers):
    """Expired rows are invisible and cleanup deletes them."""
    from sqlalchemy import text

    first, second = postgres_managers
    token = StateToken(ident="expired", cls=Counter)
    await first.set_state(token, Counter(8))
    async with first._engine.begin() as connection:
        await connection.execute(
            text(
                "UPDATE reflex_client_state SET expires_at = clock_timestamp() WHERE app = :app"
            ),
            {"app": first.app_name},
        )
    assert await second.get_state(token) == Counter()
    await first._purge_expired()
    async with first._engine.connect() as connection:
        rows = await connection.scalar(
            text("SELECT count(*) FROM reflex_client_state WHERE app = :app"),
            {"app": first.app_name},
        )
    assert rows == 0
