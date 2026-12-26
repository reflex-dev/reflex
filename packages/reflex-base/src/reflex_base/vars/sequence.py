"""Collection of string classes and utilities."""

from __future__ import annotations

import collections.abc
import dataclasses
import decimal
import inspect
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from functools import lru_cache
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Literal,
    TypeVar,
    cast,
    get_args,
    overload,
)

from typing_extensions import TypeVar as TypingExtensionsTypeVar

from reflex_base import constants
from reflex_base.constants.base import REFLEX_VAR_OPENING_TAG, Dirs
from reflex_base.utils import console, serializers, types
from reflex_base.utils.exceptions import VarTypeError, VarValueError
from reflex_base.utils.imports import ImportDict, ImportVar
from reflex_base.utils.types import GenericType, get_origin, unionize

from .base import (
    CachedVarOperation,
    CustomVarOperationReturn,
    LiteralVar,
    ToOperation,
    Var,
    VarData,
    _global_vars,
    cached_property_no_lock,
    figure_out_type,
    get_unique_variable_name,
    var_operation,
    var_operation_return,
)
from .number import (
    _IS_TRUE_IMPORT,
    _PY_ROUND_IMPORT,
    BooleanVar,
    LiteralNumberVar,
    NumberVar,
    boolify,
    raise_unsupported_operand_types,
    ternary_operation,
)

if TYPE_CHECKING:
    from typing_extensions import deprecated

    from .base import DATACLASS_TYPE, SQLA_TYPE
    from .function import FunctionVar
    from .object import ObjectVar

ARRAY_VAR_TYPE = TypeVar("ARRAY_VAR_TYPE", bound=Sequence, covariant=True)
OTHER_ARRAY_VAR_TYPE = TypeVar("OTHER_ARRAY_VAR_TYPE", bound=Sequence, covariant=True)
MAPPING_VAR_TYPE = TypeVar("MAPPING_VAR_TYPE", bound=Mapping, covariant=True)

OTHER_TUPLE = TypeVar("OTHER_TUPLE")

INNER_ARRAY_VAR = TypeVar("INNER_ARRAY_VAR")


KEY_TYPE = TypeVar("KEY_TYPE")
VALUE_TYPE = TypeVar("VALUE_TYPE")

# The format specifiers str.__format__ accepts: [[fill]align][0][width][.precision][s]
_STRING_FORMAT_SPEC = re.compile(
    r"(?:(?P<fill>.)?(?P<align>[<>^]))?(?P<zero>0)?(?P<width>[0-9]+)?(?:\.(?P<precision>[0-9]+))?s?",
    re.DOTALL,
)


