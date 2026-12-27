"""Helpers for testing event namespace token managers."""

import contextlib
from collections.abc import AsyncGenerator

from reflex.utils.token_manager import TokenManager


@contextlib.asynccontextmanager
async def managed_tokens(manager: TokenManager) -> AsyncGenerator[None, None]:
    """Remove shared tokens and stop Redis subscriptions on the test's loop.

    Args:
        manager: The original manager, even if the test replaces it.

    Yields:
        Control to the namespace test.
    """
    async with contextlib.AsyncExitStack() as stack:
        stack.push_async_callback(manager.close)
        stack.push_async_callback(manager.disconnect_all)
        yield
