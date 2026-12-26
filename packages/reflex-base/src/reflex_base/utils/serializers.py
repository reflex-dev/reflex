"""Serializers used to convert Var types to JSON strings."""

from __future__ import annotations

import base64
import dataclasses
import decimal
import functools
import inspect
import io
import json
import logging
import math
import sys
import uuid
import warnings
import weakref
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from datetime import date, datetime, time, timedelta
from enum import Enum
from importlib.util import find_spec
from pathlib import Path
from typing import Any, Literal, NamedTuple, TypeVar, get_type_hints, overload
from uuid import UUID

from reflex_base import constants
from reflex_base.constants.colors import Color
from reflex_base.environment import _on_env_var_set, environment
from reflex_base.utils import _serializer_types, types

logger = logging.getLogger(__name__)

# Mapping from type to a serializer.
# The serializer should convert the type to a JSON object.
SerializedType = str | bool | int | float | list | dict | None


Serializer = Callable[[Any], SerializedType]


SERIALIZERS: dict[type, Serializer] = {}
SERIALIZER_TYPES: dict[type, type] = {}
_OPTIONAL_SERIALIZERS: dict[str, Serializer] = {}
_OPTIONAL_SERIALIZER_TYPES: dict[str, type] = {}
_OPTIONAL_SERIALIZER_MODULES: dict[str, tuple[str, ...]] = {}

SERIALIZED_FUNCTION = TypeVar("SERIALIZED_FUNCTION", bound=Serializer)
_REGISTRY_VALUE = TypeVar("_REGISTRY_VALUE")

# Lookups are cached per type. The bound is far above the types an app serializes,
# and stops classes made at runtime from accumulating.
_TYPE_CACHE_SIZE = 4096


def _deserialize_timedelta(value: str) -> timedelta:
    """Rebuild a timedelta from its serialized form, the output of str().

    Args:
        value: The serialized timedelta, such as "1 day, 2:03:04.000005".

    Returns:
        The timedelta.

    Raises:
        ValueError: If the value is not the output of str() for a timedelta.
    """
    try:
        prefix, _, clock = value.rpartition(", ")
        days = int(prefix.partition(" ")[0]) if prefix else 0
        hours, minutes, remainder = clock.split(":", 2)
        seconds, _, micros = remainder.partition(".")
        result = timedelta(
            days,
            int(hours) * 3600 + int(minutes) * 60 + int(seconds),
            int(micros or 0),
        )
    except (ValueError, OverflowError):
        pass
    else:
        # Reject noncanonical formats and fields normalized by timedelta.
        if str(result) == value:
            return result
    msg = f"Invalid timedelta format: {value!r}"
    raise ValueError(msg)


deserializers = {
    int: int,
    float: float,
    datetime: datetime.fromisoformat,
    date: date.fromisoformat,
    time: time.fromisoformat,
    timedelta: _deserialize_timedelta,
    uuid.UUID: uuid.UUID,
    decimal.Decimal: decimal.Decimal,
    Path: Path,
}


def _get_optional_type_name(type_: type) -> str | None:
    """Identify an optional type by identity in an already-loaded module.

    Args:
        type_: The value type that may belong to an optional dependency.

    Returns:
        The optional type name, or None for an unrelated type.
    """
    name = getattr(type_, "__name__", None)
    if not isinstance(name, str):
        return None
    for module_name in _OPTIONAL_SERIALIZER_MODULES.get(name, ()):
        module = sys.modules.get(module_name)
        if module is not None and vars(module).get(name) is type_:
            return name
    return None


@overload
def serializer(
    fn: None = None,
    to: type[SerializedType] | None = None,
    overwrite: bool | None = None,
) -> Callable[[SERIALIZED_FUNCTION], SERIALIZED_FUNCTION]: ...


@overload
def serializer(
    fn: SERIALIZED_FUNCTION,
    to: type[SerializedType] | None = None,
    overwrite: bool | None = None,
) -> SERIALIZED_FUNCTION: ...


