"""Classes for immutable object vars."""

from __future__ import annotations

import collections.abc
import dataclasses
import typing
from collections.abc import Mapping
from importlib.util import find_spec
from typing import (
    Any,
    NoReturn,
    TypeVar,
    get_args,
    get_type_hints,
    is_typeddict,
    overload,
)

from reflex_base.utils import serializers, types
from reflex_base.utils.exceptions import VarAttributeError
from reflex_base.utils.types import (
    GenericType,
    get_attribute_access_type,
    get_origin,
    safe_issubclass,
    unionize,
)

from .base import (
    CachedVarOperation,
    CustomVarOperationReturn,
    LiteralVar,
    ToOperation,
    Var,
    VarData,
    cached_property_no_lock,
    figure_out_type,
    var_operation,
    var_operation_return,
)
from .hybrid_property import HybridProperty
from .number import BooleanVar, NumberVar, raise_unsupported_operand_types
from .sequence import ArrayVar, LiteralArrayVar, StringVar

OBJECT_TYPE = TypeVar("OBJECT_TYPE", covariant=True)

KEY_TYPE = TypeVar("KEY_TYPE")
VALUE_TYPE = TypeVar("VALUE_TYPE")

ARRAY_INNER_TYPE = TypeVar("ARRAY_INNER_TYPE")

OTHER_KEY_TYPE = TypeVar("OTHER_KEY_TYPE")


def _determine_value_type(var_type: GenericType):
    origin_var_type = get_origin(var_type) or var_type

    if origin_var_type in types.UnionTypes:
        return unionize(*[
            _determine_value_type(arg)
            for arg in get_args(var_type)
            if arg is not type(None)
        ])

    if is_typeddict(origin_var_type) or dataclasses.is_dataclass(origin_var_type):
        annotations = get_type_hints(origin_var_type)
        return unionize(*annotations.values())

    if origin_var_type in [dict, Mapping, collections.abc.Mapping]:
        args = get_args(var_type)
        return args[1] if args else Any

    return Any


def _unserialized_property_error(var_type: GenericType, name: str) -> VarAttributeError:
    """Build the error for a property that is never sent to the frontend.

    Args:
        var_type: The object var type that declares the property.
        name: The property name.

    Returns:
        The error to raise.
    """
    if types.is_union(var_type):
        detail = f"union type '{var_type}' may not be included in serialized state."
    elif (
        isinstance(var_type, type)
        and serializers.get_serializer(var_type)
        is serializers.serialize_sqlalchemy_base
    ):
        detail = (
            f"SQLAlchemy model '{var_type.__name__}' is not included in serialized "
            "state. Register an `rx.serializer` for the model to include the "
            "value, or access a mapped attribute instead."
        )
    elif isinstance(var_type, type) and dataclasses.is_dataclass(var_type):
        detail = (
            f"dataclass '{var_type.__name__}' is not included in serialized state. "
            "Only declared dataclass fields are serialized; register an "
            "`rx.serializer` for the dataclass to include it."
        )
    else:
        detail = (
            f"Pydantic model '{var_type.__name__}' is not included in serialized "
            "state. Use `@pydantic.computed_field` to include the computed value in "
            "model_dump()."
        )
    return VarAttributeError(f"The property '{name}' on {detail}")


PYTHON_TYPES = (Mapping,)
if find_spec("pydantic"):
    import pydantic

    PYTHON_TYPES += (pydantic.BaseModel,)


