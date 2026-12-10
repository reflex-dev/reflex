"""Contains custom types and methods to check types."""

from __future__ import annotations

import ast
import builtins
import dataclasses
import logging
import sys
import types
import typing
from collections.abc import Callable, Iterable, Mapping, Sequence
from enum import Enum
from functools import lru_cache
from importlib.util import find_spec
from types import GenericAlias
from typing import (  # noqa: UP035
    TYPE_CHECKING,
    Any,
    Awaitable,
    ClassVar,
    Dict,
    ForwardRef,
    List,
    Literal,
    MutableMapping,
    NoReturn,
    Protocol,
    Tuple,
    TypeVar,
    Union,
    _eval_type,  # pyright: ignore [reportAttributeAccessIssue]
    _GenericAlias,  # pyright: ignore [reportAttributeAccessIssue]
    _SpecialGenericAlias,  # pyright: ignore [reportAttributeAccessIssue]
    cast,
    get_args,
)
from typing import Self as Self
from typing import get_origin as get_origin_og
from typing import get_type_hints as get_type_hints_og

import typing_extensions
from typing_extensions import TypeAliasType, TypeIs, TypeVarTuple, is_typeddict
from typing_extensions import override as override

from reflex_base import constants
from reflex_base.utils.compat import annotations_from_namespace, declares_annotation

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    PROPERTY_CLASSES: tuple[type, ...]

# Potential GenericAlias types for isinstance checks.
GenericAliasTypes = (_GenericAlias, GenericAlias, _SpecialGenericAlias)

_AnnotatedAlias = type(typing.Annotated[int, ""])

# Potential Union types for isinstance checks.
UnionTypes = (Union, types.UnionType)

# Potential TypeAliasType classes for isinstance checks. On 3.12+ the native
# typing.TypeAliasType (produced by the `type` statement) and the
# typing_extensions backport are distinct classes.
TypeAliasTypes: tuple[type, ...] = (
    (TypeAliasType, typing.TypeAliasType)
    if sys.version_info >= (3, 12)
    else (TypeAliasType,)
)

# Potential TypeVarTuple classes for isinstance checks: the native class and
# the typing_extensions backport, which may be distinct.
TypeVarTuples: tuple[type, ...] = (TypeVarTuple, typing.TypeVarTuple)

# Potential type parameter classes for isinstance checks. The typing_extensions
# ParamSpec instantiates the native class, so it needs no separate entry.
TypeParams: tuple[type, ...] = (TypeVar, typing.ParamSpec, *TypeVarTuples)

# Union of generic types.
GenericType = type | _GenericAlias

# Valid state var types.
PrimitiveTypes = (int, float, bool, str, list, dict, set, tuple)
StateVarTypes = (*PrimitiveTypes, type(None))

if TYPE_CHECKING:
    from pydantic import BaseModel

    from reflex_base.vars.base import Var

VAR1 = TypeVar("VAR1", bound="Var")
VAR2 = TypeVar("VAR2", bound="Var")
VAR3 = TypeVar("VAR3", bound="Var")
VAR4 = TypeVar("VAR4", bound="Var")
VAR5 = TypeVar("VAR5", bound="Var")
VAR6 = TypeVar("VAR6", bound="Var")
VAR7 = TypeVar("VAR7", bound="Var")


class _ArgsSpec0(Protocol):
    def __call__(self) -> Sequence[Var]: ...


class _ArgsSpec1(Protocol):
    def __call__(self, var1: VAR1, /) -> Sequence[Var]: ...  # pyright: ignore [reportInvalidTypeVarUse]


class _ArgsSpec2(Protocol):
    def __call__(self, var1: VAR1, var2: VAR2, /) -> Sequence[Var]: ...  # pyright: ignore [reportInvalidTypeVarUse]


class _ArgsSpec3(Protocol):
    def __call__(self, var1: VAR1, var2: VAR2, var3: VAR3, /) -> Sequence[Var]: ...  # pyright: ignore [reportInvalidTypeVarUse]


class _ArgsSpec4(Protocol):
    def __call__(
        self,
        var1: VAR1,  # pyright: ignore [reportInvalidTypeVarUse]
        var2: VAR2,  # pyright: ignore [reportInvalidTypeVarUse]
        var3: VAR3,  # pyright: ignore [reportInvalidTypeVarUse]
        var4: VAR4,  # pyright: ignore [reportInvalidTypeVarUse]
        /,
    ) -> Sequence[Var]: ...


class _ArgsSpec5(Protocol):
    def __call__(
        self,
        var1: VAR1,  # pyright: ignore [reportInvalidTypeVarUse]
        var2: VAR2,  # pyright: ignore [reportInvalidTypeVarUse]
        var3: VAR3,  # pyright: ignore [reportInvalidTypeVarUse]
        var4: VAR4,  # pyright: ignore [reportInvalidTypeVarUse]
        var5: VAR5,  # pyright: ignore [reportInvalidTypeVarUse]
        /,
    ) -> Sequence[Var]: ...


class _ArgsSpec6(Protocol):
    def __call__(
        self,
        var1: VAR1,  # pyright: ignore [reportInvalidTypeVarUse]
        var2: VAR2,  # pyright: ignore [reportInvalidTypeVarUse]
        var3: VAR3,  # pyright: ignore [reportInvalidTypeVarUse]
        var4: VAR4,  # pyright: ignore [reportInvalidTypeVarUse]
        var5: VAR5,  # pyright: ignore [reportInvalidTypeVarUse]
        var6: VAR6,  # pyright: ignore [reportInvalidTypeVarUse]
        /,
    ) -> Sequence[Var]: ...


class _ArgsSpec7(Protocol):
    def __call__(
        self,
        var1: VAR1,  # pyright: ignore [reportInvalidTypeVarUse]
        var2: VAR2,  # pyright: ignore [reportInvalidTypeVarUse]
        var3: VAR3,  # pyright: ignore [reportInvalidTypeVarUse]
        var4: VAR4,  # pyright: ignore [reportInvalidTypeVarUse]
        var5: VAR5,  # pyright: ignore [reportInvalidTypeVarUse]
        var6: VAR6,  # pyright: ignore [reportInvalidTypeVarUse]
        var7: VAR7,  # pyright: ignore [reportInvalidTypeVarUse]
        /,
    ) -> Sequence[Var]: ...


ArgsSpec = (
    _ArgsSpec0
    | _ArgsSpec1
    | _ArgsSpec2
    | _ArgsSpec3
    | _ArgsSpec4
    | _ArgsSpec5
    | _ArgsSpec6
    | _ArgsSpec7
)

# Defined via TypeAliasType so the alias name survives type introspection
# (e.g. get_type_hints) instead of expanding to its full definition; docs render
# the short name. Reverting to plain assignment would regress that display.
Scope = TypeAliasType("Scope", MutableMapping[str, Any])
Message = TypeAliasType("Message", MutableMapping[str, Any])

Receive = TypeAliasType("Receive", Callable[[], Awaitable[Message]])
Send = TypeAliasType("Send", Callable[[Message], Awaitable[None]])

ASGIApp = TypeAliasType("ASGIApp", Callable[[Scope, Receive, Send], Awaitable[None]])

PrimitiveToAnnotation = {
    list: List,  # noqa: UP006
    tuple: Tuple,  # noqa: UP006
    dict: Dict,  # noqa: UP006
}


class Unset:
    """A class to represent an unset value.

    This is used to differentiate between a value that is not set and a value that is set to None.
    """

    def __repr__(self) -> str:
        """Return the string representation of the class.

        Returns:
            The string representation of the class.
        """
        return "Unset"

    def __bool__(self) -> bool:
        """Return False when the class is used in a boolean context.

        Returns:
            False
        """
        return False


@lru_cache
def _get_origin_cached(tp: Any):
    return get_origin_og(tp)


def get_origin(tp: Any):
    """Get the origin of a class.

    Args:
        tp: The class to get the origin of.

    Returns:
        The origin of the class.
    """
    return (
        origin
        if (origin := getattr(tp, "__origin__", None)) is not None
        else _get_origin_cached(tp)
    )


@lru_cache(maxsize=1024)
def _get_args_cached(tp: Any) -> tuple[Any, ...]:
    """Get the generic arguments of a type, memoized on the type.

    Args:
        tp: The type to get the arguments of.

    Returns:
        The generic arguments of the type.
    """
    return get_args(tp)


@lru_cache
def is_generic_alias(cls: GenericType) -> bool:
    """Check whether the class is a generic alias.

    Args:
        cls: The class to check.

    Returns:
        Whether the class is a generic alias.
    """
    return isinstance(cls, GenericAliasTypes)


