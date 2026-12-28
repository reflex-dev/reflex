"""Tests for reflex_base.utils.types."""

import importlib
import json
import subprocess
import sys
import typing
import warnings
from collections import UserList
from collections.abc import Callable, Sequence
from typing import (
    Annotated,
    Any,
    Generic,
    Literal,
    NotRequired,
    Protocol,
    Required,
    TypeVar,
    runtime_checkable,
)

import pytest
import typing_extensions
from reflex_base.utils.types import (
    ASGIApp,
    Message,
    Receive,
    Scope,
    Send,
    _isinstance,
    get_attribute_access_type,
    get_field_type,
    get_required_typed_dict_keys,
    get_typed_dict_field_types,
    is_non_string_sequence,
    is_unserialized_property,
    resolve_type_alias,
    typehint_issubclass,
)
from reflex_base.vars.base import Var
from reflex_base.vars.number import LiteralNumberVar, NumberVar
from typing_extensions import (
    ParamSpec,
    ReadOnly,
    TypeAliasType,
    TypedDict,
    TypeVarTuple,
)

P = ParamSpec("P")
Ts = TypeVarTuple("Ts")
Handlers = TypeAliasType("Handlers", tuple[Callable[P, int], *Ts], type_params=(P, Ts))


@pytest.fixture(params=["pydantic", "pydantic.v1"], ids=["v2", "v1"])
def base_model(request: pytest.FixtureRequest) -> type:
    """Provide the model base for supported Pydantic versions.

    Args:
        request: The fixture request selecting the Pydantic module.

    Returns:
        The selected model base class.
    """
    if request.param == "pydantic.v1" and sys.version_info >= (3, 14):
        pytest.skip("Pydantic v1 does not support Python 3.14 or newer.")
    return pytest.importorskip(request.param).BaseModel


@pytest.mark.parametrize("getter", [get_field_type, get_attribute_access_type])
@pytest.mark.parametrize(
    ("field_name", "expected"),
    [("name", str), ("size", int | None), ("labels", list[str]), ("missing", None)],
)
def test_pydantic_field_types_without_deprecation(
    base_model, getter, field_name, expected
):
    """Resolve inherited Pydantic fields without using deprecated v2 APIs."""

    class Parent(base_model):
        name: str

    class Item(Parent):
        size: int | None = None
        labels: list[str] = []

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        assert getter(Item, field_name) == expected


def test_pydantic_property_type_without_deprecation(base_model):
    """Keep property annotations ahead of model field introspection."""

    class Item(base_model):
        @property
        def label(self) -> str:
            """The display label."""
            return "item"

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        assert get_attribute_access_type(Item, "label") is str


def test_unserialized_property_checks_union_members():
    """The property guard detects an unserialized property in either union member."""
    base_model = pytest.importorskip("pydantic").BaseModel

    class ItemA(base_model):
        @property
        def label(self) -> str:
            return "a"

    class ItemB(base_model):
        @property
        def label(self) -> str:
            return "b"

    assert is_unserialized_property(ItemA, "label")
    assert is_unserialized_property(ItemB, "label")
    assert is_unserialized_property(ItemA | ItemB, "label")


@pytest.mark.parametrize("getter", [get_field_type, get_attribute_access_type])
def test_empty_pydantic_model_without_deprecation(getter):
    """An empty v2 field mapping must not fall back to deprecated attributes."""
    pydantic = pytest.importorskip("pydantic")

    class Item(pydantic.BaseModel):
        pass

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        assert getter(Item, "missing") is None


@pytest.mark.parametrize("getter", [get_field_type, get_attribute_access_type])
def test_field_types_with_unrelated_model_fields_method(getter):
    """Ignore ordinary methods that share the Pydantic metadata name."""

    class Item:
        count: int

        def model_fields(self):
            """An unrelated method."""

    assert getter(Item, "count") is int
    assert getter(Item, "missing") is None


@pytest.mark.parametrize("getter", [get_field_type, get_attribute_access_type])
def test_legacy_pydantic_field_types_with_model_fields_method(getter):
    """Keep v1 metadata when a model has an unrelated model_fields method."""
    if sys.version_info >= (3, 14):
        pytest.skip("Pydantic v1 does not support Python 3.14 or newer.")
    base_model = pytest.importorskip("pydantic.v1").BaseModel

    class Item(base_model):
        count: int

        def model_fields(self):
            """An unrelated method."""

    assert getter(Item, "count") is int
    assert getter(Item, "missing") is None


