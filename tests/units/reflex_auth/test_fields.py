"""Tests for the state-field helpers in ``reflex_auth._fields``."""

import threading
from typing import Any

from reflex_auth._fields import (
    get_backend_var_default,
    get_backend_var_names,
    namespace_annotations,
    set_backend_var_default,
)

import reflex as rx
from reflex.state import BaseState


def test_backend_names_do_not_evaluate_factories():
    """Finding backend vars never calls a default factory."""
    calls = []

    def factory():
        calls.append(True)
        return {}

    class FactoryState(rx.State):
        _cache: rx.Field[dict] = rx.field(default_factory=factory)
        visible: str = ""

    calls.clear()
    assert get_backend_var_names(FactoryState, own_only=True) == {"_cache"}
    assert calls == []


def test_backend_names_exclude_framework_fields_and_respect_ownership():
    """Framework bookkeeping is never listed; ``own_only`` drops inherited vars."""

    class ParentState(rx.State):
        _parent_secret: str = ""

    class ChildState(ParentState):
        _child_secret: str = ""
        shown: int = 0

    framework = get_backend_var_names(rx.State)
    assert get_backend_var_names(BaseState) == set()
    assert get_backend_var_names(ParentState) == framework | {"_parent_secret"}
    assert get_backend_var_names(ChildState) == framework | {
        "_parent_secret",
        "_child_secret",
    }
    assert get_backend_var_names(ParentState, own_only=True) == {"_parent_secret"}
    assert get_backend_var_names(ChildState, own_only=True) == {"_child_secret"}


def test_read_backend_default_does_not_copy_factory_output():
    """A default that cannot be deep-copied can still be read."""

    class LockState(BaseState):
        _lock: Any = rx.field(default_factory=threading.Lock, is_var=False)

    lock = get_backend_var_default(LockState, "_lock")
    assert isinstance(lock, type(threading.Lock()))


def test_read_backend_default_returns_the_declared_static_default():
    """A static default is returned as declared, not as a copy."""

    class StaticState(rx.State):
        _name: str = "declared"

    assert get_backend_var_default(StaticState, "_name") == "declared"


def test_updated_mutable_default_is_isolated_between_instances():
    """A mutable default set later is copied per instance and on reset."""

    class MutableState(rx.State):
        _items: list[str] = []

    set_backend_var_default(MutableState, "_items", ["default"])
    first, second = MutableState(), MutableState()
    first._items.append("first-session")
    assert second._items == ["default"]
    first.reset()
    assert first._items == ["default"]
    first._items.append("after-reset")
    assert MutableState()._items == ["default"]
    assert get_backend_var_default(MutableState, "_items") == ["default"]


def test_updated_immutable_default_replaces_a_factory():
    """An immutable default is stored directly and drops the old factory."""

    class ImmutableState(rx.State):
        _scopes: rx.Field[str] = rx.field(default_factory=lambda: "openid")

    set_backend_var_default(ImmutableState, "_scopes", "openid email")
    field = ImmutableState.get_fields()["_scopes"]
    assert field.default == "openid email"
    assert field.default_factory is None
    assert ImmutableState()._scopes == "openid email"


def test_user_backend_vars_attribute_is_an_ordinary_var():
    """A user var named ``backend_vars`` does not confuse the helpers."""

    class NameCollisionState(rx.State):
        backend_vars: str = "user-value"
        _items: list[str] = []

    assert get_backend_var_names(NameCollisionState, own_only=True) == {"_items"}
    set_backend_var_default(NameCollisionState, "_items", ["default"])
    assert get_backend_var_default(NameCollisionState, "_items") == ["default"]
    assert NameCollisionState()._items == ["default"]


def test_namespace_annotations_reads_an_explicit_mapping():
    """Eagerly stored annotations are returned as a copy."""
    declared = {"name": str, "count": "int"}
    namespace = {"__annotations__": declared, "name": "x"}

    annotations = namespace_annotations(namespace)

    assert annotations == {"name": str, "count": "int"}
    assert annotations is not declared


def test_namespace_annotations_is_empty_without_annotations():
    """A class body that declares nothing has no annotations."""
    assert namespace_annotations({"value": 1}) == {}


def test_namespace_annotations_reads_a_class_body():
    """The annotations of a real class body reach a metaclass on every Python."""
    seen: dict[str, Any] = {}

    class Recorder(type):
        def __new__(mcs, name, bases, namespace):
            seen.update(namespace_annotations(namespace))
            return super().__new__(mcs, name, bases, namespace)

    class Declared(metaclass=Recorder):
        name: str
        count: int = 0

    assert seen == {"name": str, "count": int}
    assert Declared.count == 0