class ObjectVar(Var[OBJECT_TYPE], python_types=PYTHON_TYPES):
    """Base class for immutable object vars."""

    def _or_empty(self) -> ObjectVar:
        """View an optional object as an empty object while it holds None.

        Returns:
            The object, guarded against None if its type allows None.
        """
        if types.is_optional(self._var_type):
            return object_or_empty_operation(self)
        return self

    def _key_type(self) -> type:
        """Get the type of the keys of the object.

        Returns:
            The type of the keys of the object.
        """
        return str

    @overload
    def _value_type(
        self: ObjectVar[Mapping[Any, VALUE_TYPE]],
    ) -> type[VALUE_TYPE]: ...

    @overload
    def _value_type(self) -> GenericType: ...

    def _value_type(self) -> GenericType:
        """Get the type of the values of the object.

        Returns:
            The type of the values of the object.
        """
        return _determine_value_type(self._var_type)

    def keys(self) -> ArrayVar[list[str]]:
        """Get the keys of the object.

        Returns:
            The keys of the object.
        """
        return object_keys_operation(self)

    @overload
    def values(
        self: ObjectVar[Mapping[Any, VALUE_TYPE]],
    ) -> ArrayVar[list[VALUE_TYPE]]: ...

    @overload
    def values(self) -> ArrayVar: ...

    def values(self) -> ArrayVar:
        """Get the values of the object.

        Returns:
            The values of the object.
        """
        return object_values_operation(self)

    @overload
    def entries(
        self: ObjectVar[Mapping[Any, VALUE_TYPE]],
    ) -> ArrayVar[list[tuple[str, VALUE_TYPE]]]: ...

    @overload
    def entries(self) -> ArrayVar: ...

    def entries(self) -> ArrayVar:
        """Get the entries of the object.

        Returns:
            The entries of the object.
        """
        return object_entries_operation(self)

    items = entries

    def length(self) -> NumberVar[int]:
        """Get the length of the object.

        Returns:
            The length of the object.
        """
        return self.keys().length()

    def merge(self, other: ObjectVar):
        """Merge two objects.

        Args:
            other: The other object to merge.

        Returns:
            The merged object.
        """
        return object_merge_operation(self, other)

    # NoReturn is used here to catch when key value is Any
    @overload
    def __getitem__(  # pyright: ignore [reportOverlappingOverload]
        self: ObjectVar[Mapping[Any, NoReturn]],
        key: Var | Any,
    ) -> Var: ...

    @overload
    def __getitem__(
        self: (ObjectVar[Mapping[Any, bool]]),
        key: Var | Any,
    ) -> BooleanVar: ...

    @overload
    def __getitem__(
        self: (
            ObjectVar[Mapping[Any, int]]
            | ObjectVar[Mapping[Any, float]]
            | ObjectVar[Mapping[Any, int | float]]
        ),
        key: Var | Any,
    ) -> NumberVar: ...

    @overload
    def __getitem__(
        self: ObjectVar[Mapping[Any, str]],
        key: Var | Any,
    ) -> StringVar: ...

    @overload
    def __getitem__(
        self: ObjectVar[Mapping[Any, list[ARRAY_INNER_TYPE]]],
        key: Var | Any,
    ) -> ArrayVar[list[ARRAY_INNER_TYPE]]: ...

    @overload
    def __getitem__(
        self: ObjectVar[Mapping[Any, tuple[ARRAY_INNER_TYPE, ...]]],
        key: Var | Any,
    ) -> ArrayVar[tuple[ARRAY_INNER_TYPE, ...]]: ...

    @overload
    def __getitem__(
        self: ObjectVar[Mapping[Any, Mapping[OTHER_KEY_TYPE, VALUE_TYPE]]],
        key: Var | Any,
    ) -> ObjectVar[Mapping[OTHER_KEY_TYPE, VALUE_TYPE]]: ...

    @overload
    def __getitem__(
        self: ObjectVar[Mapping[Any, VALUE_TYPE]],
        key: Var | Any,
    ) -> Var[VALUE_TYPE]: ...

    def __getitem__(self, key: Var | Any) -> Var:
        """Get an item from the object.

        Args:
            key: The key to get from the object.

        Returns:
            The item from the object.
        """
        from .sequence import LiteralStringVar

        if not isinstance(key, (StringVar, str, int, NumberVar)) or (
            isinstance(key, NumberVar) and key._is_strict_float()
        ):
            raise_unsupported_operand_types("[]", (type(self), type(key)))
        if isinstance(key, str) and isinstance(Var.create(key), LiteralStringVar):
            return self.__getattr__(key)
        return ObjectItemOperation.create(self, key).guess_type()

    def get(self, key: Var | Any, default: Var | Any | None = None) -> Var:
        """Get an item from the object.

        A present key's value is returned even when it is falsy (``0``, ``""``,
        ``False``, an empty list or dict); a missing key or a ``None`` value falls
        back to the default.

        Args:
            key: The key to get from the object.
            default: The default value if the key is not found.

        Returns:
            The item from the object.
        """
        from reflex_base.components.component import BaseComponent

        value = self.__getitem__(key)  # pyright: ignore[reportUnknownVariableType,reportUnknownMemberType,reportAttributeAccessIssue]
        # Keep computed attributes intact and guard only actual item lookups.
        item = value
        if isinstance(item, ToOperation):
            item = item._original
        if isinstance(item, ObjectItemOperation):
            # The lookup may have been cast, e.g. by a hybrid property.
            value = _own_item(item)._replace(_var_type=value._var_type).guess_type()

        if isinstance(default, BaseComponent):
            from reflex_components_core.core.cond import cond

            return cond(value.is_not_none(), value, default)  # pyright: ignore[reportUnknownMemberType,reportReturnType]

        return object_get_operation(value, default)

    # NoReturn is used here to catch when key value is Any
    @overload
    def __getattr__(  # pyright: ignore [reportOverlappingOverload]
        self: ObjectVar[Mapping[Any, NoReturn]],
        name: str,
    ) -> Var: ...

    @overload
    def __getattr__(
        self: (
            ObjectVar[Mapping[Any, int]]
            | ObjectVar[Mapping[Any, float]]
            | ObjectVar[Mapping[Any, int | float]]
        ),
        name: str,
    ) -> NumberVar: ...

    @overload
    def __getattr__(
        self: ObjectVar[Mapping[Any, str]],
        name: str,
    ) -> StringVar: ...

    @overload
    def __getattr__(
        self: ObjectVar[Mapping[Any, list[ARRAY_INNER_TYPE]]],
        name: str,
    ) -> ArrayVar[list[ARRAY_INNER_TYPE]]: ...

    @overload
    def __getattr__(
        self: ObjectVar[Mapping[Any, tuple[ARRAY_INNER_TYPE, ...]]],
        name: str,
    ) -> ArrayVar[tuple[ARRAY_INNER_TYPE, ...]]: ...

    @overload
    def __getattr__(
        self: ObjectVar[Mapping[Any, Mapping[OTHER_KEY_TYPE, VALUE_TYPE]]],
        name: str,
    ) -> ObjectVar[Mapping[OTHER_KEY_TYPE, VALUE_TYPE]]: ...

    @overload
    def __getattr__(
        self: ObjectVar,
        name: str,
    ) -> ObjectItemOperation: ...

    def __getattr__(self, name: str) -> Var:
        """Get an attribute of the var.

        Args:
            name: The name of the attribute.

        Returns:
            The attribute of the var.

        Raises:
            VarAttributeError: The State var has no such attribute or may have been annotated wrongly.
        """
        if name.startswith("__") and name.endswith("__"):
            return getattr(super(type(self), self), name)

        var_type = self._var_type

        var_type = types.value_inside_optional(var_type)

        fixed_type = get_origin(var_type) or var_type

        if fixed_type in types.UnionTypes and types.is_unserialized_property(
            var_type, name
        ):
            raise _unserialized_property_error(var_type, name)
        if isinstance(fixed_type, type) and not safe_issubclass(fixed_type, Mapping):
            # Resolve the raw descriptor once and reuse it. A HybridProperty resolves to a
            # frontend Var with this object var substituted as `self` (e.g. `State.info.a_b`);
            # any other descriptor is passed to `get_attribute_access_type` so the class
            # lookup is not repeated.
            descriptor = types.get_attribute_descriptor(fixed_type, name)
            if isinstance(descriptor, HybridProperty):
                hybrid_var = descriptor._get_var(self)
                if hybrid_var is None:
                    msg = (
                        f"The hybrid property '{name}' of {fixed_type.__name__} has no "
                        f"frontend value, so it cannot be accessed on `{self!s}`."
                    )
                    raise VarAttributeError(msg)
                return hybrid_var
            if types.is_unserialized_property(fixed_type, name, descriptor):
                raise _unserialized_property_error(fixed_type, name)
            attribute_type = get_attribute_access_type(var_type, name, descriptor)
        elif is_typeddict(fixed_type) or fixed_type in types.UnionTypes:
            attribute_type = get_attribute_access_type(var_type, name)
        else:
            return ObjectItemOperation.create(self, name).guess_type()

        if attribute_type is None:
            msg = (
                f"The State var `{self!s}` of type {self._var_type} has no attribute '{name}' or may have been annotated "
                f"wrongly."
            )
            raise VarAttributeError(msg)
        return ObjectItemOperation.create(self, name, attribute_type).guess_type()

    def contains(self, key: Var | Any) -> BooleanVar:
        """Check if the object contains a key.

        Args:
            key: The key to check.

        Returns:
            The result of the check.
        """
        return object_has_own_property_operation(self._or_empty(), key)