def test_types_import_keeps_optional_orm_lazy():
    """Importing type helpers does not import the optional SQLAlchemy stack."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import json, sys; import reflex_base.utils.types; "
                "print(json.dumps(sorted(name for name in sys.modules "
                "if name == 'sqlalchemy' or name.startswith('sqlalchemy.'))))"
            ),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert json.loads(result.stdout) == []


def test_property_classes_compatibility_export():
    """The legacy property-class tuple remains available from both modules."""
    import reflex_base.utils.types as base_types

    hybrid_module = pytest.importorskip("sqlalchemy.ext.hybrid")

    import reflex.utils.types as reflex_types

    expected_property_classes = (property, hybrid_module.hybrid_property)
    assert expected_property_classes == base_types.PROPERTY_CLASSES
    assert reflex_types.PROPERTY_CLASSES == base_types.PROPERTY_CLASSES


@pytest.mark.parametrize(
    "module_name", ["reflex_base.utils.types", "reflex.utils.types"]
)
def test_property_classes_wildcard_import_compatibility(module_name: str):
    """Wildcard imports retain the legacy property-class export."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            f"from {module_name} import *\nprint('PROPERTY_CLASSES' in locals())",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert result.stdout.strip() == "True"


def test_import_does_not_load_sqlalchemy() -> None:
    """Generic type helpers must not import optional database support."""
    script = """
import sys

from reflex_base.utils import types  # noqa: F401

assert "sqlalchemy" not in sys.modules, "SQLAlchemy imported eagerly"
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def _type_alias_types() -> list[type]:
    """Collect the TypeAliasType classes available on this Python.

    Returns:
        The typing_extensions class, plus the distinct native ``typing`` class
        on 3.12+ (the two produce separate alias objects there).
    """
    native = getattr(typing, "TypeAliasType", None)
    return (
        [TypeAliasType] if native in (None, TypeAliasType) else [TypeAliasType, native]
    )


def test_asgi_aliases_keep_their_names():
    """The ASGI type aliases are TypeAliasTypes so docs render them by name, not expanded."""
    for alias in (Scope, Message, Receive, Send, ASGIApp):
        assert isinstance(alias, TypeAliasType)

    assert Scope.__name__ == "Scope"
    assert Message.__name__ == "Message"
    assert Receive.__name__ == "Receive"
    assert Send.__name__ == "Send"
    assert ASGIApp.__name__ == "ASGIApp"


def test_resolve_type_alias_substitutes_param_spec():
    """A ParamSpec is substituted even next to a TypeVarTuple.

    That combination falls back to manual substitution on 3.11, which has to
    treat a ParamSpec as a type parameter too.
    """
    resolved = resolve_type_alias(Handlers[[str], bool, float])
    assert resolved == tuple[Callable[[str], int], bool, float]


@pytest.mark.parametrize("alias_cls", _type_alias_types())
def test_isinstance_resolves_type_alias(alias_cls: type) -> None:
    """_isinstance unwraps a TypeAliasType annotation instead of raising.

    State.__setattr__ validates assignments against the raw field annotation,
    so an alias like ``type Key = Literal["a", "b"]`` must resolve rather than
    reach the bare ``isinstance`` call, which rejects a TypeAliasType.
    """
    name = alias_cls("Name", str)
    key = alias_cls("Key", Literal["a", "b"])
    t = TypeVar("t")
    items = alias_cls("Items", list[t], type_params=(t,))  # pyright: ignore[reportGeneralTypeIssues]

    assert _isinstance("y", name, nested=1, treat_var_as_type=False)
    assert not _isinstance(1, name, nested=1, treat_var_as_type=False)
    assert _isinstance("b", key, nested=1, treat_var_as_type=False)
    assert not _isinstance("c", key, nested=1, treat_var_as_type=False)
    assert _isinstance(["z"], items[str], nested=1, treat_var_as_type=False)
    assert not _isinstance([1], items[str], nested=1, treat_var_as_type=False)
    assert _isinstance(None, key | None, nested=1, treat_var_as_type=False)
    assert _isinstance("a", key | None, nested=1, treat_var_as_type=False)
    assert not _isinstance("c", key | None, nested=1, treat_var_as_type=False)

    maybe = alias_cls("Maybe", str | None)
    assert _isinstance(None, maybe, nested=1, treat_var_as_type=False)
    assert _isinstance("x", maybe, nested=1, treat_var_as_type=False)
    assert not _isinstance(1, maybe, nested=1, treat_var_as_type=False)


def test_isinstance_checks_type_parameter_bounds() -> None:
    """A type parameter, which a field never resolves, checks only its bound."""
    t = TypeVar("t")
    bounded = TypeVar("bounded", bound=str)
    constrained = TypeVar("constrained", int, str)
    forward = TypeVar("forward", bound="Unresolvable")  # noqa: F821  # pyright: ignore[reportUndefinedVariable]
    assert _isinstance(1, t, nested=1, treat_var_as_type=False)
    assert _isinstance("x", t | None, nested=1, treat_var_as_type=False)
    assert not _isinstance("x", list[t], nested=1, treat_var_as_type=False)  # pyright: ignore[reportGeneralTypeIssues]
    assert _isinstance("x", bounded, nested=1, treat_var_as_type=False)
    assert not _isinstance(1, bounded, nested=1, treat_var_as_type=False)
    assert _isinstance(1, constrained, nested=1, treat_var_as_type=False)
    assert _isinstance("x", constrained, nested=1, treat_var_as_type=False)
    assert not _isinstance(1.5, constrained, nested=1, treat_var_as_type=False)
    assert _isinstance(object(), forward, nested=1, treat_var_as_type=False)


@pytest.mark.parametrize(
    ("value", "cls", "as_type", "as_value"),
    [
        ([True], list[int], True, True),
        ([1, "a"], list[int], False, False),
        (["a", 1], list[int], False, False),
        ([1, 1.5], list[float], True, True),
        ([None, 1], list[int | None], True, True),
        ([[1], [2]], list[list[int]], True, True),
        ([[1], ["a"]], list[list[int]], False, False),
        ([Var.create(1)], list[int], True, False),
        ([Var.create(1)], list[Var], True, True),
        ([Var.create(1)], list[NumberVar], False, False),
        ([Var.create(1)], list[LiteralNumberVar], False, False),
        ({1, 2}, set[int], True, True),
        ({1, "a"}, set[int], False, False),
        ((1, 2), tuple[int, ...], True, True),
        ((1, "a"), tuple[int, ...], False, False),
        ((1, "a"), tuple[int, str], True, True),
        ((1, "a"), tuple[str, int], False, False),
        ((1,), tuple[int, str], False, False),
        ({"a": 1}, dict[str, int], True, True),
        ({1: 1}, dict[str, int], False, False),
        ({"a": "b"}, dict[str, int], False, False),
    ],
)
def test_isinstance_checks_container_items(
    value: Any, cls: Any, as_type: bool, as_value: bool
) -> None:
    """Every item of a container is checked, a Var by the value it holds.

    A Var item matches a Var class only through ``isinstance(obj, Var)``: a
    LiteralVar is checked by its wrapped value, even when its type is exactly
    the expected class.

    Args:
        value: The container to check.
        cls: The container type to check it against.
        as_type: The result when Vars are treated as the type they represent.
        as_value: The result when they are not.
    """
    assert _isinstance(value, cls, nested=2, treat_var_as_type=True) is as_type
    assert _isinstance(value, cls, nested=2, treat_var_as_type=False) is as_value


def test_isinstance_accepts_unchecked_protocol() -> None:
    """A protocol without runtime_checkable cannot be checked, so it accepts any value."""
    t_co = TypeVar("t_co", covariant=True)

    class Reader(Protocol):
        def read(self) -> str: ...

    class Source(Protocol[t_co]):
        def get(self) -> t_co: ...

    @runtime_checkable
    class CheckedReader(Protocol):
        def read(self) -> str: ...

    bounded = TypeVar("bounded", bound=Reader)
    for annotation in (Reader, Reader | None, bounded, Source[int]):
        assert _isinstance(object(), annotation, nested=1, treat_var_as_type=False)
    assert not _isinstance(object(), CheckedReader, nested=1, treat_var_as_type=False)


@pytest.mark.parametrize("typed_dict", [typing.TypedDict, TypedDict])
def test_typehint_issubclass_typed_dict_superclass(typed_dict: Any) -> None:
    """A TypedDict superclass is compared by its fields instead of raising."""
    base = typed_dict("base", {"a": int})
    child = typed_dict("child", {"a": int, "b": str})
    optional = typed_dict("optional", {"a": int}, total=False)
    other = typed_dict("other", {"a": str})

    assert typehint_issubclass(child, base)
    assert not typehint_issubclass(base, child)
    assert not typehint_issubclass(optional, base)
    assert not typehint_issubclass(other, base)
    for plain in (int, dict, type(None)):
        assert not typehint_issubclass(plain, base)
    assert typehint_issubclass(str | None, str | base | None)
    assert not typehint_issubclass(str | None, str | base)


def test_typehint_issubclass_typed_dict_resolved_fields() -> None:
    """Qualifiers, metadata and type arguments are resolved before comparing."""
    t = TypeVar("t")

    class Base(TypedDict, Generic[t]):
        a: t

    class Child(TypedDict, Generic[t]):
        a: Annotated[t, "meta"]
        b: NotRequired[str]

    class Plain(TypedDict):
        a: Required[int]

    assert typehint_issubclass(Child[int], Base[int])
    assert typehint_issubclass(Child[int], Plain)
    assert typehint_issubclass(Plain, Base[int])
    assert not typehint_issubclass(Child[str], Base[int])
    assert not typehint_issubclass(Plain, Base[str])


@pytest.mark.parametrize("alias_cls", _type_alias_types())
def test_typehint_issubclass_resolves_type_alias(alias_cls: type) -> None:
    """typehint_issubclass resolves TypeAliasType on either side.

    Event triggers compare their provided types against handler annotations,
    so an alias-annotated handler arg must resolve instead of reaching the
    bare ``issubclass`` call or failing the origin comparison.
    """
    name = alias_cls("Name", str)
    key = alias_cls("Key", Literal["a", "b"])
    k = TypeVar("k")
    v = TypeVar("v")
    pair = alias_cls("Pair", dict[k, v], type_params=(k, v))  # pyright: ignore[reportGeneralTypeIssues]

    assert typehint_issubclass(str, name)
    assert not typehint_issubclass(int, name)
    assert typehint_issubclass(name, str)
    assert typehint_issubclass(str, key)
    assert not typehint_issubclass(int, key)
    assert typehint_issubclass(key, str)
    assert typehint_issubclass(pair[str, str], dict[str, str])
    assert typehint_issubclass(dict[str, str], pair[str, str])
    assert not typehint_issubclass(pair[str, int], dict[str, str])
    assert typehint_issubclass(str, key | None)
    assert typehint_issubclass(key | None, str | None)
    assert not typehint_issubclass(key | None, str)

    # An alias of a union must compare with union semantics on either side.
    maybe = alias_cls("Maybe", str | None)
    assert typehint_issubclass(maybe, str | None)
    assert typehint_issubclass(str | None, maybe)
    assert typehint_issubclass(maybe, maybe)
    assert not typehint_issubclass(maybe, str)
    assert typehint_issubclass(str, maybe)


@pytest.mark.parametrize("alias_cls", _type_alias_types())
def test_resolve_type_alias_unwraps_annotated(alias_cls: type) -> None:
    """``Annotated`` metadata is stripped, including around and inside aliases."""
    assert resolve_type_alias(Annotated[int, "meta"]) is int
    assert resolve_type_alias(Annotated[Annotated[int, "a"], "b"]) is int
    assert resolve_type_alias(Annotated[int | str, "meta"]) == int | str
    # An alias on either side of the annotation resolves through it.
    assert resolve_type_alias(Annotated[alias_cls("Name", str), "meta"]) is str
    assert resolve_type_alias(alias_cls("Meta", Annotated[str, "meta"])) is str
    # A union member keeps resolving.
    assert resolve_type_alias(Annotated[int, "meta"] | str) == int | str


def test_typehint_issubclass_unwraps_annotated() -> None:
    """``Annotated`` compares as the type it annotates, on either side."""
    assert typehint_issubclass(Annotated[int, "meta"], int)
    assert typehint_issubclass(int, Annotated[int, "meta"])
    assert typehint_issubclass(Annotated[int, "a"], Annotated[int, "b"])
    assert not typehint_issubclass(Annotated[str, "meta"], int)
    # The union member-wise comparison must see a union, not the metadata.
    assert typehint_issubclass(Annotated[int | str, "meta"], int | str)
    assert typehint_issubclass(int, Annotated[int | str, "meta"])
    assert not typehint_issubclass(Annotated[int | str, "meta"], int)
    assert typehint_issubclass(list[Annotated[int, "meta"]], list[int])


def test_annotated_attributes_do_not_unwrap_user_classes() -> None:
    """User-defined metadata attributes must not identify an Annotated hint."""

    class MetadataType:
        __metadata__ = ("custom",)
        __origin__ = int

    assert resolve_type_alias(MetadataType) is MetadataType


def test_isinstance_unwraps_annotated() -> None:
    """``_isinstance`` validates against the annotated type, not the metadata."""
    assert _isinstance(1, Annotated[int, "meta"], nested=1, treat_var_as_type=False)
    assert not _isinstance(
        "x", Annotated[int, "meta"], nested=1, treat_var_as_type=False
    )
    assert _isinstance(
        {"a": 1}, dict[str, Annotated[int, "meta"]], nested=2, treat_var_as_type=False
    )
    assert not _isinstance(
        {"a": "x"}, dict[str, Annotated[int, "meta"]], nested=2, treat_var_as_type=False
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ([1], True),
        ((1,), True),
        (UserList([1]), True),
        (range(1), True),
        ("ab", False),
        (b"ab", False),
        ({"a": 1}, False),
        (1, False),
    ],
)
def test_is_non_string_sequence(value: object, expected: bool) -> None:
    """Any sequence counts except a str or bytes, which hold characters, not items.

    Args:
        value: The value to check.
        expected: Whether the value counts as a sequence.
    """
    assert is_non_string_sequence(value) is expected


class _OptionalBase(TypedDict, total=False):
    nickname: str
    email: Required[str]


class _SignupData(_OptionalBase):
    name: str
    message: NotRequired[str]


def test_get_required_typed_dict_keys():
    """Required keys honor NotRequired, Required and inherited totality."""
    assert get_required_typed_dict_keys(_SignupData) == {"name", "email"}


def test_get_required_typed_dict_keys_with_postponed_annotations(tmp_path, monkeypatch):
    """Qualifiers written as strings under postponed annotations still count."""
    (tmp_path / "postponed_typed_dicts.py").write_text(
        "from __future__ import annotations\n"
        "from typing import Annotated, TypedDict\n"
        "from typing_extensions import NotRequired, Required\n"
        "class Data(TypedDict):\n"
        "    name: str\n"
        "    message: NotRequired[str]\n"
        "    agree: Annotated[NotRequired[bool], 'optional consent']\n"
        "class Partial(TypedDict, total=False):\n"
        "    email: Required[str]\n"
        "    phone: Annotated[Required[str], 'contact']\n"
        "    nickname: str\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    module = importlib.import_module("postponed_typed_dicts")
    try:
        assert get_required_typed_dict_keys(module.Data) == {"name"}
        assert get_required_typed_dict_keys(module.Partial) == {"email", "phone"}
    finally:
        del sys.modules["postponed_typed_dicts"]


def test_typed_dict_helpers_resolve_around_unresolvable_names(tmp_path, monkeypatch):
    """A name imported only for type checking reads as Any in its own field."""
    (tmp_path / "type_checking_typed_dicts.py").write_text(
        "from __future__ import annotations\n"
        "from typing import TYPE_CHECKING, Annotated, TypedDict\n"
        "from typing_extensions import NotRequired\n"
        "if TYPE_CHECKING:\n"
        "    import decimal\n"
        "    from collections.abc import Sequence as Seq\n"
        "    from decimal import Decimal\n"
        "class Order(TypedDict):\n"
        "    tags: list[str]\n"
        "    amounts: list[Decimal]\n"
        "    amount: Decimal\n"
        "    total: decimal.Decimal | None\n"
        "    tip: NotRequired[Decimal]\n"
        "    fee: NotRequired[decimal.context.Decimal]\n"
        "    seqs: Seq[str]\n"
        "    maybe_seqs: NotRequired[Seq[decimal.Decimal] | None]\n"
        "    odd: make_type()\n"
        "    agree: NotRequired[bool]\n"
        "    title: Annotated[str, {'label': 'Title'}]\n"
        "    labels: list[Annotated[str, {'label': 'Tag'}]]\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    module = importlib.import_module("type_checking_typed_dicts")
    try:
        assert get_required_typed_dict_keys(module.Order) == {
            "tags",
            "amounts",
            "amount",
            "total",
            "seqs",
            "odd",
            "title",
            "labels",
        }
        field_types = get_typed_dict_field_types(module.Order)
        # Metadata nested in a field type, unhashable here, is kept.
        assert typing.get_origin(field_types.pop("labels")) is list
        assert field_types == {
            "tags": list[str],
            "amounts": list[Any],
            "amount": Any,
            "total": Any | None,
            "tip": Any,
            "fee": Any,
            "seqs": Any,
            "maybe_seqs": Any | None,
            "odd": Any,
            "agree": bool,
            "title": str,
        }
    finally:
        del sys.modules["type_checking_typed_dicts"]


@pytest.mark.skipif(
    sys.version_info < (3, 14), reason="annotations are evaluated lazily from 3.14"
)
def test_typed_dict_helpers_resolve_lazy_annotations(tmp_path, monkeypatch):
    """Lazily evaluated annotations with an unresolvable name still resolve."""
    (tmp_path / "lazy_typed_dicts.py").write_text(
        "from typing import TYPE_CHECKING, TypedDict\n"
        "from typing_extensions import NotRequired\n"
        "if TYPE_CHECKING:\n"
        "    from decimal import Decimal\n"
        "class Base(TypedDict):\n"
        "    tags: list[str]\n"
        "    amounts: list[Decimal]\n"
        "class Order(Base):\n"
        "    tip: NotRequired[Decimal]\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    module = importlib.import_module("lazy_typed_dicts")
    try:
        assert get_required_typed_dict_keys(module.Order) == {"tags", "amounts"}
        field_types = get_typed_dict_field_types(module.Order)
        assert field_types["tags"] == list[str]
        assert typing.get_origin(field_types["amounts"]) is list
        assert "tip" in field_types
    finally:
        del sys.modules["lazy_typed_dicts"]


_FieldT = TypeVar("_FieldT")
_ItemT = TypeVar("_ItemT")


class _GenericBase(TypedDict, Generic[_FieldT]):
    value: _FieldT
    maybe: _FieldT | None


class _GenericMiddle(_GenericBase[list[_ItemT]], Generic[_ItemT]):
    flag: bool


class _Concrete(_GenericMiddle[str]):
    name: str


def test_get_typed_dict_field_types_through_generic_bases():
    """Inherited fields resolve through every specialized generic base."""
    assert get_typed_dict_field_types(_Concrete) == {
        "value": list[str],
        "maybe": list[str] | None,
        "flag": bool,
        "name": str,
    }
    assert get_typed_dict_field_types(_GenericMiddle[int])["value"] == list[int]


@pytest.mark.parametrize(
    ("value", "cls", "expected"),
    [
        ({"value": ["a"], "maybe": None}, _GenericBase[list[str]], True),
        ({"value": "a", "maybe": None}, _GenericBase[list[str]], False),
        ({"value": 1, "maybe": 2}, _GenericBase[int], True),
        ({"value": "a", "maybe": None}, _GenericBase[int], False),
        ({"value": 1, "maybe": None}, _GenericBase[int] | None, True),
        (None, _GenericBase[int] | None, True),
        ({"value": "a", "maybe": None}, _GenericBase[int] | None, False),
        ({"value": ["a"], "maybe": None, "flag": True}, _GenericMiddle[str], True),
        ({"value": "a", "maybe": None, "flag": True}, _GenericMiddle[str], False),
        (
            {"value": ["a"], "maybe": None, "flag": True, "name": "x"},
            _Concrete,
            True,
        ),
        (
            {"value": "a", "maybe": None, "flag": True, "name": "x"},
            _Concrete,
            False,
        ),
        ({"value": 1, "maybe": None}, Annotated[_GenericBase[int], "box"], True),
        ({"value": "a", "maybe": None}, Annotated[_GenericBase[int], "box"], False),
        ({}, Annotated[_Concrete, "concrete"], False),
        ({"value": 1}, _GenericBase[int], False),
        ([1], _GenericBase[int], False),
    ],
)
def test_isinstance_specialized_generic_typed_dict(
    value: Any, cls: Any, expected: bool
) -> None:
    """A specialized generic TypedDict is checked field by field, not as a Mapping."""
    assert _isinstance(value, cls, nested=2, treat_var_as_type=False) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"value": 1, "maybe": None}, True),
        ({"value": "a"}, True),
        ([1], False),
    ],
)
def test_isinstance_specialized_generic_typed_dict_outer_type_only(
    value: Any, expected: bool
) -> None:
    """Without nesting, only the dict itself is checked, as in production."""
    assert (
        _isinstance(value, _GenericBase[int], nested=0, treat_var_as_type=False)
        is expected
    )


def test_isinstance_typed_dict_with_postponed_annotations(tmp_path, monkeypatch):
    """A NotRequired key written as a string under postponed annotations may be missing."""
    (tmp_path / "postponed_checked_typed_dicts.py").write_text(
        "from __future__ import annotations\n"
        "from typing import Generic, TypeVar\n"
        "from typing_extensions import NotRequired, TypedDict\n"
        "T = TypeVar('T')\n"
        "class Plain(TypedDict):\n"
        "    value: int\n"
        "    maybe: NotRequired[int]\n"
        "class Box(TypedDict, Generic[T]):\n"
        "    value: T\n"
        "    maybe: NotRequired[T]\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    module = importlib.import_module("postponed_checked_typed_dicts")
    try:
        for cls in (module.Plain, module.Box[int]):
            assert _isinstance({"value": 1}, cls, nested=1, treat_var_as_type=False)
            assert not _isinstance({"maybe": 1}, cls, nested=1, treat_var_as_type=False)
    finally:
        del sys.modules["postponed_checked_typed_dicts"]


class _PlainSubclass(_Concrete):
    pass


def test_get_typed_dict_field_types_through_plain_subclass():
    """A subclass without type arguments keeps its bases' specialized fields."""
    assert get_typed_dict_field_types(_PlainSubclass) == get_typed_dict_field_types(
        _Concrete
    )