class ArrayVar(Var[ARRAY_VAR_TYPE], python_types=Sequence):
    """Base class for immutable array vars."""

    def _or_empty(self) -> ArrayVar:
        """View an optional array as an empty array while it holds None.

        Returns:
            The array, guarded against None if its type allows None.
        """
        if types.is_optional(self._var_type):
            return array_or_empty_operation(self)
        return self

    def join(self, sep: StringVar | str = "") -> StringVar:
        """Join the elements of the array.

        Args:
            sep: The separator between elements.

        Returns:
            The joined elements.
        """
        if not isinstance(sep, (StringVar, str)):
            raise_unsupported_operand_types("join", (type(self), type(sep)))
        if (
            isinstance(self, LiteralArrayVar)
            and (
                len(
                    args := [
                        x
                        for x in self._var_value
                        if isinstance(x, (LiteralStringVar, str))
                    ]
                )
                == len(self._var_value)
            )
            and isinstance(sep, (LiteralStringVar, str))
        ):
            sep_str = sep._var_value if isinstance(sep, LiteralStringVar) else sep
            return LiteralStringVar.create(
                sep_str.join(
                    i._var_value if isinstance(i, LiteralStringVar) else i for i in args
                )
            )
        return array_join_operation(self._or_empty(), sep)

    def reverse(self) -> ArrayVar[ARRAY_VAR_TYPE]:
        """Reverse the array.

        Returns:
            The reversed array.
        """
        return array_reverse_operation(self._or_empty())

    def __add__(self, other: ArrayVar[ARRAY_VAR_TYPE]) -> ArrayVar[ARRAY_VAR_TYPE]:
        """Concatenate two arrays.

        Parameters:
            other: The other array to concatenate.

        Returns:
            ArrayConcatOperation: The concatenation of the two arrays.
        """
        if not isinstance(other, ArrayVar):
            from .set import SetVar

            if isinstance(other, SetVar):
                return other.__radd__(self)
            raise_unsupported_operand_types("+", (type(self), type(other)))

        return array_concat_operation(self._or_empty(), other._or_empty())

    @overload
    def __getitem__(self, i: slice) -> ArrayVar[ARRAY_VAR_TYPE]: ...

    @overload
    def __getitem__(
        self: (
            ArrayVar[tuple[int, OTHER_TUPLE]]
            | ArrayVar[tuple[float, OTHER_TUPLE]]
            | ArrayVar[tuple[int | float, OTHER_TUPLE]]
        ),
        i: Literal[0, -2],
    ) -> NumberVar: ...

    @overload
    def __getitem__(
        self: ArrayVar[tuple[Any, bool]], i: Literal[1, -1]
    ) -> BooleanVar: ...

    @overload
    def __getitem__(
        self: (
            ArrayVar[tuple[Any, int]]
            | ArrayVar[tuple[Any, float]]
            | ArrayVar[tuple[Any, int | float]]
        ),
        i: Literal[1, -1],
    ) -> NumberVar: ...

    @overload
    def __getitem__(  # pyright: ignore [reportOverlappingOverload]
        self: ArrayVar[tuple[str, Any]], i: Literal[0, -2]
    ) -> StringVar: ...

    @overload
    def __getitem__(
        self: ArrayVar[tuple[Any, str]], i: Literal[1, -1]
    ) -> StringVar: ...

    @overload
    def __getitem__(
        self: ArrayVar[tuple[bool, Any]], i: Literal[0, -2]
    ) -> BooleanVar: ...

    @overload
    def __getitem__(
        self: ArrayVar[Sequence[bool]], i: int | NumberVar
    ) -> BooleanVar: ...

    @overload
    def __getitem__(
        self: (
            ArrayVar[Sequence[int]]
            | ArrayVar[Sequence[float]]
            | ArrayVar[Sequence[int | float]]
        ),
        i: int | NumberVar,
    ) -> NumberVar: ...

    @overload
    def __getitem__(self: ArrayVar[Sequence[str]], i: int | NumberVar) -> StringVar: ...

    @overload
    def __getitem__(
        self: ArrayVar[Sequence[OTHER_ARRAY_VAR_TYPE]],
        i: int | NumberVar,
    ) -> ArrayVar[OTHER_ARRAY_VAR_TYPE]: ...

    @overload
    def __getitem__(
        self: ArrayVar[Sequence[MAPPING_VAR_TYPE]],
        i: int | NumberVar,
    ) -> ObjectVar[MAPPING_VAR_TYPE]: ...

    @overload
    def __getitem__(
        self: ArrayVar[Sequence[SQLA_TYPE]],
        i: int | NumberVar,
    ) -> ObjectVar[SQLA_TYPE]: ...

    @overload
    def __getitem__(
        self: ArrayVar[Sequence[DATACLASS_TYPE]],
        i: int | NumberVar,
    ) -> ObjectVar[DATACLASS_TYPE]: ...

    @overload
    def __getitem__(self, i: int | NumberVar) -> Var: ...

    def __getitem__(self, i: Any) -> ArrayVar[ARRAY_VAR_TYPE] | Var:
        """Get a slice of the array.

        Args:
            i: The slice.

        Returns:
            The array slice operation.
        """
        if isinstance(i, slice):
            return ArraySliceOperation.create(self._or_empty(), i)
        if not isinstance(i, (int, NumberVar)) or (
            isinstance(i, NumberVar) and i._is_strict_float()
        ):
            raise_unsupported_operand_types("[]", (type(self), type(i)))
        return array_item_operation(self, i)

    def length(self) -> NumberVar[int]:
        """Get the length of the array.

        Returns:
            The length of the array.
        """
        return array_length_operation(self._or_empty())

    @overload
    @classmethod
    def range(cls, stop: int | NumberVar, /) -> ArrayVar[list[int]]: ...

    @overload
    @classmethod
    def range(
        cls,
        start: int | NumberVar,
        end: int | NumberVar,
        step: int | NumberVar = 1,
        /,
    ) -> ArrayVar[list[int]]: ...

    @overload
    @classmethod
    def range(
        cls,
        first_endpoint: int | NumberVar,
        second_endpoint: int | NumberVar | None = None,
        step: int | NumberVar | None = None,
    ) -> ArrayVar[list[int]]: ...

    @classmethod
    def range(
        cls,
        first_endpoint: int | NumberVar,
        second_endpoint: int | NumberVar | None = None,
        step: int | NumberVar | None = None,
    ) -> ArrayVar[list[int]]:
        """Create a range of numbers.

        Args:
            first_endpoint: The end of the range if second_endpoint is not provided, otherwise the start of the range.
            second_endpoint: The end of the range.
            step: The step of the range. Omitted and zero steps use 1.

        Returns:
            The range of numbers.
        """
        if any(
            not isinstance(i, (int, NumberVar))
            for i in (first_endpoint, second_endpoint, step)
            if i is not None
        ):
            raise_unsupported_operand_types(
                "range", (type(first_endpoint), type(second_endpoint), type(step))
            )
        if second_endpoint is None:
            start = 0
            end = first_endpoint
        else:
            start = first_endpoint
            end = second_endpoint

        return array_range_operation(start, end, 1 if step is None else step)

    @overload
    def contains(self, other: Any) -> BooleanVar: ...

    @overload
    def contains(self, other: Any, field: StringVar | str) -> BooleanVar: ...

    def contains(self, other: Any, field: Any = None) -> BooleanVar:
        """Check if the array contains an element.

        Args:
            other: The element to check for.
            field: The field to check.

        Returns:
            The array contains operation.
        """
        if field is not None:
            if not isinstance(field, (StringVar, str)):
                raise_unsupported_operand_types("contains", (type(self), type(field)))
            return array_contains_field_operation(self._or_empty(), other, field)
        return array_contains_operation(self._or_empty(), other)

    def pluck(self, field: StringVar | str) -> ArrayVar:
        """Pluck a field from the array.

        Args:
            field: The field to pluck from the array.

        Returns:
            The array pluck operation.
        """
        return array_pluck_operation(self._or_empty(), field)

    def __mul__(self, other: NumberVar | int) -> ArrayVar[ARRAY_VAR_TYPE]:
        """Multiply the sequence by a number or integer.

        Parameters:
            other: The number or integer to multiply the sequence by.

        Returns:
            ArrayVar[ARRAY_VAR_TYPE]: The result of multiplying the sequence by the given number or integer.
        """
        if not isinstance(other, (NumberVar, int)) or (
            isinstance(other, NumberVar) and other._is_strict_float()
        ):
            raise_unsupported_operand_types("*", (type(self), type(other)))

        return repeat_array_operation(self._or_empty(), other)

    __rmul__ = __mul__

    @overload
    def __lt__(self, other: ArrayVar[ARRAY_VAR_TYPE]) -> BooleanVar: ...

    @overload
    def __lt__(self, other: list | tuple) -> BooleanVar: ...

    def __lt__(self, other: Any):
        """Check if the array is less than another array.

        Args:
            other: The other array.

        Returns:
            The array less than operation.
        """
        if not isinstance(other, (ArrayVar, list, tuple)):
            if (
                reflected := _reflect_set_comparison(other, "__gt__", self)
            ) is not None:
                return reflected
            raise_unsupported_operand_types("<", (type(self), type(other)))

        return array_lt_operation(self, other)

    @overload
    def __gt__(self, other: ArrayVar[ARRAY_VAR_TYPE]) -> BooleanVar: ...

    @overload
    def __gt__(self, other: list | tuple) -> BooleanVar: ...

    def __gt__(self, other: Any):
        """Check if the array is greater than another array.

        Args:
            other: The other array.

        Returns:
            The array greater than operation.
        """
        if not isinstance(other, (ArrayVar, list, tuple)):
            if (
                reflected := _reflect_set_comparison(other, "__lt__", self)
            ) is not None:
                return reflected
            raise_unsupported_operand_types(">", (type(self), type(other)))

        return array_gt_operation(self, other)

    @overload
    def __le__(self, other: ArrayVar[ARRAY_VAR_TYPE]) -> BooleanVar: ...

    @overload
    def __le__(self, other: list | tuple) -> BooleanVar: ...

    def __le__(self, other: Any):
        """Check if the array is less than or equal to another array.

        Args:
            other: The other array.

        Returns:
            The array less than or equal operation.
        """
        if not isinstance(other, (ArrayVar, list, tuple)):
            if (
                reflected := _reflect_set_comparison(other, "__ge__", self)
            ) is not None:
                return reflected
            raise_unsupported_operand_types("<=", (type(self), type(other)))

        return array_le_operation(self, other)

    @overload
    def __ge__(self, other: ArrayVar[ARRAY_VAR_TYPE]) -> BooleanVar: ...

    @overload
    def __ge__(self, other: list | tuple) -> BooleanVar: ...

    def __ge__(self, other: Any):
        """Check if the array is greater than or equal to another array.

        Args:
            other: The other array.

        Returns:
            The array greater than or equal operation.
        """
        if not isinstance(other, (ArrayVar, list, tuple)):
            if (
                reflected := _reflect_set_comparison(other, "__le__", self)
            ) is not None:
                return reflected
            raise_unsupported_operand_types(">=", (type(self), type(other)))

        return array_ge_operation(self, other)

    def _element_placeholder(self) -> Var:
        """Create a placeholder var typed like this array's elements.

        Returns:
            A var with a unique name and the array's element type.
        """
        element_type = self[Var("").to(NumberVar, int)]._var_type
        return Var(
            _js_expr=get_unique_variable_name(),
            _var_type=element_type,
        ).guess_type()

    def _trace_element_fn(
        self, fn: Any, operation_name: str
    ) -> tuple[tuple[str, ...], Var]:
        """Call fn with a placeholder element to get function arg names and return expression.

        Args:
            fn: The function to trace, taking at most one argument.
            operation_name: The name of the calling operation, for error messages.

        Returns:
            A tuple of the function's argument names and its return expression.

        Raises:
            VarTypeError: If the function takes more than one argument.
        """
        if not callable(fn):
            raise_unsupported_operand_types(operation_name, (type(self), type(fn)))
        num_args = len(inspect.signature(fn).parameters)
        if num_args > 1:
            msg = f"The function passed to {operation_name} should take at most one argument."
            raise VarTypeError(msg)
        if num_args == 0:
            return (), Var.create(fn())
        element = self._element_placeholder()
        return (element._js_expr,), Var.create(fn(element))

    def map(self, fn: Any):
        """Apply a function to each element of the array.

        Args:
            fn: The function to apply, taking at most one argument.

        Returns:
            The array after applying the function.
        """
        from .function import ArgsFunctionOperation

        args, return_expr = self._trace_element_fn(fn, "map")
        return map_array_operation(
            self._or_empty(), ArgsFunctionOperation.create(args, return_expr)
        )

    if TYPE_CHECKING:

        @deprecated("Use `ArrayVar.map` instead.")
        def foreach(self, fn: Any) -> Var[list[Any]]:
            """Apply a function to each element of the array (deprecated, use map).

            Args:
                fn: The function to apply, taking at most one argument.

            Returns:
                The array after applying the function.
            """
            ...

    else:

        def foreach(self, fn: Any):
            """Apply a function to each element of the array (deprecated, use map).

            Args:
                fn: The function to apply, taking at most one argument.

            Returns:
                The array after applying the function.
            """
            console.deprecate(
                feature_name="ArrayVar.foreach",
                reason="Use ArrayVar.map instead.",
                deprecation_version="0.9.7",
                removal_version="1.0",
            )
            return self.map(fn)

    def filter(self, fn: Any = None):
        """Filter the array to the elements for which fn returns a truthy value.

        Truthiness follows Python semantics: 0, empty strings, empty arrays,
        and empty objects are falsy.

        Args:
            fn: The predicate, taking at most one argument. If None, filter by the truthiness of the elements themselves, like ``filter(None, xs)``.

        Returns:
            The filtered array.
        """
        from .function import ArgsFunctionOperation, FunctionVar

        if fn is None:
            predicate = Var(
                _js_expr="isTrue",
                _var_data=VarData(imports=_IS_TRUE_IMPORT),
            ).to(FunctionVar)
        else:
            args, return_expr = self._trace_element_fn(fn, "filter")
            if not isinstance(return_expr, BooleanVar):
                return_expr = boolify(return_expr)
            predicate = ArgsFunctionOperation.create(args, return_expr)
        return filter_array_operation(self._or_empty(), predicate)

    def reduce(self, fn: Any, initial: Any = types.Unset()):
        """Reduce the array to a single value, like functools.reduce.

        The reducer is applied from left to right. When initial is not
        provided, the first element is the initial accumulator, and reducing
        an empty array raises a TypeError at runtime.

        Args:
            fn: The reducer, taking the accumulator and the current element.
            initial: The initial accumulator value.

        Returns:
            The reduced value.

        Raises:
            VarTypeError: If the function does not take exactly two arguments.
        """
        from .function import ArgsFunctionOperation

        if not callable(fn):
            raise_unsupported_operand_types("reduce", (type(self), type(fn)))
        if len(inspect.signature(fn).parameters) != 2:
            msg = "The function passed to reduce should take exactly two arguments (accumulator, element)."
            raise VarTypeError(msg)

        element = self._element_placeholder()
        initial_var = None if isinstance(initial, types.Unset) else Var.create(initial)
        accumulator_type = (
            element._var_type if initial_var is None else initial_var._var_type
        )
        accumulator = Var(
            _js_expr=get_unique_variable_name(),
            _var_type=accumulator_type,
        ).guess_type()
        return_expr = Var.create(fn(accumulator, element))
        function_var = ArgsFunctionOperation.create(
            (accumulator._js_expr, element._js_expr),
            return_expr,
            _var_type=Callable[
                [accumulator_type, element._var_type], return_expr._var_type
            ],
        )
        if initial_var is None:
            return reduce_array_operation(self._or_empty(), function_var)
        return reduce_array_operation(self._or_empty(), function_var, initial_var)

    def flat_map(self, fn: Any):
        """Apply a function to each element of the array and flatten the results.

        Each result is flattened one level, iterating it the way Python
        does: arrays yield their elements, strings yield characters, and
        objects yield their keys. A non-iterable result raises a TypeError
        at runtime.

        Args:
            fn: The function to apply, taking at most one argument.

        Returns:
            The flattened array of the mapped results.
        """
        from .function import ArgsFunctionOperation

        args, return_expr = self._trace_element_fn(fn, "flat_map")
        return flat_map_array_operation(
            self._or_empty(), ArgsFunctionOperation.create(args, return_expr)
        )


