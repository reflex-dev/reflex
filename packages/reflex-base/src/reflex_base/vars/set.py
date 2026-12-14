"""Immutable set vars.

A set travels to the frontend as a JSON array (see ``serialize_set``), the same
value that comes back through event arguments, so every operation here compiles
to JavaScript over that array. Operations that produce a set yield an array
without duplicates; membership-style operations build a JS ``Set`` only inside
the compiled expression.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, TypeVar, overload

from reflex_base.constants.base import Dirs
from reflex_base.utils import console, types
from reflex_base.utils.imports import ImportVar
from reflex_base.utils.types import GenericType, get_origin, unionize

from .base import (
    CachedVarOperation,
    CustomVarOperationReturn,
    LiteralVar,
    Var,
    VarData,
    cached_property_no_lock,
    figure_out_type,
    var_operation,
    var_operation_return,
)
from .number import BooleanVar, NumberVar, raise_unsupported_operand_types
from .sequence import (
    ArrayVar,
    StringVar,
    _determine_value_of_array_index,
    _literal_elements_json,
    _literal_elements_var_data,
    array_or_empty_operation,
)

if TYPE_CHECKING:
    from typing_extensions import deprecated

SET_VAR_TYPE = TypeVar("SET_VAR_TYPE", bound=set | frozenset, covariant=True)
OTHER_SET_VAR_TYPE = TypeVar("OTHER_SET_VAR_TYPE", bound=set | frozenset)
SET_ELEMENT = TypeVar("SET_ELEMENT")

_OTHER_SET_TYPES = (set, frozenset, list, tuple)

# The pySet* helpers that give the serialized array its set semantics.
_SET_HELPERS_PATH = f"$/{Dirs.UTILS}/helpers/set.js"

_ARRAY_OPERATION_REASON = (
    "A set is not a sequence; call .to_array() first to use array operations."
)


def _set_type_like(var_type: GenericType, element_type: GenericType) -> GenericType:
    """Build a set type with the given element type, keeping frozenset-ness.

    Args:
        var_type: The set type whose origin (set or frozenset) to keep.
        element_type: The element type of the resulting set.

    Returns:
        ``set[element_type]``, or ``frozenset[element_type]`` for a frozenset.
    """
    var_type = types.value_inside_optional(var_type)
    origin = get_origin(var_type) or var_type
    return (frozenset if origin is frozenset else set)[element_type]


def _combined_set_type(lhs: SetVar, rhs: Var) -> GenericType:
    """The type of a set holding elements of both operands.

    Args:
        lhs: The set whose origin (set or frozenset) the result keeps.
        rhs: The other set or array.

    Returns:
        The set type whose element type is the union of both element types.
    """
    return _set_type_like(
        lhs._var_type,
        unionize(
            _determine_value_of_array_index(lhs._var_type),
            _determine_value_of_array_index(rhs._var_type),
        ),
    )


def _set_helper_operation(
    helper: str, *args: Var, var_type: GenericType
) -> CustomVarOperationReturn:
    """Call one of the ``pySet*`` helpers of state.js.

    Args:
        helper: The name of the helper.
        *args: The arguments of the helper.
        var_type: The type of the result.

    Returns:
        The var operation return.
    """
    return var_operation_return(
        js_expression=f"{helper}({', '.join(map(str, args))})",
        var_type=var_type,
        var_data=VarData(
            imports={_SET_HELPERS_PATH: [ImportVar(tag=helper, install=False)]},
        ),
    )


def _deprecate_array_operation(name: str) -> None:
    """Warn that an array operation is used on a set var.

    Args:
        name: The name of the array operation.
    """
    console.deprecate(
        feature_name=f"SetVar.{name}",
        reason=_ARRAY_OPERATION_REASON,
        deprecation_version="0.11.0",
        removal_version="1.0",
    )


def _as_array(value: Any) -> Any:
    """View a set var as an array, leaving any other value as it is.

    Args:
        value: The operand of an array operation.

    Returns:
        The array view of a set var, or the value itself.
    """
    return value.to_array() if isinstance(value, SetVar) else value


def _deprecated_array_operation(name: str) -> Callable[..., Any]:
    """Make a method that runs an array operation on the set as an array.

    The method warns that the operation is deprecated on sets, then delegates
    to the same operation on ``to_array()``, with set operands viewed as
    arrays too.

    Args:
        name: The name of the array operation.

    Returns:
        The method.
    """

    def operation(self: SetVar, *args: Any, **kwargs: Any) -> Any:
        _deprecate_array_operation(name)
        return getattr(self.to_array(), name)(*map(_as_array, args), **kwargs)

    operation.__name__ = name
    return operation


def _check_other(operation: str, this: SetVar, other: Any) -> None:
    """Reject an operand that is not a set or an array.

    Args:
        operation: The name of the operation, for the error message.
        this: The set var the operation is called on.
        other: The operand to check.
    """
    if not isinstance(other, (SetVar, ArrayVar, *_OTHER_SET_TYPES)):
        raise_unsupported_operand_types(operation, (type(this), type(other)))


class SetVar(Var[SET_VAR_TYPE], python_types=(set, frozenset)):
    """Base class for immutable set vars."""

    if TYPE_CHECKING:

        @overload
        def contains(self, other: Any) -> BooleanVar: ...

        @overload
        @deprecated(_ARRAY_OPERATION_REASON)
        def contains(self, other: Any, field: StringVar | str) -> BooleanVar: ...

        def contains(
            self, other: Any, field: StringVar | str | None = None
        ) -> BooleanVar:
            """Check if the set contains an element.

            Args:
                other: The element to check for.
                field: Deprecated: the field of an object element to compare.

            Returns:
                Whether the set contains the element.
            """
            ...

    else:

        def contains(
            self, other: Any, field: StringVar | str | None = None
        ) -> BooleanVar:
            """Check if the set contains an element.

            Args:
                other: The element to check for.
                field: Deprecated: the field of an object element to compare.

            Returns:
                Whether the set contains the element.
            """
            if field is None:
                return set_contains_operation(self, other)
            _deprecate_array_operation("contains(field)")
            return self.to_array().contains(other, field)

    has = contains

    def length(self) -> NumberVar[int]:
        """Get the number of elements in the set.

        Returns:
            The number of elements.
        """
        return set_length_operation(self)

    size = length

    def union(self, other: Any) -> SetVar[SET_VAR_TYPE]:
        """Get the elements in this set or the other.

        Args:
            other: The other set or array.

        Returns:
            The union of the two sets.
        """
        _check_other("union", self, other)
        return set_union_operation(self, other)  # ty:ignore[invalid-explicit-return]

    def intersection(self, other: Any) -> SetVar[SET_VAR_TYPE]:
        """Get the elements in both this set and the other.

        Args:
            other: The other set or array.

        Returns:
            The intersection of the two sets.
        """
        _check_other("intersection", self, other)
        return set_intersection_operation(self, other)  # ty:ignore[invalid-explicit-return]

    def difference(self, other: Any) -> SetVar[SET_VAR_TYPE]:
        """Get the elements in this set but not in the other.

        Args:
            other: The other set or array.

        Returns:
            The difference of the two sets.
        """
        _check_other("difference", self, other)
        return set_difference_operation(self, other)  # ty:ignore[invalid-explicit-return]

    def symmetric_difference(self, other: Any) -> SetVar[SET_VAR_TYPE]:
        """Get the elements in exactly one of this set and the other.

        Args:
            other: The other set or array.

        Returns:
            The symmetric difference of the two sets.
        """
        _check_other("symmetric_difference", self, other)
        return set_symmetric_difference_operation(self, other)  # ty:ignore[invalid-explicit-return]

    def issubset(self, other: Any) -> BooleanVar:
        """Check if every element of this set is in the other.

        Args:
            other: The other set or array.

        Returns:
            Whether this set is a subset of the other.
        """
        _check_other("issubset", self, other)
        return set_issubset_operation(self, other)

    def issuperset(self, other: Any) -> BooleanVar:
        """Check if every element of the other is in this set.

        Args:
            other: The other set or array.

        Returns:
            Whether this set is a superset of the other.
        """
        _check_other("issuperset", self, other)
        return set_issuperset_operation(self, other)

    def isdisjoint(self, other: Any) -> BooleanVar:
        """Check if this set and the other have no element in common.

        Args:
            other: The other set or array.

        Returns:
            Whether the two sets are disjoint.
        """
        _check_other("isdisjoint", self, other)
        return set_isdisjoint_operation(self, other)

    @overload
    def to_array(
        self: SetVar[set[SET_ELEMENT]] | SetVar[frozenset[SET_ELEMENT]],
    ) -> ArrayVar[Sequence[SET_ELEMENT]]: ...

    @overload
    def to_array(self) -> ArrayVar[Sequence[Any]]: ...

    def to_array(self) -> ArrayVar:
        """View the set as an array, for rx.foreach and array operations.

        The frontend value is already an array, so for a set that cannot be
        None this only changes the type. An optional set is viewed as an empty
        array while it holds None, as every set operation treats None as an
        empty set.

        Returns:
            The set as an array var.
        """
        array = (
            array_or_empty_operation(self)
            if types.is_optional(self._var_type)
            else self
        )
        return array.to(
            ArrayVar,
            Sequence[_determine_value_of_array_index(self._var_type)],  # ty:ignore[invalid-type-form]
        )

    if TYPE_CHECKING:

        @deprecated(_ARRAY_OPERATION_REASON)
        def __radd__(self, other: ArrayVar) -> ArrayVar:
            """Concatenate an array with the set as an array (deprecated, use to_array).

            Args:
                other: The array.

            Returns:
                The concatenated array.
            """
            ...

    else:

        def __radd__(self, other: ArrayVar) -> ArrayVar:
            """Concatenate an array with the set as an array (deprecated, use to_array).

            Args:
                other: The array.

            Returns:
                The concatenated array.
            """
            _deprecate_array_operation("__radd__")
            return other + self.to_array()

    if TYPE_CHECKING:

        @deprecated(_ARRAY_OPERATION_REASON)
        def __getitem__(self, i: Any) -> Var:
            """Index the set as an array (deprecated, use to_array).

            Args:
                i: The index or slice.

            Returns:
                The element or slice.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def __add__(self, other: Any) -> ArrayVar:
            """Concatenate the set as an array (deprecated, use to_array).

            Args:
                other: The other array.

            Returns:
                The concatenated array.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def __mul__(self, other: Any) -> ArrayVar:
            """Repeat the set as an array (deprecated, use to_array).

            Args:
                other: The number of repetitions.

            Returns:
                The repeated array.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def join(self, sep: Any = "") -> Var:
            """Join the set as an array (deprecated, use to_array).

            Args:
                sep: The separator between elements.

            Returns:
                The joined string.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def reverse(self) -> ArrayVar:
            """Reverse the set as an array (deprecated, use to_array).

            Returns:
                The reversed array.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def pluck(self, field: Any) -> ArrayVar:
            """Pluck a field from the set as an array (deprecated, use to_array).

            Args:
                field: The field to pluck.

            Returns:
                The plucked array.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def map(self, fn: Any) -> Var:
            """Map over the set as an array (deprecated, use to_array).

            Args:
                fn: The function to apply.

            Returns:
                The mapped array.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def foreach(self, fn: Any) -> Var:
            """Map over the set as an array (deprecated, use to_array).

            Args:
                fn: The function to apply.

            Returns:
                The mapped array.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def filter(self, fn: Any = None) -> ArrayVar:
            """Filter the set as an array (deprecated, use to_array).

            Args:
                fn: The predicate.

            Returns:
                The filtered array.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def reduce(self, fn: Any, initial: Any = ...) -> Var:
            """Reduce the set as an array (deprecated, use to_array).

            Args:
                fn: The reducer.
                initial: The initial accumulator.

            Returns:
                The reduced value.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def flat_map(self, fn: Any) -> Var:
            """Flat-map over the set as an array (deprecated, use to_array).

            Args:
                fn: The function to apply.

            Returns:
                The flattened array.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def __lt__(self, other: Any) -> BooleanVar:
            """Compare the set as an array (deprecated, use to_array).

            Args:
                other: The other array.

            Returns:
                The comparison.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def __le__(self, other: Any) -> BooleanVar:
            """Compare the set as an array (deprecated, use to_array).

            Args:
                other: The other array.

            Returns:
                The comparison.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def __gt__(self, other: Any) -> BooleanVar:
            """Compare the set as an array (deprecated, use to_array).

            Args:
                other: The other array.

            Returns:
                The comparison.
            """
            ...

        @deprecated(_ARRAY_OPERATION_REASON)
        def __ge__(self, other: Any) -> BooleanVar:
            """Compare the set as an array (deprecated, use to_array).

            Args:
                other: The other array.

            Returns:
                The comparison.
            """
            ...

    else:
        __getitem__ = _deprecated_array_operation("__getitem__")
        __add__ = _deprecated_array_operation("__add__")
        __mul__ = _deprecated_array_operation("__mul__")
        __rmul__ = __mul__
        join = _deprecated_array_operation("join")
        reverse = _deprecated_array_operation("reverse")
        pluck = _deprecated_array_operation("pluck")
        map = _deprecated_array_operation("map")
        foreach = _deprecated_array_operation("foreach")
        filter = _deprecated_array_operation("filter")
        reduce = _deprecated_array_operation("reduce")
        flat_map = _deprecated_array_operation("flat_map")
        __lt__ = _deprecated_array_operation("__lt__")
        __le__ = _deprecated_array_operation("__le__")
        __gt__ = _deprecated_array_operation("__gt__")
        __ge__ = _deprecated_array_operation("__ge__")


