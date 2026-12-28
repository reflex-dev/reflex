import dataclasses
from collections.abc import Sequence
from typing import Annotated, Any, Literal, TypedDict, Union, assert_type

import pytest
from reflex_base.utils import serializers
from reflex_base.utils.exceptions import VarAttributeError
from reflex_base.utils.imports import ImportVar
from reflex_base.utils.types import GenericType
from reflex_base.vars.base import Var, VarData
from reflex_base.vars.number import NumberVar
from reflex_base.vars.object import LiteralObjectVar, ObjectVar, RestProp
from reflex_base.vars.sequence import ArrayVar

import reflex as rx

pytest.importorskip("sqlalchemy")
pytest.importorskip("pydantic")

import pydantic
from sqlalchemy import JSON
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column

from reflex.experimental import hybrid_property


class HybridQuantity:
    """Mixin defining hybrid properties on top of a ``quantity`` attribute.

    Used to verify that ``hybrid_property`` resolves uniformly across every kind of
    object var (bare class, pydantic model, sqlalchemy model and dataclass).
    """

    # Provided by each subclass; typed loosely so the various concrete declarations
    # (e.g. sqlalchemy's `Mapped[int]`) don't conflict with the mixin.
    quantity: Any

    @hybrid_property
    def doubled(self) -> int:
        """A simple hybrid property reusing the same code on frontend and backend.

        Returns:
            Twice the quantity.
        """
        return self.quantity * 2

    @hybrid_property
    def is_nonzero(self) -> bool:
        """A hybrid property whose backend getter differs from the frontend var.

        Returns:
            Whether the quantity is non-zero.
        """
        return self.quantity != 0

    @is_nonzero.var
    def _is_nonzero_var(cls) -> Var[bool]:
        """The frontend var for ``is_nonzero`` (deliberately distinct from the getter).

        Returns:
            A Var that is True when the quantity is greater than zero.
        """
        return cls.quantity > 0


class Bare(HybridQuantity):
    """A bare class with a single attribute."""

    quantity: int = 0


@rx.serializer
def serialize_bare(obj: Bare) -> dict:
    """A serializer for the bare class.

    Args:
        obj: The object to serialize.

    Returns:
        A dictionary with the quantity attribute.
    """
    return {"quantity": obj.quantity}


class Base(HybridQuantity, pydantic.BaseModel):
    """A pydantic BaseModel class with a single attribute."""

    quantity: int = 0


class SqlaBase(DeclarativeBase, MappedAsDataclass):
    """Sqlalchemy declarative mapping base class."""


class SqlaModel(HybridQuantity, SqlaBase):
    """A sqlalchemy model with a single attribute."""

    __tablename__: str = "sqla_model"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, init=False)
    quantity: Mapped[int] = mapped_column(default=0)


@dataclasses.dataclass
class Dataclass(HybridQuantity):
    """A dataclass with a single attribute."""

    quantity: int = 0


class ObjectState(rx.State):
    """A reflex state with bare, base and sqlalchemy base vars."""

    bare: rx.Field[Bare] = rx.field(Bare())
    bare_optional: rx.Field[Bare | None] = rx.field(None)
    base: rx.Field[Base] = rx.field(Base())
    base_optional: rx.Field[Base | None] = rx.field(None)
    sqlamodel: rx.Field[SqlaModel] = rx.field(SqlaModel())
    sqlamodel_optional: rx.Field[SqlaModel | None] = rx.field(None)
    dataclass: rx.Field[Dataclass] = rx.field(Dataclass())
    dataclass_optional: rx.Field[Dataclass | None] = rx.field(None)

    base_list: rx.Field[list[Base]] = rx.field([Base()])


@pytest.mark.parametrize("type_", [Base, Bare, SqlaModel, Dataclass])
def test_var_create(type_: type[Base | Bare | SqlaModel | Dataclass]) -> None:
    my_object = type_()
    var = Var.create(my_object)
    assert var._var_type is type_
    assert isinstance(var, ObjectVar)
    quantity = var.quantity
    assert quantity._var_type is int


@pytest.mark.parametrize("type_", [Base, Bare, SqlaModel, Dataclass])
def test_literal_create(type_: GenericType) -> None:
    my_object = type_()
    var = LiteralObjectVar.create(my_object)
    assert var._var_type is type_

    quantity = var.quantity
    assert quantity._var_type is int