@pytest.mark.skipif(
    sys.version_info < (3, 11), reason="typing.TypedDict is generic from Python 3.11"
)
def test_get_typed_dict_field_types_through_stdlib_plain_subclass():
    """A plain subclass of a specialized typing.TypedDict resolves, or fails loudly.

    Python 3.11 keeps no trace of the specialized base on such a subclass.
    """

    class Base(typing.TypedDict, Generic[_FieldT]):
        value: _FieldT

    class Concrete(Base[list[str]]):
        pass

    class Plain(Concrete):
        pass

    assert _isinstance({"value": ["a"]}, Plain, nested=2, treat_var_as_type=False)
    if sys.version_info >= (3, 12):
        assert get_typed_dict_field_types(Plain) == {"value": list[str]}
    else:
        with pytest.raises(TypeError, match=r"typing_extensions\.TypedDict"):
            get_typed_dict_field_types(Plain)


class _Unresolved(TypedDict):
    value: _FieldT  # pyright: ignore[reportGeneralTypeIssues]


def test_get_typed_dict_field_types_rejects_unresolved_type_variables():
    """A field typed by a type variable its class does not declare is an error."""
    with pytest.raises(TypeError, match="_Unresolved"):
        get_typed_dict_field_types(_Unresolved)
    assert get_typed_dict_field_types(_GenericBase)["value"] is _FieldT


