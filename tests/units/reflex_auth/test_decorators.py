"""Unit tests for the ``reflex_auth`` wrappers (``field`` / ``var`` / ``event`` / ``page``).

These pin the contract that each wrapper records the resolved ``auth=`` value on the
wrapped object under ``AUTH_ATTR`` (``_auth``):

- ``auth=True`` is the secure default for every surface.
- ``auth=False`` opts a surface out (public).
- ``auth=<callable>`` stores the check verbatim (it runs only after auth succeeds).

For computed vars and event handlers the tag rides on the *underlying callable*
(``ComputedVar._fget`` / ``EventHandler.fn``), since the State metaclass rebuilds
the wrapper around it. A function therefore cannot back two surfaces with
different auth values; the wrappers reject that rather than fail open.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from reflex_auth import decorators as rxe_auth
from reflex_auth.decorators import event, field, page, var
from reflex_auth.enforcement import resolve_auth
from reflex_auth.types import AUTH_ATTR, EventAuthContext, VarAuthContext

import reflex as rx
from reflex.event import EventHandler


def is_admin(ctx: VarAuthContext) -> bool:
    """Sample field/var authz check: admins only."""
    return "admin" in (ctx.auth_user_state.userinfo.get("groups") or [])


def can_act(ctx: EventAuthContext) -> bool:
    """Sample event authz check: moderators only."""
    return "moderators" in (ctx.auth_user_state.userinfo.get("groups") or [])


@pytest.fixture
def getter() -> Callable[[Any], int]:
    """A fresh computed-var getter per test.

    Each test gets a distinct function object so tagging one test's getter never
    leaks into another (and so the conflict guard sees a clean callable).
    """

    def getter(self) -> int:
        return 42

    return getter


@pytest.fixture
def handler() -> Callable[[Any], None]:
    """A fresh handler-shaped function per test (see ``getter`` for why)."""

    def handler(self) -> None:
        """A plain handler-shaped function for wrapping with ``reflex_auth.event``."""

    return handler


@pytest.fixture
def render_fn() -> Callable[[], rx.Component]:
    """A minimal page render function to apply the ``page`` decorator to."""

    def index() -> rx.Component:
        return rx.text("hi")

    return index


def test_decorators_module_exports_the_four_wrappers():
    """The decorators module exposes ``field``/``var``/``event``/``page`` in ``__all__``."""
    assert set(rxe_auth.__all__) == {"field", "var", "event", "page"}
    assert rxe_auth.field is field
    assert rxe_auth.var is var
    assert rxe_auth.event is event
    assert rxe_auth.page is page


def test_auth_attr_is_underscore_auth():
    """The attribute name the wrappers write to is ``_auth``."""
    assert AUTH_ATTR == "_auth"


def test_field_default_requires_auth():
    """``reflex_auth.field`` with no ``auth=`` does not set ``_auth``; the sweep assigns the default."""
    f = field("x")
    assert not hasattr(f, AUTH_ATTR)


def test_field_auth_false_is_public():
    """``reflex_auth.field(auth=False)`` records ``False`` (public field)."""
    f = field("x", auth=False)
    assert getattr(f, AUTH_ATTR) is False


def test_field_auth_callable_is_stored_verbatim():
    """``reflex_auth.field(auth=check)`` stores the check callable unchanged."""
    f = field("x", auth=is_admin)
    assert getattr(f, AUTH_ATTR) is is_admin


def test_var_bare_usage_requires_auth(getter):
    """Bare ``var(getter)`` does not set ``_auth``; the sweep assigns the default."""
    v = var(getter)
    assert not hasattr(v, AUTH_ATTR)
    assert not hasattr(getter, AUTH_ATTR)


def test_var_tags_the_underlying_getter(getter):
    """``var`` records ``_auth`` on the getter, the tag the live state var reads.

    The State metaclass rebuilds the ComputedVar (dropping the direct tag) but
    keeps the getter as ``_fget``, so enforcement resolves auth off the getter.
    """
    v = var(auth=False)(getter)
    assert getattr(getter, AUTH_ATTR) is False
    assert getattr(v._fget, AUTH_ATTR) is False
    assert v._fget is getter


def test_var_called_usage_stores_auth_and_initial_value(getter):
    """``var(auth=check, initial_value=0)(getter)`` carries the check and placeholder."""
    decorator = var(auth=is_admin, initial_value=0)
    v = decorator(getter)
    assert getattr(v, AUTH_ATTR) is is_admin
    assert v._initial_value == 0


def test_var_auth_false_is_public(getter):
    """``var(auth=False)(getter)`` records ``False`` (public computed var)."""
    v = var(auth=False)(getter)
    assert getattr(v, AUTH_ATTR) is False


def test_var_same_getter_same_auth_is_allowed(getter):
    """Reusing one getter with the *same* auth is harmless and allowed."""
    a = var(auth=False)(getter)
    b = var(auth=False)(getter)
    assert getattr(a, AUTH_ATTR) is False
    assert getattr(b, AUTH_ATTR) is False


def test_var_conflicting_auth_on_shared_getter_raises(getter):
    """Reusing one getter with *different* auth fails loud, not open.

    Without this guard the second wrapper would clobber the getter's tag, and a
    var declared ``auth=True`` would be served as public (a silent downgrade).
    """
    var(auth=True)(getter)
    with pytest.raises(ValueError, match="different auth"):
        var(auth=False)(getter)


def test_var_same_callable_auth_reused_is_allowed(getter):
    """Reusing one getter with the *same* check object is allowed (identity match)."""
    a = var(auth=is_admin)(getter)
    b = var(auth=is_admin)(getter)
    assert getattr(a, AUTH_ATTR) is is_admin
    assert getattr(b, AUTH_ATTR) is is_admin


def test_var_conflict_guard_compares_by_identity_not_equality(getter):
    """Two distinct check objects raise even when they compare ``==`` equal.

    The guard must use identity: ``!=`` would invoke the check's ``__eq__`` and a
    check that reports itself equal to a different check would hide a real
    conflict (silently overwriting the first surface's auth).
    """

    class _AlwaysEqualCheck:
        __hash__ = object.__hash__

        def __call__(self, ctx: VarAuthContext) -> bool:
            return True

        def __eq__(self, other: object) -> bool:
            return True

    var(auth=_AlwaysEqualCheck())(getter)
    with pytest.raises(ValueError, match="different auth"):
        var(auth=_AlwaysEqualCheck())(getter)


def test_var_conflicting_auth_in_state_raises(getter):
    """The conflict surfaces while the class body runs (the second eager ``var``
    call) when a state shares one getter across two auth values.
    """
    with pytest.raises(ValueError, match="different auth"):

        class _SharedGetterState(rx.State):
            protected = var(auth=True)(getter)
            public = var(auth=False)(getter)


def test_event_bare_over_raw_fn_requires_auth(handler):
    """Bare ``event(fn)`` does not set ``_auth``; the sweep assigns the default."""
    h = event(handler)
    assert not hasattr(h, AUTH_ATTR)


def _handler_fn(h):
    """The function behind what ``event`` returned.

    ``rx.event`` returns the marked function on reflex < 0.10.2 and an
    ``EventHandler`` wrapping it from 0.10.2 on; ``reflex_auth.event`` returns whichever
    it got, so the State metaclass registers the handler either way.
    """
    return h.fn if isinstance(h, EventHandler) else h


def test_event_tags_the_underlying_fn(handler):
    """``event`` records ``_auth`` on the handler function (what enforcement reads)."""
    h = event(auth=False)(handler)
    assert getattr(handler, AUTH_ATTR) is False
    assert getattr(h, AUTH_ATTR) is False


def test_event_over_raw_fn_returns_what_rx_event_returns(handler):
    """``event(fn)`` returns ``rx.event``'s result, so the metaclass registers it."""
    h = event(handler)
    assert _handler_fn(h) is handler
    assert type(h) is type(rx.event(handler))


def test_event_in_state_registers_and_carries_auth():
    """In a State, ``reflex_auth.event`` handlers register and their ``.fn`` keeps ``_auth``."""

    class _GuardedState(rx.State):
        v: str = ""

        @event
        def protected(self):
            self.v = "x"

        @event(auth=False)
        def public(self):
            self.v = "p"

    assert "protected" in _GuardedState.event_handlers
    assert not hasattr(_GuardedState.event_handlers["protected"].fn, AUTH_ATTR)
    assert getattr(_GuardedState.event_handlers["public"].fn, AUTH_ATTR) is False


def test_event_called_auth_false_over_raw_fn_is_public(handler):
    """``event(auth=False)(fn)`` tags the function ``_auth=False`` (public handler)."""
    h = event(auth=False)(handler)
    assert getattr(h, AUTH_ATTR) is False


def test_event_called_auth_callable_over_raw_fn_stored_verbatim(handler):
    """``event(auth=check)(fn)`` stores the event check callable unchanged."""
    h = event(auth=can_act)(handler)
    assert getattr(h, AUTH_ATTR) is can_act


def test_event_conflicting_auth_on_shared_fn_raises(handler):
    """Reusing one handler function with *different* auth fails loud, not open."""
    event(auth=True)(handler)
    with pytest.raises(ValueError, match="different auth"):
        event(auth=False)(handler)


def test_event_conflicting_auth_on_fn_none_handler_raises():
    """A handler with no ``fn`` still rejects a conflicting re-tag.

    With ``fn is None`` the function-level guard has nothing to tag, so the tag
    rides the handler object itself — and re-wrapping it with different auth must
    still fail loud rather than silently downgrade.
    """
    eh = EventHandler(fn=None)
    event(auth=True)(eh)
    with pytest.raises(ValueError, match="different auth"):
        event(auth=False)(eh)


def test_event_over_existing_event_handler_requires_auth(handler):
    """Wrapping an existing EventHandler with no ``auth=`` leaves ``_auth`` absent; sweep assigns default."""
    eh = EventHandler(fn=handler)
    h = event(eh)
    assert isinstance(h, EventHandler)
    assert not hasattr(h, AUTH_ATTR)


def test_event_over_existing_event_handler_preserves_inner_fn(handler):
    """Wrapping an EventHandler preserves the original handler's ``fn``."""
    eh = EventHandler(fn=handler)
    h = event(eh)
    assert h.fn is handler


def test_event_over_existing_event_handler_auth_false(handler):
    """``event(auth=False)`` over an existing EventHandler records ``False``."""
    eh = EventHandler(fn=handler)
    h = event(auth=False)(eh)
    assert getattr(h, AUTH_ATTR) is False


def test_event_over_rx_event_marked_fn_carries_auth(handler: Callable[[Any], None]):
    """``event`` over an ``rx.event``-marked function with no ``auth=`` leaves ``_auth`` absent.

    ``rx.event`` returns the (marked) function; wrapping it with bare ``reflex_auth.event``
    does not tag it — the sweep assigns the default at compile time.
    """
    converted = rx.event(handler)
    h = event(converted)
    assert not hasattr(h, AUTH_ATTR)
    assert h is converted


def test_event_on_state_method_tags_fn_and_returned_handler():
    """``event(auth=...)`` on a state method tags the function and what it returns.

    Declared in a State body, where ``rx.event`` returns the ``EventHandler``
    on reflex >= 0.10.2 (a function outside a State stays a plain function), so
    this covers the handler ``reflex_auth.event`` gets back, bare and stacked.
    """
    returned: list[Any] = []

    def capture(h: Any) -> Any:
        returned.append(h)
        return h

    class _TaggedState(rx.State):
        @capture
        @event(auth=False)
        def plain(self):
            pass

        @capture
        @event(auth=False)
        @rx.event
        def stacked(self):
            pass

    assert len(returned) == 2
    for h in returned:
        assert getattr(h, AUTH_ATTR) is False
        assert getattr(_handler_fn(h), AUTH_ATTR) is False
    for name in ("plain", "stacked"):
        assert resolve_auth(_TaggedState.event_handlers[name]) is False


def test_page_default_follows_configured_default_and_returns_decorator(render_fn):
    """``page()`` defaults to ``auth=None`` (follow the configured default)."""
    decorator = page("/dashboard")
    assert callable(decorator)
    assert getattr(decorator(render_fn), AUTH_ATTR) is None


def test_page_auth_false_returns_decorator(render_fn):
    """``page(auth=False)`` returns a decorator that tags the page ``_auth=False``."""
    decorator = page("/public", auth=False)
    assert callable(decorator)
    assert getattr(decorator(render_fn), AUTH_ATTR) is False


def test_page_decorator_returns_a_callable_page(render_fn):
    """Applying the page decorator yields a callable page tagged with its auth."""
    decorated = page("/dashboard")(render_fn)
    assert callable(decorated)
    # No explicit auth -> tagged ``None`` (follows the configured default).
    assert getattr(decorated, AUTH_ATTR) is None


@pytest.mark.parametrize("auth_value", [True, False])
def test_page_accepts_bool_auth(auth_value: bool, render_fn):
    """``page`` accepts bool ``auth`` (True or False) and tags the page with it."""
    decorator = page("/p", auth=auth_value)
    assert callable(decorator)
    assert getattr(decorator(render_fn), AUTH_ATTR) is auth_value