class RestProp(ObjectVar[dict[str, Any]]):
    """A special object var representing forwarded rest props."""

    def merge(self, other: ObjectVar | Mapping[str, Any]):
        """Merge another object into these RestProps.

        Args:
            other: The other object (or plain mapping) to merge.

        Returns:
            The merged RestProp-typed value.
        """
        other_var = (
            other
            if isinstance(other, ObjectVar)
            else LiteralVar.create(other).to(ObjectVar)
        )
        merged_var = object_merge_operation(self, other_var)
        return type(self)(
            _js_expr=str(merged_var),
            _var_type=self._var_type,
            _var_data=VarData.merge(
                self._get_all_var_data(), merged_var._get_all_var_data()
            ),
        )


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class LiteralObjectVar(
    CachedVarOperation, ObjectVar[OBJECT_TYPE], LiteralVar[OBJECT_TYPE]
):
    """Base class for immutable literal object vars."""

    _var_value: Mapping[Var | Any, Var | Any] = dataclasses.field(default_factory=dict)

    def _key_type(self) -> type:
        """Get the type of the keys of the object.

        Returns:
            The type of the keys of the object.
        """
        args_list = typing.get_args(self._var_type)
        return args_list[0] if args_list else Any  # pyright: ignore [reportReturnType]

    def _value_type(self) -> type:
        """Get the type of the values of the object.

        Returns:
            The type of the values of the object.
        """
        args_list = typing.get_args(self._var_type)
        return args_list[1] if args_list else Any  # pyright: ignore [reportReturnType]

    @cached_property_no_lock
    def _cached_var_name(self) -> str:
        """The name of the var.

        Returns:
            The name of the var.
        """
        return (
            "({ "
            + ", ".join([
                f"[{LiteralVar.create(key)!s}] : {LiteralVar.create(value)!s}"
                for key, value in self._var_value.items()
            ])
            + " })"
        )

    def json(self) -> str:
        """Get the JSON representation of the object.

        Returns:
            The JSON representation of the object.

        Raises:
            TypeError: The keys and values of the object must be literal vars to get the JSON representation
        """
        keys_and_values = []
        for key, value in self._var_value.items():
            key = LiteralVar.create(key)
            value = LiteralVar.create(value)
            if not isinstance(key, LiteralVar) or not isinstance(value, LiteralVar):
                msg = "The keys and values of the object must be literal vars to get the JSON representation."
                raise TypeError(msg)
            keys_and_values.append(f"{key.json()}:{value.json()}")
        return "{" + ", ".join(keys_and_values) + "}"

    @classmethod
    def _get_all_var_data_without_creating_var(
        cls,
        value: Mapping,
    ) -> VarData | None:
        """Get all the var data without creating a var.

        Args:
            value: The value to get the var data from.

        Returns:
            The var data.
        """
        return VarData.merge(
            LiteralArrayVar._get_all_var_data_without_creating_var(value),
            LiteralArrayVar._get_all_var_data_without_creating_var(value.values()),
        )

    @cached_property_no_lock
    def _cached_get_all_var_data(self) -> VarData | None:
        """Get all the var data.

        Returns:
            The var data.
        """
        return VarData.merge(
            LiteralArrayVar._get_all_var_data_without_creating_var(self._var_value),
            LiteralArrayVar._get_all_var_data_without_creating_var(
                self._var_value.values()
            ),
            self._var_data,
        )

    @classmethod
    def create(
        cls,
        _var_value: object,
        _var_type: type[OBJECT_TYPE] | None = None,
        _var_data: VarData | None = None,
    ) -> LiteralObjectVar[OBJECT_TYPE]:
        """Create the literal object var.

        Args:
            _var_value: The value of the var: a mapping, or a value that serializes
                to one, such as a dataclass.
            _var_type: The type of the var.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The literal object var.

        Raises:
            TypeError: If the value is not a mapping type or a dataclass.
        """
        if not isinstance(_var_value, collections.abc.Mapping):
            from reflex_base.utils.serializers import serialize

            serialized = serialize(_var_value, get_type=False)
            if not isinstance(serialized, collections.abc.Mapping):
                msg = f"Expected a mapping type or a dataclass, got {_var_value!r} of type {type(_var_value).__name__}."
                raise TypeError(msg)

            return LiteralObjectVar(
                _js_expr="",
                _var_type=(type(_var_value) if _var_type is None else _var_type),
                _var_data=_var_data,
                _var_value=serialized,
            )

        return LiteralObjectVar(
            _js_expr="",
            _var_type=(figure_out_type(_var_value) if _var_type is None else _var_type),
            _var_data=_var_data,
            _var_value=_var_value,
        )