@pytest.mark.parametrize("type_", [Base, Bare, SqlaModel, Dataclass])
def test_guess(type_: type[Base | Bare | SqlaModel | Dataclass]) -> None:
    my_object = type_()
    var = Var.create(my_object)
    var = var.guess_type()
    assert var._var_type is type_
    assert isinstance(var, ObjectVar)
    quantity = var.quantity
    assert quantity._var_type is int


@pytest.mark.parametrize("type_", [Base, Bare, SqlaModel, Dataclass])
def test_state(type_: GenericType) -> None:
    attr_name = type_.__name__.lower()
    var = getattr(ObjectState, attr_name)
    assert var._var_type is type_

    quantity = var.quantity
    assert quantity._var_type is int


@pytest.mark.parametrize("type_", [Base, Bare, SqlaModel, Dataclass])
def test_state_to_operation(type_: GenericType) -> None:
    attr_name = type_.__name__.lower()
    original_var = getattr(ObjectState, attr_name)

    var = original_var.to(ObjectVar, type_)
    assert var._var_type is type_

    var = original_var.to(ObjectVar)
    assert var._var_type is type_


@pytest.mark.parametrize("type_", [Base, Bare, SqlaModel, Dataclass])
def test_hybrid_property_on_object_var(type_: GenericType) -> None:
    """A hybrid property on the underlying type resolves with the object var as ``self``.

    Args:
        type_: The object type to access the hybrid property on.
    """
    obj_var: ObjectVar = getattr(ObjectState, type_.__name__.lower())
    quantity = obj_var.quantity.to(NumberVar)

    # The simple hybrid property reuses its getter, with attribute access resolved
    # against the object var (e.g. `obj.doubled` behaves like `obj.quantity * 2`).
    assert str(Var.create(obj_var.doubled)) == str(Var.create(quantity * 2))

    # The custom `.var` function is used for the frontend (not the getter), so the
    # result matches `obj.quantity > 0` rather than the getter's `obj.quantity != 0`.
    assert str(Var.create(obj_var.is_nonzero)) == str(Var.create(quantity > 0))


class SqlaJsonModel(SqlaBase):
    """A sqlalchemy dataclass model with JSON columns."""

    __tablename__: str = "sqla_json_model"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, init=False)
    profile: Mapped[dict] = mapped_column(JSON, default_factory=dict)
    tags: Mapped[list[str]] = mapped_column(JSON, default_factory=list)


class SqlaJsonState(rx.State):
    """A reflex state with an optional sqlalchemy model holding JSON columns."""

    model: rx.Field[SqlaJsonModel | None] = rx.field(None)


def test_sqlalchemy_json_columns_on_state_var() -> None:
    """JSON columns typed by their ``Mapped[...]`` annotation support item and array operations."""
    profile = SqlaJsonState.model.profile
    tags = SqlaJsonState.model.tags
    assert profile._var_type is dict
    assert tags._var_type == list[str]
    assert isinstance(profile, ObjectVar)
    assert isinstance(tags, ArrayVar)

    city = str(profile["city"])
    assert city.endswith('?.["profile"]?.["city"]')
    assert city == str(profile.to(dict)["city"])
    assert str(tags.length()) == str(tags.to(list[str]).length())
    assert str(rx.foreach(tags, rx.text)) == str(
        rx.foreach(tags.to(list[str]), rx.text)
    )


def test_hybrid_property_on_object_var_issue_6617() -> None:
    """A hybrid property on a nested dataclass renders as if accessed on the state."""

    @dataclasses.dataclass
    class Info:
        a: str
        b: str

        @hybrid_property
        def a_b(self) -> str:
            return f"{self.a} - {self.b}"

    class InfoState(rx.State):
        info: Info = Info(a="a", b="b")

    assert str(Var.create(InfoState.info.a_b)) == str(
        Var.create(f"{InfoState.info.a} - {InfoState.info.b}")
    )


def test_hybrid_property_missing_attribute_still_raises() -> None:
    """Accessing a non-existent attribute on an object var still raises VarAttributeError."""
    with pytest.raises(VarAttributeError):
        _ = ObjectState.dataclass.does_not_exist


def test_hybrid_property_class_access_on_non_state_returns_descriptor() -> None:
    """Class-level access on a non-state (not via an object var) returns the descriptor.

    Only a state exposes a hybrid property as a frontend var at the class level, since
    its class attributes are vars. On a plain class accessed directly there is no var
    context, so it behaves like a normal property and returns the descriptor itself.
    """
    from reflex_base.vars.hybrid_property import HybridProperty

    @dataclasses.dataclass
    class Info:
        a: str
        b: str

        @hybrid_property
        def a_b(self) -> str:
            return f"{self.a} - {self.b}"

    # Direct class-level access yields the descriptor, not a var or a default-based value.
    assert isinstance(Info.a_b, HybridProperty)
    # Instance access still returns the computed backend value.
    assert Info(a="1", b="2").a_b == "1 - 2"


