"""Collection of base classes."""

from __future__ import annotations

import contextlib
import dataclasses
import dis
import enum
import importlib
import inspect
import sys
from collections.abc import Callable, Iterable
from types import CellType, CodeType, FunctionType, MemberDescriptorType, ModuleType
from typing import TYPE_CHECKING, Any, ClassVar, cast

from reflex_base.utils.exceptions import VarValueError

if TYPE_CHECKING:
    from reflex.state import BaseState

    from .base import Var


CellEmpty = object()

# Functions whose mere use inside a computed var getter implies a dependency on
# a var, even though the getter never reads that var directly (e.g. a gettext
# helper that reads the active locale from a contextvar). Maps the function to a
# provider returning the implied dependency Var, or None when inactive.
_implicit_dependency_providers: dict[object, Callable[[], Var | None]] = {}


def register_implicit_dependency(
    funcs: Iterable[object], provider: Callable[[], Var | None]
) -> None:
    """Register functions that imply a computed-var dependency when referenced.

    Args:
        funcs: The functions to detect (matched by object identity).
        provider: Returns the implied dependency Var, or None when the
            dependency is not currently applicable.
    """
    for func in funcs:
        _implicit_dependency_providers[func] = provider


def get_cell_value(cell: CellType) -> Any:
    """Get the value of a cell object.

    Args:
        cell: The cell object to get the value from. (func.__closure__ objects)

    Returns:
        The value from the cell or CellEmpty if a ValueError is raised.
    """
    try:
        return cell.cell_contents
    except ValueError:
        return CellEmpty


def _closure_vars(func: FunctionType) -> dict[str, Any]:
    """Get the closure of a function, with unbound values omitted.

    Args:
        func: The function.

    Returns:
        The var names and values in the closure of the function.
    """
    return {
        var_name: value
        for var_name, cell in zip(
            func.__code__.co_freevars, func.__closure__ or (), strict=False
        )
        if (value := get_cell_value(cell)) is not CellEmpty
    }


def _top_package(namespace: dict[str, Any]) -> str:
    """Get the top-level package of the module owning a global namespace.

    Args:
        namespace: A function's globals.

    Returns:
        The first component of the module's name.
    """
    return namespace.get("__name__", "").partition(".")[0]


class ScanStatus(enum.Enum):
    """State of the dis instruction scanning loop."""

    SCANNING = enum.auto()
    GETTING_ATTR = enum.auto()
    GETTING_STATE = enum.auto()
    GETTING_STATE_POST_AWAIT = enum.auto()
    GETTING_VAR = enum.auto()
    GETTING_IMPORT = enum.auto()


class UntrackedLocalVarError(VarValueError):
    """Raised when a local variable is referenced, but it is not tracked in the current scope."""


def is_dependency(state_cls: type[BaseState], name: str) -> bool:
    """Whether a computed var can depend on an attribute of a state.

    Args:
        state_cls: The state class.
        name: The attribute name.

    Returns:
        True for vars, and for other data descriptors (like a user-defined one
        that marks itself dirty) except properties and slots.
    """
    if name in state_cls.vars:
        return True
    attr = inspect.getattr_static(state_cls, name, None)
    return hasattr(type(attr), "__set__") and not isinstance(
        attr, (property, MemberDescriptorType)
    )


def assert_base_state(
    local_value: Any,
    local_name: str | None = None,
) -> type[BaseState]:
    """Assert that a local variable is a BaseState subclass.

    Args:
        local_value: The value of the local variable to check.
        local_name: The name of the local variable to check.

    Returns:
        The local variable value if it is a BaseState subclass.

    Raises:
        VarValueError: If the object is not a BaseState subclass.
    """
    from reflex.state import BaseState

    if not isinstance(local_value, type) or not issubclass(local_value, BaseState):
        msg = f"Cannot determine dependencies in fetched state {local_name!r}: {local_value!r} is not a BaseState."
        raise VarValueError(msg)
    return local_value