def _reflect_set_comparison(
    other: Any, reflected: str, array: ArrayVar
) -> BooleanVar | None:
    """Reflect an array comparison onto a set operand.

    A set var compares as its array view with a deprecation warning, so
    ``array < set`` is ``set > array`` on the set's deprecated path.

    Args:
        other: The right-hand operand.
        reflected: The name of the reflected comparison on the set.
        array: The left-hand array.

    Returns:
        The comparison, or None if the operand is not a set var.
    """
    from .set import SetVar

    if isinstance(other, SetVar):
        return getattr(other, reflected)(array)
    return None


def _literal_elements_var_data(elements: Iterable) -> VarData | None:
    """Merge the VarData of the elements of a literal collection.

    Args:
        elements: The elements of the collection.

    Returns:
        The merged VarData, or None if no element carries any.
    """
    return VarData.merge(*[
        LiteralVar._get_all_var_data_without_creating_var_dispatch(element)
        for element in elements
    ])


def _literal_elements_json(elements: Iterable) -> str:
    """Render the elements of a literal collection as a JSON array.

    Args:
        elements: The elements of the collection.

    Returns:
        The JSON array.

    Raises:
        TypeError: If an element is not a LiteralVar.
    """
    rendered = []
    for element in elements:
        element_var = LiteralVar.create(element)
        if not isinstance(element_var, LiteralVar):
            msg = f"Array elements must be of type LiteralVar, not {type(element_var)}"
            raise TypeError(msg)
        rendered.append(element_var.json())

    return "[" + ", ".join(rendered) + "]"


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class LiteralArrayVar(
    CachedVarOperation, LiteralVar[ARRAY_VAR_TYPE], ArrayVar[ARRAY_VAR_TYPE]
):
    """Base class for immutable literal array vars."""

    _var_value: Sequence[Var | Any] = dataclasses.field(default=())

    @cached_property_no_lock
    def _cached_var_name(self) -> str:
        """The name of the var.

        Returns:
            The name of the var.
        """
        return (
            "["
            + ", ".join([
                str(LiteralVar.create(element)) for element in self._var_value
            ])
            + "]"
        )

    @classmethod
    def _get_all_var_data_without_creating_var(cls, value: Iterable) -> VarData | None:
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
        return _literal_elements_json(self._var_value)

    @classmethod
    def create(
        cls,
        value: OTHER_ARRAY_VAR_TYPE,
        _var_type: type[OTHER_ARRAY_VAR_TYPE] | None = None,
        _var_data: VarData | None = None,
    ) -> LiteralArrayVar[OTHER_ARRAY_VAR_TYPE]:
        """Create a var from a string value.

        Args:
            value: The value to create the var from.
            _var_type: The type of the var.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The var.
        """
        if _var_type is None:
            _var_type = figure_out_type(value)
        # Compiled output embeds the literal; a set's order varies with the
        # hash seed, so it is sorted once here, not on the delta path.
        elements: Any = (
            serializers.sorted_set(value) if isinstance(value, set) else value
        )
        return LiteralArrayVar(
            _js_expr="",
            _var_type=_var_type,
            _var_data=_var_data,
            _var_value=elements,
        )


STRING_TYPE = TypingExtensionsTypeVar("STRING_TYPE", default=str, covariant=True)