def serializer(
    fn: SERIALIZED_FUNCTION | None = None,
    to: Any = None,
    overwrite: bool | None = None,
) -> SERIALIZED_FUNCTION | Callable[[SERIALIZED_FUNCTION], SERIALIZED_FUNCTION]:
    """Decorator to add a serializer for a given type.

    Args:
        fn: The function to decorate.
        to: The type returned by the serializer. If this is `str`, then any Var created from this type will be treated as a string.
        overwrite: Whether to overwrite the existing serializer.

    Returns:
        The decorated function.
    """

    def wrapper(fn: SERIALIZED_FUNCTION) -> SERIALIZED_FUNCTION:
        # Check the type hints to get the type of the argument.
        type_hints = get_type_hints(fn)
        args = [arg for arg in type_hints if arg != "return"]

        # Make sure the function takes a single argument.
        if len(args) != 1:
            msg = "Serializer must take a single argument."
            raise ValueError(msg)

        # Get the type of the argument.
        type_ = type_hints[args[0]]

        # Make sure the type is not already registered.
        registered_fn = SERIALIZERS.get(type_)
        if registered_fn is None and (name := _get_optional_type_name(type_)):
            registered_fn = _OPTIONAL_SERIALIZERS[name]
        if registered_fn is not None and registered_fn != fn and overwrite is not True:
            message = f"Overwriting serializer for type {type_} from {registered_fn.__module__}:{registered_fn.__qualname__} to {fn.__module__}:{fn.__qualname__}."
            if overwrite is False:
                raise ValueError(message)
            caller_frame = next(
                filter(
                    lambda frame: frame.filename != __file__,
                    inspect.getouterframes(inspect.currentframe()),
                ),
                None,
            )
            file_info = (
                f"(at {caller_frame.filename}:{caller_frame.lineno})"
                if caller_frame
                else ""
            )
            logger.warning(
                f"{message} Call rx.serializer with `overwrite=True` if this is intentional. {file_info}"
            )

        to_type = to or type_hints.get("return")

        # Apply type transformation if requested.
        if to_type:
            SERIALIZER_TYPES[type_] = to_type
            get_serializer_type.cache_clear()

        # Register the serializer.
        SERIALIZERS[type_] = fn
        get_serializer.cache_clear()

        # Return the function.
        return fn

    if fn is not None:
        return wrapper(fn)
    return wrapper


@functools.lru_cache(maxsize=_TYPE_CACHE_SIZE)
def _dataclass_serializer(type_: type) -> Serializer | None:
    """Get the fallback serializer of a dataclass type.

    A dataclass without a registered serializer is serialized to a dict of its
    fields. The field names are resolved once per type, not once per instance.

    Args:
        type_: The type to get the serializer for.

    Returns:
        The serializer for instances of the type, or None if it is not a dataclass.
    """
    if not dataclasses.is_dataclass(type_):
        return None
    names = tuple(field.name for field in dataclasses.fields(type_))

    def serialize_dataclass(value: Any) -> dict[str, Any]:
        return {name: getattr(value, name) for name in names}

    return serialize_dataclass


@overload
def serialize(
    value: Any, get_type: Literal[True]
) -> tuple[SerializedType | None, types.GenericType | None]: ...


@overload
def serialize(value: Any, get_type: Literal[False]) -> SerializedType | None: ...


@overload
def serialize(value: Any) -> SerializedType | None: ...


def serialize(
    value: Any, get_type: bool = False
) -> SerializedType | tuple[SerializedType | None, types.GenericType | None] | None:
    """Serialize the value to a JSON string.

    Args:
        value: The value to serialize.
        get_type: Whether to return the type of the serialized value.

    Returns:
        The serialized value, or None if a serializer is not found.
    """
    type_ = type(value)

    # Get the serializer for the type.
    serializer = get_serializer(type_)

    # If there is no serializer, dataclasses serialize to their fields.
    if serializer is None:
        if (serializer := _dataclass_serializer(type_)) is not None:
            serialized = serializer(value)
            return (serialized, dict) if get_type else serialized

        if get_type:
            return None, None
        return None

    # Serialize the value.
    serialized = serializer(value)

    # Return the serialized value and the type.
    if get_type:
        return serialized, get_serializer_type(type_)
    return serialized


def _find_optional_base(
    type_: type,
    registry: dict[type, _REGISTRY_VALUE],
    optional_defaults: dict[str, _REGISTRY_VALUE],
) -> tuple[_REGISTRY_VALUE | None, int]:
    """Resolve the highest-priority optional base class in the MRO.

    Args:
        type_: The type to find a serializer for.
        registry: Explicit registrations for functions or output types.
        optional_defaults: Defaults for the corresponding optional types.

    Returns:
        The matching registration and its priority, or None and -1.
    """
    best: _REGISTRY_VALUE | None = None
    best_priority = -1
    for base in getattr(type_, "__mro__", ()):
        if name := _get_optional_type_name(base):
            priority = _OPTIONAL_SERIALIZER_ORDER[name]
            if priority > best_priority:
                best = registry.get(base, optional_defaults[name])
                best_priority = priority
    return best, best_priority


