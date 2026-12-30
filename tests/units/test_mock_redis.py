"""Unit tests for the mock redis client."""

import asyncio
import time
from typing import Any

from tests.units.mock_redis import mock_redis


async def test_pubsub_listen_yields_pmessage_for_pattern_without_handler():
    """A pattern subscribed without a handler yields a redis-py shaped pmessage."""
    redis = mock_redis()
    async with redis.pubsub() as pubsub:
        await pubsub.psubscribe("__keyspace@1__:foo*")
        messages = pubsub.listen()
        confirmation = await anext(messages)
        assert confirmation["type"] == "psubscribe"

        await redis.set("foo1", b"bar")
        message = await asyncio.wait_for(anext(messages), timeout=1)

    assert message == {
        "type": "pmessage",
        "pattern": b"__keyspace@1__:foo*",
        "channel": b"__keyspace@1__:foo1",
        "data": b"set",
    }
    # The internal event log keeps its raw entries.
    assert redis._internals["event_log"][-1] == {  # pyright: ignore[reportAttributeAccessIssue]
        "channel": b"__keyspace@1__:foo1",
        "data": b"set",
    }


async def test_publish_reaches_the_pubsubs_subscribed_to_the_channel():
    """A published message is delivered to, and counted for, each open matching pubsub."""
    redis = mock_redis()
    async with redis.pubsub() as first, redis.pubsub() as second:
        listeners = []
        for pubsub in (first, second):
            await pubsub.psubscribe("channel:foo")
            listeners.append(pubsub.listen())
            assert (await anext(listeners[-1]))["type"] == "psubscribe"
        assert await redis.publish("channel:bar", b"other") == 0
        assert await redis.publish("channel:foo", b"hello") == 2
        for messages in listeners:
            assert await asyncio.wait_for(anext(messages), timeout=1) == {
                "type": "pmessage",
                "pattern": b"channel:foo",
                "channel": b"channel:foo",
                "data": b"hello",
            }
    assert await redis.publish("channel:foo", b"late") == 0


async def test_exists_counts_the_stored_keys():
    """Exists counts the given keys that are stored and have not expired."""
    redis: Any = mock_redis()
    await redis.set("a", b"1")
    await redis.set("b", b"1")
    await redis.set("gone", b"1", px=1)
    # Not by sleeping: the monotonic clock advances in steps of 16 ms on Windows.
    redis._internals["expire_times"][b"gone"] = time.monotonic()
    assert await redis.exists("a", "b", "gone", "never") == 2
    assert await redis.exists("gone") == 0