@lru_cache
def get_type_hints(obj: Any) -> dict[str, Any]:
    """Get the type hints of a class.

    Args:
        obj: The class to get the type hints of.

    Returns:
        The type hints of the class.
    """
    return get_type_hints_og(obj)


def _typed_dict_qualifier(hint: Any) -> Any:
    """Get the ``Required``/``NotRequired`` qualifier of a TypedDict field hint.

    Args:
        hint: The field's hint, resolved with extras.

    Returns:
        The origin of the hint once ``Annotated`` and ``ReadOnly`` are unwrapped.
    """
    while (origin := get_origin_og(hint)) in (
        typing_extensions.Annotated,
        typing_extensions.ReadOnly,
    ):
        hint = get_args(hint)[0]
    return origin


_TYPED_DICT_QUALIFIERS = (
    typing_extensions.Annotated,
    typing_extensions.NotRequired,
    typing_extensions.ReadOnly,
    typing_extensions.Required,
)


class _LenientNames(dict):
    """Names to evaluate an annotation with: an undefined name reads as ``Any``."""

    def __init__(self, globalns: dict[str, Any]):
        """Look names up in a module's globals, then in builtins.

        Args:
            globalns: The module's globals.
        """
        super().__init__()
        self._globalns = globalns

    def defines(self, key: str) -> bool:
        """Check whether a name is a global or a builtin.

        Args:
            key: The name.

        Returns:
            Whether the name is defined.
        """
        return key in self._globalns or hasattr(builtins, key)

    def __missing__(self, key: str) -> Any:
        """Resolve a name the annotation uses.

        Args:
            key: The name.

        Returns:
            The global or builtin it names, otherwise ``Any``.
        """
        if key in self._globalns:
            return self._globalns[key]
        return getattr(builtins, key, Any)


class _UndefinedReferences(ast.NodeTransformer):
    """Shorten ``a.b[c]`` to ``a`` when ``a`` is undefined, so it reads as ``Any``."""

    def __init__(self, names: _LenientNames):
        """Check names against those an annotation is evaluated with.

        Args:
            names: The names the annotation is evaluated with.
        """
        self._names = names

    def _visit_reference(self, node: ast.Attribute | ast.Subscript) -> ast.AST:
        """Replace an attribute or subscript of an undefined name by the name.

        Args:
            node: The attribute access or subscript.

        Returns:
            The undefined root name, otherwise the visited node.
        """
        root = node.value
        while isinstance(root, (ast.Attribute, ast.Subscript)):
            root = root.value
        if isinstance(root, ast.Name) and not self._names.defines(root.id):
            return root
        return self.generic_visit(node)

    visit_Attribute = visit_Subscript = _visit_reference  # noqa: N815


def _eval_lenient(source: str, globalns: dict[str, Any]) -> Any:
    """Evaluate an annotation, reading undefined names and their attributes as ``Any``.

    Args:
        source: The annotation's source.
        globalns: The globals of the module defining the annotation.

    Returns:
        The evaluated annotation, or ``Any`` when it still cannot be evaluated.
    """
    names = _LenientNames(globalns)
    try:
        tree = _UndefinedReferences(names).visit(ast.parse(source, mode="eval"))
        return eval(compile(tree, "<annotation>", "eval"), globalns, names)
    except Exception:
        return Any


def _typed_dict_annotations(typed_dict: Any) -> dict[str, Any]:
    """Get a TypedDict's field annotations without failing on undefined names.

    Args:
        typed_dict: The TypedDict class.

    Returns:
        Each field's annotation, with names that cannot be resolved, as those
        imported only for type checking, left as forward references.
    """
    return typing_extensions.get_annotations(
        typed_dict, format=typing_extensions.Format.FORWARDREF
    )


def _typed_dict_hints(typed_dict: Any, include_extras: bool) -> dict[str, Any]:
    """Resolve the hints of a TypedDict's fields.

    A name that cannot be resolved, as one imported only for type checking,
    reads as ``Any`` in the field that uses it, so the other fields still
    resolve.

    Args:
        typed_dict: The TypedDict class.
        include_extras: Whether to keep qualifiers and ``Annotated`` metadata.

    Returns:
        The hint of each field.
    """
    try:
        return typing_extensions.get_type_hints(
            typed_dict, include_extras=include_extras
        )
    except NameError:
        pass
    hints = {}
    for name, hint in _typed_dict_annotations(typed_dict).items():
        if isinstance(hint, typing.ForwardRef):
            module = sys.modules.get(hint.__forward_module__ or typed_dict.__module__)
            globalns = vars(module) if module is not None else {}
            hint = _eval_lenient(hint.__forward_arg__, globalns)
        while not include_extras and get_origin_og(hint) in _TYPED_DICT_QUALIFIERS:
            hint = get_args(hint)[0]
        hints[name] = hint
    return hints


def get_required_typed_dict_keys(typed_dict: Any) -> frozenset[str]:
    """Resolve the required keys of a TypedDict.

    ``__required_keys__`` misses ``Required``/``NotRequired`` qualifiers it
    cannot see at class creation: those written as strings under postponed
    annotations, and ``typing_extensions`` qualifiers on a ``typing.TypedDict``
    on Python 3.10. The resolved type hints correct it.

    Args:
        typed_dict: The TypedDict class, or a specialization of a generic one.

    Returns:
        The names of the required keys.
    """
    typed_dict = get_origin_og(typed_dict) or typed_dict
    required = frozenset(getattr(typed_dict, "__required_keys__", frozenset()))
    try:
        hints = _typed_dict_hints(typed_dict, include_extras=True)
    except Exception:
        return required
    qualifiers = {name: _typed_dict_qualifier(hint) for name, hint in hints.items()}
    return (
        required
        | {
            name
            for name, origin in qualifiers.items()
            if origin is typing_extensions.Required
        }
    ) - {
        name
        for name, origin in qualifiers.items()
        if origin is typing_extensions.NotRequired
    }


def get_typed_dict_field_types(typed_dict: Any) -> dict[str, Any]:
    """Resolve the field types of a TypedDict.

    Qualifiers and ``Annotated`` metadata are stripped, type aliases resolved,
    names that cannot be resolved read as ``Any`` in the fields that use them,
    and type arguments substituted: those of a specialization (``Data[str]``)
    and those of the specialized generic bases fields are inherited through
    (``class Data(Base[str])``), unless the subclass redeclares the field.

    Args:
        typed_dict: The TypedDict class, or a specialization of a generic one.

    Returns:
        The type of each field.

    Raises:
        TypeError: If a field's type has a type variable the TypedDict does not
            declare, as when Python 3.11 drops the type arguments of a
            ``typing.TypedDict`` subclass of a specialized generic TypedDict.
    """
    origin = get_origin_og(typed_dict) or typed_dict
    field_types = _typed_dict_hints(origin, include_extras=False)
    # Hints of inherited fields still name the generic base's type parameters,
    # so take them from each base unless this class redeclares the field.
    annotations = _typed_dict_annotations(origin)
    for base in typing_extensions.get_original_bases(origin):
        base_origin = get_origin_og(base) or base
        if typing_extensions.is_typeddict(base_origin):
            if base is base_origin and (
                params := getattr(base_origin, "__parameters__", ())
            ):
                # An unsubscripted generic base takes its type parameters'
                # defaults, or Any; a TypeVar has no has_default before 3.13.
                base = base_origin[
                    tuple(
                        param.__default__
                        if getattr(param, "has_default", bool)()
                        else Any
                        for param in params
                    )
                ]
            base_annotations = _typed_dict_annotations(base_origin)
            field_types.update(
                (name, hint)
                for name, hint in get_typed_dict_field_types(base).items()
                if annotations[name] == base_annotations[name]
            )
    substitution = _match_type_args(
        getattr(origin, "__parameters__", ()), get_args(typed_dict)
    )
    declared = getattr(typed_dict, "__parameters__", ())
    for name, hint in field_types.items():
        if isinstance(hint, TypeVar) and hint in substitution:
            hint = substitution[hint]
        elif substitution and (params := getattr(hint, "__parameters__", ())):
            hint = _apply_type_params(hint, params, substitution)
        hint = resolve_type_alias(hint)
        params = (
            (hint,)
            if isinstance(hint, TypeVar)
            else getattr(hint, "__parameters__", ())
        )
        if undeclared := [param for param in params if param not in declared]:
            msg = (
                f"Field {name!r} of TypedDict {origin.__qualname__} has type {hint}, "
                f"but the TypedDict does not declare {', '.join(map(str, undeclared))}. "
                "On Python 3.11, a typing.TypedDict subclass drops the type "
                "arguments of its generic bases: define these TypedDicts with "
                "typing_extensions.TypedDict instead."
            )
            raise TypeError(msg)
        field_types[name] = hint
    return field_types