def _registered_priority(registered_type: type) -> int | None:
    """Get the default precedence of a registered type.

    Args:
        registered_type: A key of a serializer registry.

    Returns:
        The default priority, or None for a user registration.
    """
    priority = _DEFAULT_SERIALIZER_ORDER.get(id(registered_type))
    if priority is None and (name := _get_optional_type_name(registered_type)):
        priority = _OPTIONAL_SERIALIZER_ORDER[name]
    return priority


def _find_serializer(
    type_: type,
    registry: dict[type, _REGISTRY_VALUE],
    optional_defaults: dict[str, _REGISTRY_VALUE],
) -> _REGISTRY_VALUE | None:
    """Resolve defaults and overrides without importing or mutating the registry.

    Args:
        type_: The type to find a serializer for.
        registry: Explicit registrations for functions or output types.
        optional_defaults: Defaults for the corresponding optional types.

    Returns:
        The matching registration, or None if no serializer is registered.
    """
    if (registered := registry.get(type_)) is not None:
        return registered
    if name := _get_optional_type_name(type_):
        return optional_defaults[name]

    best, best_priority = _find_optional_base(type_, registry, optional_defaults)
    # A private copy permits concurrent/reentrant registration without a lock
    # around user-defined hash or subclass callbacks, or destructive reordering.
    for registered_type, value in reversed(registry.copy().items()):
        priority = _registered_priority(registered_type)
        if (priority is None or priority > best_priority) and issubclass(
            type_, registered_type
        ):
            # User registrations follow all defaults, in reverse insertion order.
            if priority is None:
                return value
            best, best_priority = value, priority
    return best


@functools.lru_cache(maxsize=_TYPE_CACHE_SIZE)
def get_serializer(type_: type) -> Serializer | None:
    """Get the serializer for the type.

    Args:
        type_: The type to get the serializer for.

    Returns:
        The serializer for the type, or None if there is no serializer.
    """
    return _find_serializer(type_, SERIALIZERS, _OPTIONAL_SERIALIZERS)


@functools.lru_cache(maxsize=_TYPE_CACHE_SIZE)
def get_serializer_type(type_: type) -> type | None:
    """Get the converted type for the type after serializing.

    Args:
        type_: The type to get the serializer type for.

    Returns:
        The serialized type for the type, or None if there is no type conversion registered.
    """
    return _find_serializer(type_, SERIALIZER_TYPES, _OPTIONAL_SERIALIZER_TYPES)


def has_serializer(type_: type, into_type: type | None = None) -> bool:
    """Check if there is a serializer for the type.

    Args:
        type_: The type to check.
        into_type: The type to serialize into.

    Returns:
        Whether there is a serializer for the type.
    """
    serializer_for_type = get_serializer(type_)
    return serializer_for_type is not None and (
        into_type is None or get_serializer_type(type_) == into_type
    )


def can_serialize(type_: type, into_type: type | None = None) -> bool:
    """Check if there is a serializer for the type.

    Args:
        type_: The type to check.
        into_type: The type to serialize into.

    Returns:
        Whether there is a serializer for the type.
    """
    return (
        isinstance(type_, type)
        and dataclasses.is_dataclass(type_)
        and (into_type is None or into_type is dict)
    ) or has_serializer(type_, into_type)


@serializer(to=str)
def serialize_type(value: type) -> str:
    """Serialize a python type.

    Args:
        value: the type to serialize.

    Returns:
        The serialized type.
    """
    return value.__name__


if find_spec("pydantic"):
    from pydantic import BaseModel

    @serializer(to=dict)
    def serialize_base_model(model: BaseModel) -> dict:
        """Serialize a pydantic v2 BaseModel instance.

        Args:
            model: The BaseModel to serialize.

        Returns:
            The serialized BaseModel.
        """
        return model.model_dump()


@serializer
def serialize_set(value: set) -> list:
    """Serialize a set to a JSON serializable list.

    Args:
        value: The set to serialize.

    Returns:
        The serialized list.
    """
    return list(value)


