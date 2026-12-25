"""Integration tests for dependency tracking with computed vars."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

import pytest
from reflex_base.constants.state import FIELD_MARKER

import reflex as rx
from reflex.state import BaseState, State


class IntegrationTestState(State):
    """State for integration testing with dependency tracker."""

    count: int = 0
    name: str = "test"
    items: list[str] = []

    @rx.var
    def computed_count(self) -> int:
        """A computed var that depends on count.

        Returns:
            The double of the count.
        """
        return self.count * 2

    @rx.var
    def computed_name_length(self) -> int:
        """A computed var that depends on name.

        Returns:
            The length of the name.
        """
        return len(self.name)

    @rx.var
    def complex_computed(self) -> str:
        """A computed var with complex dependencies.

        Returns:
            A string combining name, count, and items length.
        """
        return f"{self.name}_{self.count}_{len(self.items)}"

    def helper_method(self) -> int:
        """A helper method that accesses state.

        Returns:
            The sum of count and the length of name.
        """
        return self.count + len(self.name)


class OtherIntegrationState(State):
    """Another state for cross-state dependency testing."""

    value: int = 42

    @rx.var
    def doubled_value(self) -> int:
        """A computed var that depends on value.

        Returns:
            The double of the value.
        """
        return self.value * 2


def test_computed_var_dependencies():
    """Test that computed vars automatically track dependencies correctly."""
    # Test the _deps method which uses DependencyTracker internally
    computed_count = IntegrationTestState.computed_vars["computed_count"]
    deps = computed_count._deps(objclass=IntegrationTestState)

    expected_deps = {IntegrationTestState.get_full_name(): {"count"}}
    assert deps == expected_deps


def test_complex_computed_var_dependencies():
    """Test complex computed var with multiple dependencies."""
    complex_computed = IntegrationTestState.computed_vars["complex_computed"]
    deps = complex_computed._deps(objclass=IntegrationTestState)

    expected_deps = {IntegrationTestState.get_full_name(): {"name", "count", "items"}}
    assert deps == expected_deps


def test_multiple_computed_vars():
    """Test that different computed vars track their own dependencies."""
    computed_count = IntegrationTestState.computed_vars["computed_count"]
    computed_name_length = IntegrationTestState.computed_vars["computed_name_length"]

    count_deps = computed_count._deps(objclass=IntegrationTestState)
    name_deps = computed_name_length._deps(objclass=IntegrationTestState)

    assert count_deps == {IntegrationTestState.get_full_name(): {"count"}}
    assert name_deps == {IntegrationTestState.get_full_name(): {"name"}}


def test_method_dependencies_integration():
    """Test tracking dependencies through method calls in computed vars."""

    class StateWithMethodDeps(State):
        value: int = 0

        def helper_method(self):
            return self.value

        @rx.var
        def computed_with_method(self) -> int:
            return self.helper_method() * 2

    computed = StateWithMethodDeps.computed_vars["computed_with_method"]
    deps = computed._deps(objclass=StateWithMethodDeps)

    expected_deps = {StateWithMethodDeps.get_full_name(): {"value"}}
    assert deps == expected_deps


def test_cross_state_dependencies():
    """Test dependencies across different state classes."""

    class StateWithCrossDeps(State):
        @rx.var
        async def cross_state_computed(self) -> int:
            other = await self.get_state(OtherIntegrationState)
            return other.value + 10

    computed = StateWithCrossDeps.computed_vars["cross_state_computed"]
    deps = computed._deps(objclass=StateWithCrossDeps)

    expected_deps = {OtherIntegrationState.get_full_name(): {"value"}}
    assert deps == expected_deps


def test_nested_function_in_computed_var():
    """Test that nested functions within computed vars track dependencies."""

    class StateWithNested(State):
        items: list[str] = []
        multiplier: int = 2

        @rx.var
        def nested_computed(self) -> int:
            def inner():
                return len(self.items) * self.multiplier

            return inner()

    computed = StateWithNested.computed_vars["nested_computed"]
    deps = computed._deps(objclass=StateWithNested)

    expected_deps = {StateWithNested.get_full_name(): {"items", "multiplier"}}
    assert deps == expected_deps


def test_list_comprehension_in_computed_var():
    """Test that list comprehensions in computed vars track dependencies."""

    class StateWithComprehension(State):
        items: list[str] = []
        min_length: int = 3

        @rx.var
        def filtered_items(self) -> list[str]:
            return [item for item in self.items if len(item) >= self.min_length]

    computed = StateWithComprehension.computed_vars["filtered_items"]
    deps = computed._deps(objclass=StateWithComprehension)

    expected_deps = {StateWithComprehension.get_full_name(): {"items", "min_length"}}
    assert deps == expected_deps


def test_property_access_in_computed_var():
    """Test that property access in computed vars tracks dependencies."""

    class StateWithProperty(State):
        _internal_value: int = 0

        @property
        def value_property(self):
            return self._internal_value * 2

        @rx.var
        def computed_with_property(self) -> int:
            return self.value_property + 1

    computed = StateWithProperty.computed_vars["computed_with_property"]
    deps = computed._deps(objclass=StateWithProperty)

    expected_deps = {StateWithProperty.get_full_name(): {"_internal_value"}}
    assert deps == expected_deps


def test_no_dependencies_computed_var():
    """Test computed vars with no state dependencies."""

    class StateWithNoDeps(State):
        @rx.var
        def constant_computed(self) -> int:
            return 42

    computed = StateWithNoDeps.computed_vars["constant_computed"]
    deps = computed._deps(objclass=StateWithNoDeps)

    # Should have no dependencies
    assert deps == {}


def test_conditional_dependencies():
    """Test computed vars with conditional dependencies."""

    class StateWithConditional(State):
        flag: bool = True
        value_a: int = 10
        value_b: int = 20

        @rx.var
        def conditional_computed(self) -> int:
            return self.value_a if self.flag else self.value_b

    computed = StateWithConditional.computed_vars["conditional_computed"]
    deps = computed._deps(objclass=StateWithConditional)

    # Should track all potentially accessed attributes
    expected_deps = {
        StateWithConditional.get_full_name(): {"flag", "value_a", "value_b"}
    }
    assert deps == expected_deps


def test_error_handling_in_dependency_tracking():
    """Test that dependency tracking handles errors gracefully."""

    class StateWithError(State):
        value: int = 0

        @rx.var
        def computed_with_error(self) -> int:
            # This should still track 'value' even if there are other issues
            return self.value

    computed = StateWithError.computed_vars["computed_with_error"]
    deps = computed._deps(objclass=StateWithError)

    expected_deps = {StateWithError.get_full_name(): {"value"}}
    assert deps == expected_deps


def test_deps_override_is_respected_by_state_analysis():
    """A ComputedVar subclass overriding _deps() keeps its dependencies.

    Downstream packages (e.g. reflex_xy) override _deps() to redirect
    analysis from a wrapper getter to the wrapped builder function.
    State analysis must dispatch through that override instead of
    analyzing the wrapper directly.
    """
    from reflex_base.vars.base import ComputedVar

    def builder(state) -> int:
        return state.values * 2

    class RedirectingVar(ComputedVar):
        """Redirect analysis to the builder and require objclass by keyword."""

        def _deps(self, *, objclass, obj=None):
            return ComputedVar._deps(self, objclass, obj=builder)

    def wrapper(state) -> int:
        return 0

    class StateWithRedirectedDeps(State):
        values: int = 1
        chart = RedirectingVar(wrapper)

    computed = StateWithRedirectedDeps.computed_vars["chart"]
    deps, rebindable = computed._dep_analysis(objclass=StateWithRedirectedDeps)
    assert deps == {StateWithRedirectedDeps.get_full_name(): {"values"}}
    # Rebindable names are unknown for an override, so analysis must
    # re-run when vars are added rather than skip this computed var.
    assert rebindable is None
    assert StateWithRedirectedDeps._var_dependencies["values"] == {
        (StateWithRedirectedDeps.get_full_name(), "chart")
    }

    state = StateWithRedirectedDeps()
    state._clean()
    state.values = 2
    assert state.dirty_vars == {"values", "chart"}


def test_deps_override_delegating_to_super_does_not_recurse():
    """An override delegating to super()._deps() must not recurse.

    State analysis dispatches through the override when obj is None; the
    base implementation analyzes directly instead of dispatching again.
    """
    from reflex_base.vars.base import ComputedVar

    class DelegatingVar(ComputedVar):
        """ComputedVar whose _deps delegates to the base implementation."""

        def _deps(self, objclass, obj=None):
            return super()._deps(objclass, obj)

    def getter(state) -> int:
        return state.values * 2

    class StateWithDelegatingDeps(State):
        values: int = 1
        doubled = DelegatingVar(getter)

    computed = StateWithDelegatingDeps.computed_vars["doubled"]
    deps, rebindable = computed._dep_analysis(objclass=StateWithDelegatingDeps)
    assert deps == {StateWithDelegatingDeps.get_full_name(): {"values"}}
    assert rebindable is None
    assert StateWithDelegatingDeps._var_dependencies["values"] == {
        (StateWithDelegatingDeps.get_full_name(), "doubled")
    }


def _read_total(state: Any) -> int:
    """Read a state from outside its class, where the tracker does not look.

    Args:
        state: The state to read.

    Returns:
        A value computed from the state.
    """
    return state.base * 2


def _first_of_two(state: Any, factor: int) -> int:
    """Read a state passed ahead of another argument.

    Args:
        state: The state to read.
        factor: What to multiply the value by.

    Returns:
        A value computed from the state.
    """
    return state.base * factor


def via_super(self: Any) -> int:
    return super(type(self), self).base * 2  # pyright: ignore [reportAttributeAccessIssue]


def via_nested_function(self: Any) -> int:
    def doubled(st: Any) -> int:
        return st.base * 2

    return doubled(self)


def via_module_function(self: Any) -> int:
    return _read_total(self)


def via_first_argument(self: Any) -> int:
    factor = 2
    return _first_of_two(self, factor)


def via_keyword(self: Any) -> int:
    return _read_total(state=self)


def via_getattr(self: Any) -> int:
    name = "base"
    return getattr(self, name) * 2


def via_container(self: Any) -> int:
    return sum(st.base for st in [self, self])


def via_alias(self: Any) -> int:
    st = self
    return st.base * 2


def via_lambda(self: Any) -> int:
    return (lambda: _read_total(self))()


def via_method(self: Any) -> int:
    return self.passes_itself()


def via_other_computed_var(self: Any) -> int:
    name = "doubled"
    return getattr(self, name)


@pytest.mark.parametrize(
    "getter",
    [
        via_super,
        via_nested_function,
        via_module_function,
        via_first_argument,
        via_keyword,
        via_getattr,
        via_container,
        via_alias,
        via_lambda,
        via_method,
        via_other_computed_var,
    ],
)
@pytest.mark.parametrize("field", ["shown", "_hidden", "inherited"])
def test_state_read_out_of_sight_invalidates(
    getter: Callable[[Any], int], field: str, forked_registration_context
):
    """A cached var is recomputed and sent when a read of its state can't be followed.

    Args:
        getter: Reads ``base`` in a way the tracker cannot follow.
        field: The state field behind ``base``.
        forked_registration_context: Isolates the states defined here.
    """

    class Grandparent(BaseState):
        inherited: int = 1

    class Parent(Grandparent):
        shown: int = 1
        _hidden: int = 1

        @property
        def base(self) -> int:
            return getattr(self, field)

        def passes_itself(self) -> int:
            return _read_total(self)

    class Child(Parent):
        @rx.var
        def doubled(self) -> int:
            return self.base * 2

        total = rx.var(getter)

    root = Grandparent(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    child = cast(Child, root.get_substate(Child.get_full_name().split(".")))
    assert child.total == 2
    root._clean()

    setattr(child, field, 5)
    assert child.total == 10
    delta = root.get_delta()
    assert delta[Child.get_full_name()] == {
        f"doubled{FIELD_MARKER}": 10,
        f"total{FIELD_MARKER}": 10,
    }


def test_zero_argument_super_invalidates(forked_registration_context):
    """``super()`` compiles without loading ``self`` on 3.11, and to its own opcode later."""

    class Parent(BaseState):
        base: int = 1

        def doubled(self) -> int:
            return self.base * 2

    class Child(Parent):
        def doubled(self) -> int:
            return 0

        @rx.var
        def total(self) -> int:
            return super().doubled()

    root = Parent(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    child = cast(Child, root.get_substate(Child.get_full_name().split(".")))
    assert child.total == 2
    child.base = 5
    assert child.total == 10


async def test_other_state_read_out_of_sight_invalidates(forked_registration_context):
    """A state fetched with ``get_state`` is depended on as a whole once it is passed on."""

    def add_up(state: Any) -> int:
        return state.base + state.extra

    class Root(BaseState):
        pass

    class Other(Root):
        base: int = 1
        extra: int = 1

    class Reader(Root):
        @rx.var
        async def stored(self) -> int:
            other = await self.get_state(Other)
            return add_up(other)

        @rx.var
        async def inline(self) -> int:
            return add_up(await self.get_state(Other))

        @rx.var
        async def captured(self) -> int:
            other = await self.get_state(Other)
            return (lambda: add_up(other))()

    root = Root(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    reader = cast(Reader, root.get_substate(Reader.get_full_name().split(".")))
    other = cast(Other, root.get_substate(Other.get_full_name().split(".")))
    names = ("stored", "inline", "captured")
    assert [await getattr(reader, name) for name in names] == [2, 2, 2]
    other.base = 5
    assert [await getattr(reader, name) for name in names] == [6, 6, 6]
    other.extra = 5
    assert [await getattr(reader, name) for name in names] == [10, 10, 10]


def test_var_added_after_state_read_out_of_sight(forked_registration_context):
    """A var added to the state later is depended on too."""

    class Root(BaseState):
        base: int = 1

        @rx.var
        def total(self) -> int:
            return sum(getattr(self, name, 0) for name in ("base", "late"))

    Root.add_var("late", int, 1)
    root = Root(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    assert root.total == 2
    root.late = 5  # pyright: ignore [reportAttributeAccessIssue]
    assert root.total == 6


def test_vars_reading_whole_state_do_not_retrigger(forked_registration_context):
    """Vars that depend on each other are each computed once per change."""
    computed: list[str] = []

    class Root(BaseState):
        base: int = 1

        @rx.var
        def first(self) -> int:
            computed.append("first")
            return _read_total(self)

        @rx.var
        def second(self) -> int:
            computed.append("second")
            return _read_total(self)

    root = Root(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    root.get_delta()
    root._clean()
    computed.clear()
    root.base = 5
    assert root.get_delta() == {
        Root.get_full_name(): {
            f"base{FIELD_MARKER}": 5,
            f"first{FIELD_MARKER}": 10,
            f"second{FIELD_MARKER}": 10,
        }
    }
    assert sorted(computed) == ["first", "second"]
    root._clean()
    assert root.get_delta() == {}


class UnregisteredMixin(State, mixin=True):
    """A state class that is never part of the state tree."""


def test_locally_imported_class_is_not_read(forked_registration_context):
    """Using a state class itself, rather than an instance, adds no dependencies."""

    class Root(BaseState):
        base: int = 1

        @rx.var
        def direct(self) -> int:
            from tests.units.vars.test_dep_tracking_integration import UnregisteredMixin

            return self.base * (2 if issubclass(int, UnregisteredMixin) else 1)

        @rx.var
        def aliased(self) -> int:
            from tests.units.vars.test_dep_tracking_integration import (
                UnregisteredMixin as Mixin,
            )

            return self.base * (lambda: 2 if issubclass(int, Mixin) else 1)()

    own = {Root.get_full_name(): {"base"}}
    assert [var._deps(objclass=Root) for var in Root.computed_vars.values()] == [
        own,
        own,
    ]


def test_super_computed_var_of_the_same_name(forked_registration_context):
    """An override that extends its parent's computed var follows the parent's inputs."""

    class Parent(BaseState):
        base: int = 1

        @rx.var
        def total(self) -> int:
            return self.base * 2

    class Child(Parent):
        bonus: int = 0

        @rx.var
        def total(self) -> int:
            return super().total + self.bonus

    root = Parent(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    child = cast(Child, root.get_substate(Child.get_full_name().split(".")))
    assert child.total == 2
    child.base = 5
    assert child.total == 10
    child.bonus = 1
    assert child.total == 11