def _unionize(args: list[GenericType]) -> GenericType:
    if not args:
        return Any  # pyright: ignore [reportReturnType]
    if len(args) == 1:
        return args[0]
    return Union[tuple(args)]  # noqa: UP007


def unionize(*args: GenericType) -> type:
    """Unionize the types.

    Args:
        args: The types to unionize.

    Returns:
        The unionized types.
    """
    return _unionize([arg for arg in args if arg is not NoReturn])


def is_none(cls: GenericType) -> bool:
    """Check if a class is None.

    Args:
        cls: The class to check.

    Returns:
        Whether the class is None.
    """
    return cls is type(None) or cls is None


def is_non_string_sequence(value: object) -> TypeIs[Sequence[Any]]:
    """Check if a value is a sequence other than a str or bytes, e.g. a list of events.

    Separate list and tuple checks come first: they are the common case, and
    cheaper than the Sequence ABC check.

    Args:
        value: The value to check.

    Returns:
        Whether the value is a sequence and not a str or bytes.
    """
    return (
        isinstance(value, list)  # noqa: SIM101 - a lone list check is the fastest
        or isinstance(value, tuple)
        or (isinstance(value, Sequence) and not isinstance(value, (str, bytes)))
    )


def is_union(cls: GenericType) -> bool:
    """Check if a class is a Union.

    Args:
        cls: The class to check.

    Returns:
        Whether the class is a Union.
    """
    origin = getattr(cls, "__origin__", None)
    if origin is Union:
        return True
    return origin is None and isinstance(cls, types.UnionType)


def is_literal(cls: GenericType) -> bool:
    """Check if a class is a Literal.

    Args:
        cls: The class to check.

    Returns:
        Whether the class is a literal.
    """
    return getattr(cls, "__origin__", None) is Literal


@lru_cache
def has_args(cls: type) -> bool:
    """Check if the class has generic parameters.

    Args:
        cls: The class to check.

    Returns:
        Whether the class has generic
    """
    if get_args(cls):
        return True

    # Check if the class inherits from a generic class (using __orig_bases__)
    if hasattr(cls, "__orig_bases__"):
        for base in cls.__orig_bases__:
            if get_args(base):
                return True

    return False


def is_optional(cls: GenericType) -> bool:
    """Check if a class is an Optional.

    Args:
        cls: The class to check.

    Returns:
        Whether the class is an Optional.
    """
    return (
        cls is None
        or cls is type(None)
        or (is_union(cls) and type(None) in get_args(cls))
    )


def is_classvar(a_type: Any) -> bool:
    """Check if a type is a ClassVar.

    Args:
        a_type: The type to check.

    Returns:
        Whether the type is a ClassVar.
    """
    return (
        a_type is ClassVar
        or (type(a_type) is _GenericAlias and a_type.__origin__ is ClassVar)
        or (
            type(a_type) is ForwardRef and a_type.__forward_arg__.startswith("ClassVar")
        )
    )


def _match_type_args(
    type_params: tuple[Any, ...], args: tuple[Any, ...]
) -> dict[Any, Any]:
    """Match subscription arguments to type parameters.

    A TypeVarTuple absorbs the middle arguments (mapped to a tuple); plain
    parameters before and after it match positionally from either end.

    Args:
        type_params: The alias's type parameters.
        args: The subscription arguments.

    Returns:
        A mapping from each type parameter to its argument(s).
    """
    tvt_index = next(
        (i for i, p in enumerate(type_params) if isinstance(p, TypeVarTuples)), None
    )
    if tvt_index is None:
        return dict(zip(type_params, args, strict=False))
    n_after = len(type_params) - tvt_index - 1
    substitution: dict[Any, Any] = dict(
        zip(type_params[:tvt_index], args[:tvt_index], strict=False)
    )
    substitution[type_params[tvt_index]] = args[tvt_index : len(args) - n_after]
    if n_after:
        substitution.update(zip(type_params[-n_after:], args[-n_after:], strict=False))
    return substitution


def _unpacked_type_var_tuple(arg: Any) -> Any | None:
    """Get the TypeVarTuple an unpacked argument (``*Ts``) refers to.

    Args:
        arg: The argument to inspect.

    Returns:
        The TypeVarTuple, or None if the argument does not unpack one.
    """
    if isinstance(arg, TypeVarTuples):
        return arg
    args = get_args(arg)
    return args[0] if len(args) == 1 and isinstance(args[0], TypeVarTuples) else None


def _substitute_type_params(
    cls: GenericType, substitution: dict[Any, Any]
) -> GenericType:
    """Substitute type parameters by rebuilding the type, expanding unpacked TypeVarTuples.

    Args:
        cls: The type to substitute into.
        substitution: Mapping from type parameter to argument(s).

    Returns:
        The type with its parameters replaced.
    """
    if isinstance(cls, TypeParams):
        return substitution.get(cls, cls)
    if not getattr(cls, "__parameters__", ()):
        return cls
    args: list[Any] = []
    for arg in get_args(cls):
        if (tvt := _unpacked_type_var_tuple(arg)) is not None:
            args.extend(substitution.get(tvt, (arg,)))
        elif isinstance(arg, list):  # a Callable's parameter list
            args.append([_substitute_type_params(a, substitution) for a in arg])
        else:
            args.append(_substitute_type_params(arg, substitution))
    if is_union(cls):
        return unionize(*args)
    return get_origin(cls)[tuple(args)]


def _apply_type_params(
    value: GenericType, params: tuple[Any, ...], substitution: dict[Any, Any]
) -> GenericType:
    """Replace the type parameters of a generic type with their arguments.

    Args:
        value: The generic type to subscript.
        params: The parameters of value, in appearance order.
        substitution: Mapping from type parameter to argument(s).

    Returns:
        The type with its parameters replaced.
    """
    flattened: list[Any] = []
    for param in params:
        if isinstance(param, TypeVarTuples):
            flattened.extend(substitution.get(param, (param,)))
        else:
            flattened.append(substitution.get(param, param))
    try:
        return value[tuple(flattened)]  # pyright: ignore[reportIndexIssue]
    except TypeError:
        # Python 3.11 rejects a ParamSpec next to an unpacked TypeVarTuple, so
        # substitute by hand instead.
        return _substitute_type_params(value, substitution)


def _annotated_origin(cls: Any) -> Any:
    """Get the type that ``Annotated[X, ...]`` annotates.

    Args:
        cls: The type to inspect.

    Returns:
        ``X`` for ``Annotated[X, ...]``, else None.
    """
    return cls.__origin__ if type(cls) is _AnnotatedAlias else None


def resolve_type_alias(cls: GenericType) -> GenericType:
    """Resolve a type alias to its underlying value.

    Unwraps ``Annotated[X, ...]`` to ``X``, and resolves TypeAliasTypes (PEP 695
    ``type`` statement): bare aliases, subscripted generic aliases (``Keys[str]``
    for ``type Keys[T] = list[T]``, substituting the type parameters into the
    alias value), and aliases appearing as members of a union.

    Args:
        cls: The type to resolve.

    Returns:
        The resolved type, or the original type if it contains no alias.
    """
    # ``Annotated`` metadata (a pydantic discriminator, a validator, a unit) is
    # never part of the type Reflex reasons about, and ``__origin__`` already
    # flattens nested annotations. Unwrapped before the alias branches so that
    # ``Annotated[SomeAlias, ...]`` resolves both layers.
    if (annotated := _annotated_origin(cls)) is not None:
        return resolve_type_alias(annotated)
    origin = get_origin(cls)
    # The subscripted case is checked first so ``Keys[str]`` keeps its arguments.
    if isinstance(origin, TypeAliasTypes):
        value = resolve_type_alias(origin.__value__)
        if params := getattr(value, "__parameters__", ()):
            value = _apply_type_params(
                value,
                params,
                _match_type_args(origin.__type_params__, get_args(cls)),
            )
        return resolve_type_alias(value)
    if isinstance(cls, TypeAliasTypes):
        return resolve_type_alias(cls.__value__)
    if is_union(cls):
        # Rebuild the union only when a member actually resolved, so the
        # common alias-free case allocates nothing.
        resolved_args = None
        args = get_args(cls)
        for index, arg in enumerate(args):
            resolved = resolve_type_alias(arg)
            if resolved is not arg:
                if resolved_args is None:
                    resolved_args = list(args)
                resolved_args[index] = resolved
        if resolved_args is not None:
            return unionize(*resolved_args)
    return cls