@dataclasses.dataclass
class DependencyTracker:
    """State machine for identifying state attributes that are accessed by a function."""

    func: FunctionType | CodeType = dataclasses.field()
    state_cls: type[BaseState] = dataclasses.field()

    dependencies: dict[str, set[str]] = dataclasses.field(default_factory=dict)

    # Attribute names looked up on a state that a newly added var would change
    # the meaning of: those that resolved to nothing, a property or a method.
    rebindable: set[str] = dataclasses.field(default_factory=set)

    scan_status: ScanStatus = dataclasses.field(default=ScanStatus.SCANNING)
    top_of_stack: str | None = dataclasses.field(default=None)

    tracked_locals: dict[str, type[BaseState] | ModuleType] = dataclasses.field(
        default_factory=dict
    )

    _getting_state_class: type[BaseState] | ModuleType | None = dataclasses.field(
        default=None
    )
    _get_var_value_positions: dis.Positions | None = dataclasses.field(default=None)
    _last_import_name: str | None = dataclasses.field(default=None)

    # A module loaded by the previous instruction, so `pkg.mod.helper` can be
    # resolved attribute by attribute (a code object has no globals of its own).
    _attr_base: ModuleType | None = dataclasses.field(default=None)
    # Globals and closure of the enclosing function when ``func`` is a nested
    # code object (comprehension, lambda), which carries neither itself.
    _globals: dict[str, Any] | None = dataclasses.field(default=None)
    _closure: dict[str, Any] | None = dataclasses.field(default=None)
    # The helper functions already followed, shared by the nested scans, so a
    # helper that calls itself is scanned once. Keyed by function, not code:
    # closures from one factory share their code but not what they call.
    _seen: set[FunctionType] = dataclasses.field(default_factory=set)

    INVALID_NAMES: ClassVar[list[str]] = ["parent_state", "substates", "get_substate"]

    def __post_init__(self):
        """After initializing, populate the dependencies dict."""
        with contextlib.suppress(AttributeError):
            # unbox functools.partial
            self.func = cast(FunctionType, self.func.func)  # pyright: ignore[reportAttributeAccessIssue]
        with contextlib.suppress(AttributeError):
            # unbox EventHandler
            self.func = cast(FunctionType, self.func.fn)  # pyright: ignore[reportAttributeAccessIssue,reportFunctionMemberAccess]

        if isinstance(self.func, FunctionType):
            with contextlib.suppress(AttributeError, IndexError):
                # the first argument to the function is the name of "self" arg
                self.tracked_locals[self.func.__code__.co_varnames[0]] = self.state_cls

        self._populate_dependencies()

    def _merge_deps(self, tracker: DependencyTracker) -> None:
        """Merge dependencies from another DependencyTracker.

        Args:
            tracker: The DependencyTracker to merge dependencies from.
        """
        for state_name, dep_name in tracker.dependencies.items():
            self.dependencies.setdefault(state_name, set()).update(dep_name)
        self.rebindable.update(tracker.rebindable)

    def get_tracked_local(self, local_name: str) -> type[BaseState] | ModuleType:
        """Get the value of a local name tracked in the current function scope.

        Args:
            local_name: The name of the local variable to fetch.

        Returns:
            The value of local name tracked in the current scope (a referenced
            BaseState subclass or imported module).

        Raises:
            UntrackedLocalVarError: If the local variable is not being tracked.
        """
        try:
            local_value = self.tracked_locals[local_name]
        except KeyError as ke:
            msg = f"{local_name!r} is not tracked in the current scope."
            raise UntrackedLocalVarError(msg) from ke
        return local_value

    def load_attr_or_method(self, instruction: dis.Instruction) -> None:
        """Handle loading an attribute or method from the object on top of the stack.

        This method directly tracks attributes and recursively merges
        dependencies from analyzing the dependencies of any methods called.

        Args:
            instruction: The dis instruction to process.

        Raises:
            VarValueError: if the attribute is an disallowed name or attribute
                does not reference a BaseState.
        """
        from .base import ComputedVar

        if instruction.argval in self.INVALID_NAMES:
            msg = f"Cached var {self!s} cannot access arbitrary state via `{instruction.argval}`."
            raise VarValueError(msg)
        if instruction.argval == "get_state":
            # Special case: arbitrary state access requested.
            self.scan_status = ScanStatus.GETTING_STATE
            return
        if instruction.argval == "get_var_value":
            # Special case: arbitrary var access requested.
            self._get_var_value_positions = instruction.positions
            self.scan_status = ScanStatus.GETTING_VAR
            return

        # Reset status back to SCANNING after attribute is accessed.
        self.scan_status = ScanStatus.SCANNING
        if not self.top_of_stack:
            return
        target_obj = self.get_tracked_local(self.top_of_stack)
        if isinstance(target_obj, ModuleType):
            # `mod.helper` on an inline-imported module.
            self._track_ref(getattr(target_obj, instruction.argval, None))
            return
        try:
            target_state = assert_base_state(target_obj, local_name=self.top_of_stack)
        except VarValueError:
            # If the target state is not a BaseState, we cannot track dependencies on it.
            return
        # Look up the raw descriptor first via inspect.getattr_static so we can detect
        # property-like descriptors (e.g. HybridProperty) that override __get__ to return
        # something other than themselves when accessed via the class.
        try:
            static_obj = inspect.getattr_static(target_state, instruction.argval)
        except AttributeError:
            static_obj = None

        if isinstance(static_obj, property) and not isinstance(static_obj, ComputedVar):
            # recurse into property fget functions
            ref_obj = static_obj.fget
        else:
            try:
                ref_obj = getattr(target_state, instruction.argval)
            except AttributeError:
                # Not found on this state class, maybe it is a dynamic attribute that will be picked up later.
                ref_obj = None
        if callable(ref_obj):
            # recurse into callable attributes
            self._merge_deps(
                type(self)(func=cast(FunctionType, ref_obj), state_cls=target_state)
            )
            self.rebindable.add(instruction.argval)
        elif is_dependency(target_state, instruction.argval):
            self.dependencies.setdefault(target_state.get_full_name(), set()).add(
                instruction.argval
            )
        else:
            self.rebindable.add(instruction.argval)

    def _load_fast_pair(self, instruction: dis.Instruction) -> None:
        """Handle an instruction loading two locals (or storing one, loading one).

        Every loaded name may be an inline-imported function that implies a
        dependency, as for a single load. The first name of STORE_FAST_LOAD_FAST
        is a store, not a load.

        Args:
            instruction: The dis instruction to process.
        """
        loaded = instruction.argval[instruction.opname == "STORE_FAST_LOAD_FAST" :]
        for name in loaded:
            if name in self.tracked_locals:
                self._add_implicit_dependency(self.tracked_locals[name])
        if instruction.argval[-1] in self.tracked_locals:
            # The last loaded value is the top of the stack, so the next load
            # instruction is an attribute of it.
            self.top_of_stack = instruction.argval[-1]
            self.scan_status = ScanStatus.GETTING_ATTR

    def _track_load(
        self, instruction: dis.Instruction, attr_base: ModuleType | None
    ) -> None:
        """Track a global, closure or module attribute load the scan has no state for.

        The loaded name may be a function implying a dependency (e.g. a gettext
        helper reading the active locale), or a module such a helper is then
        loaded from (``pkg.mod.helper``).

        Args:
            instruction: A LOAD_GLOBAL, LOAD_DEREF, LOAD_ATTR or LOAD_METHOD.
            attr_base: The module the previous instruction loaded, if any.
        """
        if instruction.opname in ("LOAD_ATTR", "LOAD_METHOD"):
            if attr_base is not None:
                self._track_ref(getattr(attr_base, instruction.argval, None))
            return
        if self.scan_status == ScanStatus.GETTING_ATTR:
            # A name loaded right after a tracked local means the local was
            # used as a value (e.g. passed to a function), not for an attribute.
            self.scan_status = ScanStatus.SCANNING
            self.top_of_stack = None
        names = (
            self._get_globals()
            if instruction.opname == "LOAD_GLOBAL"
            else self._get_closure()
        )
        self._track_ref(names.get(instruction.argval))

    def _track_ref(self, obj: object) -> None:
        """Track what a load resolved to: a helper implying a dependency, or a module.

        A module stays the base of the next attribute load, so a helper loaded
        off it (``pkg.mod.helper``) is detected too.

        Args:
            obj: The loaded object (may be anything).
        """
        self._add_implicit_dependency(obj)
        self._attr_base = obj if isinstance(obj, ModuleType) else None

    def _add_implicit_dependency(self, obj: object) -> None:
        """Record an implied dependency if ``obj`` is a registered function.

        A plain function of the getter's own top-level package is followed into
        its body, so a registered function it calls (e.g. gettext in an app's
        own helper) is found too. A library's functions are not followed: a
        library registers its own.

        Args:
            obj: The object a load instruction resolved to (may be anything).
        """
        if not _implicit_dependency_providers:
            return
        try:
            provider = _implicit_dependency_providers.get(obj)
        except TypeError:
            return  # unhashable objects can't be registered functions
        if provider is None:
            if isinstance(obj, FunctionType) and _top_package(
                obj.__globals__
            ) == _top_package(self._get_globals()):
                self._follow_helper(obj)
            return
        dep_var = provider()
        if dep_var is None:
            return
        var_data = dep_var._get_all_var_data()
        if var_data is None or not var_data.state:
            return
        self.dependencies.setdefault(var_data.state, set()).add(var_data.field_name)

    def _follow_helper(self, helper: FunctionType) -> None:
        """Merge the dependencies a plain function's body implies.

        The body is scanned as a code object, so its first argument is not
        taken for the state. A body the scan cannot read (e.g. a relative
        import inside it) implies nothing, as before helpers were followed,
        and leaves the getter's own dependencies intact.

        Args:
            helper: A function the getter references.
        """
        if helper in self._seen:
            return
        self._seen.add(helper)
        try:
            tracker = type(self)(
                func=helper.__code__,
                state_cls=self.state_cls,
                _globals=helper.__globals__,
                _closure=_closure_vars(helper),
                _seen=self._seen,
            )
        except Exception:
            return
        self._merge_deps(tracker)

    def _get_globals(self) -> dict[str, Any]:
        """Get the globals of the function.

        Returns:
            The var names and values in the globals of the function.
        """
        if isinstance(self.func, CodeType):
            return self._globals or {}
        return self.func.__globals__  # pyright: ignore[reportAttributeAccessIssue]

    def _get_closure(self) -> dict[str, Any]:
        """Get the closure of the function, with unbound values omitted.

        Returns:
            The var names and values in the closure of the function.
        """
        if isinstance(self.func, CodeType):
            return self._closure or {}
        return _closure_vars(cast(FunctionType, self.func))

    def handle_getting_state(self, instruction: dis.Instruction) -> None:
        """Handle bytecode analysis when `get_state` was called in the function.

        If the wrapped function is getting an arbitrary state and saving it to a
        local variable, this method associates the local variable name with the
        state class in self.tracked_locals.

        When an attribute/method is accessed on a tracked local, it will be
        associated with this state.

        Args:
            instruction: The dis instruction to process.

        Raises:
            VarValueError: if the state class cannot be determined from the instruction.
        """
        if isinstance(self.func, CodeType):
            msg = "Dependency detection cannot identify get_state class from a code object."
            raise VarValueError(msg)
        if instruction.opname in ("LOAD_FAST", "LOAD_FAST_BORROW"):
            self._getting_state_class = self.get_tracked_local(
                local_name=instruction.argval,
            )
        elif instruction.opname == "LOAD_GLOBAL":
            # Special case: referencing state class from global scope.
            try:
                self._getting_state_class = self._get_globals()[instruction.argval]
            except (ValueError, KeyError) as ve:
                msg = f"Cached var {self!s} cannot access arbitrary state `{instruction.argval}`, not found in globals."
                raise VarValueError(msg) from ve
        elif instruction.opname == "LOAD_DEREF":
            # Special case: referencing state class from closure.
            try:
                self._getting_state_class = self._get_closure()[instruction.argval]
            except (ValueError, KeyError) as ve:
                msg = f"Cached var {self!s} cannot access arbitrary state `{instruction.argval}`, is it defined yet?"
                raise VarValueError(msg) from ve
        elif instruction.opname in ("LOAD_ATTR", "LOAD_METHOD"):
            self._getting_state_class = getattr(
                self._getting_state_class,
                instruction.argval,
            )
        elif instruction.opname == "GET_AWAITABLE":
            # Now inside the `await` machinery, subsequent instructions
            # operate on the result of the `get_state` call.
            self.scan_status = ScanStatus.GETTING_STATE_POST_AWAIT
            if self._getting_state_class is not None:
                self.top_of_stack = "_"
                self.tracked_locals[self.top_of_stack] = self._getting_state_class
                self._getting_state_class = None

    def handle_getting_state_post_await(self, instruction: dis.Instruction) -> None:
        """Handle bytecode analysis after `get_state` was called in the function.

        This function is called _after_ awaiting self.get_state to capture the
        local variable holding the state instance or directly record access to
        attributes accessed on the result of get_state.

        Args:
            instruction: The dis instruction to process.

        Raises:
            VarValueError: if the state class cannot be determined from the instruction.
        """
        if instruction.opname == "STORE_FAST" and self.top_of_stack:
            # Storing the result of get_state in a local variable.
            self.tracked_locals[instruction.argval] = self.tracked_locals.pop(
                self.top_of_stack
            )
            self.top_of_stack = None
            self.scan_status = ScanStatus.SCANNING
        elif instruction.opname in ("LOAD_ATTR", "LOAD_METHOD"):
            # Attribute access on an inline `get_state`, not assigned to a variable.
            self.load_attr_or_method(instruction)

    def _eval_var(self, positions: dis.Positions) -> Var:
        """Evaluate instructions from the wrapped function to get the Var object.

        Args:
            positions: The disassembly positions of the get_var_value call.

        Returns:
            The Var object.

        Raises:
            VarValueError: if the source code for the var cannot be determined.
        """
        # Get the original source code and eval it to get the Var.
        module = inspect.getmodule(self.func)
        if module is None or self._get_var_value_positions is None:
            msg = f"Cannot determine the source code for the var in {self.func!r}."
            raise VarValueError(msg)
        start_line = self._get_var_value_positions.end_lineno
        start_column = self._get_var_value_positions.end_col_offset
        end_line = positions.end_lineno
        end_column = positions.end_col_offset
        if (
            start_line is None
            or start_column is None
            or end_line is None
            or end_column is None
        ):
            msg = f"Cannot determine the source code for the var in {self.func!r}."
            raise VarValueError(msg)
        source = inspect.getsource(module).splitlines(True)[start_line - 1 : end_line]
        # Create a python source string snippet.
        if len(source) > 1:
            snipped_source = "".join([
                *source[0][start_column:],
                *source[1:-1],
                *source[-1][:end_column],
            ])
        else:
            snipped_source = source[0][start_column:end_column]
        # Evaluate the string in the context of the function's globals, closure and tracked local scope.
        return eval(
            f"({snipped_source})",
            self._get_globals(),
            {**self._get_closure(), **self.tracked_locals},
        )

    def handle_getting_var(self, instruction: dis.Instruction) -> None:
        """Handle bytecode analysis when `get_var_value` was called in the function.

        This only really works if the expression passed to `get_var_value` is
        evaluable in the function's global scope or closure, so getting the var
        value from a var saved in a local variable or in the class instance is
        not possible.

        Args:
            instruction: The dis instruction to process.

        Raises:
            VarValueError: if the source code for the var cannot be determined.
        """
        if instruction.opname == "CALL":
            if instruction.positions is None:
                msg = f"Cannot determine the source code for the var in {self.func!r}."
                raise VarValueError(msg)
            the_var = self._eval_var(instruction.positions)
            the_var_data = the_var._get_all_var_data()
            if the_var_data is None:
                msg = f"Cannot determine the source code for the var in {self.func!r}."
                raise VarValueError(msg)
            for state_name, field_names in the_var._dependency_fields().items():
                self.dependencies.setdefault(state_name, set()).update(field_names)
            self.scan_status = ScanStatus.SCANNING

    def _populate_dependencies(self) -> None:
        """Update self.dependencies based on the disassembly of self.func.

        Save references to attributes accessed on "self" or other fetched states.

        Recursively called when the function makes a method call on "self" or
        define comprehensions or nested functions that may reference "self".
        """
        for instruction in dis.get_instructions(self.func):
            # Only the instruction right after a module load continues its chain.
            attr_base, self._attr_base = self._attr_base, None
            if self.scan_status == ScanStatus.GETTING_STATE:
                self.handle_getting_state(instruction)
            elif self.scan_status == ScanStatus.GETTING_STATE_POST_AWAIT:
                self.handle_getting_state_post_await(instruction)
            elif self.scan_status == ScanStatus.GETTING_VAR:
                self.handle_getting_var(instruction)
            elif (
                instruction.opname
                in (
                    "LOAD_FAST",
                    "LOAD_DEREF",
                    "LOAD_FAST_BORROW",
                    "LOAD_FAST_CHECK",
                    "LOAD_FAST_AND_CLEAR",
                )
                and instruction.argval in self.tracked_locals
            ):
                # A tracked local may be an inline-imported function that
                # implies a dependency (e.g. a gettext helper).
                self._add_implicit_dependency(self.tracked_locals[instruction.argval])
                # bytecode loaded the class instance to the top of stack, next load instruction
                # is referencing an attribute on self
                self.top_of_stack = instruction.argval
                self.scan_status = ScanStatus.GETTING_ATTR
            elif instruction.opname in (
                "LOAD_FAST_LOAD_FAST",
                "LOAD_FAST_BORROW_LOAD_FAST_BORROW",
                "STORE_FAST_LOAD_FAST",
            ):
                self._load_fast_pair(instruction)
            elif self.scan_status == ScanStatus.GETTING_ATTR and instruction.opname in (
                "LOAD_ATTR",
                "LOAD_METHOD",
            ):
                self.load_attr_or_method(instruction)
                self.top_of_stack = None
            elif instruction.opname in (
                "LOAD_ATTR",
                "LOAD_METHOD",
                "LOAD_GLOBAL",
                "LOAD_DEREF",
            ):
                self._track_load(instruction, attr_base)
            elif instruction.opname == "LOAD_CONST" and isinstance(
                instruction.argval, CodeType
            ):
                # recurse into nested functions / comprehensions, which can reference
                # instance attributes from the outer scope
                self._merge_deps(
                    type(self)(
                        func=instruction.argval,
                        state_cls=self.state_cls,
                        tracked_locals=self.tracked_locals,
                        _globals=self._get_globals(),
                        _closure=self._get_closure(),
                        _seen=self._seen,
                    )
                )
            elif instruction.opname == "IMPORT_NAME":
                if instruction.argval is None:
                    continue
                self.scan_status = ScanStatus.GETTING_IMPORT
                self._last_import_name = instruction.argval
                importlib.import_module(instruction.argval)
                top_module_name = instruction.argval.split(".")[0]
                self.tracked_locals[instruction.argval] = sys.modules[top_module_name]
                self.top_of_stack = instruction.argval
            elif instruction.opname == "IMPORT_FROM":
                if not self._last_import_name:
                    msg = f"Cannot find package associated with import {instruction.argval} in {self.func!r}."
                    raise VarValueError(msg)
                # The previous name of `from ... import a, b` went back to scanning.
                self.scan_status = ScanStatus.GETTING_IMPORT
                if instruction.argval in self._last_import_name.split("."):
                    # `import ... as ...` case:
                    # import from interim package, update tracked_locals for the last imported name.
                    self.tracked_locals[self._last_import_name] = getattr(
                        self.tracked_locals[self._last_import_name], instruction.argval
                    )
                    continue
                # Importing a name from a package/module.
                if self._last_import_name is not None and self.top_of_stack:
                    # The full import name does NOT end up in scope for a `from ... import`.
                    self.tracked_locals.pop(self._last_import_name)
                self.tracked_locals[instruction.argval] = getattr(
                    importlib.import_module(self._last_import_name),
                    instruction.argval,
                )
                # If we see a STORE_FAST, we can assign the top of stack to an aliased name.
                self.top_of_stack = instruction.argval
            elif (
                self.scan_status == ScanStatus.GETTING_IMPORT
                and instruction.opname == "STORE_FAST"
                and self.top_of_stack is not None
            ):
                self.tracked_locals[instruction.argval] = self.tracked_locals.pop(
                    self.top_of_stack
                )
                self.top_of_stack = None
                # The name is bound, so the code after the import is scanned again.
                self.scan_status = ScanStatus.SCANNING