def _sorted_primitives(value: set | frozenset) -> list | None:
    """Sort a set holding only ints, only strs or only floats.

    The elements compare as their JSON primitives, never through a subclass's
    own ordering: an enum may order its members differently, or fail against
    a plain value.

    Args:
        value: The set.

    Returns:
        The elements in ascending order, or None for any other mix of types.
    """
    if all(isinstance(item, int) for item in value):
        return sorted(value, key=int.__int__)
    if all(isinstance(item, str) for item in value):
        return sorted(value, key=str.__str__)
    # NaN has no order, so a set holding one sorts by its serialized form.
    if all(isinstance(item, float) for item in value) and not any(
        map(math.isnan, value)
    ):
        return sorted(value, key=float.__float__)
    return None


def sorted_set(value: set | frozenset) -> list:
    """Order a set for output that must be the same in every process.

    A set's iteration order varies with the per-process hash seed; compiled
    JSX embeds set literals, so a compile sorts them (a state delta does
    not: its order carries no meaning and sorting costs on every update).

    Args:
        value: The set.

    Returns:
        The elements, sorted; elements that are not all ints, all strs or
        all floats sort by their serialized form.
    """
    ordered = _sorted_primitives(value)
    if ordered is not None:
        return ordered
    return sorted(value, key=json.JSONEncoder(default=serialize_snapshot).encode)


@serializer
def serialize_frozenset(value: frozenset) -> list:
    """Serialize a frozenset to a JSON serializable list.

    Args:
        value: The frozenset to serialize.

    Returns:
        The serialized list.
    """
    return list(value)


def serialize_snapshot(
    value: Any, *, default: Serializer | None = None
) -> SerializedType:
    """Serialize initial state deterministically without sorting live updates.

    Args:
        value: A value that needs a JSON serializer.
        default: The compiler's serializer for nested values, to collect imports.

    Returns:
        The serialized value, with unordered collections in stable order.
    """
    if not isinstance(value, (set, frozenset)) or get_serializer(type(value)) not in (
        serialize_set,
        serialize_frozenset,
    ):
        return serialize(value)

    ordered = _sorted_primitives(value)
    if ordered is not None:
        return ordered

    # Nested frozensets have no total order. Reuse the encoded sort keys so
    # the outer encoder doesn't serialize each subtree a second time.
    encode = json.JSONEncoder(default=default or serialize_snapshot).encode
    return [json.loads(item) for item in sorted(map(encode, value))]


@serializer
def serialize_sequence(value: Sequence) -> list:
    """Serialize a sequence to a JSON serializable list.

    Args:
        value: The sequence to serialize.

    Returns:
        The serialized list.
    """
    return list(value)


@serializer(to=dict)
def serialize_mapping(value: Mapping) -> dict:
    """Serialize a mapping type to a dictionary.

    Args:
        value: The mapping instance to serialize.

    Returns:
        A new dictionary containing the same key-value pairs as the input mapping.
    """
    return {**value}


@serializer(to=str)
def serialize_datetime(dt: date | datetime | time | timedelta) -> str:
    """Serialize a datetime to a JSON string.

    Args:
        dt: The datetime to serialize.

    Returns:
        The serialized datetime.
    """
    return str(dt)


@serializer(to=str)
def serialize_path(path: Path) -> str:
    """Serialize a pathlib.Path to a JSON string.

    Args:
        path: The path to serialize.

    Returns:
        The serialized path.
    """
    return str(path.as_posix())


@serializer
def serialize_enum(en: Enum) -> str:
    """Serialize a enum to a JSON string.

    Args:
        en: The enum to serialize.

    Returns:
        The serialized enum.
    """
    return en.value


@serializer(to=str)
def serialize_uuid(uuid: UUID) -> str:
    """Serialize a UUID to a JSON string.

    Args:
        uuid: The UUID to serialize.

    Returns:
        The serialized UUID.
    """
    return str(uuid)


@serializer(to=float)
def serialize_decimal(value: decimal.Decimal) -> float:
    """Serialize a Decimal to a float.

    Args:
        value: The Decimal to serialize.

    Returns:
        The serialized Decimal as a float.
    """
    return float(value)


@serializer(to=str)
def serialize_color(color: Color) -> str:
    """Serialize a color.

    Args:
        color: The color to serialize.

    Returns:
        The serialized color.
    """
    return color.__format__("")