def value_inside_optional(cls: GenericType) -> GenericType:
    """Get the value inside an Optional type or the original type.

    Args:
        cls: The class to check.

    Returns:
        The value inside the Optional type or the original type.
    """
    if is_union(cls) and len(args := get_args(cls)) >= 2 and type(None) in args:
        if len(args) == 2:
            return args[0] if args[1] is type(None) else args[1]
        return unionize(*[arg for arg in args if arg is not type(None)])
    return cls


def _get_pydantic_fields(cls: GenericType) -> dict[str, Any]:
    """Get model fields using the supported Pydantic API.

    Args:
        cls: The class to check.

    Returns:
        The model's fields, or an empty dictionary for other classes.
    """
    fields = getattr(cls, "model_fields", None)
    return fields if isinstance(fields, dict) else getattr(cls, "__fields__", {})


def get_field_type(cls: GenericType, field_name: str) -> GenericType | None:
    """Get the type of a field in a class.

    Args:
        cls: The class to check.
        field_name: The name of the field to check.

    Returns:
        The type of the field, if it exists, else None.
    """
    if (fields := getattr(cls, "_fields", None)) is not None and field_name in fields:
        return fields[field_name].annotated_type
    field = _get_pydantic_fields(cls).get(field_name)
    if field is not None and hasattr(field, "annotation"):
        annotation = field.annotation
        if not isinstance(annotation, (str, ForwardRef)):
            return annotation
    type_hints = get_type_hints(cls)
    return type_hints.get(field_name, None)


@lru_cache
def _get_property_classes() -> tuple[type, ...]:
    """Resolve the legacy property-class tuple on explicit access.

    Returns:
        Python's property class and SQLAlchemy's hybrid property class when
        SQLAlchemy is installed.
    """
    if find_spec("sqlalchemy") and find_spec("sqlalchemy.ext"):
        from sqlalchemy.ext.hybrid import hybrid_property

        return property, hybrid_property
    return (property,)


def __getattr__(name: str) -> object:
    """Resolve compatibility attributes without importing optional runtimes.

    Args:
        name: The module attribute being requested.

    Returns:
        The lazily resolved compatibility value.

    Raises:
        AttributeError: If the module does not define the requested attribute.
    """
    if name == "PROPERTY_CLASSES":
        return _get_property_classes()
    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)


def __dir__() -> list[str]:
    """List module attributes, including lazy compatibility exports.

    Returns:
        The module's attribute names.
    """
    return sorted({*globals(), "PROPERTY_CLASSES"})


def get_property_hint(attr: Any | None) -> GenericType | None:
    """Check if an attribute is a property and return its type hint.

    Args:
        attr: The descriptor to check.

    Returns:
        The type hint of the property, if it is a property, else None.
    """
    if not isinstance(attr, property):
        sqlalchemy_hybrid = sys.modules.get("sqlalchemy.ext.hybrid")
        if sqlalchemy_hybrid is None or not isinstance(
            attr, sqlalchemy_hybrid.hybrid_property
        ):
            return None
    if (getter := getattr(attr, "fget", None)) is None:
        return None
    hints = get_type_hints(getter)
    return hints.get("return", None)


_NO_DESCRIPTOR: Any = object()


def get_attribute_descriptor(cls: GenericType, name: str) -> Any:
    """Resolve the raw class attribute for ``name`` without raising.

    Centralizes the lookup ``get_attribute_access_type`` performs so a caller that also
    needs the descriptor itself (e.g. to detect a property-like class such as
    ``HybridProperty``) can share one lookup instead of repeating it.

    Args:
        cls: The class to read the attribute from.
        name: The attribute name.

    Returns:
        The resolved attribute/descriptor, or ``None`` if it is absent.
    """
    try:
        return getattr(cls, name, None)
    except NotImplementedError:
        return None


def is_unserialized_property(
    cls: GenericType, name: str, descriptor: Any = _NO_DESCRIPTOR
) -> bool:
    """Check whether ``name`` is a property that the default serializer of ``cls`` omits.

    Dataclasses serialize their fields only. Pydantic models serialize with the stock
    ``model_dump()``, which adds ``computed_field`` properties only. A registered
    serializer, a ``model_serializer`` or an overridden ``model_dump`` may include the
    property, so it is not flagged. A union is flagged if any member omits it.

    Args:
        cls: The type to check.
        name: The attribute name.
        descriptor: The attribute of ``name`` on ``cls``, if already resolved; ``cls``
            must then be a class.

    Returns:
        Whether the frontend never receives the value of the property.
    """
    if descriptor is _NO_DESCRIPTOR:
        if is_union(cls):
            return any(is_unserialized_property(arg, name) for arg in get_args(cls))
        cls = get_origin(cls) or cls
        if not isinstance(cls, type):
            return False
        descriptor = get_attribute_descriptor(cls, name)
    if not isinstance(descriptor, property):
        return False

    from reflex_base.utils import serializers

    serializer = serializers.get_serializer(cls)
    if serializer is serializers.serialize_sqlalchemy_base:
        import sqlalchemy

        return name not in sqlalchemy.inspect(cls).attrs

    if dataclasses.is_dataclass(cls):
        return serializer is None and name not in {
            field.name for field in dataclasses.fields(cls)
        }
    decorators = getattr(cls, "__pydantic_decorators__", None)
    if decorators is None or decorators.model_serializers:
        return False
    model = cast("type[BaseModel]", cls)
    return (
        serializer in (serializers.serialize_base_model, serializers.serialize_sqlmodel)
        and model.model_dump.__module__ in ("pydantic.main", "sqlmodel.main")
        and name not in model.model_computed_fields
    )


def _get_mapped_annotation(cls: type, name: str) -> GenericType | None:
    """Get the type that a SQLAlchemy model declares for an attribute with ``Mapped[...]``.

    Only the annotation of ``name`` is resolved, in the module of the class that
    declares it, so a symbol imported only for type checking may annotate any
    other attribute.

    Args:
        cls: The mapped class.
        name: The attribute name.

    Returns:
        The type ``T`` of a resolvable ``Mapped[T]`` annotation without ``None``, as
        the column decides nullability, else None, also when ``T`` is ``Any`` or
        ``object``.
    """
    from sqlalchemy.orm import Mapped

    for klass in cls.__mro__:
        annotations = annotations_from_namespace(klass.__dict__)
        if name in annotations:
            break
    else:
        return None
    hint = _resolve_annotation(
        annotations[name],
        getattr(sys.modules.get(klass.__module__), "__dict__", None),
    )
    origin = get_origin(hint)
    if not (isinstance(origin, type) and issubclass(origin, Mapped)):
        return None
    type_ = value_inside_optional(resolve_type_alias(get_args(hint)[0]))
    # `Mapped[Any]` defers to the column type.
    return None if type_ is Any or type_ is object else type_


def _get_column_python_type(column_type: Any) -> GenericType | None:
    """Get the python type of a SQLAlchemy column type.

    Args:
        column_type: The SQLAlchemy column type.

    Returns:
        The python type, parametrized by the item type of an array type unless
        that is uninformative, or None if the column type does not implement it.
    """
    try:
        type_ = column_type.python_type
    except NotImplementedError:
        return None
    if hasattr(column_type, "item_type"):
        try:
            item_type = column_type.item_type.python_type
        except NotImplementedError:
            return type_
        # The bare array type of e.g. ARRAY(JSON) lets `Mapped[...]` refine it.
        if item_type is not object:
            type_ = PrimitiveToAnnotation.get(type_, type_)[item_type]
    return type_


@lru_cache(maxsize=1024)
def _get_column_access_type(cls: type, name: str) -> GenericType | None:
    """Get the type of a mapped column of a SQLAlchemy model.

    The python type of the column type wins, unless it is uninformative (``object``
    for JSON, or not implemented) or the ``Mapped[...]`` annotation refines it, e.g.
    ``Mapped[dict[str, int]]`` over ``dict``. The column decides nullability.

    Args:
        cls: The mapped class.
        name: The column attribute name.

    Returns:
        The type of the column, or None if unknown.
    """
    import sqlalchemy

    column = sqlalchemy.inspect(cls).columns[name]
    type_ = _get_column_python_type(column.type)
    if type_ is None or type_ is object:
        type_ = _get_mapped_annotation(cls, name) or type_
    # A parametrized python type, e.g. `List[int]` of an ARRAY column, is kept.
    # Type parameters and TypedDict keys refine a bare one; a subclass such as
    # `bool` over `int` does not, as the database returns `type_` itself. A
    # parametrized generic TypedDict does not either: its keys are not resolved.
    elif (
        isinstance(type_, type)
        and (declared := _get_mapped_annotation(cls, name)) is not None
        and (
            (get_origin(declared) or declared) is type_
            or (type_ is dict and typing_extensions.is_typeddict(declared))
        )
    ):
        type_ = declared
    if type_ is not None and getattr(column, "nullable", False):
        return type_ | None
    return type_