@var_operation
def set_contains_operation(
    haystack: SetVar, needle: Any | Var
) -> CustomVarOperationReturn[bool]:
    """Check if a set contains an element.

    Args:
        haystack: The set to check.
        needle: The element to check for.

    Returns:
        The set contains operation.
    """
    return _set_helper_operation("pySetHas", haystack, needle, var_type=bool)


@var_operation
def set_match_operation(subject: Var, cases: ArrayVar) -> CustomVarOperationReturn[Any]:
    """Swap an ``rx.match`` subject for the first set case it equals.

    ``rx.match`` compares the JSON of the subject with the JSON of each case,
    and a set serializes in its iteration order, so a subject equal to a set
    case takes that case's form before the comparison.

    Args:
        subject: The match subject.
        cases: The set cases of the match.

    Returns:
        The set match operation.
    """
    return _set_helper_operation(
        "pySetMatch", subject, cases, var_type=subject._var_type
    )


@var_operation
def set_length_operation(value: SetVar) -> CustomVarOperationReturn[int]:
    """Get the number of elements in a set.

    Args:
        value: The set.

    Returns:
        The set length operation.
    """
    return var_operation_return(
        js_expression=f"{value.to_array()!s}.length", var_type=int
    )


@var_operation
def set_union_operation(
    lhs: SetVar[SET_VAR_TYPE], rhs: SetVar | ArrayVar
) -> CustomVarOperationReturn[SET_VAR_TYPE]:
    """Get the union of two sets.

    Args:
        lhs: The left-hand side set.
        rhs: The right-hand side set or array.

    Returns:
        The set union operation.
    """
    return _set_helper_operation(
        "pySetUnion", lhs, rhs, var_type=_combined_set_type(lhs, rhs)
    )


