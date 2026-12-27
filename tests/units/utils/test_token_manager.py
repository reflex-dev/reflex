"""Unit tests for TokenManager implementations."""

import asyncio
import functools
import pickle
import time
import uuid
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from functools import partial
from typing import Any, cast
from unittest.mock import AsyncMock, Mock, patch

import pytest
from pytest_mock import MockerFixture
from redis.asyncio.client import PubSub
from redis.exceptions import ConnectionError as RedisConnectionError
from reflex_base.event.context import EventContext
from reflex_base.registry import RegistrationContext
from reflex_base.session import SessionTokenManager
from reflex_base.utils.exceptions import ReflexRuntimeError

import reflex as rx
from reflex import config
from reflex.app import EventNamespace
from reflex.istate.data import RouterData
from reflex.state import StateUpdate
from reflex.utils import redis_pubsub
from reflex.utils.tasks import ensure_task
from reflex.utils.token_manager import (
    LocalTokenManager,
    LostAndFoundRecord,
    RedisTokenManager,
    SocketRecord,
    TokenManager,
    get_token_manager,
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


@pytest.fixture
def local_manager():
    """Create a LocalTokenManager instance.

    Returns:
        A LocalTokenManager instance for testing.
    """
    return LocalTokenManager()


async def test_when_token_disconnects_connected(local_manager):
    """Event not set while connected, set after disconnect.

    Args:
        local_manager: LocalTokenManager fixture instance.
    """
    await local_manager.link_token_to_sid("tok1", "sid1")
    evt = local_manager.when_token_disconnects("tok1")
    assert not evt.is_set()
    await local_manager.disconnect_token("tok1", "sid1")
    assert evt.is_set()


def test_when_token_disconnects_already_disconnected(local_manager):
    """Event set immediately for unknown token.

    Args:
        local_manager: LocalTokenManager fixture instance.
    """
    evt = local_manager.when_token_disconnects("nonexistent")
    assert evt.is_set()


async def test_when_session_disconnects_connected(local_manager):
    """Event not set while connected, set after disconnect.

    Args:
        local_manager: LocalTokenManager fixture instance.
    """
    await local_manager.link_token_to_sid("tok2", "sid2")
    evt = local_manager.when_session_disconnects("sid2")
    assert not evt.is_set()
    await local_manager.disconnect_token("tok2", "sid2")
    assert evt.is_set()


def test_when_session_disconnects_already_disconnected(local_manager):
    """Event set immediately for unknown sid.

    Args:
        local_manager: LocalTokenManager fixture instance.
    """
    evt = local_manager.when_session_disconnects("nonexistent")
    assert evt.is_set()


@pytest.mark.parametrize(
    ("method", "key", "events_attr"),
    [
        ("when_token_disconnects", "tok6", "_token_disconnect_events"),
        ("when_session_disconnects", "sid6", "_sid_disconnect_events"),
    ],
)
async def test_watchers_share_one_disconnect_event(
    local_manager, method, key, events_attr
):
    """Repeated calls return one shared event, so storage does not grow per call.

    Args:
        local_manager: LocalTokenManager fixture instance.
        method: The when_* method under test.
        key: The client token or sid passed to it.
        events_attr: The attribute holding the stored events.
    """
    await local_manager.link_token_to_sid("tok6", "sid6")
    events = [getattr(local_manager, method)(key) for _ in range(3)]
    assert events == [events[0]] * 3
    assert getattr(local_manager, events_attr) == {key: events[0]}
    assert not events[0].is_set()
    await local_manager.disconnect_token("tok6", "sid6")
    assert events[0].is_set()
    assert getattr(local_manager, events_attr) == {}


@pytest.mark.parametrize(
    ("method", "key"),
    [("when_token_disconnects", "tok"), ("when_session_disconnects", "sid")],
)
async def test_when_disconnects_after_removal_without_notify(
    local_manager, method, key
):
    """A mapping dropped without a notification still reads as disconnected.

    RedisTokenManager drops cached records of other instances this way.

    Args:
        local_manager: LocalTokenManager fixture instance.
        method: The when_* method under test.
        key: The client token or sid passed to it.
    """
    await local_manager.link_token_to_sid("tok", "sid")
    getattr(local_manager, method)(key)
    local_manager.token_to_socket.pop("tok")
    local_manager.sid_to_token.pop("sid")
    assert getattr(local_manager, method)(key).is_set()


async def test_lifecycle_ignores_records_of_other_instances():
    """A record cached from another instance reads as disconnected, before and after it goes.

    RedisTokenManager caches the records of other instances (for example to
    deliver shared state) and drops them without a disconnect notification.
    """
    redis = mock_redis()
    manager = RedisTokenManager(redis)
    key = manager._get_redis_key("tok")
    await redis.set(key, pickle.dumps(SocketRecord(instance_id="other", sid="sid")))
    try:
        assert await manager.is_token_connected("tok")
        assert manager.sid_to_token == {"sid": "tok"}
        for _ in range(2):
            assert manager.when_session_disconnects("sid").is_set()
            assert manager.when_token_disconnects("tok").is_set()
            assert manager._sid_disconnect_events == {}
            assert manager._token_disconnect_events == {}
            # The other instance's client goes away; its record is dropped silently.
            await redis.delete(key)
            await manager._handle_socket_record_del("tok")
    finally:
        await manager.close()


async def test_lifecycle_wakes_watchers_when_another_instance_claims_token():
    """Watchers of a local socket wake when another instance claims its token.

    The record of a connected token can expire in redis; if another instance
    links the token before this one restores the record, this instance adopts
    the newer record and its own socket no longer counts as connected here.
    """
    redis = mock_redis()
    manager = RedisTokenManager(redis)
    key = manager._get_redis_key("tok")
    record = SocketRecord(instance_id=manager.instance_id, sid="sid")
    # The state link_token_to_sid leaves for a socket connected here.
    manager.token_to_socket["tok"] = record
    manager.sid_to_token["sid"] = "tok"
    await redis.set(key, pickle.dumps(record))
    try:
        session_event = manager.when_session_disconnects("sid")
        token_event = manager.when_token_disconnects("tok")
        # The record expires and another instance claims the token.
        await redis.delete(key)
        await redis.set(key, pickle.dumps(SocketRecord(instance_id="other", sid="s2")))
        await manager._handle_socket_record_del("tok")
        assert manager.token_to_socket == {
            "tok": SocketRecord(instance_id="other", sid="s2")
        }
        assert session_event.is_set()
        assert token_event.is_set()
        assert manager._sid_disconnect_events == {}
        assert manager._token_disconnect_events == {}
    finally:
        await manager.close()


async def test_notify_disconnect_only_matching(local_manager):
    """Disconnect wakes only the matching token watcher.

    Args:
        local_manager: LocalTokenManager fixture instance.
    """
    await local_manager.link_token_to_sid("tok_c", "sid_c")
    await local_manager.link_token_to_sid("tok_d", "sid_d")
    evt_c = local_manager.when_token_disconnects("tok_c")
    evt_d = local_manager.when_token_disconnects("tok_d")
    await local_manager.disconnect_token("tok_c", "sid_c")
    assert evt_c.is_set()
    assert not evt_d.is_set()


async def test_cleanup_after_disconnect_notify(local_manager):
    """Events dict cleaned up after notify.

    Args:
        local_manager: LocalTokenManager fixture instance.
    """
    await local_manager.link_token_to_sid("tok8", "sid8")
    local_manager.when_token_disconnects("tok8")
    assert "tok8" in local_manager._token_disconnect_events
    await local_manager.disconnect_token("tok8", "sid8")
    assert "tok8" not in local_manager._token_disconnect_events


async def test_disconnect_token_notifies_watchers(local_manager):
    """disconnect_token wakes token and session watchers after removing the mappings.

    Args:
        local_manager: LocalTokenManager fixture instance.
    """
    await local_manager.link_token_to_sid("tok11", "sid11")
    token_event = local_manager.when_token_disconnects("tok11")
    sid_event = local_manager.when_session_disconnects("sid11")
    await local_manager.disconnect_token("tok11", "sid11")
    assert token_event.is_set()
    assert sid_event.is_set()
    assert "tok11" not in local_manager.token_to_socket
    assert "sid11" not in local_manager.sid_to_token


async def test_on_disconnect_watcher_registered_before_cleanup(
    event_namespace_factory,
):
    """A watcher registered after on_disconnect but before cleanup still wakes.

    Args:
        event_namespace_factory: EventNamespace factory fixture.
    """
    namespace = event_namespace_factory()
    await namespace.link_token_to_sid("sid_race", "tok_race")
    task = namespace.on_disconnect("sid_race")
    assert task is not None
    event = namespace._token_manager.when_session_disconnects("sid_race")
    await task
    assert event.is_set()


def test_get_token_manager_returns_namespace_manager(event_namespace_factory):
    """get_token_manager returns the running app's token manager.

    Args:
        event_namespace_factory: EventNamespace factory fixture.
    """
    namespace = event_namespace_factory()
    with RegistrationContext(_app=Mock(event_namespace=namespace)):
        assert get_token_manager() is namespace._token_manager


def test_get_token_manager_without_namespace():
    """An app without an event namespace cannot serve lifecycle events."""
    with (
        RegistrationContext(_app=Mock(event_namespace=None)),
        pytest.raises(ReflexRuntimeError) as err,
    ):
        get_token_manager()
    assert str(err.value) == "Event namespace is not initialized. Is the app running?"


def test_rx_get_token_manager():
    """rx.get_token_manager is the token manager accessor."""
    assert rx.get_token_manager is get_token_manager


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
    async def manager(self, mock_redis) -> AsyncGenerator[RedisTokenManager, None]:
        """Create a RedisTokenManager instance with mocked config.

        Args:
            mock_redis: Mock Redis client fixture.

        Yields:
            RedisTokenManager instance for testing.
        """
        with patch("reflex_base.config.get_config") as mock_get_config:
            mock_config = Mock()
            mock_config.redis_token_expiration = 3600
            mock_get_config.return_value = mock_config

            manager = RedisTokenManager(mock_redis)

        try:
            yield manager
        finally:
            await manager.close()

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


@pytest.fixture
def redis_url(monkeypatch: pytest.MonkeyPatch) -> str:
    """Return the Redis URL, with the test's socket records in their own keys.

    The Redis server is shared by the whole run, and by the CI steps that rerun
    the suite against it, so records another test left behind (they live for
    `redis_token_expiration`) would otherwise show up in this test's view of
    every token.

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        The Redis URL.
    """
    redis_url = config.get_config().redis_url
    if redis_url is None:
        pytest.skip("Redis URL not configured")
    monkeypatch.setattr(
        RedisTokenManager,
        "_token_socket_record_prefix",
        f"{RedisTokenManager._token_socket_record_prefix}{uuid.uuid4().hex}_",
    )
    return redis_url


def session_environ() -> dict[str, Any]:
    """Generate a handshake environ that a browser session validated.

    Returns:
        The handshake request information.
    """
    codec = SessionTokenManager("namespace", secrets=(b"s" * 32,))
    return {"asgi.scope": {"reflex.session": codec.create()}}


@pytest.fixture
async def event_namespace_factory(
    attached_mock_event_context: EventContext,
) -> AsyncGenerator[Callable[[], EventNamespace], None]:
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

    # Awaited on the test's loop rather than run in a fresh one with
    # asyncio.run: the redis client is bound to this loop, so a fresh loop's
    # deletes fail and the records outlive the test.
    for obj in created_objs:
        await obj._token_manager.disconnect_all()
        await obj._token_manager.close()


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
@pytest.mark.parametrize("missed_deletion", [False, True])
async def test_redis_token_manager_lost_and_found(
    event_namespace_factory: Callable[[], EventNamespace],
    missed_deletion: bool,
):
    """Updates emitted for lost and found tokens should be routed correctly via redis.

    Args:
        event_namespace_factory: Factory fixture for EventNamespace instances.
        missed_deletion: Whether the second instance misses the deletion of the
            first one's socket record and keeps routing the token to it, as when
            its keyspace subscriber, which no connect waits for, subscribes only
            after the deletion.
    """
    event_namespace1 = event_namespace_factory()
    emit1_mock: Mock = event_namespace1.emit  # pyright: ignore[reportAssignmentType]
    event_namespace2 = event_namespace_factory()
    emit2_mock: Mock = event_namespace2.emit  # pyright: ignore[reportAssignmentType]
    manager2 = event_namespace2._token_manager
    assert isinstance(manager2, RedisTokenManager)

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

    if missed_deletion:
        assert manager2._socket_record_task is not None
        manager2._socket_record_task.cancel()
    if task := event_namespace1.on_disconnect(sid="sid1"):
        await task
    await event_namespace2.emit_update(StateUpdate(), token="token1")
    # Update should be dropped on the floor.
    await asyncio.sleep(2)
    emit1_mock.assert_not_called()
    emit2_mock.assert_not_called()
    if missed_deletion:
        assert manager2.token_to_socket["token1"] == SocketRecord(
            instance_id=event_namespace1._token_manager.instance_id, sid="sid1"
        )

    # A new connection gets a new sid. Under the sid of the first instance's
    # socket, which the second instance may still cache, the connect would be
    # taken for a reconnect of that socket and the token left unlinked.
    await event_namespace2.on_connect(
        sid="sid3", environ=session_environ(), auth={"token": "token1"}
    )
    await event_namespace2.emit_update(StateUpdate(), token="token1")
    await _wait_for_call_count_positive(emit2_mock)
    emit1_mock.assert_not_called()
    emit2_mock.assert_called_once()
    emit2_mock.reset_mock()

    if task := event_namespace2.on_disconnect(sid="sid3"):
        await task
    await event_namespace1.on_connect(
        sid="sid4", environ=session_environ(), auth={"token": "token1"}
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


class FakeSubscription:
    """A subscription whose messages a test sends."""

    def __init__(self, messages: asyncio.Queue[dict[str, Any]]):
        """Create the subscription.

        Args:
            messages: The queue the test puts the messages in.
        """
        self.messages = messages

    async def __aenter__(self) -> "FakeSubscription":
        """Enter the subscription.

        Returns:
            The subscription.
        """
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        """Leave the subscription.

        Args:
            exc_info: The exception raised in the block, if any.
        """

    async def psubscribe(self, *patterns: str) -> None:
        """Take the patterns, which the tests do not need.

        Args:
            patterns: The patterns.
        """

    async def listen(self):
        """Pass on the messages the test sends.

        Yields:
            The messages.
        """
        while True:
            yield await self.messages.get()


async def test_redis_token_manager_enumerates_the_tokens_of_a_cluster():
    """A cluster's tokens are scanned on every primary, through the cluster client."""
    from redis.asyncio import RedisCluster

    redis = Mock(spec=RedisCluster)
    redis.get_connection_kwargs = Mock(return_value={})
    manager = RedisTokenManager(redis)
    keys = [manager._get_redis_key(token).encode() for token in ("a", "b")]

    async def scan_iter(match: str):  # noqa: RUF029
        assert match == manager._get_redis_key("*")
        for key in keys:
            yield key

    redis.scan_iter = scan_iter

    assert [token async for token in manager.enumerate_tokens()] == ["a", "b"]
    redis.scan.assert_not_called()


async def test_redis_token_manager_emits_lost_and_found_through_a_cluster():
    """A cluster client sends the delta as a PUBLISH command, which every redis-py version has."""
    from redis.asyncio import RedisCluster

    redis = Mock(spec=RedisCluster)
    redis.execute_command = AsyncMock(return_value=1)
    manager = RedisTokenManager(redis)
    manager.token_to_socket["token"] = SocketRecord(instance_id="other", sid="sid")
    update = StateUpdate(delta={"state": {"value": 1}})

    assert await manager.emit_lost_and_found("token", update)

    redis.execute_command.assert_awaited_once()
    command, channel, payload = redis.execute_command.await_args.args
    assert (command, channel) == (
        "PUBLISH",
        f"channel:{manager._get_lost_and_found_key('other')}",
    )
    assert pickle.loads(payload) == LostAndFoundRecord(token="token", update=update)


async def test_redis_token_manager_resync_socket_records():
    """A new subscription restores this instance's lost records and drops cached ones.

    A failover can lose the latest writes, and the notifications sent while
    the subscription was lapsed are lost. A record another instance stored
    meanwhile is adopted, and one that survived is kept as it is.
    """
    redis = mock_redis()
    manager = RedisTokenManager(redis)
    own = SocketRecord(instance_id=manager.instance_id, sid="sid-own")
    kept = SocketRecord(instance_id=manager.instance_id, sid="sid-kept")
    claimed = SocketRecord(instance_id=manager.instance_id, sid="sid-claimed")
    newer = SocketRecord(instance_id="other", sid="sid-newer")
    foreign = SocketRecord(instance_id="other", sid="sid-foreign")
    for token, record in {
        "own": own,
        "kept": kept,
        "claimed": claimed,
        "foreign": foreign,
    }.items():
        manager.token_to_socket[token] = record
        manager.sid_to_token[record.sid] = token
    await redis.set(manager._get_redis_key("kept"), pickle.dumps(kept))
    await redis.set(manager._get_redis_key("claimed"), pickle.dumps(newer))

    await manager._resync_socket_records()

    keys = redis._internals["keys"]  # pyright: ignore[reportAttributeAccessIssue]
    assert {key: pickle.loads(value) for key, value in keys.items()} == {
        manager._get_redis_key("own").encode(): own,
        manager._get_redis_key("kept").encode(): kept,
        manager._get_redis_key("claimed").encode(): newer,
    }
    assert redis._internals["expire_times"].keys() == {  # pyright: ignore[reportAttributeAccessIssue]
        manager._get_redis_key("own").encode()
    }
    assert manager.token_to_socket == {"own": own, "kept": kept, "claimed": newer}
    assert manager.token_to_socket["kept"] is kept
    assert manager.sid_to_token == {
        "sid-own": "own",
        "sid-kept": "kept",
        "sid-newer": "claimed",
    }


@pytest.mark.parametrize(
    "reply_lost",
    [
        pytest.param(False, id="stored"),
        # The pipeline's retry finds the record its first attempt stored.
        pytest.param(True, id="reply_lost"),
    ],
)
async def test_redis_token_manager_resync_keeps_disconnected_tokens_gone(
    monkeypatch: pytest.MonkeyPatch, reply_lost: bool
):
    """A token disconnected while its record is stored again does not come back.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        reply_lost: Whether the restore's reply says the record was already there.
    """
    redis = mock_redis()
    manager = RedisTokenManager(redis)
    record = SocketRecord(instance_id=manager.instance_id, sid="sid-own")
    manager.token_to_socket["own"] = record
    manager.sid_to_token["sid-own"] = "own"
    pipeline = redis.pipeline

    def pipeline_disconnecting_first(transaction: bool = True) -> Any:
        restore = pipeline(transaction)
        execute = restore.execute

        async def disconnect_then_execute() -> list[Any]:
            await manager.disconnect_token("own", "sid-own")
            replies = await execute()
            return [False] * len(replies) if reply_lost else replies

        monkeypatch.setattr(restore, "execute", disconnect_then_execute)
        return restore

    monkeypatch.setattr(redis, "pipeline", pipeline_disconnecting_first)

    await manager._resync_socket_records()

    assert redis._internals["keys"] == {}  # pyright: ignore[reportAttributeAccessIssue]
    assert manager.token_to_socket == {}


async def test_redis_token_manager_lost_and_found_lapse(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """Connects wait for the lost and found subscription again while it lapses.

    The wait is bounded from the lapse on, not from the first subscription,
    whose wait is long over by then.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
    """
    messages: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    monkeypatch.setattr(
        redis_pubsub, "pubsub", lambda redis: FakeSubscription(messages)
    )
    manager = RedisTokenManager(Mock(aclose=AsyncMock()))
    try:
        manager.ensure_lost_and_found_task(AsyncMock())
        messages.put_nowait({"type": "psubscribe"})
        await asyncio.wait_for(manager._lost_and_found_subscribed.wait(), timeout=1)
        # The first subscription's wait ended long ago.
        manager._lost_and_found_wait_deadline = 0.0

        messages.put_nowait({"type": "punsubscribe"})
        async with asyncio.timeout(1):
            while manager._lost_and_found_subscribed.is_set():  # noqa: ASYNC110
                await asyncio.sleep(0)
        connect = asyncio.create_task(
            manager.ensure_lost_and_found_subscribed(AsyncMock())
        )
        for _ in range(10):
            await asyncio.sleep(0)
        assert not connect.done()

        messages.put_nowait({"type": "psubscribe"})
        await asyncio.wait_for(connect, timeout=1)

        assert manager._lost_and_found_task is not None
        assert not manager._lost_and_found_task.done()
        assert [
            record.getMessage()
            for record in caplog.records
            if record.name == "reflex.utils.token_manager"
        ] == []
    finally:
        await manager.close()


async def test_redis_token_manager_resyncs_after_a_lapse_only(
    monkeypatch: pytest.MonkeyPatch,
):
    """Socket records are stored again when the subscription comes back, not at first."""
    messages: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    monkeypatch.setattr(
        redis_pubsub,
        "pubsub",
        lambda redis, keyspace_events: FakeSubscription(messages),
    )
    manager = RedisTokenManager(
        Mock(aclose=AsyncMock(), get_connection_kwargs=Mock(return_value={"db": 0}))
    )
    resync = AsyncMock()
    monkeypatch.setattr(manager, "_resync_socket_records", resync)
    try:
        manager._ensure_socket_record_task()
        messages.put_nowait({"type": "psubscribe"})
        async with asyncio.timeout(1):
            while not manager._socket_records_subscribed_before:  # noqa: ASYNC110
                await asyncio.sleep(0)
        resync.assert_not_awaited()

        messages.put_nowait({"type": "punsubscribe"})
        messages.put_nowait({"type": "psubscribe"})
        async with asyncio.timeout(1):
            while not resync.await_count:  # noqa: ASYNC110
                await asyncio.sleep(0)
        resync.assert_awaited_once_with()
    finally:
        await manager.close()


async def test_redis_token_manager_resync_failure_restarts_the_subscription(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """A resync that fails ends the subscription, and its task subscribes again.

    The next subscription resyncs again, so records the failover lost are not
    left missing.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
    """
    messages: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    subscriptions: list[FakeSubscription] = []

    def subscribe(redis: Any, keyspace_events: str) -> FakeSubscription:
        subscriptions.append(FakeSubscription(messages))
        return subscriptions[-1]

    monkeypatch.setattr(redis_pubsub, "pubsub", subscribe)
    redis = mock_redis()
    manager = RedisTokenManager(redis)
    record = SocketRecord(instance_id=manager.instance_id, sid="sid-own")
    manager.token_to_socket["own"] = record
    manager.sid_to_token["sid-own"] = "own"
    manager._socket_records_subscribed_before = True
    pipeline = redis.pipeline
    errors = [RedisConnectionError("Connection refused")]

    def pipeline_failing_once(transaction: bool = True) -> Any:
        if errors:
            return Mock(execute=AsyncMock(side_effect=errors.pop()))
        return pipeline(transaction)

    monkeypatch.setattr(redis, "pipeline", pipeline_failing_once)
    keys = redis._internals["keys"]  # pyright: ignore[reportAttributeAccessIssue]

    async def restored() -> None:
        while not keys:  # noqa: ASYNC110
            await asyncio.sleep(0.01)

    # The first subscription's resync fails, the one its task starts next succeeds.
    messages.put_nowait({"type": "psubscribe"})
    messages.put_nowait({"type": "psubscribe"})
    try:
        manager._ensure_socket_record_task()
        await asyncio.wait_for(restored(), timeout=5)

        assert {key: pickle.loads(value) for key, value in keys.items()} == {
            manager._get_redis_key("own").encode(): record
        }
        assert len(subscriptions) == 2
        assert manager._socket_record_task is not None
        assert not manager._socket_record_task.done()
        assert [
            record.getMessage()
            for record in caplog.records
            if record.name.startswith("reflex.utils.")
        ] == [
            "_subscribe_socket_record_updates: task error suppressed: Connection refused"
        ]
    finally:
        await manager.close()


async def test_late_disconnect_preserves_token_watcher():
    """A stale session cannot end the current session's token watch."""
    manager = LocalTokenManager()
    await manager.link_token_to_sid("token", "current")
    disconnected = manager.when_token_disconnects("token")
    await manager.disconnect_token("token", "old")
    assert not disconnected.is_set()
    await manager.disconnect_token("token", "current")
    assert disconnected.is_set()


async def test_reconnect_starts_a_new_disconnect_watch():
    """Reusing a token after disconnect leaves its previous watchers signalled."""
    manager = LocalTokenManager()
    await manager.link_token_to_sid("token", "old")
    old_session = manager.when_session_disconnects("old")
    old_token = manager.when_token_disconnects("token")
    await manager.disconnect_token("token", "old")
    await manager.link_token_to_sid("token", "new")

    assert old_session.is_set()
    assert old_token.is_set()
    current = manager.when_token_disconnects("token")
    assert not current.is_set()
    await manager.disconnect_token("token", "new")
    assert current.is_set()
