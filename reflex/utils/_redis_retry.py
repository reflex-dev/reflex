"""Retry policies for Reflex's redis clients that raise auth errors at once."""

from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from redis.asyncio.retry import Retry
from redis.exceptions import AuthenticationError, AuthorizationError
from redis.retry import Retry as RetrySync

T = TypeVar("T")

# ConnectionError subclasses no retry can fix: a wrong password, a missing
# AUTH or a failed OCSP certificate check.
_NOT_RETRIED = (AuthenticationError, AuthorizationError)


class FailFastRetry(Retry):
    """An async Retry that raises authentication and authorization errors at once.

    redis-py retries every subclass of a supported error, and these subclass
    ConnectionError. Raising from the failure handler, which runs before the
    backoff, works on every supported redis-py version.
    """

    async def call_with_retry(
        self,
        do: Callable[[], Awaitable[T]],
        fail: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> T:
        """Call do, retrying supported errors other than auth errors.

        Args:
            do: The operation to call.
            fail: The failure handler, called with each error before a retry.
            *args: Further positional arguments of Retry.call_with_retry.
            **kwargs: Further keyword arguments of Retry.call_with_retry.

        Returns:
            The result of do.
        """

        async def fail_fast(error: Exception, *fail_args: Any) -> None:
            await fail(error, *fail_args)
            if isinstance(error, _NOT_RETRIED):
                raise error

        return await super().call_with_retry(do, fail_fast, *args, **kwargs)


class FailFastRetrySync(RetrySync):
    """A sync Retry that raises authentication and authorization errors at once."""

    def call_with_retry(
        self,
        do: Callable[[], T],
        fail: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> T:
        """Call do, retrying supported errors other than auth errors.

        Args:
            do: The operation to call.
            fail: The failure handler, called with each error before a retry.
            *args: Further positional arguments of Retry.call_with_retry.
            **kwargs: Further keyword arguments of Retry.call_with_retry.

        Returns:
            The result of do.
        """

        def fail_fast(error: Exception, *fail_args: Any) -> None:
            fail(error, *fail_args)
            if isinstance(error, _NOT_RETRIED):
                raise error

        return super().call_with_retry(do, fail_fast, *args, **kwargs)