@var_operation
def set_intersection_operation(
    lhs: SetVar[SET_VAR_TYPE], rhs: SetVar | ArrayVar
) -> CustomVarOperationReturn[SET_VAR_TYPE]:
    """Get the intersection of two sets.

    Args:
        lhs: The left-hand side set.
        rhs: The right-hand side set or array.

    Returns:
        The set intersection operation.
    """
    return _set_helper_operation(
        "pySetIntersection",
        lhs,
        rhs,
        var_type=types.value_inside_optional(lhs._var_type),
    )


@var_operation
def set_difference_operation(
    lhs: SetVar[SET_VAR_TYPE], rhs: SetVar | ArrayVar
) -> CustomVarOperationReturn[SET_VAR_TYPE]:
    """Get the elements of a set that are not in another.

    Args:
        lhs: The left-hand side set.
        rhs: The right-hand side set or array.

    Returns:
        The set difference operation.
    """
    return _set_helper_operation(
        "pySetDifference",
        lhs,
        rhs,
        var_type=types.value_inside_optional(lhs._var_type),
    )


@var_operation
def set_symmetric_difference_operation(
    lhs: SetVar[SET_VAR_TYPE], rhs: SetVar | ArrayVar
) -> CustomVarOperationReturn[SET_VAR_TYPE]:
    """Get the elements in exactly one of two sets.

    Args:
        lhs: The left-hand side set.
        rhs: The right-hand side set or array.

    Returns:
        The set symmetric difference operation.
    """
    return _set_helper_operation(
        "pySetSymmetricDifference", lhs, rhs, var_type=_combined_set_type(lhs, rhs)
    )


