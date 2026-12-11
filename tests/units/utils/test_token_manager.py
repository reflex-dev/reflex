"""Unit tests for TokenManager implementations."""

import asyncio
import dataclasses
import functools
import logging
import math
import pickle
import time
from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import asynccontextmanager
from functools import partial
from typing import Any, cast
from unittest.mock import AsyncMock, Mock, call, patch

import pytest
from pytest_mock import MockerFixture
from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ResponseError
from reflex_base.event.context import EventContext
from reflex_base.session import SessionTokenManager

from reflex import config
from reflex.app import EventNamespace
from reflex.istate.data import RouterData
from reflex.state import StateUpdate
from reflex.utils import token_manager
from reflex.utils.tasks import ensure_task
from reflex.utils.token_manager import (
    LocalTokenManager,
    RedisTokenManager,
    SocketRecord,
    TokenManager,
)
from tests.units.mock_redis import mock_redis


@pytest.mark.parametrize("backend", ["local", "redis", "redis-down"])
async def test_duplicate_token_uses_session_bound_factory(
    mocker: MockerFixture, backend: str
):
    """Every duplicate path preserves the caller's session-bound token factory.

    Args:
        mocker: Mock fixture.
        backend: The token manager backend and availability.
    """
    codec = SessionTokenManager("duplicates", secrets=(b"s" * 32,))
    session = codec.create()
    token = codec.create_client_token(session)
    if backend == "local":
        manager = LocalTokenManager()
    else:
        redis = AsyncMock()
        redis.get_connection_kwargs = Mock(return_value={"db": 0})
        redis.exists.return_value = True
        if backend == "redis-down":
            redis.exists.side_effect = ConnectionError("unavailable")
        manager = RedisTokenManager(redis)
        mocker.patch.object(manager, "_ensure_socket_record_task")
    manager.token_to_socket[token] = SocketRecord(
        instance_id=manager.instance_id, sid="sid1"
    )
    manager.sid_to_token["sid1"] = token
    factory = Mock(side_effect=partial(codec.create_client_token, session))

    replacement = await manager.link_token_to_sid(token, "sid2", token_factory=factory)

    assert replacement is not None
    assert replacement != token
    assert session.authorizes(replacement)
    assert not codec.create().authorizes(replacement)
    assert manager.sid_to_token == {"sid1": token, "sid2": replacement}
    factory.assert_called_once_with()


class TestTokenManager:
    """Tests for the TokenManager factory."""

    @patch("reflex.utils.token_manager.prerequisites.check_redis_used")
    @patch("reflex.utils.token_manager.prerequisites.get_redis")
    def test_create_local_when_no_redis(self, mock_get_redis, mock_check_redis_used):
        """Test factory creates LocalTokenManager when Redis is not available.

        Args:
            mock_get_redis: Mock for prerequisites.get_redis.
            mock_check_redis_used: Mock for prerequisites.check_redis_used.
        """
        mock_check_redis_used.return_value = False

        manager = TokenManager.create()

        assert isinstance(manager, LocalTokenManager)
        mock_get_redis.assert_not_called()

    @patch("reflex.utils.token_manager.prerequisites.check_redis_used")
    @patch("reflex.utils.token_manager.prerequisites.get_redis")
    def test_create_local_when_redis_client_none(
        self, mock_get_redis, mock_check_redis_used
    ):
        """Test factory creates LocalTokenManager when Redis client is None.

        Args:
            mock_get_redis: Mock for prerequisites.get_redis.
            mock_check_redis_used: Mock for prerequisites.check_redis_used.
        """
        mock_check_redis_used.return_value = True
        mock_get_redis.return_value = None

        manager = TokenManager.create()

        assert isinstance(manager, LocalTokenManager)

    @patch("reflex.utils.token_manager.prerequisites.check_redis_used")
    @patch("reflex.utils.token_manager.prerequisites.get_redis")
    def test_create_redis_when_redis_available(
        self, mock_get_redis, mock_check_redis_used
    ):
        """Test factory creates RedisTokenManager when Redis is available.

        Args:
            mock_get_redis: Mock for prerequisites.get_redis.
            mock_check_redis_used: Mock for prerequisites.check_redis_used.
        """
        mock_check_redis_used.return_value = True
        mock_redis_client = Mock()
        mock_redis_client.get_connection_kwargs.return_value = {"db": 0}
        mock_get_redis.return_value = mock_redis_client

        manager = TokenManager.create()

        assert isinstance(manager, RedisTokenManager)
        assert manager.redis is mock_redis_client


class TestLocalTokenManager:
    """Tests for LocalTokenManager."""

    @pytest.fixture
    def manager(self):
        """Create a LocalTokenManager instance.

        Returns:
            A LocalTokenManager instance for testing.
        """
        return LocalTokenManager()

    @pytest.mark.parametrize(
        ("token", "sid"),
        [
            ("token1", "sid1"),
            ("test-token", "test-sid"),
            ("12345", "67890"),
        ],
    )
    async def test_link_token_to_sid_normal_case(self, manager, token, sid):
        """Test normal token linking returns None.

        Args:
            manager: LocalTokenManager fixture instance.
            token: Token string to test.
            sid: Session ID string to test.
        """
        result = await manager.link_token_to_sid(token, sid)

        assert result is None
        assert manager.token_to_sid[token] == sid
        assert manager.sid_to_token[sid] == token

    async def test_link_token_to_sid_same_token_same_sid(self, manager):
        """Test linking same token to same SID (reconnection).

        Args:
            manager: LocalTokenManager fixture instance.
        """
        token, sid = "token1", "sid1"

        await manager.link_token_to_sid(token, sid)
        result = await manager.link_token_to_sid(token, sid)

        assert result is None
        assert manager.token_to_sid[token] == sid
        assert manager.sid_to_token[sid] == token

    async def test_link_token_to_sid_duplicate_token_different_sid(self, manager):
        """Test duplicate token detection generates new token.

        Args:
            manager: LocalTokenManager fixture instance.
        """
        token = "duplicate_token"
        sid1, sid2 = "sid1", "sid2"

        # First connection
        result1 = await manager.link_token_to_sid(token, sid1)
        assert result1 is None

        # Duplicate token with different SID
        result2 = await manager.link_token_to_sid(token, sid2)
        assert result2 is not None
        assert result2 != token

        # Check mappings
        assert manager.token_to_sid[result2] == sid2
        assert manager.sid_to_token[sid2] == result2
        assert manager.token_to_sid[token] == sid1

    @pytest.mark.parametrize(
        ("token", "sid"),
        [
            ("token1", "sid1"),
            ("test-token", "test-sid"),
        ],
    )
    async def test_disconnect_token(self, manager, token, sid):
        """Test token disconnection cleans up mappings.

        Args:
            manager: LocalTokenManager fixture instance.
            token: Token string to test.
            sid: Session ID string to test.
        """
        await manager.link_token_to_sid(token, sid)

        await manager.disconnect_token(token, sid)

        assert token not in manager.token_to_sid
        assert sid not in manager.sid_to_token

    async def test_disconnect_nonexistent_token(self, manager):
        """Test disconnecting nonexistent token doesn't raise error.

        Args:
            manager: LocalTokenManager fixture instance.
        """
        await manager.disconnect_token("nonexistent", "nonexistent")

        assert len(manager.token_to_sid) == 0
        assert len(manager.sid_to_token) == 0

    async def test_enumerate_tokens(self, manager):
        """Test enumerate_tokens yields all linked tokens.

        Args:
            manager: LocalTokenManager fixture instance.
        """
        tokens_sids = [("token1", "sid1"), ("token2", "sid2"), ("token3", "sid3")]

        for token, sid in tokens_sids:
            await manager.link_token_to_sid(token, sid)

        found_tokens = set()
        async for token in manager.enumerate_tokens():
            found_tokens.add(token)

        expected_tokens = {token for token, _ in tokens_sids}
        assert found_tokens == expected_tokens

        # Disconnect a token and ensure it's removed.
        await manager.disconnect_token("token2", "sid2")
        expected_tokens.remove("token2")

        found_tokens = set()
        async for token in manager.enumerate_tokens():
            found_tokens.add(token)

        assert found_tokens == expected_tokens

        # Disconnect all tokens, none should remain
        await manager.disconnect_all()
        found_tokens = set()
        async for token in manager.enumerate_tokens():
            found_tokens.add(token)
        assert not found_tokens