class StringVar(Var[STRING_TYPE], python_types=str):
    """Base class for immutable string vars."""

    def _or_empty(self) -> StringVar[Any]:
        """View an optional string as an empty string while it holds None.

        Returns:
            The string, guarded against None if its type allows None.
        """
        var_type = self._var_type
        # Most strings are plain ``str``: skip the union check for them.
        if var_type is str or not types.is_optional(var_type):
            return self
        return string_or_empty_operation(self)

    def __format__(self, format_spec: str) -> str:
        """Format the string, as Python's str.__format__ does.

        Args:
            format_spec: The format specifier.

        Returns:
            The formatted string.

        Raises:
            VarValueError: If Python does not accept the format specifier for a string.
        """
        if not format_spec:
            return super().__format__(format_spec)

        match = _STRING_FORMAT_SPEC.fullmatch(format_spec)
        if match is None:
            msg = (
                f"Invalid format specifier '{format_spec}' for object of type 'StringVar'. "
                "It is only supported to use a fill, an alignment ('<', '>' or '^'), a width and a precision."
            )
            raise VarValueError(msg)

        string = self._or_empty()
        if (precision := match["precision"]) is not None:
            string = string[: int(precision)]
        if width := int(match["width"] or 0):
            fill = LiteralStringVar.create(match["fill"] or match["zero"] or " ")
            padding = width - string.length()
            align = match["align"]
            if align == ">":
                string = fill * padding + string
            elif align == "^":
                left = padding // 2
                string = fill * left + string + fill * (padding - left)
            else:
                string += fill * padding
        return f"{string}"

    def __add__(self, other: StringVar | str) -> ConcatVarOperation:
        """Concatenate two strings.

        Args:
            other: The other string.

        Returns:
            The string concatenation operation.
        """
        if not isinstance(other, (StringVar, str)):
            raise_unsupported_operand_types("+", (type(self), type(other)))

        return ConcatVarOperation.create(self, other)

    def __radd__(self, other: StringVar | str) -> ConcatVarOperation:
        """Concatenate two strings.

        Args:
            other: The other string.

        Returns:
            The string concatenation operation.
        """
        if not isinstance(other, (StringVar, str)):
            raise_unsupported_operand_types("+", (type(other), type(self)))

        return ConcatVarOperation.create(other, self)

    def __mul__(self, other: NumberVar | int) -> StringVar:
        """Multiply the sequence by a number or an integer.

        Args:
            other: The number or integer to multiply the sequence by.

        Returns:
            StringVar: The resulting sequence after multiplication.
        """
        if not isinstance(other, (NumberVar, int)) or (
            isinstance(other, NumberVar) and other._is_strict_float()
        ):
            raise_unsupported_operand_types("*", (type(self), type(other)))

        return string_repeat_operation(self._or_empty(), other)

    def __rmul__(self, other: NumberVar | int) -> StringVar:
        """Multiply the sequence by a number or an integer.

        Args:
            other: The number or integer to multiply the sequence by.

        Returns:
            StringVar: The resulting sequence after multiplication.
        """
        if not isinstance(other, (NumberVar, int)) or (
            isinstance(other, NumberVar) and other._is_strict_float()
        ):
            raise_unsupported_operand_types("*", (type(other), type(self)))

        return string_repeat_operation(self._or_empty(), other)

    @overload
    def __getitem__(self, i: slice) -> StringVar: ...

    @overload
    def __getitem__(self, i: int | NumberVar) -> StringVar: ...

    def __getitem__(self, i: Any) -> StringVar:
        """Get a slice of the string.

        Args:
            i: The slice.

        Returns:
            The string slice operation.
        """
        if isinstance(i, slice):
            if i.step is None:
                return string_slice_operation(self, i.start, i.stop)
            return string_chars_operation(self)[i].join()
        if not isinstance(i, (int, NumberVar)) or (
            isinstance(i, NumberVar) and i._is_strict_float()
        ):
            raise_unsupported_operand_types("[]", (type(self), type(i)))
        return string_item_operation(self, i)

    def length(self) -> NumberVar:
        """Get the length of the string.

        Returns:
            The string length operation.
        """
        return string_length_operation(self)

    def lower(self) -> StringVar:
        """Convert the string to lowercase.

        Returns:
            The string lower operation.
        """
        return string_lower_operation(self._or_empty())

    def lstrip(self, chars: StringVar | str | None = None) -> StringVar:
        """Left strip the string.

        Args:
            chars: Characters to remove from the left side. If None, strip whitespace.

        Returns:
            The string lstrip operation.
        """
        if chars is not None and not isinstance(chars, (StringVar, str)):
            raise_unsupported_operand_types("lstrip", (type(self), type(chars)))

        return string_lstrip_operation(self._or_empty(), chars)

    def upper(self) -> StringVar:
        """Convert the string to uppercase.

        Returns:
            The string upper operation.
        """
        return string_upper_operation(self._or_empty())

    def title(self) -> StringVar:
        """Convert the string to title case, as Python's str.title does.

        A word starts after any character that is not cased, such as a hyphen or
        a digit. The character data comes from the browser's Unicode version.

        Returns:
            The string title operation.
        """
        return string_title_operation(self._or_empty())

    def capitalize(self) -> StringVar:
        """Capitalize the string.

        Returns:
            The string capitalize operation.
        """
        return string_capitalize_operation(self._or_empty())

    def strip(self, chars: StringVar | str | None = None) -> StringVar:
        """Strip the string.

        Args:
            chars: Characters to remove from both ends. If None, strip whitespace.

        Returns:
            The string strip operation.
        """
        if chars is not None and not isinstance(chars, (StringVar, str)):
            raise_unsupported_operand_types("strip", (type(self), type(chars)))

        return string_strip_operation(self._or_empty(), chars)

    def reversed(self) -> StringVar:
        """Reverse the string.

        Returns:
            The string reverse operation.
        """
        return string_chars_operation(self).reverse().join()

    def rstrip(self, chars: StringVar | str | None = None) -> StringVar:
        """Right strip the string.

        Args:
            chars: Characters to remove from the right side. If None, strip whitespace.

        Returns:
            The string rstrip operation.
        """
        if chars is not None and not isinstance(chars, (StringVar, str)):
            raise_unsupported_operand_types("rstrip", (type(self), type(chars)))

        return string_rstrip_operation(self._or_empty(), chars)

    def contains(
        self, other: StringVar | str, field: StringVar | str | None = None
    ) -> BooleanVar:
        """Check if the string contains another string.

        Args:
            other: The other string.
            field: The field to check.

        Returns:
            The string contains operation.
        """
        if not isinstance(other, (StringVar, str)):
            raise_unsupported_operand_types("contains", (type(self), type(other)))
        if field is not None:
            if not isinstance(field, (StringVar, str)):
                raise_unsupported_operand_types("contains", (type(self), type(field)))
            return string_contains_field_operation(self, other, field)
        return string_contains_operation(self._or_empty(), other)

    def split(self, separator: StringVar | str = "") -> ArrayVar[list[str]]:
        """Split the string.

        With no separator, or an empty one, this splits into individual
        characters. That differs from Python's ``str.split()``, which splits
        on whitespace. Pass a separator such as ``" "`` to split into words.

        Args:
            separator: The separator. Defaults to ``""``, which splits into
                individual characters.

        Returns:
            The string split operation.
        """
        if not isinstance(separator, (StringVar, str)):
            raise_unsupported_operand_types("split", (type(self), type(separator)))
        return string_split_operation(self, separator)

    def startswith(self, prefix: StringVar | str) -> BooleanVar:
        """Check if the string starts with a prefix.

        Args:
            prefix: The prefix.

        Returns:
            The string starts with operation.
        """
        if not isinstance(prefix, (StringVar, str)):
            raise_unsupported_operand_types("startswith", (type(self), type(prefix)))
        return string_starts_with_operation(self._or_empty(), prefix)

    def endswith(self, suffix: StringVar | str) -> BooleanVar:
        """Check if the string ends with a suffix.

        Args:
            suffix: The suffix.

        Returns:
            The string ends with operation.
        """
        if not isinstance(suffix, (StringVar, str)):
            raise_unsupported_operand_types("endswith", (type(self), type(suffix)))
        return string_ends_with_operation(self._or_empty(), suffix)

    def __lt__(self, other: StringVar | str) -> BooleanVar:
        """Check if the string is less than another string.

        Args:
            other: The other string.

        Returns:
            The string less than operation.
        """
        if not isinstance(other, (StringVar, str)):
            raise_unsupported_operand_types("<", (type(self), type(other)))

        return string_lt_operation(self, other)

    def __gt__(self, other: StringVar | str) -> BooleanVar:
        """Check if the string is greater than another string.

        Args:
            other: The other string.

        Returns:
            The string greater than operation.
        """
        if not isinstance(other, (StringVar, str)):
            raise_unsupported_operand_types(">", (type(self), type(other)))

        return string_gt_operation(self, other)

    def __le__(self, other: StringVar | str) -> BooleanVar:
        """Check if the string is less than or equal to another string.

        Args:
            other: The other string.

        Returns:
            The string less than or equal operation.
        """
        if not isinstance(other, (StringVar, str)):
            raise_unsupported_operand_types("<=", (type(self), type(other)))

        return string_le_operation(self, other)

    def __ge__(self, other: StringVar | str) -> BooleanVar:
        """Check if the string is greater than or equal to another string.

        Args:
            other: The other string.

        Returns:
            The string greater than or equal operation.
        """
        if not isinstance(other, (StringVar, str)):
            raise_unsupported_operand_types(">=", (type(self), type(other)))

        return string_ge_operation(self, other)

    @overload
    def replace(  # pyright: ignore [reportOverlappingOverload]
        self, search_value: StringVar | str, new_value: StringVar | str
    ) -> StringVar: ...

    @overload
    def replace(
        self, search_value: Any, new_value: Any
    ) -> CustomVarOperationReturn[StringVar]: ...

    def replace(self, search_value: Any, new_value: Any) -> StringVar:  # pyright: ignore [reportInconsistentOverload]
        """Replace a string with a value.

        Args:
            search_value: The string to search.
            new_value: The value to be replaced with.

        Returns:
            The string replace operation.
        """
        if not isinstance(search_value, (StringVar, str)):
            raise_unsupported_operand_types("replace", (type(self), type(search_value)))
        if not isinstance(new_value, (StringVar, str)):
            raise_unsupported_operand_types("replace", (type(self), type(new_value)))

        return string_replace_operation(self._or_empty(), search_value, new_value)


@var_operation
def string_lt_operation(lhs: StringVar[Any] | str, rhs: StringVar[Any] | str):
    """Check if a string is less than another string.

    Args:
        lhs: The left-hand side string.
        rhs: The right-hand side string.

    Returns:
        The string less than operation.
    """
    return var_operation_return(js_expression=f"{lhs!s} < {rhs!s}", var_type=bool)


@var_operation
def string_gt_operation(lhs: StringVar[Any] | str, rhs: StringVar[Any] | str):
    """Check if a string is greater than another string.

    Args:
        lhs: The left-hand side string.
        rhs: The right-hand side string.

    Returns:
        The string greater than operation.
    """
    return var_operation_return(js_expression=f"{lhs!s} > {rhs!s}", var_type=bool)


@var_operation
def string_le_operation(lhs: StringVar[Any] | str, rhs: StringVar[Any] | str):
    """Check if a string is less than or equal to another string.

    Args:
        lhs: The left-hand side string.
        rhs: The right-hand side string.

    Returns:
        The string less than or equal operation.
    """
    return var_operation_return(js_expression=f"{lhs!s} <= {rhs!s}", var_type=bool)


@var_operation
def string_ge_operation(lhs: StringVar[Any] | str, rhs: StringVar[Any] | str):
    """Check if a string is greater than or equal to another string.

    Args:
        lhs: The left-hand side string.
        rhs: The right-hand side string.

    Returns:
        The string greater than or equal operation.
    """
    return var_operation_return(js_expression=f"{lhs!s} >= {rhs!s}", var_type=bool)


@var_operation
def string_or_empty_operation(string: Var) -> CustomVarOperationReturn[str]:
    """View an optional string as an empty string while it holds None.

    Args:
        string: The optional string.

    Returns:
        The guarded string operation, typed without None.
    """
    return var_operation_return(
        js_expression=f'({string!s} ?? "")',
        var_type=types.value_inside_optional(string._var_type),
    )


@var_operation
def string_lower_operation(string: StringVar[Any]):
    """Convert a string to lowercase.

    Args:
        string: The string to convert.

    Returns:
        The lowercase string.
    """
    return var_operation_return(js_expression=f"{string!s}.toLowerCase()", var_type=str)


@var_operation
def string_upper_operation(string: StringVar[Any]):
    """Convert a string to uppercase.

    Args:
        string: The string to convert.

    Returns:
        The uppercase string.
    """
    return var_operation_return(js_expression=f"{string!s}.toUpperCase()", var_type=str)


@var_operation
def string_title_operation(string: StringVar[Any]):
    """Convert a string to title case, as Python's str.title does.

    Args:
        string: The string to convert.

    Returns:
        The title case string.
    """
    return var_operation_return(
        js_expression=f"pyTitle({string!s})",
        var_type=str,
        var_data=VarData(imports=_PY_TITLE_IMPORT),
    )