def get_attribute_access_type(
    cls: GenericType, name: str, descriptor: Any = _NO_DESCRIPTOR
) -> GenericType | None:
    """Check if an attribute can be accessed on the cls and return its type.

    Supports pydantic models, unions, and annotated attributes on rx.Model.

    Args:
        cls: The class to check.
        name: The name of the attribute to check.
        descriptor: A pre-resolved descriptor for ``name`` on ``cls`` (from
            ``get_attribute_descriptor``); resolved here when not provided.

    Returns:
        The type of the attribute, if accessible, or None
    """
    attr = (
        get_attribute_descriptor(cls, name)
        if descriptor is _NO_DESCRIPTOR
        else descriptor
    )

    if hint := get_property_hint(attr):
        return hint

    if name in _get_pydantic_fields(cls):
        # pydantic models
        return get_field_type(cls, name)
    if isinstance(cls, type) and "sqlalchemy.orm" in sys.modules:
        import sqlalchemy
        from sqlalchemy.ext.associationproxy import AssociationProxyInstance
        from sqlalchemy.orm import (
            DeclarativeBase,
            Mapped,
            QueryableAttribute,
            Relationship,
        )

        sqlmodel_type = getattr(sys.modules.get("sqlmodel"), "SQLModel", None)

        if issubclass(cls, DeclarativeBase):
            insp = sqlalchemy.inspect(cls)
            if name in insp.synonyms:
                # A synonym without a custom getter has a generated one typed Any.
                synonym = insp.synonyms[name]
                hint = get_property_hint(synonym.descriptor)
                if hint is not None and hint is not Any:
                    return hint
                return get_attribute_access_type(cls, synonym.name)
            if (
                name in insp.columns
                and (type_ := _get_column_access_type(cls, name)) is not None
            ):
                return type_
            if name in insp.all_orm_descriptors:
                descriptor = insp.all_orm_descriptors[name]
                if hint := get_property_hint(descriptor):
                    return hint
                if isinstance(descriptor, QueryableAttribute):
                    prop = descriptor.property
                    if isinstance(prop, Relationship):
                        type_ = prop.mapper.class_
                        if prop.uselist:
                            return list[type_]
                        is_many_to_one = (
                            bool(prop.local_columns)
                            and prop.direction.name == "MANYTOONE"
                        )
                        if is_many_to_one and any(
                            col.nullable for col in prop.local_columns
                        ):
                            return type_ | None
                        if declares_annotation(cls, name):
                            hint_type = None
                            ns: dict[str, Any] = {}
                            for base in cls.__mro__:
                                ann_map = annotations_from_namespace(base.__dict__)
                                if isinstance(ann_map, dict) and name in ann_map:
                                    raw_ann = ann_map[name]
                                    mod = sys.modules.get(base.__module__)
                                    ns = vars(mod) if mod is not None else {}
                                    if isinstance(raw_ann, str):
                                        try:
                                            hint_type = eval(raw_ann, ns)
                                        except Exception:
                                            hint_type = None
                                    else:
                                        hint_type = raw_ann
                                    break
                            if hint_type is not None:
                                hint_origin = get_origin(hint_type)
                                if isinstance(hint_origin, type) and issubclass(
                                    hint_origin, Mapped
                                ):
                                    mapped_args = get_args(hint_type)
                                    if mapped_args:
                                        inner = mapped_args[0]
                                        if isinstance(inner, ForwardRef):
                                            try:
                                                inner = eval(inner.__forward_arg__, ns)
                                            except Exception:
                                                inner = None
                                        elif isinstance(inner, str):
                                            try:
                                                inner = eval(inner, ns)
                                            except Exception:
                                                inner = None
                                        if inner is not None:
                                            if inner is type(None) or (
                                                is_union(inner)
                                                and type(None) in get_args(inner)
                                            ):
                                                return type_ | None
                                            return type_
                        if is_many_to_one and all(
                            not col.nullable for col in prop.local_columns
                        ):
                            return type_
                        return type_ | None
                if isinstance(attr, AssociationProxyInstance):
                    return list[
                        get_attribute_access_type(
                            attr.target_class,
                            attr.remote_attr.key,  # pyright: ignore [reportAttributeAccessIssue]
                        )
                    ]
        elif (
            sqlmodel_type is not None
            and not is_generic_alias(cls)
            and issubclass(cls, sqlmodel_type)
            # Probes for unannotated names must not trigger hint resolution,
            # which may fail on unresolvable ForwardRefs.
            and declares_annotation(cls, name)
        ):
            # Check in the annotations directly (for sqlmodel.Relationship)
            hints = get_type_hints(cls)  # pyright: ignore [reportArgumentType]
            if name in hints:
                type_ = hints[name]
                type_origin = get_origin(type_)
                if isinstance(type_origin, type) and issubclass(type_origin, Mapped):
                    return get_args(type_)[0]  # SQLAlchemy v2
                return type_
    if is_union(cls):
        # Check in each arg of the annotation.
        return unionize(
            *(get_attribute_access_type(arg, name) for arg in get_args(cls))
        )
    if is_generic_alias(cls) and typing_extensions.is_typeddict(get_origin_og(cls)):
        # A specialized generic TypedDict: its fields name the type parameters.
        return get_typed_dict_field_types(cls).get(name)
    if isinstance(cls, type):
        # Bare class. Skip hint resolution entirely when the name is not
        # annotated anywhere in the MRO: attribute probes (e.g. inspect's
        # `_is_coroutine_marker` check) must not trigger, and warn about,
        # ForwardRef resolution of unrelated annotations.
        try:
            if declares_annotation(cls, name):
                hints = get_type_hints(cls)  # pyright: ignore [reportArgumentType]
                if name in hints:
                    return hints[name]
        except NameError as e:
            logger.warning(f"Failed to resolve ForwardRefs for {cls}.{name} due to {e}")
    return None  # Attribute is not accessible.


@lru_cache
def get_base_class(cls: GenericType) -> type:
    """Get the base class of a class.

    Args:
        cls: The class.

    Returns:
        The base class of the class.

    Raises:
        TypeError: If a literal has multiple types.
    """
    if is_literal(cls):
        # only literals of the same type are supported.
        arg_type = type(get_args(cls)[0])
        if not all(type(arg) is arg_type for arg in get_args(cls)):
            msg = "only literals of the same type are supported"
            raise TypeError(msg)
        return type(get_args(cls)[0])

    if is_union(cls):
        return tuple(get_base_class(arg) for arg in get_args(cls))  # pyright: ignore [reportReturnType]

    return get_base_class(cls.__origin__) if is_generic_alias(cls) else cls


# "No extra items" sentinels of PEP 728 TypedDicts (typing on Python 3.15+,
# typing_extensions on older versions).
_NO_EXTRA_ITEMS_SENTINELS = tuple(
    sentinel
    for mod in (typing, typing_extensions)
    if (sentinel := getattr(mod, "NoExtraItems", None)) is not None
)


@lru_cache
def _runtime_typed_dict_field_types(cls: GenericType) -> dict[str, Any]:
    """Resolve the field types for repeated runtime TypedDict checks.

    Args:
        cls: The TypedDict class or specialization being checked.

    Returns:
        The field types used for runtime validation.
    """
    if sys.version_info[:2] == (3, 11) and typing.is_typeddict(cls):
        if "__orig_bases__" not in vars(cls):
            # Python 3.11 can discard specialized bases of stdlib TypedDicts.
            # Keep checking the available field hints when they cannot be recovered.
            return get_type_hints(cls)
    return get_typed_dict_field_types(cls)


_cached_required_typed_dict_keys = lru_cache(get_required_typed_dict_keys)


def does_obj_satisfy_typed_dict(
    obj: Any,
    cls: GenericType,
    *,
    nested: int = 0,
    treat_var_as_type: bool = True,
    treat_mutable_obj_as_immutable: bool = False,
) -> bool:
    """Check if an object satisfies a typed dict.

    Args:
        obj: The object to check.
        cls: The typed dict to check against.
        nested: How many levels deep to check.
        treat_var_as_type: Whether to treat Var as the type it represents, i.e. _var_type.
        treat_mutable_obj_as_immutable: Whether to treat mutable objects as immutable. Useful if a component declares a mutable object as a prop, but the value is not expected to change.

    Returns:
        Whether the object satisfies the typed dict.
    """
    if not isinstance(obj, Mapping):
        return False

    origin = get_origin_og(cls) or cls
    key_names_to_values = _runtime_typed_dict_field_types(cls)
    required_keys = _cached_required_typed_dict_keys(origin)
    is_closed = getattr(origin, "__closed__", False)
    extra_items_type = getattr(origin, "__extra_items__", Any)
    if any(extra_items_type is sentinel for sentinel in _NO_EXTRA_ITEMS_SENTINELS):
        # Extra keys of a non-closed TypedDict are unconstrained; a closed
        # one already rejected them above.
        extra_items_type = Any

    for key, value in obj.items():
        if is_closed and key not in key_names_to_values:
            return False
        if nested:
            if key in key_names_to_values:
                expected_type = key_names_to_values[key]
                if not _isinstance(
                    value,
                    expected_type,
                    nested=nested - 1,
                    treat_var_as_type=treat_var_as_type,
                    treat_mutable_obj_as_immutable=treat_mutable_obj_as_immutable,
                ):
                    return False
            else:
                if not _isinstance(
                    value,
                    extra_items_type,
                    nested=nested - 1,
                    treat_var_as_type=treat_var_as_type,
                    treat_mutable_obj_as_immutable=treat_mutable_obj_as_immutable,
                ):
                    return False

    # required keys are all present
    return required_keys.issubset(frozenset(obj))