def test_hybrid_property_class_access_on_state_returns_var() -> None:
    """Class-level access on a state still resolves to a frontend var (not the descriptor)."""
    from reflex_base.vars.hybrid_property import HybridProperty

    class HybridState(rx.State):
        value: str = "v"

        @hybrid_property
        def shout(self) -> str:
            return self.value

    assert not isinstance(HybridState.shout, HybridProperty)
    assert isinstance(Var.create(HybridState.shout), Var)


def test_typing() -> None:
    # Bare
    var = ObjectState.bare.to(ObjectVar)
    _ = assert_type(var, ObjectVar[Bare])

    # Base
    var = ObjectState.base
    _ = assert_type(var, ObjectVar[Base])
    optional_var = ObjectState.base_optional
    _ = assert_type(optional_var, ObjectVar[Base])
    list_var = ObjectState.base_list
    _ = assert_type(list_var, ArrayVar[Sequence[Base]])
    list_var_0 = list_var[0]
    _ = assert_type(list_var_0, ObjectVar[Base])

    # Sqla
    var = ObjectState.sqlamodel
    _ = assert_type(var, ObjectVar[SqlaModel])
    optional_var = ObjectState.sqlamodel_optional
    _ = assert_type(optional_var, ObjectVar[SqlaModel])
    list_var = ObjectState.base_list
    _ = assert_type(list_var, ArrayVar[Sequence[Base]])
    list_var_0 = list_var[0]
    _ = assert_type(list_var_0, ObjectVar[Base])

    # Dataclass
    var = ObjectState.dataclass
    _ = assert_type(var, ObjectVar[Dataclass])
    optional_var = ObjectState.dataclass_optional
    _ = assert_type(optional_var, ObjectVar[Dataclass])
    list_var = ObjectState.base_list
    _ = assert_type(list_var, ArrayVar[Sequence[Base]])
    list_var_0 = list_var[0]
    _ = assert_type(list_var_0, ObjectVar[Base])


def test_rest_prop_merge_with_dict_preserves_type_and_spreads():
    """`RestProp.merge` accepts a dict, spreads both, and stays a RestProp.

    The result must remain a `RestProp` so a memo body can keep forwarding it
    (e.g. `rest.merge({...})` passed positionally still lifts to a `{...}` spread).
    """
    rest = RestProp(_js_expr="rest", _var_type=dict[str, Any])

    # A plain mapping merges like an object var (the signature accepts Mapping).
    merged = rest.merge({"color": "red"})

    assert isinstance(merged, RestProp)
    assert merged._var_type == dict[str, Any]
    assert str(merged) == '({...rest, ...({ ["color"] : "red" })})'


def test_rest_prop_merge_with_object_var():
    """`RestProp.merge` spreads another object Var after the rest props."""
    rest = RestProp(_js_expr="rest", _var_type=dict[str, Any])
    other = Var(_js_expr="extra", _var_type=dict).to(ObjectVar)

    merged = rest.merge(other)

    assert isinstance(merged, RestProp)
    assert str(merged) == "({...rest, ...extra})"


def test_rest_prop_merge_propagates_var_data():
    """`RestProp.merge` carries the merged object's VarData (deps/imports)."""
    rest = RestProp(_js_expr="rest", _var_type=dict[str, Any])
    other = Var(
        _js_expr="extra",
        _var_type=dict,
        _var_data=VarData(imports={"some-lib": [ImportVar(tag="thing")]}),
    ).to(ObjectVar)

    merged = rest.merge(other)

    var_data = merged._get_all_var_data()
    assert var_data is not None
    assert "some-lib" in dict(var_data.imports)