class TestRedisTokenManager:
    """Tests for RedisTokenManager."""

    @pytest.fixture
    def mock_redis(self):
        """Create a mock Redis client.

        Returns:
            AsyncMock configured as Redis client for testing.
        """
        redis = AsyncMock()
        redis.exists = AsyncMock()
        redis.set = AsyncMock()
        redis.delete = AsyncMock()

        # Non-async call
        redis.get_connection_kwargs = Mock(return_value={"db": 0})

        # Mock out pubsub
        async def listen():
            await asyncio.sleep(1)
            if False:
                yield
            return

        @asynccontextmanager
        async def pubsub():
            pubsub_mock = AsyncMock()
            pubsub_mock.listen = listen
            yield pubsub_mock

        redis.pubsub = pubsub
        return redis

    @pytest.fixture
    def manager(self, mock_redis):
        """Create a RedisTokenManager instance with mocked config.

        Args:
            mock_redis: Mock Redis client fixture.

        Returns:
            RedisTokenManager instance for testing.
        """
        with patch("reflex_base.config.get_config") as mock_get_config:
            mock_config = Mock()
            mock_config.redis_token_expiration = 3600
            mock_get_config.return_value = mock_config

            return RedisTokenManager(mock_redis)

    def test_get_redis_key(self, manager):
        """Test Redis key generation follows expected pattern.

        Args:
            manager: RedisTokenManager fixture instance.
        """
        token = "test_token_123"
        expected_key = f"token_manager_socket_record_{token}"

        assert manager._get_redis_key(token) == expected_key

    async def test_link_token_to_sid_normal_case(self, manager, mock_redis):
        """Test normal token linking stores in both Redis and local dicts.

        Args:
            manager: RedisTokenManager fixture instance.
            mock_redis: Mock Redis client fixture.
        """
        token, sid = "token1", "sid1"
        mock_redis.exists.return_value = False

        result = await manager.link_token_to_sid(token, sid)

        assert result is None
        mock_redis.exists.assert_called_once_with(
            f"token_manager_socket_record_{token}"
        )
        mock_redis.set.assert_called_once_with(
            f"token_manager_socket_record_{token}",
            pickle.dumps(SocketRecord(instance_id=manager.instance_id, sid=sid)),
            ex=3600,
            nx=False,
        )
        assert manager.token_to_socket[token].sid == sid
        assert manager.sid_to_token[sid] == token

    async def test_link_token_to_sid_reconnection_skips_redis(
        self, manager, mock_redis
    ):
        """Test reconnection with same token/SID skips Redis check.

        Args:
            manager: RedisTokenManager fixture instance.
            mock_redis: Mock Redis client fixture.
        """
        token, sid = "token1", "sid1"
        manager.token_to_socket[token] = SocketRecord(
            instance_id=manager.instance_id, sid=sid
        )

        result = await manager.link_token_to_sid(token, sid)

        assert result is None
        mock_redis.exists.assert_not_called()
        mock_redis.set.assert_not_called()

    async def test_link_token_to_sid_duplicate_detected(self, manager, mock_redis):
        """Test duplicate token detection generates new token.

        Args:
            manager: RedisTokenManager fixture instance.
            mock_redis: Mock Redis client fixture.
        """
        token, sid = "token1", "sid1"
        mock_redis.exists.return_value = True

        result = await manager.link_token_to_sid(token, sid)

        assert result is not None
        assert result != token
        assert len(result) == 36  # UUID4 length

        mock_redis.exists.assert_called_once_with(
            f"token_manager_socket_record_{token}"
        )
        mock_redis.set.assert_called_once_with(
            f"token_manager_socket_record_{result}",
            pickle.dumps(SocketRecord(instance_id=manager.instance_id, sid=sid)),
            ex=3600,
            nx=False,
        )
        assert manager.token_to_sid[result] == sid
        assert manager.sid_to_token[sid] == result

    async def test_link_token_to_sid_redis_error_fallback(self, manager, mock_redis):
        """Test Redis error falls back to local manager behavior.

        Args:
            manager: RedisTokenManager fixture instance.
            mock_redis: Mock Redis client fixture.
        """
        token, sid = "token1", "sid1"
        mock_redis.exists.side_effect = Exception("Redis connection error")
        token_factory = Mock(return_value="replacement-token")

        with patch.object(
            LocalTokenManager, "link_token_to_sid", new_callable=AsyncMock
        ) as mock_super:
            mock_super.return_value = None

            result = await manager.link_token_to_sid(
                token, sid, token_factory=token_factory
            )

            assert result is None
            mock_super.assert_called_once_with(token, sid, token_factory=token_factory)

    async def test_link_token_to_sid_redis_set_error_continues(
        self, manager, mock_redis
    ):
        """Test Redis set error doesn't prevent local storage.

        Args:
            manager: RedisTokenManager fixture instance.
            mock_redis: Mock Redis client fixture.
        """
        token, sid = "token1", "sid1"
        mock_redis.exists.return_value = False
        mock_redis.set.side_effect = Exception("Redis set error")

        result = await manager.link_token_to_sid(token, sid)

        assert result is None
        assert manager.token_to_sid[token] == sid
        assert manager.sid_to_token[sid] == token

    async def test_disconnect_token_owned_locally(self, manager, mock_redis):
        """Test disconnect cleans up both Redis and local mappings when owned locally.

        Args:
            manager: RedisTokenManager fixture instance.
            mock_redis: Mock Redis client fixture.
        """
        token, sid = "token1", "sid1"
        manager.token_to_socket[token] = SocketRecord(
            instance_id=manager.instance_id, sid=sid
        )
        manager.sid_to_token[sid] = token

        await manager.disconnect_token(token, sid)

        mock_redis.delete.assert_called_once_with(
            f"token_manager_socket_record_{token}"
        )
        assert token not in manager.token_to_sid
        assert sid not in manager.sid_to_token

    async def test_disconnect_token_not_owned_locally(self, manager, mock_redis):
        """Test disconnect doesn't clean up when not owned locally.

        Args:
            manager: RedisTokenManager fixture instance.
            mock_redis: Mock Redis client fixture.
        """
        token, sid = "token1", "sid1"

        await manager.disconnect_token(token, sid)

        mock_redis.delete.assert_not_called()

    async def test_disconnect_token_clears_local_before_redis_delete(
        self, manager, mock_redis
    ):
        """Local mappings are dropped before the redis delete round-trip starts."""
        token, sid = "token1", "sid1"
        manager.token_to_socket[token] = SocketRecord(
            instance_id=manager.instance_id, sid=sid
        )
        manager.sid_to_token[sid] = token

        cached_at_delete = {}

        def delete(key):
            cached_at_delete["token"] = token in manager.token_to_socket
            cached_at_delete["sid"] = sid in manager.sid_to_token

        mock_redis.delete.side_effect = delete

        await manager.disconnect_token(token, sid)

        mock_redis.delete.assert_called_once_with(
            f"token_manager_socket_record_{token}"
        )
        assert cached_at_delete == {"token": False, "sid": False}

    async def test_is_token_connected_ignores_stale_own_record(
        self, manager, mock_redis
    ):
        """A redis record claiming this instance without a live local link is stale."""
        stale = SocketRecord(instance_id=manager.instance_id, sid="sid1")
        mock_redis.get = AsyncMock(return_value=pickle.dumps(stale))

        assert not await manager.is_token_connected("token1")
        assert "token1" not in manager.token_to_socket
        assert "sid1" not in manager.sid_to_token

    async def test_fetch_socket_record_own_record_with_live_link(
        self, manager, mock_redis
    ):
        """A redis record claiming this instance with a live local link is cached."""
        record = SocketRecord(instance_id=manager.instance_id, sid="sid1")
        manager.sid_to_token["sid1"] = "token1"
        mock_redis.get = AsyncMock(return_value=pickle.dumps(record))

        assert await manager._fetch_socket_record("token1") == record
        assert manager.token_to_socket["token1"] == record

    async def test_socket_record_del_keeps_live_local_mapping(
        self, manager, mock_redis
    ):
        """A late redis del notification must not drop a live local mapping."""
        token, sid = "token1", "sid2"
        record = SocketRecord(instance_id=manager.instance_id, sid=sid)
        manager.token_to_socket[token] = record
        manager.sid_to_token[sid] = token

        await manager._handle_socket_record_del(token)

        assert manager.token_to_socket[token] == record
        assert manager.sid_to_token[sid] == token
        mock_redis.set.assert_called_once_with(
            f"token_manager_socket_record_{token}",
            pickle.dumps(record),
            ex=3600,
            nx=True,
        )

    async def test_socket_record_del_adopts_newer_record_when_restore_loses(
        self, manager, mock_redis
    ):
        """A rejected NX restore adopts the newer redis record immediately."""
        token, sid = "token1", "sid1"
        stale = SocketRecord(instance_id=manager.instance_id, sid=sid)
        manager.token_to_socket[token] = stale
        manager.sid_to_token[sid] = token
        newer = SocketRecord(instance_id="other-instance", sid="sid2")
        mock_redis.set.return_value = None
        mock_redis.get = AsyncMock(return_value=pickle.dumps(newer))

        await manager._handle_socket_record_del(token)

        assert manager.token_to_socket[token] == newer
        assert manager.sid_to_token["sid2"] == token
        assert sid not in manager.sid_to_token

    async def test_socket_record_del_drops_foreign_cache(self, manager, mock_redis):
        """A del notification drops a cached foreign record."""
        manager.token_to_socket["token1"] = SocketRecord(
            instance_id="other-instance", sid="sid9"
        )

        await manager._handle_socket_record_del("token1")

        assert "token1" not in manager.token_to_socket
        mock_redis.set.assert_not_called()

    async def test_is_token_connected_after_late_disconnect_notification(
        self, manager, mock_redis
    ):
        """A late del notification for a relinked token must not break delivery."""
        token = "token1"
        mock_redis.exists.return_value = False
        await manager.link_token_to_sid(token, "sid1")
        # Old socket disconnects; the client relinks before the notification arrives.
        await manager.disconnect_token(token, "sid1")
        await manager.link_token_to_sid(token, "sid2")
        # The keyspace notification for the old delete arrives late.
        await manager._handle_socket_record_del(token)

        record = manager.token_to_socket.get(token)
        mock_redis.get = AsyncMock(
            return_value=pickle.dumps(record) if record else None
        )
        assert await manager.is_token_connected(token)

    async def test_disconnect_token_redis_error(self, manager, mock_redis):
        """Test disconnect continues with local cleanup even if Redis fails.

        Args:
            manager: RedisTokenManager fixture instance.
            mock_redis: Mock Redis client fixture.
        """
        token, sid = "token1", "sid1"
        manager.token_to_socket[token] = SocketRecord(
            instance_id=manager.instance_id, sid=sid
        )
        manager.sid_to_token[sid] = token
        mock_redis.delete.side_effect = Exception("Redis delete error")

        await manager.disconnect_token(token, sid)

        assert token not in manager.token_to_sid
        assert sid not in manager.sid_to_token

    @pytest.mark.parametrize(
        "redis_error",
        [
            Exception("Connection timeout"),
            Exception("Redis server down"),
            Exception("Network error"),
        ],
    )
    async def test_various_redis_errors_handled_gracefully(
        self, manager, mock_redis, redis_error
    ):
        """Test various Redis errors are handled gracefully.

        Args:
            manager: RedisTokenManager fixture instance.
            mock_redis: Mock Redis client fixture.
            redis_error: Exception to test error handling.
        """
        token, sid = "token1", "sid1"
        mock_redis.exists.side_effect = redis_error

        with patch.object(
            LocalTokenManager, "link_token_to_sid", new_callable=AsyncMock
        ) as mock_super:
            mock_super.return_value = None

            result = await manager.link_token_to_sid(token, sid)

            assert result is None
            mock_super.assert_called_once()

    async def test_is_token_connected_locally_owned(self, manager, mock_redis):
        """A locally owned socket record is authoritative, without a redis lookup."""
        manager.token_to_socket["token1"] = SocketRecord(
            instance_id=manager.instance_id, sid="sid1"
        )

        assert await manager.is_token_connected("token1")
        mock_redis.get.assert_not_called()

    async def test_is_token_connected_stale_foreign_record(self, manager, mock_redis):
        """A cached foreign record is refreshed from redis and dropped when gone."""
        manager.token_to_socket["token1"] = SocketRecord(
            instance_id="other-instance", sid="sid1"
        )
        manager.sid_to_token["sid1"] = "token1"
        mock_redis.get = AsyncMock(return_value=None)

        assert not await manager.is_token_connected("token1")
        assert "token1" not in manager.token_to_socket
        assert "sid1" not in manager.sid_to_token

    async def test_is_token_connected_foreign_record_moved(self, manager, mock_redis):
        """A cached foreign record and its sid mapping are replaced on a move."""
        manager.token_to_socket["token1"] = SocketRecord(
            instance_id="old-instance", sid="sid1"
        )
        manager.sid_to_token["sid1"] = "token1"
        new_record = SocketRecord(instance_id="new-instance", sid="sid2")
        mock_redis.get = AsyncMock(return_value=pickle.dumps(new_record))

        assert await manager.is_token_connected("token1")
        assert manager.token_to_socket["token1"] == new_record
        assert "sid1" not in manager.sid_to_token
        assert manager.sid_to_token["sid2"] == "token1"

    async def test_is_token_connected_redis_error_trusts_cache(
        self, manager, mock_redis
    ):
        """A redis failure preserves and trusts the cached foreign record."""
        record = SocketRecord(instance_id="other-instance", sid="sid1")
        manager.token_to_socket["token1"] = record
        manager.sid_to_token["sid1"] = "token1"
        mock_redis.get = AsyncMock(side_effect=Exception("Redis down"))

        assert await manager.is_token_connected("token1")
        assert not await manager.is_token_connected("unknown-token")
        assert manager.token_to_socket["token1"] == record
        assert manager.sid_to_token["sid1"] == "token1"

    def test_inheritance_from_local_manager(self, manager):
        """Test RedisTokenManager inherits from LocalTokenManager.

        Args:
            manager: RedisTokenManager fixture instance.
        """
        assert isinstance(manager, LocalTokenManager)
        assert hasattr(manager, "token_to_sid")
        assert hasattr(manager, "sid_to_token")

    async def test_close_cancels_tasks_and_closes_redis(self, manager, mock_redis):
        """Test close cancels background pub/sub tasks and closes the Redis client.

        Args:
            manager: RedisTokenManager fixture instance.
            mock_redis: Mock Redis client fixture.
        """
        manager._ensure_socket_record_task()
        task = manager._socket_record_task
        assert task is not None

        await manager.close()

        assert task.cancelled()
        assert manager._socket_record_task is None
        assert manager._lost_and_found_task is None
        mock_redis.aclose.assert_awaited_once()

    async def test_close_without_tasks(self, manager, mock_redis):
        """Test close works when no background tasks were started.

        Args:
            manager: RedisTokenManager fixture instance.
            mock_redis: Mock Redis client fixture.
        """
        await manager.close()

        mock_redis.aclose.assert_awaited_once()