class _Unloaded:
    """Stands in for the Var classes until they are first needed."""


_Var: type = _Unloaded
_LiteralVar: type = _Unloaded
_Field: type = _Unloaded


def _load_var_classes() -> None:
    """Resolve the Var classes ``_isinstance`` compares against.

    ``reflex_base.vars`` imports this module, so the import has to be deferred;
    doing it per call is measurable when validating large containers.
    """
    global _Var, _LiteralVar, _Field
    from reflex_base.vars import Field, LiteralVar, Var

    _Var, _LiteralVar, _Field = Var, LiteralVar, Field


def _all_isinstance(
    items: Iterable[Any], cls: GenericType, nested: int, treat_var_as_type: bool
) -> bool:
    """Check that every item of a container is an instance of a class.

    An item whose type is exactly ``cls`` passes without the full check, which
    spares the common container of plain values a call per item. Var classes
    are left out of that: ``_isinstance`` checks a Var by the value it holds.
    Must be called from ``_isinstance``, after the Var classes are loaded.

    Args:
        items: The items to check.
        cls: The class every item must be an instance of.
        nested: How many levels deep to check each item.
        treat_var_as_type: Whether to treat Var as the type it represents.

    Returns:
        Whether every item is an instance of the class.
    """
    exact = None if isinstance(cls, type) and issubclass(cls, _Var) else cls
    for item in items:
        if type(item) is not exact and not _isinstance(
            item, cls, nested=nested, treat_var_as_type=treat_var_as_type
        ):
            return False
    return True


def _isinstance(
    obj: Any,
    cls: GenericType,
    *,
    nested: int = 0,
    treat_var_as_type: bool = True,
    treat_mutable_obj_as_immutable: bool = False,
) -> bool:
    """Check if an object is an instance of a class.

    Args:
        obj: The object to check.
        cls: The class to check against.
        nested: How many levels deep to check.
        treat_var_as_type: Whether to treat Var as the type it represents, i.e. _var_type.
        treat_mutable_obj_as_immutable: Whether to treat mutable objects as immutable. Useful if a component declares a mutable object as a prop, but the value is not expected to change.

    Returns:
        Whether the object is an instance of the class.
    """
    if cls is Any:
        return True

    if _Var is _Unloaded:
        _load_var_classes()

    if cls is _Var:
        return isinstance(obj, _Var)
    if isinstance(obj, _Var):
        if type(cls) is _AnnotatedAlias:
            return _isinstance(
                obj,
                cls.__origin__,
                nested=nested,
                treat_var_as_type=treat_var_as_type,
                treat_mutable_obj_as_immutable=treat_mutable_obj_as_immutable,
            )
        if isinstance(obj, _LiteralVar):
            return treat_var_as_type and _isinstance(
                obj._var_value, cls, nested=nested, treat_var_as_type=True
            )
        return treat_var_as_type and typehint_issubclass(
            obj._var_type,
            cls,
            treat_mutable_superclasss_as_immutable=treat_mutable_obj_as_immutable,
            treat_literals_as_union_of_types=True,
            treat_any_as_subtype_of_everything=True,
        )

    if cls is None or cls is type(None):
        return obj is None

    # ``is_union``, ``is_literal`` and ``get_origin`` all start from this
    # attribute; container checks call back in once per element, so read it once.
    origin_attr = getattr(cls, "__origin__", None)

    # Loops rather than generator expressions throughout: a generator capturing
    # the arguments makes them closure cells, allocated on every call.
    if origin_attr is Union or (
        origin_attr is None and isinstance(cls, types.UnionType)
    ):
        for arg in _get_args_cached(cls):
            if _isinstance(
                obj, arg, nested=nested, treat_var_as_type=treat_var_as_type
            ):
                return True
        return False

    if origin_attr is Literal:
        return obj in _get_args_cached(cls)

    origin = origin_attr if origin_attr is not None else _get_origin_cached(cls)

    if origin is None:
        if is_typeddict(cls):
            if nested:
                return does_obj_satisfy_typed_dict(
                    obj,
                    cls,
                    nested=nested - 1,
                    treat_var_as_type=treat_var_as_type,
                    treat_mutable_obj_as_immutable=treat_mutable_obj_as_immutable,
                )
            return isinstance(obj, dict)

        # cls is a float
        if cls is float:
            return isinstance(obj, (float, int))

        # cls is a simple class
        try:
            return isinstance(obj, cls)
        except TypeError:
            # A bare PEP 695 type alias is opaque to ``isinstance``; unwrap it
            # and re-dispatch. Alias members of a union resolve in the
            # per-member recursion of the union branch above.
            if isinstance(cls, TypeAliasTypes):
                return _isinstance(
                    obj,
                    resolve_type_alias(cls),
                    nested=nested,
                    treat_var_as_type=treat_var_as_type,
                    treat_mutable_obj_as_immutable=treat_mutable_obj_as_immutable,
                )
            if isinstance(cls, TypeVar):
                # A field never resolves its type parameter, so a value only
                # has to satisfy the bound or one of the constraints. A string
                # bound cannot be resolved here and accepts anything.
                bounds = (
                    (cls.__bound__,)
                    if cls.__bound__ is not None
                    else cls.__constraints__
                )
                if not bounds or any(
                    isinstance(bound, (str, ForwardRef)) for bound in bounds
                ):
                    return True
                for bound in bounds:
                    if _isinstance(
                        obj,
                        bound,
                        nested=nested,
                        treat_var_as_type=treat_var_as_type,
                        treat_mutable_obj_as_immutable=treat_mutable_obj_as_immutable,
                    ):
                        return True
                return False
            if typing_extensions.is_protocol(cls):
                # A protocol without @runtime_checkable cannot be checked.
                return True
            raise

    if type(cls) is _AnnotatedAlias:
        return _isinstance(
            obj,
            origin,
            nested=nested,
            treat_var_as_type=treat_var_as_type,
            treat_mutable_obj_as_immutable=treat_mutable_obj_as_immutable,
        )

    args = _get_args_cached(cls)

    if not args:
        if treat_mutable_obj_as_immutable:
            if origin is dict:
                origin = Mapping
            elif origin is list or origin is set:
                origin = Sequence
        # cls is a simple generic class
        return isinstance(obj, origin)

    if origin is _Var and args:
        # cls is a Var
        return _isinstance(
            obj,
            args[0],
            nested=nested,
            treat_var_as_type=treat_var_as_type,
            treat_mutable_obj_as_immutable=treat_mutable_obj_as_immutable,
        )

    if type(origin) is not type and is_typeddict(origin):
        # A specialized generic TypedDict (``P[str]``) carries the generic's
        # type arguments, not a Mapping's key and value types, and rejects
        # isinstance checks.
        if nested:
            return does_obj_satisfy_typed_dict(
                obj,
                cls,
                nested=nested - 1,
                treat_var_as_type=treat_var_as_type,
                treat_mutable_obj_as_immutable=treat_mutable_obj_as_immutable,
            )
        return isinstance(obj, dict)

    if nested > 0 and args:
        if origin is list:
            expected_class = Sequence if treat_mutable_obj_as_immutable else list
            return isinstance(obj, expected_class) and _all_isinstance(
                obj, args[0], nested - 1, treat_var_as_type
            )
        if origin is tuple:
            if args[-1] is Ellipsis:
                return isinstance(obj, tuple) and _all_isinstance(
                    obj, args[0], nested - 1, treat_var_as_type
                )
            if not isinstance(obj, tuple) or len(obj) != len(args):
                return False
            for item, arg in zip(obj, args, strict=True):
                if not _isinstance(
                    item, arg, nested=nested - 1, treat_var_as_type=treat_var_as_type
                ):
                    return False
            return True
        if safe_issubclass(origin, Mapping):
            expected_class = (
                dict
                if origin is dict and not treat_mutable_obj_as_immutable
                else Mapping
            )
            return (
                isinstance(obj, expected_class)
                and _all_isinstance(obj.keys(), args[0], nested - 1, treat_var_as_type)
                and _all_isinstance(
                    obj.values(), args[1], nested - 1, treat_var_as_type
                )
            )
        if origin is set:
            expected_class = Sequence if treat_mutable_obj_as_immutable else set
            return isinstance(obj, expected_class) and _all_isinstance(
                obj, args[0], nested - 1, treat_var_as_type
            )

    if args and origin is _Field:
        return _isinstance(
            obj, args[0], nested=nested, treat_var_as_type=treat_var_as_type
        )

    try:
        return isinstance(obj, get_base_class(cls))
    except TypeError:
        # A subscripted PEP 695 type alias keeps the alias as its origin, so it
        # matches none of the branches above and get_base_class hands the
        # opaque alias back; unwrap it and re-dispatch. Checked lazily here so
        # alias-free generic checks pay nothing.
        if isinstance(origin, TypeAliasTypes):
            return _isinstance(
                obj,
                resolve_type_alias(cls),
                nested=nested,
                treat_var_as_type=treat_var_as_type,
                treat_mutable_obj_as_immutable=treat_mutable_obj_as_immutable,
            )
        if typing_extensions.is_protocol(origin):
            # A subscripted protocol without @runtime_checkable cannot be checked.
            return True
        raise