@var_operation
def object_keys_operation(value: ObjectVar):
    """Get the keys of an object.

    Args:
        value: The object to get the keys from.

    Returns:
        The keys of the object.
    """
    return var_operation_return(
        js_expression=f"Object.keys({value!s} ?? {{}})",
        var_type=list[str],
    )


@var_operation
def object_values_operation(value: ObjectVar):
    """Get the values of an object.

    Args:
        value: The object to get the values from.

    Returns:
        The values of the object.
    """
    return var_operation_return(
        js_expression=f"Object.values({value!s} ?? {{}})",
        var_type=list[value._value_type()],
    )


@var_operation
def object_entries_operation(value: ObjectVar):
    """Get the entries of an object.

    Args:
        value: The object to get the entries from.

    Returns:
        The entries of the object.
    """
    return var_operation_return(
        js_expression=f"Object.entries({value!s} ?? {{}})",
        var_type=list[tuple[str, value._value_type()]],
    )


@var_operation
def object_merge_operation(lhs: ObjectVar, rhs: ObjectVar):
    """Merge two objects.

    Args:
        lhs: The first object to merge.
        rhs: The second object to merge.

    Returns:
        The merged object.
    """
    return var_operation_return(
        js_expression=f"({{...{lhs!s}, ...{rhs!s}}})",
        var_type=Mapping[
            lhs._key_type() | rhs._key_type(),
            lhs._value_type() | rhs._value_type(),
        ],
    )


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class ObjectItemOperation(CachedVarOperation, Var):
    """Operation to get an item from an object."""

    _object: ObjectVar = dataclasses.field(
        default_factory=lambda: LiteralObjectVar.create({})
    )
    _key: Var | Any = dataclasses.field(default_factory=lambda: LiteralVar.create(None))

    @cached_property_no_lock
    def _cached_var_name(self) -> str:
        """The name of the operation.

        Returns:
            The name of the operation.
        """
        return f"{self._object!s}?.[{self._key!s}]"

    @classmethod
    def create(
        cls,
        object: ObjectVar,
        key: Var | Any,
        _var_type: GenericType | None = None,
        _var_data: VarData | None = None,
    ) -> ObjectItemOperation:
        """Create the object item operation.

        Args:
            object: The object to get the item from.
            key: The key to get from the object.
            _var_type: The type of the item.
            _var_data: Additional hooks and imports associated with the operation.

        Returns:
            The object item operation.
        """
        return cls(
            _js_expr="",
            _var_type=object._value_type() if _var_type is None else _var_type,
            _var_data=_var_data,
            _object=object,
            _key=key if isinstance(key, Var) else LiteralVar.create(key),
        )