async def test_socket_record_subscriber_restores_deleted_live_record():
    """The keyspace subscriber restores a deleted record of a live local socket."""
    redis = mock_redis()
    manager = RedisTokenManager(redis)
    token, sid = "token1", "sid1"
    key = manager._get_redis_key(token)
    record = manager.token_to_socket[token] = SocketRecord(
        instance_id=manager.instance_id, sid=sid
    )
    manager.sid_to_token[sid] = token
    await manager._store_socket_record(token, record)
    event_log = redis._internals["event_log"]  # pyright: ignore[reportAttributeAccessIssue]
    on_update = redis._internals["event_log_on_update"]  # pyright: ignore[reportAttributeAccessIssue]

    async def logged(channel: bytes, data: bytes, start: int = 0):
        """Wait until the mock redis logs an event.

        Args:
            channel: The channel of the event.
            data: The data of the event.
            start: The event log index to search from.
        """
        while {"channel": channel, "data": data} not in event_log[start:]:
            on_update.clear()
            await on_update.wait()

    manager._ensure_socket_record_task()
    try:
        await asyncio.wait_for(
            logged(
                b"psubscribe", f"__keyspace@1__:{manager._get_redis_key('*')}".encode()
            ),
            timeout=1,
        )
        start = len(event_log)
        await redis.delete(key)
        # Shorter than the subscriber's retry delay, so a crashed listen fails.
        await asyncio.wait_for(
            logged(f"__keyspace@1__:{key}".encode(), b"set", start), timeout=0.5
        )
    finally:
        await manager.close()
    assert pickle.loads(cast("bytes", await redis.get(key))) == record