def is_dataframe(value: type) -> bool:
    """Check if the given value is a dataframe.

    Args:
        value: The value to check.

    Returns:
        Whether the value is a dataframe.
    """
    if is_generic_alias(value) or value == Any:
        return False
    return value.__name__ == "DataFrame"


def is_valid_var_type(type_: type) -> bool:
    """Check if the given type is a valid prop type.

    Args:
        type_: The type to check.

    Returns:
        Whether the type is a valid prop type.
    """
    from reflex_base.utils import serializers

    if is_union(type_):
        return all(is_valid_var_type(arg) for arg in get_args(type_))

    if is_literal(type_):
        types = {type(value) for value in get_args(type_)}
        return all(is_valid_var_type(type_) for type_ in types)

    type_ = origin if (origin := get_origin(type_)) is not None else type_

    return (
        issubclass(type_, StateVarTypes)
        or serializers.has_serializer(type_)
        or dataclasses.is_dataclass(type_)
    )


def check_type_in_allowed_types(value_type: type, allowed_types: Iterable) -> bool:
    """Check that a value type is found in a list of allowed types.

    Args:
        value_type: Type of value.
        allowed_types: Iterable of allowed types.

    Returns:
        If the type is found in the allowed types.
    """
    return get_base_class(value_type) in allowed_types


def check_prop_in_allowed_types(prop: Any, allowed_types: Iterable) -> bool:
    """Check that a prop value is in a list of allowed types.
    Does the check in a way that works regardless if it's a raw value or a state Var.

    Args:
        prop: The prop to check.
        allowed_types: The list of allowed types.

    Returns:
        If the prop type match one of the allowed_types.
    """
    from reflex_base.vars import Var

    type_ = prop._var_type if isinstance(prop, Var) else type(prop)
    return type_ in allowed_types


def is_encoded_fstring(value: Any) -> bool:
    """Check if a value is an encoded Var f-string.

    Args:
        value: The value string to check.

    Returns:
        Whether the value is an f-string
    """
    return isinstance(value, str) and constants.REFLEX_VAR_OPENING_TAG in value


def validate_literal(key: str, value: Any, expected_type: type, comp_name: str):
    """Check that a value is a valid literal.

    Args:
        key: The prop name.
        value: The prop value to validate.
        expected_type: The expected type(literal type).
        comp_name: Name of the component.

    Raises:
        ValueError: When the value is not a valid literal.
    """
    from reflex_base.vars import Var

    if (
        is_literal(expected_type)
        and not isinstance(value, Var)  # validating vars is not supported yet.
        and not is_encoded_fstring(value)  # f-strings are not supported.
        and value not in expected_type.__args__
    ):
        allowed_values = expected_type.__args__
        if value not in allowed_values:
            allowed_value_str = ",".join([
                str(v) if not isinstance(v, str) else f"'{v}'" for v in allowed_values
            ])
            value_str = f"'{value}'" if isinstance(value, str) else value
            msg = f"prop value for {key!s} of the `{comp_name}` component should be one of the following: {allowed_value_str}. Got {value_str} instead"
            raise ValueError(msg)


def safe_issubclass(cls: Any, cls_check: Any | tuple[Any, ...]):
    """Check if a class is a subclass of another class. Returns False if internal error occurs.

    Args:
        cls: The class to check.
        cls_check: The class to check against.

    Returns:
        Whether the class is a subclass of the other class.
    """
    try:
        return issubclass(cls, cls_check)
    except TypeError:
        return False