@var_operation
def string_capitalize_operation(string: StringVar[Any]):
    """Capitalize a string, as Python's str.capitalize does.

    Args:
        string: The string to capitalize.

    Returns:
        The capitalized string.
    """
    return var_operation_return(
        js_expression=f"pyCapitalize({string!s})",
        var_type=str,
        var_data=VarData(imports=_PY_CAPITALIZE_IMPORT),
    )


_PY_STRIP_IMPORT: ImportDict = {
    f"$/{Dirs.STATE_PATH}": [ImportVar(tag="pyStrip")],
}

_PY_LSTRIP_IMPORT: ImportDict = {
    f"$/{Dirs.STATE_PATH}": [ImportVar(tag="pyLstrip")],
}

_PY_RSTRIP_IMPORT: ImportDict = {
    f"$/{Dirs.STATE_PATH}": [ImportVar(tag="pyRstrip")],
}

_PY_TITLE_IMPORT: ImportDict = {
    f"$/{Dirs.STATE_PATH}": [ImportVar(tag="pyTitle")],
}
_PY_CAPITALIZE_IMPORT: ImportDict = {
    f"$/{Dirs.STATE_PATH}": [ImportVar(tag="pyCapitalize")],
}

_PY_STR_CHARS_IMPORT: ImportDict = {
    f"$/{Dirs.STATE_PATH}": [ImportVar(tag="pyStrChars")],
}

_PY_STR_SPLIT_IMPORT: ImportDict = {
    f"$/{Dirs.STATE_PATH}": [ImportVar(tag="pyStrSplit")],
}

_PY_STR_LENGTH_IMPORT: ImportDict = {
    f"$/{Dirs.STATE_PATH}": [ImportVar(tag="pyStrLength")],
}

_PY_STR_AT_IMPORT: ImportDict = {
    f"$/{Dirs.STATE_PATH}": [ImportVar(tag="pyStrAt")],
}

_PY_STR_SLICE_IMPORT: ImportDict = {
    f"$/{Dirs.STATE_PATH}": [ImportVar(tag="pyStrSlice")],
}


@var_operation
def string_strip_operation(
    string: StringVar[Any],
    chars: StringVar[Any] | str | None = None,
):
    """Strip whitespace or the given characters from both ends of a string.

    Args:
        string: The string to strip.
        chars: The set of characters to remove. If None, strip whitespace.

    Returns:
        The stripped string.
    """
    return var_operation_return(
        js_expression=f"pyStrip({string!s}, {chars!s})",
        var_type=str,
        var_data=VarData(imports=_PY_STRIP_IMPORT),
    )


@var_operation
def string_lstrip_operation(
    string: StringVar[Any],
    chars: StringVar[Any] | str | None = None,
):
    """Strip whitespace or the given characters from the start of a string.

    Args:
        string: The string to strip.
        chars: The set of characters to remove. If None, strip whitespace.

    Returns:
        The stripped string.
    """
    return var_operation_return(
        js_expression=f"pyLstrip({string!s}, {chars!s})",
        var_type=str,
        var_data=VarData(imports=_PY_LSTRIP_IMPORT),
    )


@var_operation
def string_rstrip_operation(
    string: StringVar[Any],
    chars: StringVar[Any] | str | None = None,
):
    """Strip whitespace or the given characters from the end of a string.

    Args:
        string: The string to strip.
        chars: The set of characters to remove. If None, strip whitespace.

    Returns:
        The stripped string.
    """
    return var_operation_return(
        js_expression=f"pyRstrip({string!s}, {chars!s})",
        var_type=str,
        var_data=VarData(imports=_PY_RSTRIP_IMPORT),
    )


@var_operation
def string_contains_field_operation(
    haystack: StringVar[Any], needle: StringVar[Any] | str, field: StringVar[Any] | str
):
    """Check if a string contains another string.

    Args:
        haystack: The haystack.
        needle: The needle.
        field: The field to check.

    Returns:
        The string contains operation.
    """
    return var_operation_return(
        js_expression=f"{haystack!s}.some(obj => obj[{field!s}] === {needle!s})",
        var_type=bool,
    )


@var_operation
def string_contains_operation(haystack: StringVar[Any], needle: StringVar[Any] | str):
    """Check if a string contains another string.

    Args:
        haystack: The haystack.
        needle: The needle.

    Returns:
        The string contains operation.
    """
    return var_operation_return(
        js_expression=f"{haystack!s}.includes({needle!s})", var_type=bool
    )


@var_operation
def string_starts_with_operation(
    full_string: StringVar[Any], prefix: StringVar[Any] | str
):
    """Check if a string starts with a prefix.

    Args:
        full_string: The full string.
        prefix: The prefix.

    Returns:
        Whether the string starts with the prefix.
    """
    return var_operation_return(
        js_expression=f"{full_string!s}.startsWith({prefix!s})", var_type=bool
    )


@var_operation
def string_ends_with_operation(
    full_string: StringVar[Any], suffix: StringVar[Any] | str
):
    """Check if a string ends with a suffix.

    Args:
        full_string: The full string.
        suffix: The suffix.

    Returns:
        Whether the string ends with the suffix.
    """
    return var_operation_return(
        js_expression=f"{full_string!s}.endsWith({suffix!s})", var_type=bool
    )


@var_operation
def string_chars_operation(string: StringVar[Any]):
    """Convert a string to an array of Unicode code points.

    Args:
        string: The string to convert.

    Returns:
        The string's Unicode code points as an array.
    """
    return var_operation_return(
        js_expression=f"pyStrChars({string!s})",
        var_type=list[str],
        var_data=VarData(imports=_PY_STR_CHARS_IMPORT),
    )


@var_operation
def string_repeat_operation(string: StringVar[Any], count: NumberVar | int):
    """Repeat a string a number of times.

    Args:
        string: The string to repeat.
        count: The number of repetitions.

    Returns:
        The repeated string.
    """
    return var_operation_return(
        js_expression=f"{string!s}.repeat(Math.max(0, {count!s}))",
        var_type=str,
    )


@var_operation
def string_length_operation(string: StringVar[Any]):
    """Get the number of Unicode code points in a string.

    Args:
        string: The string.

    Returns:
        The number of code points.
    """
    return var_operation_return(
        js_expression=f"pyStrLength({string!s})",
        var_type=int,
        var_data=VarData(imports=_PY_STR_LENGTH_IMPORT),
    )


@var_operation
def string_item_operation(string: StringVar[Any], index: NumberVar | int):
    """Get an item from a string.

    Args:
        string: The string.
        index: The index of the item.

    Returns:
        The item from the string.
    """
    return var_operation_return(
        js_expression=f"pyStrAt({string!s}, {index!s})",
        var_type=str,
        var_data=VarData(imports=_PY_STR_AT_IMPORT),
    )


@var_operation
def string_slice_operation(
    string: StringVar[Any],
    start: NumberVar | int | None,
    stop: NumberVar | int | None,
):
    """Slice a string by Unicode code points.

    Args:
        string: The string.
        start: The start index, or None to slice from the start.
        stop: The stop index, or None to slice to the end.

    Returns:
        The sliced string.
    """
    return var_operation_return(
        js_expression=f"pyStrSlice({string!s}, {start!s}, {stop!s})",
        var_type=str,
        var_data=VarData(imports=_PY_STR_SLICE_IMPORT),
    )


@var_operation
def array_join_operation(array: ArrayVar, sep: StringVar[Any] | str = ""):
    """Join the elements of an array.

    Args:
        array: The array.
        sep: The separator.

    Returns:
        The joined elements.
    """
    return var_operation_return(js_expression=f"{array!s}.join({sep!s})", var_type=str)


@var_operation
def string_replace_operation(
    string: StringVar[Any], search_value: StringVar | str, new_value: StringVar | str
):
    """Replace a string with a value.

    Args:
        string: The string.
        search_value: The string to search.
        new_value: The value to be replaced with.

    Returns:
        The string replace operation.
    """
    # Given a string, replaceAll expands patterns such as `$&` and `$$` in it. The
    # result of a replacer function is inserted as is; the new value is evaluated
    # once and the replacer returns it for every match.
    return var_operation_return(
        js_expression=f"{string!s}.replaceAll({search_value!s}, ((value) => () => value)({new_value!s}))",
        var_type=str,
    )


@var_operation
def get_decimal_string_separator_operation(value: NumberVar, separator: StringVar):
    """Get the decimal string separator.

    Args:
        value: The number.
        separator: The separator.

    Returns:
        The decimal string separator.
    """
    # maximumSignificantDigits: 21 (the JS maximum) keeps every digit of the
    # Number value, as Python's grouping format does; the toLocaleString
    # default of 3 fraction digits would round 0.000123 to 0, and a
    # maximumFractionDigits cap would still round values below 1e-20 to 0.
    # The value is parenthesized so a negated var (`-(x)`) or a bare int
    # literal (`1234`) is not parsed as negating / extending the
    # toLocaleString result, which would render NaN or invalid JS. The
    # optional chain keeps a nullish value (e.g. `rows[0].balance` on an
    # empty list) rendering as undefined instead of throwing, as the
    # unparenthesized `?.` chain did before.
    return var_operation_return(
        js_expression=f"(({value!s})?.toLocaleString('en-US', {{maximumSignificantDigits: 21}}).replaceAll(',', {separator!s}))",
        var_type=str,
    )