def test_annotated_value_type_is_unwrapped() -> None:
    """An ``Annotated`` value type resolves to the type it annotates.

    A pydantic discriminated union is spelled ``Annotated[A | B, Field(...)]``,
    so reading one out of a mapping must guess the union rather than choke on
    the metadata.
    """

    class GenericColor(pydantic.BaseModel):
        kind: Literal["generic"] = "generic"
        name: str = ""

    class BrandedColor(pydantic.BaseModel):
        kind: Literal["branded"] = "branded"
        name: str = ""
        brand: str = ""

    any_color = Annotated[
        GenericColor | BrandedColor, pydantic.Field(discriminator="kind")
    ]
    colors = Var(_js_expr="colors", _var_type=dict[str, any_color]).guess_type()
    assert isinstance(colors, ObjectVar)

    # A literal key reads as an attribute, a Var key as an item operation.
    for color in (
        colors["red"],
        colors[Var(_js_expr="key", _var_type=str).guess_type()],
    ):
        assert isinstance(color, ObjectVar)
        assert color._var_type == GenericColor | BrandedColor
        assert color.name._var_type is str


def test_annotated_var_type_is_unwrapped() -> None:
    """``guess_type`` sees through ``Annotated`` on the var's own type."""
    annotated = Annotated[Base, "metadata"]
    var = Var(_js_expr="obj", _var_type=annotated).guess_type()

    assert isinstance(var, ObjectVar)
    assert var._var_type is Base
    assert var.quantity._var_type is int


def test_plain_property_on_pydantic_model_raises() -> None:
    """Plain Pydantic properties are not included in serialized state."""

    class Item(pydantic.BaseModel):
        name: str = "solo"

        @property
        def label(self) -> str:
            return f"{self.name}!"

        @pydantic.computed_field
        @property
        def tag(self) -> str:
            return f"#{self.name}"

    class ItemState(rx.State):
        item: rx.Field[Item] = rx.field(Item())

    with pytest.raises(VarAttributeError, match="computed_field"):
        _ = ItemState.item.label

    assert ItemState.item.name._var_type is str
    assert ItemState.item.tag._var_type is str


def test_plain_property_on_dataclass_raises() -> None:
    """Plain dataclass properties are not included in serialized state."""

    @dataclasses.dataclass
    class Point:
        x: int = 1

        @property
        def double(self) -> int:
            return self.x * 2

    class PointState(rx.State):
        point: rx.Field[Point] = rx.field(Point())

    with pytest.raises(
        VarAttributeError,
        match="declared dataclass fields",
    ):
        _ = PointState.point.double

    assert PointState.point.x._var_type is int


def test_dataclass_field_implemented_by_property() -> None:
    """A dataclass field with a property getter and setter is serialized."""

    @dataclasses.dataclass
    class Temperature:
        celsius: float = 0.0  # pyright: ignore[reportRedeclaration, reportAssignmentType]

        @property
        def celsius(self) -> float:  # noqa: F811
            return self._celsius

        @celsius.setter
        def celsius(self, value: float) -> None:
            self._celsius = 0.0 if isinstance(value, property) else value

    class TemperatureState(rx.State):
        temperature: rx.Field[Temperature] = rx.field(Temperature(21.5))

    assert TemperatureState.temperature.celsius._var_type is float


def test_plain_property_on_pydantic_model_with_custom_serializer() -> None:
    """Plain properties remain accessible when a custom serializer can include them."""

    class Item(pydantic.BaseModel):
        name: str = "solo"

        @property
        def label(self) -> str:
            return f"{self.name}!"

        @pydantic.model_serializer
        def serialize_model(self) -> dict[str, str]:
            return {
                "name": self.name,
                "label": self.label,
            }

    class ItemState(rx.State):
        item: rx.Field[Item] = rx.field(Item())

    assert Item().model_dump() == {"name": "solo", "label": "solo!"}
    assert ItemState.item.label._var_type is str


def test_plain_property_on_pydantic_model_with_model_dump_override() -> None:
    """Plain properties remain accessible when an overridden model_dump includes them."""

    class Item(pydantic.BaseModel):
        name: str = "solo"

        @property
        def label(self) -> str:
            return f"{self.name}!"

        def model_dump(self, **kwargs) -> dict[str, Any]:
            return {**super().model_dump(**kwargs), "label": self.label}

    class ItemState(rx.State):
        item: rx.Field[Item] = rx.field(Item())

    assert ItemState.item.label._var_type is str