def format_dataframe_values(df: _serializer_types.DataFrame) -> list[list[Any]]:
    """Format dataframe values to a list of lists.

    Args:
        df: The dataframe to format.

    Returns:
        The dataframe as a list of lists.
    """
    # pandas is already loaded when a DataFrame exists. Its NA marker has no JSON form, so send null.
    na = sys.modules["pandas"].NA
    return [
        [
            str(d) if isinstance(d, (list, tuple)) else None if d is na else d
            for d in data
        ]
        for data in list(df.to_numpy().tolist())
    ]


def serialize_dataframe(df: _serializer_types.DataFrame) -> dict:
    """Serialize a pandas dataframe.

    Args:
        df: The dataframe to serialize.

    Returns:
        The serialized dataframe.
    """
    return {
        "columns": df.columns.tolist(),
        "data": format_dataframe_values(df),
    }


def serialize_numpy_generic(value: _serializer_types.generic) -> Any:
    """Serialize a numpy scalar as the Python value it holds.

    Values computed with pandas or numpy, such as ``df["price"].sum()``, are
    numpy scalars, which JSON cannot encode.

    Args:
        value: The numpy scalar to serialize.

    Returns:
        The equivalent Python value.
    """
    item = value.item()
    numpy = sys.modules["numpy"]
    # longdouble and clongdouble have no wider Python type, so item() returns
    # them unchanged. A longdouble narrows to a float; a complex value has no
    # JSON form, as for Python's complex.
    if isinstance(item, numpy.floating):
        return float(item)
    if isinstance(item, numpy.generic):
        return None
    return item


def serialize_numpy_array(value: _serializer_types.ndarray) -> list:
    """Serialize a numpy array as nested lists of Python values.

    Args:
        value: The numpy array to serialize.

    Returns:
        The array as nested lists.
    """
    return value.tolist()


def serialize_figure(figure: _serializer_types.Figure) -> dict:
    """Serialize a plotly figure.

    Args:
        figure: The figure to serialize.

    Returns:
        The serialized figure.
    """
    from plotly.io import to_json

    return json.loads(str(to_json(figure)))


def serialize_template(template: _serializer_types.Template) -> dict:
    """Serialize a plotly template.

    Args:
        template: The template to serialize.

    Returns:
        The serialized template.
    """
    from plotly.io import to_json

    return {
        "data": json.loads(str(to_json(template.data))),
        "layout": json.loads(str(to_json(template.layout))),
    }


def serialize_image(image: _serializer_types.Image) -> str:
    """Serialize a Pillow image as a data URI.

    Args:
        image: The image to serialize.

    Returns:
        The serialized image.
    """
    from PIL.Image import MIME

    buff = io.BytesIO()
    image_format = getattr(image, "format", None) or "PNG"
    image.save(buff, format=image_format)
    image_bytes = buff.getvalue()
    base64_image = base64.b64encode(image_bytes).decode("utf-8")
    try:
        # Newer method to get the mime type, but does not always work.
        mime_type = image.get_format_mimetype()  # pyright: ignore [reportAttributeAccessIssue]
    except AttributeError:
        try:
            # Fallback method
            mime_type = MIME[image_format]
        except KeyError:
            # Unknown mime_type: warn and return image/png and hope the browser can sort it out.
            warnings.warn(  # noqa: B028
                f"Unknown mime type for {image} {image_format}. Defaulting to image/png"
            )
            mime_type = "image/png"

    return f"data:{mime_type};base64,{base64_image}"


def serialize_sqlmodel(m: _serializer_types.SQLModel) -> dict[str, Any]:
    """Serialize a SQLModel instance, including its loaded relationships.

    Args:
        m: The SQLModel instance to serialize.

    Returns:
        The model fields and available relationships.
    """
    from sqlalchemy.orm.exc import DetachedInstanceError

    fields = m.model_dump()
    relationships = {}
    for name in m.__sqlmodel_relationships__:
        with suppress(DetachedInstanceError):
            relationships[name] = getattr(m, name)
    return {**fields, **relationships}


class _SQLAlchemyLayout(NamedTuple):
    """The attribute names of a SQLAlchemy model class."""

    fields: tuple[str, ...]
    columns: tuple[str, ...]
    synonyms: tuple[tuple[str, str, bool | None], ...]
    relationships: tuple[tuple[str, bool], ...]
    primary_key: tuple[str, ...]