async def test_restore_socket_records_adopts_newer_records(
    caplog: pytest.LogCaptureFixture,
):
    """A restore writes missing records back and adopts newer ones it finds instead.

    Args:
        caplog: The pytest log capture fixture.
    """
    redis = mock_redis()
    manager = RedisTokenManager(redis)
    key = manager._get_redis_key
    own = {
        token: SocketRecord(instance_id=manager.instance_id, sid=f"sid-{token}")
        for token in ("lost", "kept", "claimed", "vanished")
    }
    foreign = SocketRecord(instance_id="other-instance", sid="sid-foreign")
    newer = {
        token: SocketRecord(instance_id="other-instance", sid=f"sid-newer-{token}")
        for token in ("claimed", "vanished")
    }
    for token, record in {**own, "foreign": foreign}.items():
        manager.token_to_socket[token] = record
        manager.sid_to_token[record.sid] = token
    for token, record in {"kept": own["kept"], **newer}.items():
        await redis.set(key(token), pickle.dumps(record))
    real_pipeline = redis.pipeline

    def pipeline(transaction: bool = True) -> Any:
        """Make the newer record of "vanished" disappear after the round trip.

        Args:
            transaction: Passed on to the mock pipeline.

        Returns:
            The mock pipeline.
        """
        restore: Any = real_pipeline(transaction=transaction)
        execute = restore.execute

        async def execute_then_disconnect() -> list[Any]:
            results = await execute()
            # Its socket on the other instance disconnects before the read.
            await redis.delete(key("vanished"))
            return results

        restore.execute = execute_then_disconnect
        return restore

    redis.pipeline = pipeline  # pyright: ignore[reportAttributeAccessIssue]
    with patch.object(
        manager, "_get_token_owner", wraps=manager._get_token_owner
    ) as get_token_owner:
        await manager._restore_socket_records()

        # Only the records that differ from this instance's are read again.
        assert get_token_owner.await_args_list == [
            call("claimed", refresh=True),
            call("vanished", refresh=True),
        ]
        assert await redis.get(key("lost")) == pickle.dumps(own["lost"])
        assert redis._internals["expire_times"][key("lost").encode()] > time.monotonic()  # pyright: ignore[reportAttributeAccessIssue]
        assert await redis.get(key("kept")) == pickle.dumps(own["kept"])
        assert await redis.get(key("claimed")) == pickle.dumps(newer["claimed"])
        assert await redis.get(key("vanished")) is None
        assert await redis.get(key("foreign")) is None
        assert manager.token_to_socket == {
            **own,
            "claimed": newer["claimed"],
            "foreign": foreign,
        }
        assert manager.sid_to_token == {
            "sid-lost": "lost",
            "sid-kept": "kept",
            "sid-newer-claimed": "claimed",
            "sid-vanished": "vanished",
            "sid-foreign": "foreign",
        }

        # The socket that lost the claimed token cannot delete the newer record.
        await manager.disconnect_token("claimed", "sid-claimed")
        assert await redis.get(key("claimed")) == pickle.dumps(newer["claimed"])

        # A restore that fails raises, for the subscriber to retry, and reads
        # nothing back.
        failing_pipeline = Mock()
        failing_pipeline.execute = AsyncMock(
            side_effect=RedisConnectionError("redis down")
        )
        redis.pipeline = Mock(return_value=failing_pipeline)  # pyright: ignore[reportAttributeAccessIssue]
        with pytest.raises(RedisConnectionError) as exc_info:
            await manager._restore_socket_records()
        assert str(exc_info.value) == "redis down"
        assert get_token_owner.await_count == 2

    assert [
        record
        for record in caplog.records
        if record.name == "reflex.utils.token_manager"
    ] == []
    assert manager.token_to_socket["vanished"] == own["vanished"]


async def test_restore_socket_records_deletes_records_of_disconnected_sockets():
    """A record stored again for a socket that disconnected meanwhile is deleted unless replaced."""
    redis = mock_redis()
    manager = RedisTokenManager(redis)
    key = manager._get_redis_key
    own = {
        token: SocketRecord(instance_id=manager.instance_id, sid=f"sid-{token}")
        for token in ("gone", "claimed", "kept", "leaving")
    }
    for token, record in own.items():
        manager.token_to_socket[token] = record
        manager.sid_to_token[record.sid] = token
    # Only "leaving" still has its record; the others expired while the
    # subscriber was not listening.
    await redis.set(key("leaving"), pickle.dumps(own["leaving"]))
    newer = SocketRecord(instance_id="other-instance", sid="sid-newer")
    real_pipeline = redis.pipeline

    def pipeline(transaction: bool = True) -> Any:
        """Disconnect two sockets while the restore is in flight.

        Args:
            transaction: Passed on to the mock pipeline.

        Returns:
            The mock pipeline.
        """
        restore: Any = real_pipeline(transaction=transaction)
        execute = restore.execute

        async def execute_while_disconnecting() -> list[Any]:
            # The sockets disconnect after the restore read their records and
            # before it stores them again.
            await manager.disconnect_token("gone", "sid-gone")
            await manager.disconnect_token("claimed", "sid-claimed")
            # This one is disconnecting: its local record is gone, and its
            # delete has not reached redis yet.
            manager.token_to_socket.pop("leaving")
            manager.sid_to_token.pop("sid-leaving")
            results = await execute()
            # Another instance claims one of the tokens before the restore
            # looks at the results.
            await redis.set(key("claimed"), pickle.dumps(newer))
            return results

        restore.execute = execute_while_disconnecting
        return restore

    redis.pipeline = pipeline  # pyright: ignore[reportAttributeAccessIssue]
    await manager._restore_socket_records()

    assert await redis.get(key("gone")) is None
    assert await redis.get(key("claimed")) == pickle.dumps(newer)
    assert await redis.get(key("kept")) == pickle.dumps(own["kept"])
    # The restore did not store that record, so its own disconnect deletes it.
    assert await redis.get(key("leaving")) == pickle.dumps(own["leaving"])
    assert manager.token_to_socket == {"kept": own["kept"]}
    assert manager.sid_to_token == {"sid-kept": "kept"}


@dataclasses.dataclass
class RedisOutage:
    """Switch that makes the subscribers of a mock redis fail."""

    # Raised by config_set, psubscribe and listen until the limit is reached.
    error: Exception | None = None
    # How many times the error is raised before redis works again.
    limit: float = math.inf
    # How many times the error was raised.
    failures: int = 0
    # Whether only listen raises, so a subscription is sent but not confirmed.
    only_listen: bool = False
    # The most recently opened pubsub.
    pubsub: Any = None


def breakable_pubsub(redis: Redis) -> RedisOutage:
    """Let a test take the pubsub of a mock redis down.

    During an outage config_set and psubscribe raise its error, unless only
    listen is to fail, and listen raises it in place of its next message, as
    redis-py does when the server cannot be reached.

    Args:
        redis: The mock redis client to patch.

    Returns:
        The switch controlling the outage.
    """
    outage = RedisOutage()
    real_pubsub = redis.pubsub
    # No token is connected elsewhere, so link_token_to_sid keeps the token.
    redis.exists = AsyncMock(return_value=False)  # pyright: ignore[reportAttributeAccessIssue]

    def fail() -> None:
        if outage.error is not None and outage.failures < outage.limit:
            outage.failures += 1
            raise outage.error

    async def config_set(name: str, value: str) -> None:  # noqa: RUF029
        if not outage.only_listen:
            fail()

    @asynccontextmanager
    async def pubsub() -> AsyncGenerator[Any, None]:
        async with real_pubsub() as pubsub_mock:
            real_psubscribe, real_listen = pubsub_mock.psubscribe, pubsub_mock.listen

            async def psubscribe(*patterns: str) -> None:
                if not outage.only_listen:
                    fail()
                await real_psubscribe(*patterns)

            async def listen() -> AsyncGenerator[dict[str, Any], None]:
                async for message in real_listen():
                    fail()
                    yield message

            pubsub_mock.psubscribe = psubscribe  # pyright: ignore[reportAttributeAccessIssue]
            pubsub_mock.listen = listen
            outage.pubsub = pubsub_mock
            yield pubsub_mock

    redis.config_set = config_set  # pyright: ignore[reportAttributeAccessIssue]
    redis.pubsub = pubsub  # pyright: ignore[reportAttributeAccessIssue]
    return outage


def forget(redis: Redis, key: str) -> None:
    """Drop a key from a mock redis without a keyspace notification.

    This is what a subscriber sees when a key expires while it is disconnected.

    Args:
        redis: The mock redis client.
        key: The key to drop.
    """
    for internal in ("keys", "expire_times"):
        redis._internals[internal].pop(key.encode(), None)  # pyright: ignore[reportAttributeAccessIssue]