class _BareGenericChild(_GenericBase):
    name: str


class _BareGenericGrandchild(_BareGenericChild):
    pass


def test_get_typed_dict_field_types_through_unsubscripted_generic_base():
    """An unsubscripted generic base has Any for type parameters without defaults."""
    expected = {"value": Any, "maybe": Any | None, "name": str}
    assert get_typed_dict_field_types(_BareGenericChild) == expected
    assert get_typed_dict_field_types(_BareGenericGrandchild) == expected


_DefaultT = typing_extensions.TypeVar("_DefaultT", default=bool)


class _DefaultBase(TypedDict, Generic[_DefaultT]):
    flag: _DefaultT


class _DefaultChild(_DefaultBase):
    pass


def test_get_typed_dict_field_types_unsubscripted_base_uses_defaults():
    """An unsubscripted generic base takes its type parameters' defaults."""
    assert get_typed_dict_field_types(_DefaultChild) == {"flag": bool}


class _ReadOnlyBase(TypedDict, Generic[_FieldT]):
    value: ReadOnly[_FieldT]
    other: ReadOnly[_FieldT]


class _Narrowed(_ReadOnlyBase[Sequence[str]]):
    value: ReadOnly[list[str]]


def test_get_typed_dict_field_types_keeps_redeclared_fields():
    """A field a subclass redeclares keeps its own type over the base's."""
    assert get_typed_dict_field_types(_Narrowed) == {
        "value": list[str],
        "other": Sequence[str],
    }