def test_plain_property_with_registered_serializer() -> None:
    """Plain properties remain accessible when a registered serializer includes them."""

    class Item(pydantic.BaseModel):
        name: str = "solo"

        @property
        def label(self) -> str:
            return f"{self.name}!"

    @dataclasses.dataclass
    class Point:
        x: int = 1

        @property
        def double(self) -> int:
            return self.x * 2

    try:

        @rx.serializer
        def serialize_item(value: Item) -> dict:
            return {"name": value.name, "label": value.label}

        @rx.serializer
        def serialize_point(value: Point) -> dict:
            return {"x": value.x, "double": value.double}

        class SerializedState(rx.State):
            item: rx.Field[Item] = rx.field(Item())
            point: rx.Field[Point] = rx.field(Point())

        assert SerializedState.item.label._var_type is str
        assert SerializedState.point.double._var_type is int
    finally:
        for type_ in (Item, Point):
            serializers.SERIALIZERS.pop(type_, None)
            serializers.SERIALIZER_TYPES.pop(type_, None)
        serializers.get_serializer.cache_clear()
        serializers.get_serializer_type.cache_clear()


def test_plain_property_on_union_of_pydantic_models_raises() -> None:
    """Plain properties are rejected when either union branch omits them."""

    class ItemA(pydantic.BaseModel):
        name: str = "a"

        @property
        def label(self) -> str:
            return f"{self.name}!"

    class ItemB(pydantic.BaseModel):
        name: str = "b"

        @property
        def label(self) -> str:
            return f"{self.name}?"

    class UnionState(rx.State):
        item: rx.Field[ItemA | ItemB] = rx.field(ItemA())

    with pytest.raises(VarAttributeError, match="union type"):
        _ = UnionState.item.label


def test_plain_property_on_typing_union_raises() -> None:
    """Plain properties are rejected on typing.Union model types."""

    class ItemA(pydantic.BaseModel):
        @property
        def label(self) -> str:
            return "a"

    class ItemB(pydantic.BaseModel):
        @property
        def label(self) -> str:
            return "b"

    class UnionState(rx.State):
        item: rx.Field[Union[ItemA, ItemB]] = rx.field(ItemA())  # noqa: UP007

    with pytest.raises(VarAttributeError, match="union type"):
        _ = UnionState.item.label


@dataclasses.dataclass
class _ClashingFields:
    """A dataclass whose fields shadow every ``ObjectVar`` method name."""

    id: int = 1
    contains: bool = True
    entries: list[str] = dataclasses.field(default_factory=list)
    get: str = ""
    items: list[str] = dataclasses.field(default_factory=list)
    keys: list[str] = dataclasses.field(default_factory=list)
    length: int = 0
    merge: str = ""
    values: list[int] = dataclasses.field(default_factory=list)


def test_declared_fields_shadow_object_var_methods() -> None:
    """Fields named like ``ObjectVar`` methods resolve to the field, not the method."""
    # Typed as Any: statically `order.items` is the ObjectVar method; at
    # runtime the declared field shadows it, which is what is under test.
    order: Any = ObjectVar(_js_expr="order", _var_type=_ClashingFields)

    assert str(order.contains) == 'order?.["contains"]'
    assert order.contains._var_type is bool
    assert str(order.entries) == 'order?.["entries"]'
    assert order.entries._var_type == list[str]
    assert str(order.get) == 'order?.["get"]'
    assert order.get._var_type is str
    assert str(order.items) == 'order?.["items"]'
    assert order.items._var_type == list[str]
    assert isinstance(order.items, ArrayVar)
    assert str(order.items.length()) == 'order?.["items"].length'
    assert str(order.keys) == 'order?.["keys"]'
    assert order.keys._var_type == list[str]
    assert str(order.length) == 'order?.["length"]'
    assert order.length._var_type is int
    assert isinstance(order.length, NumberVar)
    assert str(order.merge) == 'order?.["merge"]'
    assert order.merge._var_type is str
    assert str(order.values) == 'order?.["values"]'
    assert order.values._var_type == list[int]


def test_declared_fields_shadow_object_var_methods_on_state_var() -> None:
    """Attribute access on a state var matches item access for clashing fields."""

    class OrderState(rx.State):
        order: rx.Field[_ClashingFields] = rx.field(_ClashingFields())
        orders: rx.Field[list[_ClashingFields]] = rx.field([_ClashingFields()])

    order: Any = OrderState.order
    assert str(order.items) == str(order["items"])
    assert str(order.length) == str(order["length"])
    assert order.items._var_type == list[str]
    assert order.length._var_type is int