@var_operation
def set_issubset_operation(
    lhs: SetVar, rhs: SetVar | ArrayVar
) -> CustomVarOperationReturn[bool]:
    """Check if every element of a set is in another.

    Args:
        lhs: The left-hand side set.
        rhs: The right-hand side set or array.

    Returns:
        The set issubset operation.
    """
    return _set_helper_operation("pySetIsSubset", lhs, rhs, var_type=bool)


@var_operation
def set_issuperset_operation(
    lhs: SetVar, rhs: SetVar | ArrayVar
) -> CustomVarOperationReturn[bool]:
    """Check if a set contains every element of another.

    Args:
        lhs: The left-hand side set.
        rhs: The right-hand side set or array.

    Returns:
        The set issuperset operation.
    """
    return _set_helper_operation("pySetIsSubset", rhs, lhs, var_type=bool)


@var_operation
def set_isdisjoint_operation(
    lhs: SetVar, rhs: SetVar | ArrayVar
) -> CustomVarOperationReturn[bool]:
    """Check if two sets have no element in common.

    Args:
        lhs: The left-hand side set.
        rhs: The right-hand side set or array.

    Returns:
        The set isdisjoint operation.
    """
    return _set_helper_operation("pySetIsDisjoint", lhs, rhs, var_type=bool)


