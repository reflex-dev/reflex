"""Tests for reflex.utils._redis_retry."""

import inspect
from unittest import mock

import pytest
import redis.asyncio.retry
import redis.retry
from redis.backoff import ConstantBackoff
from redis.exceptions import (
    AuthenticationError,
    AuthorizationError,
    BusyLoadingError,
    ConnectionError,
    ReadOnlyError,
    TimeoutError,
)

from reflex.utils._redis_retry import FailFastRetry, FailFastRetrySync

_SUPPORTED = (ConnectionError, TimeoutError, ReadOnlyError)
_RETRIED = [ConnectionError, BusyLoadingError, TimeoutError, ReadOnlyError]
_NOT_RETRIED = [AuthenticationError, AuthorizationError]


@pytest.mark.parametrize("error_class", _NOT_RETRIED)
async def test_fail_fast_retry_raises_auth_errors_at_once(
    monkeypatch: pytest.MonkeyPatch, error_class: type[Exception]
):
    """Both retries run an auth error's operation and failure handler once, then raise it."""
    sleep = mock.AsyncMock()
    monkeypatch.setattr(redis.asyncio.retry, "sleep", sleep)
    sync_sleep = mock.Mock()
    monkeypatch.setattr(redis.retry, "sleep", sync_sleep)
    error = error_class("denied")
    command, fail = mock.AsyncMock(side_effect=error), mock.AsyncMock()
    sync_command, sync_fail = mock.Mock(side_effect=error), mock.Mock()

    with pytest.raises(error_class) as excinfo:
        await FailFastRetry(ConstantBackoff(1), 8, _SUPPORTED).call_with_retry(
            command, fail
        )
    assert excinfo.value is error
    with pytest.raises(error_class) as excinfo:
        FailFastRetrySync(ConstantBackoff(1), 8, _SUPPORTED).call_with_retry(
            sync_command, sync_fail
        )
    assert excinfo.value is error

    assert command.await_count == 1
    assert fail.await_args_list == [mock.call(error)]
    assert sleep.await_count == 0
    assert sync_command.call_count == 1
    assert sync_fail.call_args_list == [mock.call(error)]
    assert sync_sleep.call_count == 0


def _accepts_failure_count(retry_class: type) -> bool:
    """Whether a redis-py Retry's call_with_retry takes with_failure_count.

    Args:
        retry_class: The redis-py Retry class to inspect.

    Returns:
        True when the installed redis-py passes the failure count through.
    """
    return (
        "with_failure_count"
        in inspect.signature(retry_class.call_with_retry).parameters  # ty:ignore[missing-attribute]
    )


@pytest.mark.parametrize("error_class", _RETRIED)
async def test_fail_fast_retry_retries_transient_errors(
    monkeypatch: pytest.MonkeyPatch, error_class: type[Exception]
):
    """Both retries still retry transient errors with the backoff."""
    sleep = mock.AsyncMock()
    monkeypatch.setattr(redis.asyncio.retry, "sleep", sleep)
    sync_sleep = mock.Mock()
    monkeypatch.setattr(redis.retry, "sleep", sync_sleep)
    error = error_class("transient")
    command = mock.AsyncMock(side_effect=[error, error, "OK"])
    fail = mock.AsyncMock()
    sync_command = mock.Mock(side_effect=[error, error, "OK"])
    sync_fail = mock.Mock()

    assert (
        await FailFastRetry(ConstantBackoff(1), 8, _SUPPORTED).call_with_retry(
            command, fail
        )
        == "OK"
    )
    assert (
        FailFastRetrySync(ConstantBackoff(1), 8, _SUPPORTED).call_with_retry(
            sync_command, sync_fail
        )
        == "OK"
    )

    assert command.await_count == 3
    assert fail.await_args_list == [mock.call(error), mock.call(error)]
    assert sleep.await_args_list == [mock.call(1), mock.call(1)]
    assert sync_command.call_count == 3
    assert sync_fail.call_args_list == [mock.call(error), mock.call(error)]
    assert sync_sleep.call_args_list == [mock.call(1), mock.call(1)]


@pytest.mark.parametrize(
    ("retry_class", "is_async"),
    [(FailFastRetry, True), (FailFastRetrySync, False)],
)
async def test_fail_fast_retry_passes_failure_count(
    monkeypatch: pytest.MonkeyPatch, retry_class: type, is_async: bool
):
    """Each retry passes the failure count through where redis-py supports it."""
    if not _accepts_failure_count(retry_class.__mro__[1]):
        pytest.skip("this redis-py version has no with_failure_count")
    monkeypatch.setattr(redis.asyncio.retry, "sleep", mock.AsyncMock())
    monkeypatch.setattr(redis.retry, "sleep", mock.Mock())
    error = ConnectionError("transient")
    mock_class = mock.AsyncMock if is_async else mock.Mock
    command = mock_class(side_effect=[error, error, "OK"])
    fail = mock_class()

    result = retry_class(ConstantBackoff(1), 8, _SUPPORTED).call_with_retry(
        command, fail, with_failure_count=True
    )
    if is_async:
        result = await result

    assert result == "OK"
    assert fail.call_args_list == [mock.call(error, 1), mock.call(error, 2)]