@var_operation
def _own_item(item: ObjectItemOperation):
    """Read a dictionary entry without following the JavaScript prototype.

    Like ``?.[]``, the key is only evaluated when the object is not nullish.

    Args:
        item: The typed lookup, including its object and key expressions.

    Returns:
        The own property value or undefined if absent.
    """
    return var_operation_return(
        js_expression=(
            "((obj, getKey) => { if (obj == null) return undefined; "
            "const key = getKey(); "
            "return Object.hasOwn(obj, key) ? obj[key] : undefined; })"
            f"(({item._object!s}), () => ({item._key!s}))"
        ),
        var_type=item._var_type,
    )


@var_operation
def object_get_operation(value: Var, default: Var | Any):
    """Get an object item, or a default when it is missing or None.

    Args:
        value: The object item.
        default: The value to use when the item is null or undefined.

    Returns:
        The item, or the default.
    """
    return var_operation_return(
        js_expression=f"(({value!s}) ?? ({default!s}))",
        var_type=unionize(
            types.value_inside_optional(value._var_type), default._var_type
        ),
    )


@var_operation
def object_or_empty_operation(
    value: Var,
) -> CustomVarOperationReturn[Mapping[Any, Any]]:
    """View an optional object as an empty object while it holds None.

    Args:
        value: The optional object.

    Returns:
        The guarded object operation, typed without None.
    """
    return var_operation_return(
        js_expression=f"({value!s} ?? {{}})",
        var_type=types.value_inside_optional(value._var_type),
    )


@var_operation
def object_has_own_property_operation(object: ObjectVar, key: Var):
    """Check if an object has a key.

    Args:
        object: The object to check.
        key: The key to check.

    Returns:
        The result of the check.
    """
    return var_operation_return(
        js_expression=f"{object!s}.hasOwnProperty({key!s})",
        var_type=bool,
    )