def test_unserialized_property_on_sqlalchemy_dataclass():
    """Test that plain properties on SQLAlchemy dataclasses are flagged."""
    pytest.importorskip("sqlalchemy")
    from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column

    class Base(MappedAsDataclass, DeclarativeBase):
        pass

    class User(Base):
        __tablename__ = "test_user_property"

        id: Mapped[int] = mapped_column(primary_key=True)
        first_name: Mapped[str]
        last_name: Mapped[str]

        @property
        def double(self) -> str:
            """The full name, which is not a mapped attribute."""
            return f"{self.first_name} {self.last_name}"

    assert is_unserialized_property(User, "double")


def test_unserialized_property_on_sqlalchemy_model():
    """Flag plain SQLAlchemy properties while allowing mapped attributes."""
    pytest.importorskip("sqlalchemy")
    from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

    class Base(DeclarativeBase):
        pass

    class User(Base):
        __tablename__ = "test_user_property"

        id: Mapped[int] = mapped_column(primary_key=True)
        first: Mapped[str]

        @property
        def double(self) -> str:
            """The first name twice, which is not a mapped attribute."""
            return self.first * 2

    assert is_unserialized_property(User, "double")
    assert not is_unserialized_property(User, "first")


def test_unserialized_hybrid_property_on_sqlalchemy_dataclass(monkeypatch):
    """Flag SQLAlchemy hybrid properties that are absent from serialized state."""
    pytest.importorskip("sqlalchemy")
    from reflex_base.utils import serializers
    from reflex_base.utils.exceptions import VarAttributeError
    from reflex_base.vars.object import ObjectVar
    from sqlalchemy.ext.hybrid import hybrid_property
    from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column

    class Base(MappedAsDataclass, DeclarativeBase):
        pass

    class User(Base):
        __tablename__ = "test_user_hybrid_property"

        id: Mapped[int] = mapped_column(primary_key=True)
        first: Mapped[str]

        @hybrid_property
        def upper_name(self) -> str:
            return self.first.upper()

    assert is_unserialized_property(User, "upper_name")
    with pytest.raises(VarAttributeError) as exc_info:
        ObjectVar[User]("user", _var_type=User | None).upper_name
    assert str(exc_info.value) == (
        "The property 'upper_name' on SQLAlchemy model 'User' is not included in "
        "serialized state. Register an `rx.serializer` for the model to include the "
        "value, or access a mapped attribute instead."
    )

    class Derived(User):
        pass

    monkeypatch.setattr(serializers, "SERIALIZERS", serializers.SERIALIZERS.copy())
    monkeypatch.setattr(
        serializers, "SERIALIZER_TYPES", serializers.SERIALIZER_TYPES.copy()
    )

    @serializers.serializer
    def serialize_derived(user: Derived) -> dict:
        if not user.first:
            return {}
        return {"upper_name": user.upper_name}

    assert serializers.serialize(Derived(id=1, first="Ada")) == {"upper_name": "ADA"}
    assert serializers.serialize(Derived(id=2, first="")) == {}
    # A custom serializer can choose its keys at runtime.
    assert not is_unserialized_property(User, "upper_name")
    assert ObjectVar[User]("user", _var_type=User | None).upper_name._var_type is str