def _ordered(value: set | frozenset) -> list:
    """Order the elements of a set literal, so it compiles the same way every run.

    Args:
        value: The set to order.

    Returns:
        The sorted elements, or the set's own order when they do not compare.
    """
    try:
        return sorted(value)
    except TypeError:
        return list(value)


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class LiteralSetVar(CachedVarOperation, LiteralVar[SET_VAR_TYPE], SetVar[SET_VAR_TYPE]):
    """Base class for immutable literal set vars."""

    _var_value: set[Var | Any] | frozenset[Var | Any] = dataclasses.field(
        default_factory=frozenset
    )

    @cached_property_no_lock
    def _cached_var_name(self) -> str:
        """The name of the var.

        Returns:
            The name of the var.
        """
        return (
            "["
            + ", ".join([
                str(LiteralVar.create(element)) for element in _ordered(self._var_value)
            ])
            + "]"
        )

    @classmethod
    def _get_all_var_data_without_creating_var(
        cls, value: set | frozenset
    ) -> VarData | None:
        """Get all the VarData associated with the Var without creating a Var.

        Args:
            value: The value to get the VarData for.

        Returns:
            The VarData associated with the Var.
        """
        return _literal_elements_var_data(value)

    @cached_property_no_lock
    def _cached_get_all_var_data(self) -> VarData | None:
        """Get all the VarData associated with the Var.

        Returns:
            The VarData associated with the Var.
        """
        return VarData.merge(
            _literal_elements_var_data(self._var_value), self._var_data
        )

    def json(self) -> str:
        """Get the JSON representation of the var.

        Returns:
            The JSON representation of the var.
        """
        return _literal_elements_json(_ordered(self._var_value))

    @classmethod
    def create(
        cls,
        value: OTHER_SET_VAR_TYPE,
        _var_type: type[OTHER_SET_VAR_TYPE] | None = None,
        _var_data: VarData | None = None,
    ) -> LiteralSetVar[OTHER_SET_VAR_TYPE]:
        """Create a var from a set value.

        Args:
            value: The value to create the var from.
            _var_type: The type of the var.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The var.
        """
        return LiteralSetVar(
            _js_expr="",
            _var_type=figure_out_type(value) if _var_type is None else _var_type,
            _var_data=_var_data,
            _var_value=value,
        )