@var_operation
def get_decimal_string_operation(
    value: NumberVar, decimals: NumberVar, separator: StringVar
):
    """Get the decimal string of the number.

    Args:
        value: The number.
        decimals: The number of decimals.
        separator: The separator.

    Returns:
        The decimal string of the number.
    """
    # toLocaleString rounds half away from zero on the shortest decimal form, so
    # 0.125 and 1.005 would show as 0.13 and 1.01. pyRound rounds them as Python's
    # format does, leaving toLocaleString to pad and group. The call is optional
    # because pyRound returns undefined for a missing value.
    return var_operation_return(
        js_expression=f"(pyRound({value!s}, {decimals!s})?.toLocaleString('en-US', ((decimals) => ({{minimumFractionDigits: decimals, maximumFractionDigits: decimals}}))({decimals!s})).replaceAll(',', {separator!s}))",
        var_type=str,
        var_data=VarData(imports=_PY_ROUND_IMPORT),
    )


# Compile regex for finding reflex var tags.
_decode_var_pattern_re = (
    rf"{constants.REFLEX_VAR_OPENING_TAG}(.*?){constants.REFLEX_VAR_CLOSING_TAG}"
)
_decode_var_pattern = re.compile(_decode_var_pattern_re, flags=re.DOTALL)


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class LiteralStringVar(LiteralVar[STRING_TYPE], StringVar[STRING_TYPE]):
    """Base class for immutable literal string vars."""

    _var_value: str = dataclasses.field(default="")

    @classmethod
    def _get_all_var_data_without_creating_var(cls, value: str) -> VarData | None:
        """Get all the VarData associated with the Var without creating a Var.

        Args:
            value: The value to get the VarData for.

        Returns:
            The VarData associated with the Var.
        """
        if REFLEX_VAR_OPENING_TAG not in value:
            return None
        return cls.create(value)._get_all_var_data()

    @classmethod
    def create(
        cls,
        value: str,
        _var_type: GenericType | None = None,
        _var_data: VarData | None = None,
    ) -> StringVar:
        """Create a var from a string value.

        Args:
            value: The value to create the var from.
            _var_type: The type of the var.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The var.
        """
        # Determine var type in case the value is inherited from str.
        _var_type = _var_type or type(value) or str

        if REFLEX_VAR_OPENING_TAG in value:
            strings_and_vals: list[Var | str] = []
            offset = 0

            # Find all tags
            while m := _decode_var_pattern.search(value):
                start, end = m.span()

                strings_and_vals.append(value[:start])

                serialized_data = m.group(1)

                if serialized_data.isnumeric() or (
                    serialized_data[0] == "-" and serialized_data[1:].isnumeric()
                ):
                    # This is a global immutable var.
                    var = _global_vars[int(serialized_data)]
                    strings_and_vals.append(var)
                    value = value[(end + len(var._js_expr)) :]

                offset += end - start

            strings_and_vals.append(value)

            filtered_strings_and_vals = [
                s for s in strings_and_vals if isinstance(s, Var) or s
            ]
            if len(filtered_strings_and_vals) == 1:
                only_string = filtered_strings_and_vals[0]
                if isinstance(only_string, str):
                    return LiteralVar.create(only_string).to(StringVar, _var_type)
                return only_string.to(StringVar, only_string._var_type)

            if len(
                literal_strings := [
                    s
                    for s in filtered_strings_and_vals
                    if isinstance(s, (str, LiteralStringVar))
                ]
            ) == len(filtered_strings_and_vals):
                return LiteralStringVar.create(
                    "".join(
                        s._var_value if isinstance(s, LiteralStringVar) else s
                        for s in literal_strings
                    ),
                    _var_type=_var_type,
                    _var_data=VarData.merge(
                        _var_data,
                        *(
                            s._get_all_var_data()
                            for s in filtered_strings_and_vals
                            if isinstance(s, Var)
                        ),
                    ),
                )

            concat_result = ConcatVarOperation.create(
                *filtered_strings_and_vals,
                _var_data=_var_data,
            )

            return (
                concat_result
                if _var_type is str
                else concat_result.to(StringVar, _var_type)
            )

        return LiteralStringVar(
            _js_expr=json.dumps(value),
            _var_type=_var_type,
            _var_data=_var_data,
            _var_value=value,
        )

    def json(self) -> str:
        """Get the JSON representation of the var.

        Returns:
            The JSON representation of the var.
        """
        return json.dumps(self._var_value)


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class ConcatVarOperation(CachedVarOperation, StringVar[str]):
    """Representing a concatenation of literal string vars."""

    _var_value: tuple[Var, ...] = dataclasses.field(default_factory=tuple)

    @cached_property_no_lock
    def _cached_var_name(self) -> str:
        """The name of the var.

        Returns:
            The name of the var.
        """
        list_of_strs: list[str | Var] = []
        last_string = ""
        for var in self._var_value:
            if isinstance(var, LiteralStringVar):
                last_string += var._var_value
            else:
                if last_string:
                    list_of_strs.append(last_string)
                    last_string = ""
                list_of_strs.append(var)

        if last_string:
            list_of_strs.append(last_string)

        list_of_strs_filtered = [
            str(LiteralVar.create(s)) for s in list_of_strs if isinstance(s, Var) or s
        ]

        if len(list_of_strs_filtered) == 1:
            return list_of_strs_filtered[0]

        return "(" + "+".join(list_of_strs_filtered) + ")"

    @cached_property_no_lock
    def _cached_get_all_var_data(self) -> VarData | None:
        """Get all the VarData asVarDatae Var.

        Returns:
            The VarData associated with the Var.
        """
        return VarData.merge(
            *[
                var._get_all_var_data()
                for var in self._var_value
                if isinstance(var, Var)
            ],
            self._var_data,
        )

    @classmethod
    def create(
        cls,
        *value: Var | str,
        _var_data: VarData | None = None,
    ) -> ConcatVarOperation:
        """Create a var from a string value.

        Args:
            *value: The values to concatenate.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The var.
        """
        return cls(
            _js_expr="",
            _var_type=str,
            _var_data=_var_data,
            _var_value=tuple(map(LiteralVar.create, value)),
        )


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class BackendEndpointVar(StringVar[str]):
    """The url of a backend endpoint, as the page reaches the backend.

    The frontend computes it with ``getBackendURL``, which swaps a loopback
    ``api_url`` host for the page's own. The backend resolves it against the
    backend url the page reported, so a url argument of a frontend event a
    handler returns (see ``BackendUrlVar``) carries the url the browser would
    have computed.
    """

    _endpoint: constants.Endpoint = dataclasses.field(default=constants.Endpoint.PING)

    @classmethod
    def create(cls, endpoint: constants.Endpoint) -> BackendEndpointVar:
        """Create the url var of a backend endpoint.

        Args:
            endpoint: The endpoint.

        Returns:
            The var.
        """
        return cls(
            _js_expr=f"getBackendURL(env.{endpoint.name})",
            _var_type=str,
            _var_data=VarData(
                imports={
                    f"$/{Dirs.STATE_PATH}": "getBackendURL",
                    "$/env.json": ImportVar(tag="env", is_default=True),
                }
            ),
            _endpoint=endpoint,
        )

    def _decode(self) -> str:
        """Resolve the endpoint url for the page of the event being processed.

        Returns:
            The endpoint under the backend url the page reported, or the
            configured endpoint url without one.
        """
        # Import here to avoid circular imports.
        from reflex_base.event.context import EventContext

        try:
            backend_url = EventContext.get().router_data.get(
                constants.RouteVar.BACKEND_URL
            )
        except LookupError:
            backend_url = None
        if not backend_url:
            return self._endpoint.get_url()
        url = backend_url + self._endpoint.value
        if self._endpoint is constants.Endpoint.EVENT:
            # The reported url is http(s); the event endpoint is a websocket.
            return "ws" + url.removeprefix("http")
        return url


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class BackendUrlVar(ToOperation, StringVar[str]):
    """A url argument of a frontend event, resolved by the backend when it can be.

    It compiles to the url it wraps. Decoded for an event a handler returns,
    a url built from string literals and ``BackendEndpointVar`` becomes the
    absolute url; any other url decodes as the var it wraps.
    """

    _original: Var = dataclasses.field(default=Var(_js_expr="null", _var_type=None))

    _default_var_type: ClassVar[GenericType] = str

    def _decode(self) -> Any:
        """Decode the url for an event a backend handler returns.

        Returns:
            The resolved url, or the wrapped var's decoded value.
        """
        if (value := _backend_string(self._original)) is not None:
            return value
        return self._original._decode()