def test_hybrid_on_abstract_base_with_concrete_serializer(monkeypatch):
    """A concrete serializer can supply hybrids declared by an unmapped base."""
    pytest.importorskip("sqlalchemy")
    from reflex_base.utils import serializers
    from reflex_base.vars.object import ObjectVar
    from sqlalchemy.ext.hybrid import hybrid_property
    from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

    class Base(DeclarativeBase):
        pass

    class AbstractUser(Base):
        __abstract__ = True
        name: Mapped[str]

        @hybrid_property
        def upper_name(self) -> str:
            return self.name.upper()

    class User(AbstractUser):
        __tablename__ = "test_abstract_hybrid"
        id: Mapped[int] = mapped_column(primary_key=True)

    monkeypatch.setattr(serializers, "SERIALIZERS", serializers.SERIALIZERS.copy())
    monkeypatch.setattr(
        serializers, "SERIALIZER_TYPES", serializers.SERIALIZER_TYPES.copy()
    )

    @serializers.serializer
    def serialize_user(user: User) -> dict:
        return {"upper_name": user.upper_name}

    assert serializers.serialize(User(id=1, name="Ada")) == {"upper_name": "ADA"}
    user = ObjectVar[AbstractUser]("user", _var_type=AbstractUser | None)
    assert user.upper_name._var_type is str