_SQLALCHEMY_LAYOUTS: weakref.WeakKeyDictionary[type, _SQLAlchemyLayout] = (
    weakref.WeakKeyDictionary()
)
_WARNED_EXPIRED_SQLALCHEMY_MODELS: weakref.WeakSet[type] = weakref.WeakSet()


@functools.cache
def _in_dev_mode() -> bool:
    """Return whether development warnings are enabled.

    Returns:
        Whether Reflex is in development mode.
    """
    return environment.REFLEX_ENV_MODE.get() == constants.Env.DEV


_on_env_var_set(environment.REFLEX_ENV_MODE.name, _in_dev_mode.cache_clear)


def _get_sqlalchemy_layout(cls: type) -> _SQLAlchemyLayout:
    """Get the attribute layout of a mapped class, cached while the class exists.

    Write-only and dynamic relationships never hold loaded values, so they and
    their synonyms are not part of the layout.

    Args:
        cls: The mapped class.

    Returns:
        The unmapped dataclass fields, the other mapped columns, the synonyms
        with their target attribute and the target's ``uselist`` flag (None for
        a column), the relationships with their ``uselist`` flags and the
        primary-key attributes.
    """
    if (layout := _SQLALCHEMY_LAYOUTS.get(cls)) is not None:
        return layout
    import sqlalchemy

    mapper = sqlalchemy.inspect(cls)
    manager = mapper.class_manager
    relationships = mapper.relationships
    synonyms = mapper.synonyms
    loadable = {
        key: prop.uselist
        for key, prop in relationships.items()
        if prop.lazy not in ("write_only", "dynamic")
    }
    layout = _SQLALCHEMY_LAYOUTS[cls] = _SQLAlchemyLayout(
        fields=tuple(
            field.name for field in dataclasses.fields(cls) if field.name not in manager
        )
        if dataclasses.is_dataclass(cls)
        else (),
        columns=tuple(
            key for key in manager if key not in relationships and key not in synonyms
        ),
        synonyms=tuple(
            (key, prop.name, loadable.get(prop.name))
            for key, prop in synonyms.items()
            if prop.name not in relationships or prop.name in loadable
        ),
        relationships=tuple((key, loadable[key]) for key in manager if key in loadable),
        primary_key=tuple(
            mapper.get_property_by_column(column).key for column in mapper.primary_key
        ),
    )
    return layout


def _serialize_sqlalchemy_model(
    m: _serializer_types.DeclarativeBase,
    seen: set[int],
) -> dict[str, Any]:
    """Serialize a SQLAlchemy model while avoiding relationship cycles.

    An attribute is unloaded when it is in neither ``state.dict`` nor
    ``state.committed_state``. Only an instance with an identity key can
    lazy-load, so its unloaded attributes are omitted. A transient or pending
    instance sends every attribute, with unassigned relationships as None or an
    empty collection.

    Args:
        m: The SQLAlchemy model instance.
        seen: Object identities on the current serialization path.

    Returns:
        The loaded model fields and relationships.
    """
    from sqlalchemy.orm.attributes import instance_state

    state = instance_state(m)
    layout = _get_sqlalchemy_layout(type(m))
    values = state.dict
    committed = state.committed_state
    has_identity_key = state.key is not None

    if (
        (expired_attributes := state.expired_attributes)
        and has_identity_key
        and layout.columns
        and type(m) not in _WARNED_EXPIRED_SQLALCHEMY_MODELS
        and _in_dev_mode()
        and all(key in expired_attributes for key in layout.columns)
    ):
        logger.warning(
            "SQLAlchemy model %s has all mapped columns expired and will serialize "
            "without them. Set expire_on_commit=False or reload the model in an open "
            "session before serializing it.",
            type(m).__name__,
        )
        _WARNED_EXPIRED_SQLALCHEMY_MODELS.add(type(m))

    seen.add(id(m))

    try:
        result = {name: values[name] for name in layout.fields if name in values}

        for key in layout.columns:
            if key in values:
                result[key] = values[key]
            elif not has_identity_key or key in committed:
                result[key] = getattr(m, key)

        for key, source, uselist in layout.synonyms:
            if source in values or not has_identity_key or source in committed:
                value = getattr(m, key)
                result[key] = (
                    value
                    if uselist is None
                    else _serialize_sqlalchemy_relationship(value, uselist, seen)
                )

        for key, uselist in layout.relationships:
            if key in values or not has_identity_key or key in committed:
                result[key] = _serialize_sqlalchemy_relationship(
                    getattr(m, key), uselist, seen
                )

        return result
    finally:
        seen.remove(id(m))