async def wait_until(condition: Callable[[], bool], timeout: float = 5.0) -> None:
    """Poll until a condition holds.

    Args:
        condition: The condition to wait for.
        timeout: The maximum time to wait in seconds.
    """
    async with asyncio.timeout(timeout):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.001)


def subscriptions(redis: Redis, pattern: str) -> int:
    """Count the subscriptions made to a pattern on a mock redis.

    Args:
        redis: The mock redis client.
        pattern: The subscribed pattern.

    Returns:
        How many times the pattern was subscribed to.
    """
    return redis._internals["event_log"].count({  # pyright: ignore[reportAttributeAccessIssue]
        "channel": b"psubscribe",
        "data": pattern.encode(),
    })


def subscriber_logs(caplog: pytest.LogCaptureFixture) -> list[tuple[str, str, str]]:
    """Get every record logged by the subscriber tasks and the token manager.

    Args:
        caplog: The pytest log capture fixture.

    Returns:
        The (logger name, level name, message) triples, in log order.
    """
    return [
        (record.name, record.levelname, record.getMessage())
        for record in caplog.records
        if record.name in ("reflex.utils.tasks", "reflex.utils.token_manager")
    ]


def outage_logs(subscriber: str, error: str) -> list[tuple[str, str, str]]:
    """Get the records a subscriber task logs over one outage.

    Args:
        subscriber: The name of the subscriber's coroutine function.
        error: The message of the first error of the outage.

    Returns:
        The record for the start of the outage and the record for its end.
    """
    return [
        (
            "reflex.utils.tasks",
            "ERROR",
            f"{subscriber}: task error, retrying until it recovers: {error}",
        ),
        ("reflex.utils.tasks", "INFO", f"{subscriber}: task recovered"),
    ]


@pytest.fixture
def subscriber_retry_delay(monkeypatch: pytest.MonkeyPatch) -> Callable[[float], None]:
    """Set the delay before the subscriber tasks retry for the first time.

    Args:
        monkeypatch: The pytest monkeypatch fixture.

    Returns:
        A function taking the delay, in seconds, for subscribers started after it.
    """

    def set_delay(exception_delay: float) -> None:
        def ensure_task_with_delay(*args: Any, **kwargs: Any) -> asyncio.Task:
            return ensure_task(*args, **{**kwargs, "exception_delay": exception_delay})

        monkeypatch.setattr(token_manager, "ensure_task", ensure_task_with_delay)

    return set_delay


async def test_lost_and_found_subscriber_survives_redis_outage(
    subscriber_retry_delay: Callable[[float], None],
    caplog: pytest.LogCaptureFixture,
):
    """Deltas from another instance are delivered again after a long redis outage.

    Args:
        subscriber_retry_delay: Sets the first retry delay of the subscribers.
        caplog: The pytest log capture fixture.
    """
    caplog.set_level(logging.INFO, logger="reflex.utils.tasks")
    subscriber_retry_delay(0.001)
    redis = mock_redis()
    outage = breakable_pubsub(redis)
    owner, publisher = RedisTokenManager(redis), RedisTokenManager(redis)
    channel = f"channel:{owner._get_lost_and_found_key(owner.instance_id)}"
    expected_logs = outage_logs("_subscribe_lost_and_found_updates", "redis down")
    emit_update = AsyncMock()
    before, after = (
        StateUpdate(delta={"state": {"count": 1}}),
        StateUpdate(delta={"state": {"count": 2}}),
    )

    owner.ensure_lost_and_found_task(emit_update)
    task = owner._lost_and_found_task
    assert task is not None
    try:
        assert await owner.link_token_to_sid("token1", "sid1") is None
        await wait_until(lambda: subscriptions(redis, channel) == 1)
        assert await publisher.emit_lost_and_found("token1", before)
        await wait_until(lambda: emit_update.await_count == 1)

        # Redis goes away: the subscriber notices on its next read, then fails
        # to subscribe six times, more than the default exception limit allows.
        outage.error, outage.limit = RedisConnectionError("redis down"), 7
        await redis.publish(channel, b"")
        # mock_redis replays the last event before a subscription to it: make
        # that an unrelated one, as redis does not replay anything.
        await redis.set("unrelated", b"")
        await wait_until(
            lambda: task.done() or subscriber_logs(caplog)[-1:] == expected_logs[1:]
        )
        assert subscriber_logs(caplog) == expected_logs
        assert outage.failures == 7

        assert await publisher.emit_lost_and_found("token1", after)
        await wait_until(lambda: emit_update.await_count == 2)
        assert not task.done()
    finally:
        await owner.close()
        await publisher.close()

    assert emit_update.await_args_list == [
        call(before, "token1"),
        call(after, "token1"),
    ]
    assert subscriber_logs(caplog) == expected_logs


