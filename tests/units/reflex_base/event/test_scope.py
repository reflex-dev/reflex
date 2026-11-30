"""Tests for the per-event ambient-context scope hook."""

import contextlib
import weakref
from typing import TYPE_CHECKING, cast

import pytest
from reflex_base.event import scope

if TYPE_CHECKING:
    from reflex.state import BaseState

# The scope hook never touches the root state when providers ignore it, so a
# dummy stands in for a real BaseState in these tests.
_ROOT = cast("BaseState", object())


@pytest.fixture(autouse=True)
def clean_providers():
    """Isolate the global provider registry per test.

    Yields:
        None
    """
    saved = list(scope._providers)
    scope._providers.clear()
    yield
    scope._providers[:] = saved


def test_no_providers_is_nullcontext():
    assert isinstance(scope.event_scope(_ROOT), contextlib.nullcontext)
    assert not scope.has_event_scope_providers()


@pytest.mark.asyncio
async def test_provider_scope_entered_and_exited():
    events: list[str] = []

    @contextlib.contextmanager
    def cm():
        """Record entering and exiting the scope.

        Yields:
            None.
        """
        events.append("enter")
        try:
            yield
        finally:
            events.append("exit")

    async def provider(_root):  # noqa: RUF029 (async required by provider protocol)
        """Provide the recording context.

        Args:
            _root: The root state of the event.

        Returns:
            The recording context.
        """
        return cm()

    scope.register_event_scope_provider(provider)
    async with scope.event_scope(_ROOT):
        events.append("body")

    assert events == ["enter", "body", "exit"]


@pytest.mark.asyncio
async def test_earlier_scope_cleaned_up_when_later_provider_raises():
    exited: list[str] = []

    @contextlib.contextmanager
    def tracking_cm():
        """Record exiting the scope.

        Yields:
            None.
        """
        try:
            yield
        finally:
            exited.append("first")

    async def first(_root):  # noqa: RUF029 (async required by provider protocol)
        """Provide the tracking context.

        Args:
            _root: The root state of the event.

        Returns:
            The tracking context.
        """
        return tracking_cm()

    async def second(_root):  # noqa: RUF029 (async required by provider protocol)
        """Fail before providing a context.

        Args:
            _root: The root state of the event.

        Raises:
            RuntimeError: Always.
        """
        msg = "boom"
        raise RuntimeError(msg)

    scope.register_event_scope_provider(first)
    scope.register_event_scope_provider(second)

    with pytest.raises(RuntimeError, match="boom"):
        async with scope.event_scope(_ROOT):
            pass

    # The first provider's context must be exited even though the second raised.
    assert exited == ["first"]


@pytest.mark.asyncio
async def test_body_exception_is_forwarded_to_providers():
    seen: list[BaseException | None] = []

    @contextlib.contextmanager
    def observing_cm():
        """Record the exception raised inside the scope.

        Yields:
            None.
        """
        try:
            yield
        except BaseException as exc:
            seen.append(exc)
            raise

    async def provider(_root):  # noqa: RUF029 (async required by provider protocol)
        """Provide the observing context.

        Args:
            _root: The root state of the event.

        Returns:
            The observing context.
        """
        return observing_cm()

    scope.register_event_scope_provider(provider)

    with pytest.raises(RuntimeError, match="handler failed"):
        async with scope.event_scope(_ROOT):
            msg = "handler failed"
            raise RuntimeError(msg)

    assert [str(exc) for exc in seen] == ["handler failed"]


@pytest.mark.asyncio
async def test_provider_can_suppress_a_body_exception():
    async def provider(_root):  # noqa: RUF029 (async required by provider protocol)
        """Provide a context suppressing RuntimeError.

        Args:
            _root: The root state of the event.

        Returns:
            The suppressing context.
        """
        return contextlib.suppress(RuntimeError)

    scope.register_event_scope_provider(provider)

    async with scope.event_scope(_ROOT):
        msg = "swallowed"
        raise RuntimeError(msg)


@pytest.mark.asyncio
async def test_entered_scope_releases_the_root_state():
    """A background task's scope must not pin the tree its proxy replaces."""

    class Root:
        pass

    async def provider(_root):  # noqa: RUF029 (async required by provider protocol)
        """Provide a context that does nothing.

        Args:
            _root: The root state of the event.

        Returns:
            The empty context.
        """
        return contextlib.nullcontext()

    scope.register_event_scope_provider(provider)
    root = Root()
    root_ref = weakref.ref(root)
    event_scope = scope.event_scope(cast("BaseState", root))
    del root

    async with event_scope:
        assert root_ref() is None


class _DeltaState:
    """A stand-in state whose delta records the provider scope it resolved in."""

    def __init__(self, name: str, scopes: list[str], fail: bool = False):
        """Name the state and share the record of entered scopes.

        Args:
            name: The state's name in the delta.
            scopes: The scopes entered so far, appended to by the provider.
            fail: Whether resolving the delta raises.
        """
        self.name = name
        self.scopes = scopes
        self.fail = fail

    async def _get_resolved_delta(self) -> dict[str, dict[str, object]]:
        """The delta, naming the scope it was resolved in.

        Returns:
            The state's delta.

        Raises:
            ValueError: If the state was built to fail.
        """
        if self.fail:
            msg = "resolution failed"
            raise ValueError(msg)
        return {self.name: {"scope": self.scopes[-1]}}


def _register_scope_provider(scopes: list[str], suppress: bool = False) -> None:
    """Register a provider recording its scope and optionally suppressing errors.

    Args:
        scopes: Appended "inside" while the scope is entered.
        suppress: Whether the scope swallows an exception.
    """

    @contextlib.contextmanager
    def cm():
        """Mark the scope as entered.

        Yields:
            None.
        """
        scopes.append("inside")
        if suppress:
            with contextlib.suppress(ValueError):
                yield
        else:
            yield

    async def provider(_root):  # noqa: RUF029 (async required by provider protocol)
        """Provide the recording context.

        Args:
            _root: The root state of the event.

        Returns:
            The recording context.
        """
        return cm()

    scope.register_event_scope_provider(provider)


@pytest.mark.asyncio
async def test_resolve_delta_in_scope_resolves_the_root_inside_the_scope():
    scopes = ["outside"]
    _register_scope_provider(scopes)
    root = cast("BaseState", _DeltaState("root", scopes))

    assert await scope.resolve_delta_in_scope(root) == {"root": {"scope": "inside"}}


@pytest.mark.asyncio
async def test_resolve_delta_in_scope_resolves_a_given_state():
    scopes = ["outside"]
    _register_scope_provider(scopes)
    root = cast("BaseState", _DeltaState("root", scopes))
    state = cast("BaseState", _DeltaState("sub", scopes))

    assert await scope.resolve_delta_in_scope(root, state) == {
        "sub": {"scope": "inside"}
    }


@pytest.mark.asyncio
async def test_resolve_delta_in_scope_is_empty_when_the_scope_suppresses_the_error():
    scopes = ["outside"]
    _register_scope_provider(scopes, suppress=True)
    root = cast("BaseState", _DeltaState("root", scopes, fail=True))

    assert await scope.resolve_delta_in_scope(root) == {}