def _serialize_sqlalchemy_relationship(
    value: Any,
    uselist: bool,
    seen: set[int],
) -> Any:
    """Serialize the loaded value of a SQLAlchemy relationship.

    Args:
        value: The related instance, collection or None.
        uselist: Whether the relationship holds a collection.
        seen: Object identities on the current serialization path.

    Returns:
        The serialized related instance or collection.
    """
    if value is None:
        return None
    if not uselist:
        return _serialize_sqlalchemy_related(value, seen)
    if isinstance(value, Mapping):
        return {
            key: _serialize_sqlalchemy_related(item, seen)
            for key, item in value.items()
        }
    return [_serialize_sqlalchemy_related(item, seen) for item in value]


def _serialize_sqlalchemy_related(
    item: Any,
    seen: set[int],
) -> Any:
    """Serialize a related SQLAlchemy model while avoiding relationship cycles.

    Args:
        item: The related SQLAlchemy model instance.
        seen: Object identities currently being serialized.

    Returns:
        The serialized model, a primary-key reference for an already-seen
        model, or None when a complete primary-key reference is unavailable.
    """
    if id(item) in seen:
        from sqlalchemy.orm.attributes import instance_state

        values = instance_state(item).dict
        pk_data = {
            key: values.get(key)
            for key in _get_sqlalchemy_layout(type(item)).primary_key
        }
        return None if None in pk_data.values() else pk_data

    item_serializer = get_serializer(type(item))
    if item_serializer is not None and item_serializer is not serialize_sqlalchemy_base:
        return item_serializer(item)

    return _serialize_sqlalchemy_model(item, seen)


def serialize_sqlalchemy_base(
    m: _serializer_types.DeclarativeBase,
) -> dict[str, Any]:
    """Serialize loaded SQLAlchemy attributes without following relationship cycles.

    Args:
        m: The DeclarativeBase instance.

    Returns:
        The loaded model fields and relationships.
    """
    return _serialize_sqlalchemy_model(m, set())


def _prepare_serializers_for_fork() -> None:
    """Finish Plotly JSON initialization before forking a process using it."""
    for name in ("Figure", "Template"):
        for module_name in _OPTIONAL_SERIALIZER_MODULES[name]:
            module = sys.modules.get(module_name)
            if module is not None and isinstance(vars(module).get(name), type):
                # JSON engines can defer imports until their first invocation.
                # Finish those imports too, without holding a serializer lock.
                with suppress(ImportError):
                    from plotly.io import to_json

                    to_json({"data": []}, validate=False)

                return


_INITIAL_SERIALIZER_TYPES = tuple(SERIALIZERS)
_DEFAULT_SERIALIZER_ORDER = {
    id(type_): index for index, type_ in enumerate(_INITIAL_SERIALIZER_TYPES)
}
_OPTIONAL_SERIALIZERS = {
    "DataFrame": serialize_dataframe,
    "generic": serialize_numpy_generic,
    "ndarray": serialize_numpy_array,
    "Figure": serialize_figure,
    "Template": serialize_template,
    "Image": serialize_image,
    "DeclarativeBase": serialize_sqlalchemy_base,
    "SQLModel": serialize_sqlmodel,
}
_OPTIONAL_SERIALIZER_TYPES = {
    "DataFrame": dict,
    "generic": object,
    "ndarray": list,
    "Figure": dict,
    "Template": dict,
    "Image": str,
    "SQLModel": dict[str, Any],
    "DeclarativeBase": dict,
}
_OPTIONAL_SERIALIZER_MODULES = {
    "DataFrame": ("pandas", "pandas.core.frame"),
    "generic": ("numpy",),
    "ndarray": ("numpy",),
    "Figure": ("plotly.graph_objs._figure",),
    "Template": ("plotly.graph_objs.layout._template",),
    "Image": ("PIL.Image",),
    "SQLModel": ("sqlmodel.main",),
    "DeclarativeBase": ("sqlalchemy.orm", "sqlalchemy.orm.decl_api"),
}
_OPTIONAL_SERIALIZER_ORDER = {
    name: len(_INITIAL_SERIALIZER_TYPES) + index
    for index, name in enumerate(_OPTIONAL_SERIALIZERS)
}