def typehint_issubclass(
    possible_subclass: Any,
    possible_superclass: Any,
    *,
    treat_mutable_superclasss_as_immutable: bool = False,
    treat_literals_as_union_of_types: bool = True,
    treat_any_as_subtype_of_everything: bool = False,
) -> bool:
    """Check if a type hint is a subclass of another type hint.

    Args:
        possible_subclass: The type hint to check.
        possible_superclass: The type hint to check against.
        treat_mutable_superclasss_as_immutable: Whether to treat target classes as immutable.
        treat_literals_as_union_of_types: Whether to treat literals as a union of their types.
        treat_any_as_subtype_of_everything: Whether to treat Any as a subtype of everything. This is the default behavior in Python.

    Returns:
        Whether the type hint is a subclass of the other type hint.
    """
    if possible_subclass is possible_superclass or possible_superclass is Any:
        return True
    if possible_subclass is Any:
        return treat_any_as_subtype_of_everything
    if possible_subclass is NoReturn:
        return True

    # ``Annotated[X, ...]`` compares as ``X``. ``get_origin`` reports ``X``
    # rather than ``Annotated``, so the comparisons below would otherwise read
    # the hint as a bare ``X`` carrying the metadata as a type argument.
    if (
        _annotated_origin(possible_subclass) is not None
        or _annotated_origin(possible_superclass) is not None
    ):
        return typehint_issubclass(
            resolve_type_alias(possible_subclass),
            resolve_type_alias(possible_superclass),
            treat_mutable_superclasss_as_immutable=treat_mutable_superclasss_as_immutable,
            treat_literals_as_union_of_types=treat_literals_as_union_of_types,
            treat_any_as_subtype_of_everything=treat_any_as_subtype_of_everything,
        )

    provided_type_origin = get_origin(possible_subclass)
    accepted_type_origin = get_origin(possible_superclass)

    if provided_type_origin is None and accepted_type_origin is None:
        # In this case, we are dealing with a non-generic type, so we can use issubclass
        try:
            return issubclass(possible_subclass, possible_superclass)
        except TypeError:
            # A bare PEP 695 type alias is opaque to ``issubclass``; unwrap it
            # and re-dispatch.
            if isinstance(possible_subclass, TypeAliasTypes) or isinstance(
                possible_superclass, TypeAliasTypes
            ):
                return typehint_issubclass(
                    resolve_type_alias(possible_subclass),
                    resolve_type_alias(possible_superclass),
                    treat_mutable_superclasss_as_immutable=treat_mutable_superclasss_as_immutable,
                    treat_literals_as_union_of_types=treat_literals_as_union_of_types,
                    treat_any_as_subtype_of_everything=treat_any_as_subtype_of_everything,
                )
            raise

    if treat_literals_as_union_of_types and is_literal(possible_superclass):
        args = get_args(possible_superclass)
        return any(
            typehint_issubclass(
                possible_subclass,
                type(arg),
                treat_mutable_superclasss_as_immutable=treat_mutable_superclasss_as_immutable,
                treat_literals_as_union_of_types=treat_literals_as_union_of_types,
                treat_any_as_subtype_of_everything=treat_any_as_subtype_of_everything,
            )
            for arg in args
        )

    if is_literal(possible_subclass):
        args = get_args(possible_subclass)
        return all(
            _isinstance(
                arg,
                possible_superclass,
                treat_mutable_obj_as_immutable=treat_mutable_superclasss_as_immutable,
                nested=2,
            )
            for arg in args
        )

    provided_type_origin = (
        Union if provided_type_origin is types.UnionType else provided_type_origin
    )
    accepted_type_origin = (
        Union if accepted_type_origin is types.UnionType else accepted_type_origin
    )

    # Get type arguments (e.g., [float, int] for dict[float, int])
    provided_args = get_args(possible_subclass)
    accepted_args = get_args(possible_superclass)

    if accepted_type_origin is Union:
        if provided_type_origin is not Union:
            if isinstance(provided_type_origin or possible_subclass, TypeAliasTypes):
                # A PEP 695 type alias — bare (checked via the hint itself
                # when the origin is None) or subscripted (the alias is the
                # origin) — must unwrap before the member-wise comparison so
                # an alias of a union is compared with union semantics.
                return typehint_issubclass(
                    resolve_type_alias(possible_subclass),
                    possible_superclass,
                    treat_mutable_superclasss_as_immutable=treat_mutable_superclasss_as_immutable,
                    treat_literals_as_union_of_types=treat_literals_as_union_of_types,
                    treat_any_as_subtype_of_everything=treat_any_as_subtype_of_everything,
                )
            return any(
                typehint_issubclass(
                    possible_subclass,
                    accepted_arg,
                    treat_mutable_superclasss_as_immutable=treat_mutable_superclasss_as_immutable,
                    treat_literals_as_union_of_types=treat_literals_as_union_of_types,
                    treat_any_as_subtype_of_everything=treat_any_as_subtype_of_everything,
                )
                for accepted_arg in accepted_args
            )
        return all(
            any(
                typehint_issubclass(
                    provided_arg,
                    accepted_arg,
                    treat_mutable_superclasss_as_immutable=treat_mutable_superclasss_as_immutable,
                    treat_literals_as_union_of_types=treat_literals_as_union_of_types,
                    treat_any_as_subtype_of_everything=treat_any_as_subtype_of_everything,
                )
                for accepted_arg in accepted_args
            )
            for provided_arg in provided_args
        )
    if provided_type_origin is Union:
        if isinstance(accepted_type_origin or possible_superclass, TypeAliasTypes):
            # Same as above, mirrored: the union members must compare against
            # the alias's resolved value, not the opaque alias.
            return typehint_issubclass(
                possible_subclass,
                resolve_type_alias(possible_superclass),
                treat_mutable_superclasss_as_immutable=treat_mutable_superclasss_as_immutable,
                treat_literals_as_union_of_types=treat_literals_as_union_of_types,
                treat_any_as_subtype_of_everything=treat_any_as_subtype_of_everything,
            )
        return all(
            typehint_issubclass(
                provided_arg,
                possible_superclass,
                treat_mutable_superclasss_as_immutable=treat_mutable_superclasss_as_immutable,
                treat_literals_as_union_of_types=treat_literals_as_union_of_types,
                treat_any_as_subtype_of_everything=treat_any_as_subtype_of_everything,
            )
            for provided_arg in provided_args
        )

    if isinstance(
        provided_type_origin or possible_subclass, TypeAliasTypes
    ) or isinstance(accepted_type_origin or possible_superclass, TypeAliasTypes):
        # A PEP 695 type alias on either side is opaque to the origin
        # comparison below, so unwrap it and re-dispatch.
        return typehint_issubclass(
            resolve_type_alias(possible_subclass),
            resolve_type_alias(possible_superclass),
            treat_mutable_superclasss_as_immutable=treat_mutable_superclasss_as_immutable,
            treat_literals_as_union_of_types=treat_literals_as_union_of_types,
            treat_any_as_subtype_of_everything=treat_any_as_subtype_of_everything,
        )

    provided_type_origin = provided_type_origin or possible_subclass
    accepted_type_origin = accepted_type_origin or possible_superclass

    if treat_mutable_superclasss_as_immutable:
        if accepted_type_origin is dict:
            accepted_type_origin = Mapping
        elif accepted_type_origin is list or accepted_type_origin is set:
            accepted_type_origin = Sequence

    # Check if the origin of both types is the same (e.g., list for list[int])
    if not safe_issubclass(
        provided_type_origin or possible_subclass,
        accepted_type_origin or possible_superclass,
    ):
        return False

    # Ensure all specific types are compatible with accepted types
    # Note this is not necessarily correct, as it doesn't check against contravariance and covariance
    # It also ignores when the length of the arguments is different
    return all(
        typehint_issubclass(
            provided_arg,
            accepted_arg,
            treat_mutable_superclasss_as_immutable=treat_mutable_superclasss_as_immutable,
            treat_literals_as_union_of_types=treat_literals_as_union_of_types,
            treat_any_as_subtype_of_everything=treat_any_as_subtype_of_everything,
        )
        for provided_arg, accepted_arg in zip(
            provided_args, accepted_args, strict=False
        )
        if accepted_arg is not Any
    )


def _resolve_annotation(
    value: Any, base_globals: dict[str, Any] | None, *, strict: bool = False
) -> Any:
    """Resolve a string or ForwardRef annotation into a type object if possible.

    Args:
        value: The raw annotation to resolve.
        base_globals: The globals of the module declaring the annotation.
        strict: Whether an annotation naming an undefined symbol raises,
            unless it is a ClassVar.

    Returns:
        The resolved annotation, or the unresolved ForwardRef.

    Raises:
        NameError: If strict and the annotation names an undefined symbol.
    """
    if isinstance(value, str):
        value = ForwardRef(value, is_argument=False, is_class=True)
    try:
        if sys.version_info >= (3, 13):
            return _eval_type(value, base_globals, None, type_params=())
        return _eval_type(value, base_globals, None)
    except NameError:
        if strict and not is_classvar(value):
            raise
        return value


def resolve_annotations(
    raw_annotations: Mapping[str, type[Any]], module_name: str | None
) -> dict[str, type[Any]]:
    """Partially taken from typing.get_type_hints.

    Resolve string or ForwardRef annotations into type objects if possible.

    Args:
        raw_annotations: The raw annotations to resolve.
        module_name: The name of the module.

    Returns:
        The resolved annotations.
    """
    module = sys.modules.get(module_name, None) if module_name is not None else None

    base_globals: dict[str, Any] | None = (
        module.__dict__ if module is not None else None
    )

    return {
        name: _resolve_annotation(value, base_globals)
        for name, value in raw_annotations.items()
    }


TYPES_THAT_HAS_DEFAULT_VALUE = (int, float, tuple, list, set, dict, str)


def get_default_value_for_type(t: GenericType) -> Any:
    """Get the default value of the var.

    Args:
        t: The type of the var.

    Returns:
        The default value of the var, if it has one, else None.

    Raises:
        ImportError: If the var is a dataframe and pandas is not installed.
    """
    if is_optional(t):
        return None

    origin = get_origin(t) if is_generic_alias(t) else t
    if origin is Literal:
        args = get_args(t)
        return args[0] if args else None
    if safe_issubclass(origin, TYPES_THAT_HAS_DEFAULT_VALUE):
        return origin()
    if safe_issubclass(origin, Mapping):
        return {}
    if is_dataframe(origin):
        try:
            import pandas as pd

            return pd.DataFrame()
        except ImportError as e:
            msg = "Please install pandas to use dataframes in your app."
            raise ImportError(msg) from e
    return None


IMMUTABLE_TYPES = (
    int,
    float,
    bool,
    str,
    bytes,
    frozenset,
    tuple,
    type(None),
    Enum,
)


def is_immutable(i: Any) -> bool:
    """Check if a value is immutable.

    Args:
        i: The value to check.

    Returns:
        Whether the value is immutable.
    """
    return isinstance(i, IMMUTABLE_TYPES)


_MUTABLE_BUILTIN_TYPES = (list, dict, set)

_MUTABLE_MODEL_BASES = (
    ("sqlalchemy.orm.decl_api", "DeclarativeBase"),
    ("pydantic.main", "BaseModel"),
)


@lru_cache(maxsize=1024)
def is_mutable_type(type_: type) -> bool:
    """Check if a type is mutable, so in-place changes to a state value of it must be tracked.

    Args:
        type_: The type to check.

    Returns:
        Whether the type is mutable and should be wrapped.
    """
    from reflex_base.vars.base import Var

    if issubclass(type_, _MUTABLE_BUILTIN_TYPES) or (
        dataclasses.is_dataclass(type_) and not issubclass(type_, Var)
    ):
        return True
    # A model's defining module is already loaded before its subclasses exist.
    # Read its namespace directly so lazy module attributes cannot load packages.
    for module_name, base_name in _MUTABLE_MODEL_BASES:
        if (module := sys.modules.get(module_name)) is not None:
            base = vars(module).get(base_name)
            if base is not None and issubclass(type_, base):
                return True
    return False


if not TYPE_CHECKING:
    # Keep the historical wildcard-import surface while allowing the optional
    # SQLAlchemy descriptor class to resolve only when that export is used.
    __all__ = [name for name in globals() if not name.startswith("_")]
    __all__.append("PROPERTY_CLASSES")
