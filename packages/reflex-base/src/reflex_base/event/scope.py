"""Per-event ambient context providers (e.g. i18n locale).

A provider yields a context manager entered around both handler execution and
delta resolution; it is called fresh at each phase, so state a handler changed
is re-read. Middleware can't do this (separate pre/post calls). No registered
providers means a ``nullcontext`` fast path.
"""

from __future__ import annotations

import contextlib
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from types import TracebackType

    from reflex.istate.delta import Delta
    from reflex.state import BaseState

# A provider takes the root state and returns (async) a synchronous context
# manager to enter for the current event phase.
EventScopeProvider = Callable[
    ["BaseState"], Awaitable[contextlib.AbstractContextManager[None]]
]

_providers: list[EventScopeProvider] = []


def register_event_scope_provider(provider: EventScopeProvider) -> None:
    """Register a per-event ambient-context provider.

    Args:
        provider: Async callable from root state to a context manager.
    """
    _providers.append(provider)


def has_event_scope_providers() -> bool:
    """Whether any event-scope providers are registered.

    Returns:
        True if at least one provider is registered.
    """
    return bool(_providers)


class _EventScope:
    """Async context manager entering every registered provider's scope."""

    __slots__ = ("_root_state", "_stack")

    def __init__(self, root_state: BaseState):
        """Remember the root state for the providers.

        Args:
            root_state: The root state each provider receives.
        """
        self._root_state = root_state
        self._stack = contextlib.ExitStack()

    async def __aenter__(self) -> None:
        """Enter the scope of every registered provider."""
        # Drop the reference so a background task's scope does not pin the tree
        # its proxy replaces on `async with self`.
        root_state = self._root_state
        del self._root_state
        # ``async with`` only calls ``__aexit__`` if ``__aenter__`` returns, so
        # a provider raising mid-loop would otherwise leak the contexts already
        # entered (e.g. an earlier provider's contextvar token).
        try:
            for provider in _providers:
                self._stack.enter_context(await provider(root_state))
        except BaseException:
            self._stack.close()
            raise

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None:
        """Exit the providers' scopes in reverse order.

        Args:
            exc_type: The type of the exception that ended the block, if any.
            exc_value: The exception that ended the block, if any.
            traceback: Its traceback, if any.

        Returns:
            Whether a provider suppressed the exception.
        """
        # Forwarded so a provider's context manager can observe (and suppress)
        # an exception raised by the handler or by delta resolution.
        return self._stack.__exit__(exc_type, exc_value, traceback)


def event_scope(
    root_state: BaseState,
) -> contextlib.AbstractAsyncContextManager[None]:
    """Ambient-context scope for processing an event.

    Args:
        root_state: The client's root state instance.

    Returns:
        A scope entering every provider, or a no-op when none are registered.
    """
    if not _providers:
        return contextlib.nullcontext()
    return _EventScope(root_state)


async def resolve_delta_in_scope(
    root_state: BaseState, state: BaseState | None = None
) -> Delta:
    """Resolve a delta in the event scope derived from the root state now.

    The scope is derived afresh, so state the handler changed that a provider
    reads (e.g. the i18n locale) applies to the computed vars resolved here.

    Args:
        root_state: The client's root state, which the providers read.
        state: The state whose delta to resolve; the root state by default.

    Returns:
        The delta, or an empty one if a provider suppressed a resolution error.
    """
    async with event_scope(root_state):
        return await (root_state if state is None else state)._get_resolved_delta()
    # A provider suppressed the resolution error: there is nothing to send.
    return {}