def _backend_string(var: Var) -> str | None:
    """Get the string a var builds when the backend can compute it.

    Args:
        var: The var.

    Returns:
        The string, or None when the var depends on frontend values.
    """
    if isinstance(var, LiteralStringVar):
        return var._var_value
    if isinstance(var, ToOperation):
        return _backend_string(var._original)
    if isinstance(var, BackendEndpointVar):
        return var._decode()
    if isinstance(var, ConcatVarOperation):
        parts = []
        for part in var._var_value:
            if (value := _backend_string(part)) is None:
                return None
            parts.append(value)
        return "".join(parts)
    return None


@var_operation
def string_split_operation(string: StringVar[Any], sep: StringVar | str = ""):
    """Split a string.

    Args:
        string: The string to split.
        sep: The separator.

    Returns:
        The split string. An empty separator splits by code points.
    """
    if not isinstance(sep, LiteralStringVar):
        js_expression = f"pyStrSplit({string._or_empty()!s}, {sep!s})"
        var_data = VarData(imports=_PY_STR_SPLIT_IMPORT)
    elif sep._var_value == "":
        # pyStrChars reads null as an empty string itself.
        js_expression = f"pyStrChars({string!s})"
        var_data = VarData(imports=_PY_STR_CHARS_IMPORT)
    else:
        js_expression = f"{string._or_empty()!s}.split({sep!s})"
        var_data = None
    return var_operation_return(
        js_expression=js_expression, var_type=list[str], var_data=var_data
    )


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class ArraySliceOperation(CachedVarOperation, ArrayVar):
    """Base class for immutable string vars that are the result of a string slice operation."""

    _array: ArrayVar = dataclasses.field(
        default_factory=lambda: LiteralArrayVar.create([])
    )
    _start: NumberVar | int = dataclasses.field(default_factory=lambda: 0)
    _stop: NumberVar | int = dataclasses.field(default_factory=lambda: 0)
    _step: NumberVar | int = dataclasses.field(default_factory=lambda: 1)

    @cached_property_no_lock
    def _cached_var_name(self) -> str:
        """The name of the var.

        Returns:
            The name of the var.

        Raises:
            ValueError: If the slice step is zero.
        """
        start, end, step = self._start, self._stop, self._step

        normalized_start = (
            LiteralVar.create(start) if start is not None else Var(_js_expr="undefined")
        )
        normalized_end = (
            LiteralVar.create(end) if end is not None else Var(_js_expr="undefined")
        )
        forward = f"{self._array!s}.slice({normalized_start!s}, {normalized_end!s})"
        if step is None:
            return forward
        if not isinstance(step, Var):
            if step == 0:
                msg = "slice step cannot be zero"
                raise ValueError(msg)
            if step == 1:
                return forward
            if step > 0:
                return f"{forward}.filter((_, i) => i % {step} === 0)"

        # A negative step is the reversed forward slice [end + 1:start + 1], where -1 + 1 is the length.
        length = self._array.length()

        def index_after(index: NumberVar | int) -> NumberVar | int:
            if isinstance(index, int):
                return length if index == -1 else index + 1
            return ternary_operation(index == -1, length, index + 1).to(int)

        reverse_start = "undefined" if end is None else index_after(end)
        reverse_end = "undefined" if start is None else index_after(start)
        # slice() already copies, so the in-place reverse() does not mutate the source.
        backward = (
            f"{self._array!s}.slice({reverse_start!s}, {reverse_end!s}).reverse()"
        )

        if not isinstance(step, Var):
            if step == -1:
                return backward
            return f"{backward}.filter((_, i) => i % {-step} === 0)"

        return f"({step!s} > 0 ? {forward}.filter((_, i) => i % {step!s} === 0) : {backward}.filter((_, i) => i % {-step!s} === 0))"

    @classmethod
    def create(
        cls,
        array: ArrayVar,
        slice: slice,
        _var_data: VarData | None = None,
    ) -> ArraySliceOperation:
        """Create a var from a string value.

        Args:
            array: The array.
            slice: The slice.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The var.
        """
        return cls(
            _js_expr="",
            _var_type=array._var_type,
            _var_data=_var_data,
            _array=array,
            _start=slice.start,
            _stop=slice.stop,
            _step=slice.step,
        )


@var_operation
def array_pluck_operation(
    array: ArrayVar[ARRAY_VAR_TYPE],
    field: StringVar | str,
) -> CustomVarOperationReturn[ARRAY_VAR_TYPE]:
    """Pluck a field from an array of objects.

    Args:
        array: The array to pluck from.
        field: The field to pluck from the objects in the array.

    Returns:
        The reversed array.
    """
    return var_operation_return(
        js_expression=f"{array!s}.map(e=>e?.[{field!s}])",
        var_type=array._var_type,
    )


@var_operation
def array_reverse_operation(
    array: ArrayVar[ARRAY_VAR_TYPE],
) -> CustomVarOperationReturn[ARRAY_VAR_TYPE]:
    """Reverse an array.

    Args:
        array: The array to reverse.

    Returns:
        The reversed array.
    """
    return var_operation_return(
        js_expression=f"{array!s}.slice().reverse()",
        var_type=array._var_type,
    )


_COMPARE_ARRAYS_IMPORT = {
    "$/utils/helpers/array.js": [
        ImportVar(tag="compareArrays", is_default=True, install=False)
    ],
}
_ARRAY_COMPARE_VAR_DATA = VarData(imports=_COMPARE_ARRAYS_IMPORT)
_DATE_ARRAY_COMPARE_VAR_DATA = VarData(
    imports={
        **_COMPARE_ARRAYS_IMPORT,
        "$/utils/helpers/datetime.js": [
            ImportVar(tag="compareDatetime", is_default=True, install=False)
        ],
    }
)


@lru_cache(maxsize=1024)
def _holds_dates(array_type: GenericType) -> bool:
    """Check whether the innermost items of an array type are dates or datetimes.

    Args:
        array_type: The type of the array, possibly nested.

    Returns:
        Whether its leaf item type is a date, which serializes to a string.
    """
    item_type = _determine_value_of_array_index(array_type)
    while (inner := _determine_value_of_array_index(item_type)) is not Any:
        item_type = inner
    return types.safe_issubclass(item_type, date)


def _array_compare_operation(
    lhs: ArrayVar | list | tuple,
    rhs: ArrayVar | list | tuple,
    operator: Literal["<", "<=", ">", ">="],
) -> CustomVarOperationReturn[bool]:
    """Order two arrays element-wise with Python list semantics.

    Args:
        lhs: The left-hand side array.
        rhs: The right-hand side array.
        operator: The comparison operator.

    Returns:
        The result of the comparison.
    """
    # var_operation has already turned list and tuple operands into Vars.
    if _holds_dates(cast(Var, lhs)._var_type) or _holds_dates(cast(Var, rhs)._var_type):
        return var_operation_return(
            f"(compareArrays({lhs!s}, {rhs!s}, compareDatetime) {operator} 0)",
            bool,
            _DATE_ARRAY_COMPARE_VAR_DATA,
        )
    return var_operation_return(
        f"(compareArrays({lhs!s}, {rhs!s}) {operator} 0)",
        bool,
        _ARRAY_COMPARE_VAR_DATA,
    )


@var_operation
def array_lt_operation(lhs: ArrayVar | list | tuple, rhs: ArrayVar | list | tuple):
    """Check if an array is less than another array.

    Args:
        lhs: The left-hand side array.
        rhs: The right-hand side array.

    Returns:
        The array less than operation.
    """
    return _array_compare_operation(lhs, rhs, "<")


@var_operation
def array_gt_operation(lhs: ArrayVar | list | tuple, rhs: ArrayVar | list | tuple):
    """Check if an array is greater than another array.

    Args:
        lhs: The left-hand side array.
        rhs: The right-hand side array.

    Returns:
        The array greater than operation.
    """
    return _array_compare_operation(lhs, rhs, ">")


@var_operation
def array_le_operation(lhs: ArrayVar | list | tuple, rhs: ArrayVar | list | tuple):
    """Check if an array is less than or equal to another array.

    Args:
        lhs: The left-hand side array.
        rhs: The right-hand side array.

    Returns:
        The array less than or equal operation.
    """
    return _array_compare_operation(lhs, rhs, "<=")


@var_operation
def array_ge_operation(lhs: ArrayVar | list | tuple, rhs: ArrayVar | list | tuple):
    """Check if an array is greater than or equal to another array.

    Args:
        lhs: The left-hand side array.
        rhs: The right-hand side array.

    Returns:
        The array greater than or equal operation.
    """
    return _array_compare_operation(lhs, rhs, ">=")