@pytest.mark.parametrize("redis_back", [False, True])
async def test_connect_during_lost_and_found_retry_delay(
    redis_back: bool,
    subscriber_retry_delay: Callable[[float], None],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """A connect during a retry delay longer than its wait has the subscriber retry now.

    With redis still down the connect waits for that attempt and warns. With
    redis back it returns subscribed, and a delta sent to it is delivered.

    Args:
        redis_back: Whether redis works again when the client connects.
        subscriber_retry_delay: Sets the first retry delay of the subscribers.
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
    """
    caplog.set_level(logging.INFO, logger="reflex.utils.tasks")
    # A fiftieth of the 5 s wait and the 1 s first delay: the delay after the
    # fifth failure (16 s) outlasts the wait for that attempt.
    timeout = 0.1
    monkeypatch.setattr(token_manager, "LOST_AND_FOUND_SUBSCRIBE_TIMEOUT", timeout)
    subscriber_retry_delay(0.02)
    redis = mock_redis()
    outage = breakable_pubsub(redis)
    owner, publisher = RedisTokenManager(redis), RedisTokenManager(redis)
    channel = f"channel:{owner._get_lost_and_found_key(owner.instance_id)}"
    emit_update = AsyncMock()
    update = StateUpdate(delta={"state": {"count": 1}})

    try:
        await owner.ensure_lost_and_found_subscribed(emit_update)
        assert owner._lost_and_found_subscribed.is_set()

        outage.error = RedisConnectionError("redis down")
        await redis.publish(channel, b"")
        # mock_redis replays the last event before a subscription to it: make
        # that an unrelated one, as redis does not replay anything.
        await redis.set("unrelated", b"")
        await wait_until(lambda: outage.failures == 5)
        # The fifth attempt's wait is over, and its retry is 0.17 s away.
        await asyncio.sleep(timeout + 0.05)
        if redis_back:
            outage.error = None

        started = time.monotonic()
        await owner.ensure_lost_and_found_subscribed(emit_update)
        waited = time.monotonic() - started

        if redis_back:
            assert owner._lost_and_found_subscribed.is_set()
            assert await owner.link_token_to_sid("token1", "sid1") is None
            assert await publisher.emit_lost_and_found("token1", update)
            await wait_until(lambda: emit_update.await_count == 1)
            assert subscriber_logs(caplog) == outage_logs(
                "_subscribe_lost_and_found_updates", "redis down"
            )
        else:
            assert subscriber_logs(caplog) == [
                outage_logs("_subscribe_lost_and_found_updates", "redis down")[0],
                (
                    "reflex.utils.token_manager",
                    "WARNING",
                    (
                        "Redis did not confirm the lost and found subscription in "
                        "time; updates from other instances may be lost until it does."
                    ),
                ),
            ]
            assert waited >= timeout
            assert not owner._lost_and_found_subscribed.is_set()
            # The subscriber retried while the connect waited.
            assert outage.failures > 5
    finally:
        await owner.close()
        await publisher.close()

    emit_update.assert_has_awaits([call(update, "token1")] if redis_back else [])


async def test_connect_does_not_wait_again_for_an_unconfirmed_retry(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """A retry that redis never confirms holds connects up only once, as a first attempt does.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
    """
    attempts = 0

    async def listen() -> AsyncGenerator[dict[str, Any], None]:
        """Fail the first subscription, never confirm the next.

        Yields:
            Nothing: the second subscription is never confirmed.

        Raises:
            ConnectionError: When the first subscription fails.
        """
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            msg = "connection lost"
            raise ConnectionError(msg)
        await asyncio.Event().wait()
        yield {}

    @asynccontextmanager
    async def pubsub():
        yield Mock(psubscribe=AsyncMock(), listen=listen)

    monkeypatch.setattr(token_manager, "LOST_AND_FOUND_SUBSCRIBE_TIMEOUT", 0.05)
    # Retry the failed subscription at once instead of after a second.
    monkeypatch.setattr(
        token_manager, "ensure_task", functools.partial(ensure_task, exception_delay=0)
    )
    manager = RedisTokenManager(Mock(pubsub=pubsub, aclose=AsyncMock()))
    try:
        await manager.ensure_lost_and_found_subscribed(AsyncMock())
        assert attempts == 2
        started = time.monotonic()
        await manager.ensure_lost_and_found_subscribed(AsyncMock())

        assert time.monotonic() - started < 0.05
        assert attempts == 2
        assert [
            record.getMessage()
            for record in caplog.records
            if record.name == "reflex.utils.token_manager"
        ] == [
            (
                "Redis did not confirm the lost and found subscription in time; "
                "updates from other instances may be lost until it does."
            )
        ]
    finally:
        await manager.close()


async def test_socket_record_subscriber_survives_redis_outage(
    subscriber_retry_delay: Callable[[float], None],
    caplog: pytest.LogCaptureFixture,
):
    """After a long redis outage, expired records are stored again and claimed ones adopted.

    Args:
        subscriber_retry_delay: Sets the first retry delay of the subscribers.
        caplog: The pytest log capture fixture.
    """
    caplog.set_level(logging.INFO, logger="reflex.utils.tasks")
    subscriber_retry_delay(0.001)
    redis = mock_redis()
    outage = breakable_pubsub(redis)
    manager = RedisTokenManager(redis)
    pattern = f"__keyspace@1__:{manager._get_redis_key('*')}"
    expected_logs = outage_logs("_subscribe_socket_record_updates", "redis down")
    expired_key, claimed_key, foreign_key = (
        manager._get_redis_key(token) for token in ("token1", "token2", "token3")
    )
    keys = redis._internals["keys"]  # pyright: ignore[reportAttributeAccessIssue]

    try:
        assert await manager.link_token_to_sid("token1", "sid1") is None
        assert await manager.link_token_to_sid("token2", "sid2") is None
        task = manager._socket_record_task
        assert task is not None
        await wait_until(lambda: subscriptions(redis, pattern) == 1)
        expired_record = pickle.dumps(manager.token_to_socket["token1"])
        # A cached record of a socket on another instance.
        manager.token_to_socket["token3"] = SocketRecord(
            instance_id="other-instance", sid="sid3"
        )

        # Redis goes away: the subscriber notices on its next read, then fails
        # to subscribe six times, more than the default exception limit allows.
        # It misses that one record is deleted and that another instance
        # claims the other token.
        outage.error, outage.limit = RedisConnectionError("redis down"), 7
        await redis.delete(expired_key)
        claim_record = SocketRecord(instance_id="other-instance", sid="sid4")
        claim = pickle.dumps(claim_record)
        await redis.set(claimed_key, claim)
        # mock_redis replays the last event before a subscription to it: make
        # that an unrelated one, as redis does not replay anything.
        await redis.set("unrelated", b"")
        await wait_until(
            lambda: task.done() or subscriber_logs(caplog)[-1:] == expected_logs[1:]
        )
        assert subscriber_logs(caplog) == expected_logs
        assert outage.failures == 7

        await wait_until(lambda: expired_key.encode() in keys)
        assert await redis.get(expired_key) == expired_record
        assert redis._internals["expire_times"][expired_key.encode()] > time.monotonic()  # pyright: ignore[reportAttributeAccessIssue]
        # A record that still exists is not overwritten.
        assert await redis.get(claimed_key) == claim
        # Only this instance's own records are stored.
        assert await redis.get(foreign_key) is None

        # The subscriber handles notifications again.
        await redis.delete(expired_key)
        await wait_until(lambda: expired_key.encode() in keys)
        assert not task.done()

        # The claim was adopted, so the socket that lost the token cannot
        # delete it when it disconnects.
        assert manager.token_to_socket["token2"] == claim_record
        assert "sid2" not in manager.sid_to_token
        await manager.disconnect_token("token2", "sid2")
        assert await redis.get(claimed_key) == claim
    finally:
        await manager.close()

    assert subscriber_logs(caplog) == expected_logs


async def test_socket_record_subscriber_retries_refused_config(
    subscriber_retry_delay: Callable[[float], None],
    caplog: pytest.LogCaptureFixture,
):
    """A redis that refuses CONFIG SET is logged once and retried without a limit.

    Args:
        subscriber_retry_delay: Sets the first retry delay of the subscribers.
        caplog: The pytest log capture fixture.
    """
    caplog.set_level(logging.INFO, logger="reflex.utils.tasks")
    subscriber_retry_delay(0.001)
    redis = mock_redis()
    outage = breakable_pubsub(redis)
    outage.error = ResponseError("unknown command 'CONFIG'")
    manager = RedisTokenManager(redis)

    manager._ensure_socket_record_task()
    task = manager._socket_record_task
    assert task is not None
    try:
        await wait_until(lambda: outage.failures > 5 or task.done())
        assert subscriber_logs(caplog) == [
            outage_logs("_subscribe_socket_record_updates", "unknown command 'CONFIG'")[
                0
            ]
        ]
        assert not task.done()
    finally:
        await manager.close()


async def test_socket_record_subscriber_restores_records_on_resubscribe(
    subscriber_retry_delay: Callable[[float], None],
    caplog: pytest.LogCaptureFixture,
):
    """Every confirmed subscription stores this instance's missing records again.

    Args:
        subscriber_retry_delay: Sets the first retry delay of the subscribers.
        caplog: The pytest log capture fixture.
    """
    caplog.set_level(logging.INFO, logger="reflex.utils.tasks")
    subscriber_retry_delay(0.001)
    redis = mock_redis()
    outage = breakable_pubsub(redis)
    manager = RedisTokenManager(redis)
    pattern = f"__keyspace@1__:{manager._get_redis_key('*')}"
    lost_key, marker_key = (
        manager._get_redis_key(token) for token in ("token1", "token2")
    )
    keys = redis._internals["keys"]  # pyright: ignore[reportAttributeAccessIssue]

    async def resubscribe() -> None:
        """Lose a record, then resubscribe the way redis-py does after it reconnects.

        Returns once the subscriber has handled a later notification, so the
        confirmation before it has been handled too.
        """
        forget(redis, lost_key)
        await outage.pubsub.psubscribe(pattern)
        await redis.delete(marker_key)
        await wait_until(lambda: marker_key.encode() in keys)

    try:
        assert await manager.link_token_to_sid("token1", "sid1") is None
        assert await manager.link_token_to_sid("token2", "sid2") is None
        task = manager._socket_record_task
        assert task is not None
        await wait_until(lambda: subscriptions(redis, pattern) == 1)
        record, marker_record = (
            pickle.dumps(manager.token_to_socket[token])
            for token in ("token1", "token2")
        )

        await resubscribe()
        assert await redis.get(lost_key) == record

        # The connection drops and the restore on the next subscription fails:
        # that ends the subscription too, and the outage lasts until the
        # following subscription restores the record.
        pipeline = redis.pipeline
        failing_pipeline = Mock()
        failing_pipeline.execute = AsyncMock(
            side_effect=RedisConnectionError("restore failed")
        )
        redis.pipeline = Mock(  # pyright: ignore[reportAttributeAccessIssue]
            side_effect=[failing_pipeline, pipeline(transaction=False)]
        )
        forget(redis, lost_key)
        outage.error, outage.limit = RedisConnectionError("redis down"), 1
        await redis.delete(marker_key)
        expected_logs = outage_logs("_subscribe_socket_record_updates", "redis down")
        await wait_until(
            lambda: (
                marker_key.encode() in keys
                and expected_logs[1] in subscriber_logs(caplog)
            )
        )
        assert await redis.get(lost_key) == record
        assert subscriber_logs(caplog) == expected_logs
        # The first subscription, the resubscription, and one after each failure.
        assert subscriptions(redis, pattern) == 4
        # Both records were sent in one round trip, to expire like any other.
        assert redis.pipeline.call_args_list == [call(transaction=False)] * 2
        assert failing_pipeline.set.call_args_list == [
            call(lost_key, record, ex=manager.token_expiration, nx=True),
            call(marker_key, marker_record, ex=manager.token_expiration, nx=True),
        ]
        failing_pipeline.execute.assert_awaited_once_with()
        assert not task.done()
    finally:
        await manager.close()


@pytest.mark.parametrize(
    "subscriber",
    ["_subscribe_lost_and_found_updates", "_subscribe_socket_record_updates"],
)
async def test_subscription_lost_before_confirmation_is_not_a_recovery(
    subscriber: str,
    subscriber_retry_delay: Callable[[float], None],
    caplog: pytest.LogCaptureFixture,
):
    """A subscription sent but dropped before Redis confirms it does not end the outage.

    Args:
        subscriber: The name of the subscriber's coroutine function.
        subscriber_retry_delay: Sets the first retry delay of the subscribers.
        caplog: The pytest log capture fixture.
    """
    caplog.set_level(logging.INFO, logger="reflex.utils.tasks")
    subscriber_retry_delay(0.01)
    redis = mock_redis()
    outage = breakable_pubsub(redis)
    outage.error = RedisConnectionError("connection reset before the confirmation")
    outage.limit, outage.only_listen = 4, True
    manager = RedisTokenManager(redis)
    expected_logs = outage_logs(subscriber, "connection reset before the confirmation")

    started = time.monotonic()
    if subscriber == "_subscribe_lost_and_found_updates":
        manager.ensure_lost_and_found_task(AsyncMock())
    else:
        manager._ensure_socket_record_task()
    try:
        await wait_until(lambda: subscriber_logs(caplog)[-1:] == expected_logs[1:])
        elapsed = time.monotonic() - started

        assert subscriber_logs(caplog) == expected_logs
        assert outage.failures == 4
        # The delays kept doubling: 0.01, 0.02, 0.04 and 0.08 s.
        assert elapsed > 0.14
    finally:
        await manager.close()


async def test_close_during_subscriber_retry_delay(
    subscriber_retry_delay: Callable[[float], None],
):
    """Closing the manager does not wait for subscribers that are waiting to retry.

    Args:
        subscriber_retry_delay: Sets the first retry delay of the subscribers.
    """
    subscriber_retry_delay(30.0)
    redis = mock_redis()
    outage = breakable_pubsub(redis)
    outage.error = RedisConnectionError("redis down")
    manager = RedisTokenManager(redis)

    manager.ensure_lost_and_found_task(AsyncMock())
    manager._ensure_socket_record_task()
    tasks = (manager._lost_and_found_task, manager._socket_record_task)
    await wait_until(lambda: outage.failures == 2)

    await asyncio.wait_for(manager.close(), timeout=1)

    assert all(task is not None and task.cancelled() for task in tasks)


@pytest.fixture
def redis_url():
    """Returns the Redis URL from the environment."""
    redis_url = config.get_config().redis_url
    if redis_url is None:
        pytest.skip("Redis URL not configured")
    return redis_url


def session_environ() -> dict[str, Any]:
    """Generate a handshake environ that a browser session validated.

    Returns:
        The handshake request information.
    """
    codec = SessionTokenManager("namespace", secrets=(b"s" * 32,))
    return {"asgi.scope": {"reflex.session": codec.create()}}


@pytest.fixture
def event_namespace_factory(
    attached_mock_event_context: EventContext,
) -> Generator[Callable[[], EventNamespace], None, None]:
    """Create namespaces with validated browser sessions and an active context.

    Args:
        attached_mock_event_context: The active event context.

    Yields:
        The EventNamespace factory function.
    """
    namespace = config.get_config().get_event_namespace()
    created_objs = []

    def new_event_namespace() -> EventNamespace:
        # These tests cover token management only: without a state, linking a
        # token to a sid does not load the client's state.
        mock_app = Mock(_state=None)
        mock_app._session_token_manager = SessionTokenManager(
            "namespace", secrets=(b"s" * 32,)
        )

        event_namespace = EventNamespace(namespace=namespace, app=mock_app)
        event_namespace.emit = AsyncMock()
        created_objs.append(event_namespace)
        return event_namespace

    yield new_event_namespace

    for obj in created_objs:
        asyncio.run(obj._token_manager.disconnect_all())


@pytest.mark.usefixtures("redis_url")
@pytest.mark.asyncio
async def test_redis_token_manager_enumerate_tokens(
    event_namespace_factory: Callable[[], EventNamespace],
):
    """Integration test for RedisTokenManager enumerate_tokens interface.

    Should support enumerating tokens across separate instances of the
    RedisTokenManager.

    Args:
        event_namespace_factory: Factory fixture for EventNamespace instances.
    """
    event_namespace1 = event_namespace_factory()
    event_namespace2 = event_namespace_factory()

    await event_namespace1.on_connect(
        sid="sid1", environ=session_environ(), auth={"token": "token1"}
    )
    await event_namespace2.on_connect(
        sid="sid2", environ=session_environ(), auth={"token": "token2"}
    )

    found_tokens = set()
    async for token in event_namespace1._token_manager.enumerate_tokens():
        found_tokens.add(token)

    assert "token1" in found_tokens
    assert "token2" in found_tokens
    assert len(found_tokens) == 2

    await event_namespace1._token_manager.disconnect_all()

    found_tokens = set()
    async for token in event_namespace1._token_manager.enumerate_tokens():
        found_tokens.add(token)
    assert "token2" in found_tokens
    assert len(found_tokens) == 1

    await event_namespace2._token_manager.disconnect_all()

    found_tokens = set()
    async for token in event_namespace1._token_manager.enumerate_tokens():
        found_tokens.add(token)
    assert not found_tokens


@pytest.mark.usefixtures("redis_url")
@pytest.mark.asyncio
async def test_redis_token_manager_get_token_owner(
    event_namespace_factory: Callable[[], EventNamespace],
):
    """Integration test for RedisTokenManager get_token_owner interface.

    Should support retrieving the owner of a token across separate instances of the
    RedisTokenManager.

    Args:
        event_namespace_factory: Factory fixture for EventNamespace instances.
    """
    event_namespace1 = event_namespace_factory()
    event_namespace2 = event_namespace_factory()

    await event_namespace1.on_connect(
        sid="sid1", environ=session_environ(), auth={"token": "token1"}
    )
    await event_namespace2.on_connect(
        sid="sid2", environ=session_environ(), auth={"token": "token2"}
    )

    assert isinstance((manager1 := event_namespace1._token_manager), RedisTokenManager)
    assert isinstance((manager2 := event_namespace2._token_manager), RedisTokenManager)

    assert await manager1._get_token_owner("token1") == manager1.instance_id
    assert await manager1._get_token_owner("token2") == manager2.instance_id
    assert await manager2._get_token_owner("token1") == manager1.instance_id
    assert await manager2._get_token_owner("token2") == manager2.instance_id


async def _wait_for_call_count_positive(mock: Mock, timeout: float = 5.0):
    """Wait until the mock's call count is positive.

    Args:
        mock: The mock to wait on.
        timeout: The maximum time to wait in seconds.
    """
    deadline = time.monotonic() + timeout
    while mock.call_count == 0 and time.monotonic() < deadline:  # noqa: ASYNC110
        await asyncio.sleep(0.1)


@pytest.mark.usefixtures("redis_url")
@pytest.mark.asyncio
async def test_redis_token_manager_restore_does_not_clobber_new_owner(
    event_namespace_factory: Callable[[], EventNamespace],
):
    """A late keep-alive restore must not overwrite another instance's record.

    Args:
        event_namespace_factory: Factory fixture for EventNamespace instances.
    """
    event_namespace1 = event_namespace_factory()
    event_namespace2 = event_namespace_factory()

    manager1 = event_namespace1._token_manager
    manager2 = event_namespace2._token_manager
    assert isinstance(manager1, RedisTokenManager)
    assert isinstance(manager2, RedisTokenManager)

    await event_namespace1.on_connect(
        sid="sid1", environ=session_environ(), auth={"token": "token1"}
    )
    # Stop the live subscriber so the deletion notification is handled manually.
    assert manager1._socket_record_task is not None
    manager1._socket_record_task.cancel()
    # The record expires and another instance claims the token.
    await manager1.redis.delete(manager1._get_redis_key("token1"))
    await event_namespace2.on_connect(
        sid="sid2", environ=session_environ(), auth={"token": "token1"}
    )
    # The first instance processes the expiration notification late.
    await manager1._handle_socket_record_del("token1")

    assert await manager2._get_token_owner("token1", refresh=True) == (
        manager2.instance_id
    )
    # The losing restore adopted the newer record locally.
    assert manager1.token_to_socket["token1"].instance_id == manager2.instance_id


@pytest.mark.usefixtures("redis_url")
@pytest.mark.asyncio
async def test_redis_token_manager_lost_and_found(
    event_namespace_factory: Callable[[], EventNamespace],
):
    """Updates emitted for lost and found tokens should be routed correctly via redis.

    Args:
        event_namespace_factory: Factory fixture for EventNamespace instances.
    """
    event_namespace1 = event_namespace_factory()
    emit1_mock: Mock = event_namespace1.emit  # pyright: ignore[reportAssignmentType]
    event_namespace2 = event_namespace_factory()
    emit2_mock: Mock = event_namespace2.emit  # pyright: ignore[reportAssignmentType]

    await event_namespace1.on_connect(
        sid="sid1", environ=session_environ(), auth={"token": "token1"}
    )
    await event_namespace2.on_connect(
        sid="sid2", environ=session_environ(), auth={"token": "token2"}
    )

    await event_namespace2.emit_update(StateUpdate(), token="token1")
    await _wait_for_call_count_positive(emit1_mock)
    emit2_mock.assert_not_called()
    emit1_mock.assert_called_once()
    emit1_mock.reset_mock()

    await event_namespace2.emit_update(StateUpdate(), token="token2")
    await _wait_for_call_count_positive(emit2_mock)
    emit1_mock.assert_not_called()
    emit2_mock.assert_called_once()
    emit2_mock.reset_mock()

    if task := event_namespace1.on_disconnect(sid="sid1"):
        await task
    await event_namespace2.emit_update(StateUpdate(), token="token1")
    # Update should be dropped on the floor.
    await asyncio.sleep(2)
    emit1_mock.assert_not_called()
    emit2_mock.assert_not_called()

    await event_namespace2.on_connect(
        sid="sid1", environ=session_environ(), auth={"token": "token1"}
    )
    await event_namespace2.emit_update(StateUpdate(), token="token1")
    await _wait_for_call_count_positive(emit2_mock)
    emit1_mock.assert_not_called()
    emit2_mock.assert_called_once()
    emit2_mock.reset_mock()

    if task := event_namespace2.on_disconnect(sid="sid1"):
        await task
    await event_namespace1.on_connect(
        sid="sid1", environ=session_environ(), auth={"token": "token1"}
    )
    await event_namespace2.emit_update(StateUpdate(), token="token1")
    await _wait_for_call_count_positive(emit1_mock)
    emit2_mock.assert_not_called()
    emit1_mock.assert_called_once()
    emit1_mock.reset_mock()


@pytest.mark.asyncio
async def test_redis_token_manager_waits_for_an_unconfirmed_subscription_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """Connects stop waiting once redis has had its time to confirm the subscription.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
    """

    async def listen():
        """Never confirm the subscription."""
        await asyncio.Event().wait()
        if False:
            yield

    @asynccontextmanager
    async def pubsub():
        yield Mock(psubscribe=AsyncMock(), listen=listen)

    monkeypatch.setattr(
        "reflex.utils.token_manager.LOST_AND_FOUND_SUBSCRIBE_TIMEOUT", 0.05
    )
    manager = RedisTokenManager(Mock(pubsub=pubsub, aclose=AsyncMock()))
    try:
        await manager.ensure_lost_and_found_subscribed(AsyncMock())
        started = time.monotonic()
        await manager.ensure_lost_and_found_subscribed(AsyncMock())
        assert time.monotonic() - started < 0.05

        assert manager._lost_and_found_task is not None
        assert not manager._lost_and_found_task.done()
        assert [record.getMessage() for record in caplog.records] == [
            (
                "Redis did not confirm the lost and found subscription in time; "
                "updates from other instances may be lost until it does."
            )
        ]
    finally:
        await manager.close()


@pytest.mark.asyncio
async def test_redis_token_manager_waits_again_while_resubscribing(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """A subscriber that fails and subscribes again makes connects wait again.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
    """
    fail = asyncio.Event()
    attempts = 0

    async def listen():
        """Confirm and then fail the first subscription, never confirm the next.

        Yields:
            The confirmation of the first subscription.

        Raises:
            ConnectionError: When the first subscription fails.
        """
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            yield {"type": "psubscribe"}
            await fail.wait()
            msg = "connection lost"
            raise ConnectionError(msg)
        await asyncio.Event().wait()

    @asynccontextmanager
    async def pubsub():
        yield Mock(psubscribe=AsyncMock(), listen=listen)

    monkeypatch.setattr(
        "reflex.utils.token_manager.LOST_AND_FOUND_SUBSCRIBE_TIMEOUT", 0.05
    )
    # Retry the failed subscription at once instead of after a second.
    monkeypatch.setattr(
        "reflex.utils.token_manager.ensure_task",
        functools.partial(ensure_task, exception_delay=0),
    )
    manager = RedisTokenManager(Mock(pubsub=pubsub, aclose=AsyncMock()))
    try:
        await manager.ensure_lost_and_found_subscribed(AsyncMock())
        # Outlast the first subscription's wait before it fails.
        await asyncio.sleep(0.1)
        fail.set()
        while attempts < 2:  # noqa: ASYNC110
            await asyncio.sleep(0)

        await manager.ensure_lost_and_found_subscribed(AsyncMock())

        assert [
            record.getMessage()
            for record in caplog.records
            if record.name == "reflex.utils.token_manager"
        ] == [
            (
                "Redis did not confirm the lost and found subscription in time; "
                "updates from other instances may be lost until it does."
            )
        ]
    finally:
        await manager.close()


@pytest.mark.usefixtures("redis_url")
@pytest.mark.asyncio
async def test_redis_token_manager_lost_and_found_subscribes_before_connecting(
    event_namespace_factory: Callable[[], EventNamespace],
    monkeypatch: pytest.MonkeyPatch,
):
    """A connect waits for the lost and found subscription, so no update is lost.

    Redis drops a message published before its subscriber is subscribed, and
    the socket record tells other instances to publish as soon as it is stored.

    Args:
        event_namespace_factory: Factory fixture for EventNamespace instances.
        monkeypatch: The pytest monkeypatch fixture.
    """
    psubscribe = PubSub.psubscribe

    async def slow_psubscribe(self: PubSub, *args, **kwargs):
        if any("lost_and_found" in str(arg) for arg in args):
            await asyncio.sleep(0.5)
        return await psubscribe(self, *args, **kwargs)

    monkeypatch.setattr(PubSub, "psubscribe", slow_psubscribe)
    event_namespace1 = event_namespace_factory()
    emit1_mock: Mock = event_namespace1.emit  # pyright: ignore[reportAssignmentType]
    event_namespace2 = event_namespace_factory()

    await event_namespace1.on_connect(
        sid="sid1", environ=session_environ(), auth={"token": "token1"}
    )
    await event_namespace2.emit_update(StateUpdate(), token="token1")
    await _wait_for_call_count_positive(emit1_mock)

    emit1_mock.assert_called_once()


@pytest.mark.usefixtures("redis_url")
@pytest.mark.asyncio
async def test_redis_token_manager_lost_and_found_router_data(
    event_namespace_factory: Callable[[], EventNamespace],
):
    """Updates emitted for lost and found tokens should serialize properly.

    Args:
        event_namespace_factory: Factory fixture for EventNamespace instances.
    """
    event_namespace1 = event_namespace_factory()
    emit1_mock: Mock = event_namespace1.emit  # pyright: ignore[reportAssignmentType]
    event_namespace2 = event_namespace_factory()
    emit2_mock: Mock = event_namespace2.emit  # pyright: ignore[reportAssignmentType]

    await event_namespace1.on_connect(
        sid="sid1", environ=session_environ(), auth={"token": "token1"}
    )
    await event_namespace2.on_connect(
        sid="sid2", environ=session_environ(), auth={"token": "token2"}
    )

    router = RouterData.from_router_data(
        {"headers": {"x-test": "value"}},
    )

    await event_namespace2.emit_update(
        StateUpdate(delta={"state": {"router": router}}), token="token1"
    )
    await _wait_for_call_count_positive(emit1_mock)
    emit2_mock.assert_not_called()
    emit1_mock.assert_called_once()
    assert isinstance(emit1_mock.call_args[0][1], StateUpdate)
    assert isinstance(emit1_mock.call_args[0][1].delta["state"]["router"], RouterData)
    assert emit1_mock.call_args[0][1].delta["state"]["router"] == router
    emit1_mock.reset_mock()