def test_declared_fields_shadow_object_var_methods_on_model_and_typeddict() -> None:
    """Pydantic model and TypedDict fields also win over ``ObjectVar`` methods."""

    class Track(pydantic.BaseModel):
        items: list[str] = []
        length: int = 0

    class Series(TypedDict):
        keys: list[str]
        values: list[int]

    track: Any = ObjectVar(_js_expr="track", _var_type=Track)
    assert str(track.items) == 'track?.["items"]'
    assert track.items._var_type == list[str]
    assert str(track.length) == 'track?.["length"]'
    assert track.length._var_type is int

    series: Any = ObjectVar(_js_expr="series", _var_type=Series)
    assert str(series.keys) == 'series?.["keys"]'
    assert series.keys._var_type == list[str]
    assert str(series.values) == 'series?.["values"]'
    assert series.values._var_type == list[int]

    optional: Any = ObjectVar(_js_expr="order", _var_type=_ClashingFields | None)
    assert str(optional.items) == 'order?.["items"]'
    assert optional.items._var_type == list[str]


def test_object_var_methods_kept_without_declared_fields() -> None:
    """Without a declared field of the same name, the methods keep working."""

    @dataclasses.dataclass
    class Plain:
        id: int = 1

    plain = ObjectVar(_js_expr="plain", _var_type=Plain)
    assert str(plain.keys()) == "Object.keys(plain ?? {})"
    assert str(plain.values()) == "Object.values(plain ?? {})"
    assert str(plain.entries()) == "Object.entries(plain ?? {})"
    assert str(plain.items()) == "Object.entries(plain ?? {})"
    assert str(plain.length()) == "Object.keys(plain ?? {}).length"
    assert str(plain.contains("id")) == 'plain.hasOwnProperty("id")'
    assert str(plain.merge(plain)) == "({...plain, ...plain})"

    mapping = ObjectVar(_js_expr="mapping", _var_type=dict[str, int])
    assert str(mapping.keys()) == "Object.keys(mapping ?? {})"
    assert str(mapping.values()) == "Object.values(mapping ?? {})"
    assert str(mapping.items()) == "Object.entries(mapping ?? {})"
    assert str(mapping.length()) == "Object.keys(mapping ?? {}).length"
    assert str(mapping.get("a")) == '(isTrue(mapping?.["a"]) ? mapping?.["a"] : null)'


def test_object_var_length_method_ignores_keys_field() -> None:
    """``length()`` still counts keys when only a ``keys`` field is declared."""

    @dataclasses.dataclass
    class Keyed:
        keys: list[str] = dataclasses.field(default_factory=list)

    keyed: Any = ObjectVar(_js_expr="keyed", _var_type=Keyed)
    assert str(keyed.keys) == 'keyed?.["keys"]'
    assert str(keyed.length()) == "Object.keys(keyed ?? {}).length"


def test_unserialized_property_named_like_method_keeps_method() -> None:
    """An unserialized property does not shadow the ``ObjectVar`` method.

    Only a declared (serialized) field wins over the method; a plain
    property is never sent to the frontend, so ``var.items`` and friends
    keep resolving to the methods, as they did before field shadowing.
    """

    @dataclasses.dataclass
    class Basket:
        id: int = 1

        @property
        def items(self) -> list[str]:
            return []

        @property
        def label(self) -> str:
            return "basket"

    basket = ObjectVar(_js_expr="basket", _var_type=Basket)
    assert str(basket.items()) == "Object.entries(basket ?? {})"
    with pytest.raises(VarAttributeError, match="declared dataclass fields"):
        _ = basket.label  # pyright: ignore[reportAttributeAccessIssue]

    class Cart(pydantic.BaseModel):
        id: int = 1

        @property
        def keys(self) -> list[str]:
            return []

        @property
        def values(self) -> list[int]:
            return []

    cart = ObjectVar(_js_expr="cart", _var_type=Cart)
    assert str(cart.keys()) == "Object.keys(cart ?? {})"
    assert str(cart.values()) == "Object.values(cart ?? {})"

    class BoxA(pydantic.BaseModel):
        @property
        def items(self) -> list[str]:
            return []

    class BoxB(pydantic.BaseModel):
        @property
        def items(self) -> list[str]:
            return []

    box = ObjectVar(_js_expr="box", _var_type=Union[BoxA, BoxB])  # noqa: UP007
    assert str(box.items()) == "Object.entries(box ?? {})"


def test_serialized_computed_field_named_like_method_shadows_it() -> None:
    """A serialized computed field named ``items`` wins over the method."""

    class Order(pydantic.BaseModel):
        id: int = 1

        @pydantic.computed_field
        @property
        def items(self) -> list[str]:
            return []

    order: Any = ObjectVar(_js_expr="order", _var_type=Order)
    assert str(order.items) == 'order?.["items"]'
    assert order.items._var_type == list[str]