@var_operation
def array_or_empty_operation(array: Var) -> CustomVarOperationReturn[Sequence]:
    """View an optional array (or set) as an empty array while it holds None.

    Args:
        array: The optional array.

    Returns:
        The guarded array operation, typed without None.
    """
    return var_operation_return(
        js_expression=f"({array!s} ?? [])",
        var_type=types.value_inside_optional(array._var_type),
    )


@var_operation
def array_length_operation(array: ArrayVar):
    """Get the length of an array.

    Args:
        array: The array.

    Returns:
        The length of the array.
    """
    return var_operation_return(
        js_expression=f"{array!s}.length",
        var_type=int,
    )


def is_tuple_type(t: GenericType) -> bool:
    """Check if a type is a tuple type.

    Args:
        t: The type to check.

    Returns:
        Whether the type is a tuple type.
    """
    return get_origin(t) is tuple


def _determine_value_of_array_index(
    var_type: GenericType, index: int | float | decimal.Decimal | None = None
):
    """Determine the value of an array index.

    Args:
        var_type: The type of the array.
        index: The index of the array.

    Returns:
        The value of the array index.
    """
    origin_var_type = get_origin(var_type) or var_type
    if origin_var_type in types.UnionTypes:
        return unionize(*[
            _determine_value_of_array_index(t, index)
            for t in get_args(var_type)
            if t is not type(None)
        ])
    if origin_var_type is range:
        return int
    if origin_var_type in [
        Sequence,
        Iterable,
        list,
        set,
        frozenset,
        collections.abc.Set,
        collections.abc.Sequence,
        collections.abc.Iterable,
    ]:
        args = get_args(var_type)
        return args[0] if args else Any
    if origin_var_type is tuple:
        args = get_args(var_type)
        if len(args) == 2 and args[1] is ...:
            return args[0]
        return (
            args[int(index) % len(args)]
            if args and index is not None
            else (unionize(*args) if args else Any)
        )
    return Any


@var_operation
def array_item_operation(array: ArrayVar, index: NumberVar | int):
    """Get an item from an array.

    Args:
        array: The array.
        index: The index of the item.

    Returns:
        The item from the array.
    """
    element_type = _determine_value_of_array_index(
        array._var_type,
        (
            index
            if isinstance(index, int)
            else (index._var_value if isinstance(index, LiteralNumberVar) else None)
        ),
    )

    return var_operation_return(
        js_expression=f"{array!s}?.at?.({index!s})",
        var_type=element_type,
    )


@var_operation
def array_range_operation(
    start: NumberVar | int, stop: NumberVar | int, step: NumberVar | int
):
    """Create a range of numbers.

    Args:
        start: The start of the range.
        stop: The end of the range.
        step: The step of the range.

    Returns:
        The range of numbers.
    """
    return var_operation_return(
        js_expression=f"Array.from({{ length: Math.ceil(({stop!s} - {start!s}) / ({step!s} || 1)) }}, (_, i) => {start!s} + i * ({step!s} || 1))",
        var_type=list[int],
    )


@var_operation
def array_contains_field_operation(
    haystack: ArrayVar, needle: Any | Var, field: StringVar | str
):
    """Check if an array contains an element.

    Args:
        haystack: The array to check.
        needle: The element to check for.
        field: The field to check.

    Returns:
        The array contains operation.
    """
    return var_operation_return(
        js_expression=f"{haystack!s}.some(obj => obj[{field!s}] === {needle!s})",
        var_type=bool,
    )


@var_operation
def array_contains_operation(
    haystack: ArrayVar, needle: Any | Var
) -> CustomVarOperationReturn[bool]:
    """Check if an array contains an element.

    Args:
        haystack: The array to check.
        needle: The element to check for.

    Returns:
        The array contains operation.
    """
    return var_operation_return(
        js_expression=f"{haystack!s}.includes({needle!s})",
        var_type=bool,
    )


@var_operation
def repeat_array_operation(
    array: ArrayVar[ARRAY_VAR_TYPE], count: NumberVar | int
) -> CustomVarOperationReturn[ARRAY_VAR_TYPE]:
    """Repeat an array a number of times.

    Args:
        array: The array to repeat.
        count: The number of times to repeat the array.

    Returns:
        The repeated array.
    """
    return var_operation_return(
        js_expression=f"Array.from({{ length: {count!s} }}).flatMap(() => {array!s})",
        var_type=array._var_type,
    )


@var_operation
def map_array_operation(
    array: ArrayVar[ARRAY_VAR_TYPE],
    function: FunctionVar,
) -> CustomVarOperationReturn[list[Any]]:
    """Map a function over an array.

    Args:
        array: The array.
        function: The function to map.

    Returns:
        The mapped array.
    """
    return var_operation_return(
        js_expression=f"{array!s}.map({function!s})", var_type=list[Any]
    )


@var_operation
def filter_array_operation(
    array: ArrayVar[ARRAY_VAR_TYPE],
    predicate: FunctionVar,
) -> CustomVarOperationReturn[ARRAY_VAR_TYPE]:
    """Filter an array with a predicate function.

    Args:
        array: The array to filter.
        predicate: The predicate deciding which elements to keep.

    Returns:
        The filtered array.
    """
    return var_operation_return(
        js_expression=f"{array!s}.filter({predicate!s})",
        var_type=array._var_type,
    )


@var_operation
def reduce_array_operation(
    array: ArrayVar[ARRAY_VAR_TYPE],
    function: FunctionVar,
    initial: Var | None = None,
) -> CustomVarOperationReturn[Any]:
    """Reduce an array to a single value with a two-argument function.

    Args:
        array: The array to reduce.
        function: The reducer, called with the accumulator and the current element.
        initial: The initial accumulator value. If None, the first element is used.

    Returns:
        The reduced value.
    """
    callable_args = get_args(function._var_type)
    return_type = callable_args[-1] if callable_args else Any
    if initial is not None:
        return var_operation_return(
            js_expression=f"{array!s}.reduce({function!s}, {initial!s})",
            var_type=unionize(return_type, initial._var_type),
        )
    param_types = callable_args[0] if callable_args else None
    element_type = (
        param_types[1]
        if isinstance(param_types, list) and len(param_types) == 2
        else Any
    )
    return var_operation_return(
        js_expression=f"{array!s}.reduce({function!s})",
        var_type=unionize(return_type, element_type),
    )


_PY_FLAT_MAP_IMPORT: ImportDict = {
    f"$/{Dirs.STATE_PATH}": [ImportVar(tag="pyFlatMap")],
}


@var_operation
def flat_map_array_operation(
    array: ArrayVar[ARRAY_VAR_TYPE],
    function: FunctionVar,
) -> CustomVarOperationReturn[list[Any]]:
    """Map a function over an array and flatten the iterable results one level.

    Args:
        array: The array to map over.
        function: The function to apply to each element.

    Returns:
        The flattened array of mapped results.
    """
    return var_operation_return(
        js_expression=f"pyFlatMap({array!s}, {function!s})",
        var_type=list[Any],
        var_data=VarData(imports=_PY_FLAT_MAP_IMPORT),
    )


@var_operation
def array_concat_operation(
    lhs: ArrayVar[ARRAY_VAR_TYPE], rhs: ArrayVar[ARRAY_VAR_TYPE]
) -> CustomVarOperationReturn[ARRAY_VAR_TYPE]:
    """Concatenate two arrays.

    Args:
        lhs: The left-hand side array.
        rhs: The right-hand side array.

    Returns:
        The concatenated array.
    """
    return var_operation_return(
        js_expression=f"[...{lhs!s}, ...{rhs!s}]",
        var_type=lhs._var_type | rhs._var_type,
    )


class RangeVar(ArrayVar[Sequence[int]], python_types=range):
    """Base class for immutable range vars."""


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class LiteralRangeVar(CachedVarOperation, LiteralVar[Sequence[int]], RangeVar):
    """Base class for immutable literal range vars."""

    _var_value: range = dataclasses.field(default_factory=lambda: range(0))

    @classmethod
    def create(
        cls,
        value: range,
        _var_type: type[range] | None = None,
        _var_data: VarData | None = None,
    ) -> RangeVar:
        """Create a var from a string value.

        Args:
            value: The value to create the var from.
            _var_type: The type of the var.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The var.
        """
        return cls(
            _js_expr="",
            _var_type=_var_type or range,
            _var_data=_var_data,
            _var_value=value,
        )

    @cached_property_no_lock
    def _cached_var_name(self) -> str:
        """The name of the var.

        Returns:
            The name of the var.
        """
        return f"Array.from({{ length: Math.ceil(({self._var_value.stop!s} - {self._var_value.start!s}) / {self._var_value.step!s}) }}, (_, i) => {self._var_value.start!s} + i * {self._var_value.step!s})"

    @cached_property_no_lock
    def _cached_get_all_var_data(self) -> VarData | None:
        """Get all the var data.

        Returns:
            The var data.
        """
        return self._var_data

    def json(self) -> str:
        """Get the JSON representation of the var.

        Returns:
            The JSON representation of the var.
        """
        return json.dumps(
            list(self._var_value),
        )
