"""Environment variable management."""

from __future__ import annotations

import dataclasses
import enum
import importlib
import logging
import os
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Generic,
    Literal,
    TypeVar,
    get_args,
    get_origin,
    get_type_hints,
)

from typing_extensions import TypeForm

from reflex_base import constants
from reflex_base.constants.base import LogLevel
from reflex_base.plugins import Plugin
from reflex_base.utils.exceptions import EnvironmentVarValueError
from reflex_base.utils.types import GenericType, is_union, value_inside_optional

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

logger = logging.getLogger(__name__)


def get_default_value_for_field(field: dataclasses.Field) -> Any:
    """Get the default value for a field.

    Args:
        field: The field.

    Returns:
        The default value.

    Raises:
        ValueError: If no default value is found.
    """
    if field.default != dataclasses.MISSING:
        return field.default
    if field.default_factory != dataclasses.MISSING:
        return field.default_factory()
    msg = f"Missing value for environment variable {field.name} and no default value found"
    raise ValueError(msg)


# TODO: Change all interpret_.* signatures to value: str, field: dataclasses.Field once we migrate rx.Config to dataclasses
def interpret_boolean_env(value: str, field_name: str) -> bool:
    """Interpret a boolean environment variable value.

    Args:
        value: The environment variable value.
        field_name: The field name.

    Returns:
        The interpreted value.

    Raises:
        EnvironmentVarValueError: If the value is invalid.
    """
    true_values = ["true", "1", "yes", "y"]
    false_values = ["false", "0", "no", "n"]

    if value.lower() in true_values:
        return True
    if value.lower() in false_values:
        return False
    msg = f"Invalid boolean value: {value!r} for {field_name}"
    raise EnvironmentVarValueError(msg)


def interpret_int_env(value: str, field_name: str) -> int:
    """Interpret an integer environment variable value.

    Args:
        value: The environment variable value.
        field_name: The field name.

    Returns:
        The interpreted value.

    Raises:
        EnvironmentVarValueError: If the value is invalid.
    """
    try:
        return int(value)
    except ValueError as ve:
        msg = f"Invalid integer value: {value!r} for {field_name}"
        raise EnvironmentVarValueError(msg) from ve


def interpret_float_env(value: str, field_name: str) -> float:
    """Interpret a float environment variable value.

    Args:
        value: The environment variable value.
        field_name: The field name.

    Returns:
        The interpreted value.

    Raises:
        EnvironmentVarValueError: If the value is invalid.
    """
    try:
        return float(value)
    except ValueError as ve:
        msg = f"Invalid float value: {value!r} for {field_name}"
        raise EnvironmentVarValueError(msg) from ve


_TIMEDELTA_UNITS: dict[str, str] = {
    "us": "microseconds",
    "ms": "milliseconds",
    "s": "seconds",
    "m": "minutes",
    "h": "hours",
    "d": "days",
}

_TIMEDELTA_PATTERN = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*([a-z]*)")


def interpret_timedelta_env(value: str, field_name: str) -> timedelta:
    """Interpret a duration environment variable value.

    A bare number is read as seconds. A unit suffix overrides that: ``us``,
    ``ms``, ``s``, ``m``, ``h`` and ``d`` are understood, making ``30``, ``30s``,
    ``500ms`` and ``5m`` all valid.

    Args:
        value: The environment variable value.
        field_name: The field name.

    Returns:
        The interpreted value.

    Raises:
        EnvironmentVarValueError: If the value is invalid.
    """
    match = _TIMEDELTA_PATTERN.fullmatch(value.strip().lower())
    keyword = _TIMEDELTA_UNITS.get(match.group(2) or "s") if match else None
    if match is None or keyword is None:
        units = ", ".join(_TIMEDELTA_UNITS)
        msg = (
            f"Invalid duration value: {value!r} for {field_name}. Expected a "
            f"number of seconds, optionally suffixed with one of {units}."
        )
        raise EnvironmentVarValueError(msg)
    amount = match.group(1)
    try:
        # Only a written fraction goes through float: an integer of microseconds
        # is exact at any size, where float silently rounds the large ones.
        return timedelta(**{keyword: float(amount) if "." in amount else int(amount)})
    except (OverflowError, ValueError) as e:
        # A value can be well-formed and still be more than a timedelta holds.
        # OverflowError is not a ValueError, so letting it out would escape the
        # union fallback in `interpret_env_var_value` as well as this contract.
        msg = f"Invalid duration value: {value!r} for {field_name} is out of range."
        raise EnvironmentVarValueError(msg) from e


def interpret_existing_path_env(value: str, field_name: str) -> ExistingPath:
    """Interpret a path environment variable value as an existing path.

    Args:
        value: The environment variable value.
        field_name: The field name.

    Returns:
        The interpreted value.

    Raises:
        EnvironmentVarValueError: If the path does not exist.
    """
    path = Path(value)
    if not path.exists():
        msg = f"Path does not exist: {path!r} for {field_name}"
        raise EnvironmentVarValueError(msg)
    return path


def interpret_path_env(value: str, field_name: str) -> Path:
    """Interpret a path environment variable value.

    Args:
        value: The environment variable value.
        field_name: The field name.

    Returns:
        The interpreted value.
    """
    return Path(value)


@dataclasses.dataclass
class _InvalidPlugin(Plugin):
    """Placeholder for a plugin spec that could not be resolved or instantiated.

    Returned by the plugin env-var interpreters instead of raising, so a single
    bad entry does not abort interpretation of an entire plugin list. ``Config``
    inspects the resulting list and either raises ``ConfigError`` (for
    ``Config.plugins`` / ``REFLEX_PLUGINS``) or warns and drops the entry (for
    ``REFLEX_EXTRA_PLUGINS`` and ``disable_plugins``).
    """

    spec: str
    error: str

    def describe(self) -> str:
        """Describe the failed plugin spec for warning/error messages.

        Returns:
            A string combining the import path and the recorded error.
        """
        return f"{self.spec!r} ({self.error})"


def interpret_plugin_class_env(value: str, field_name: str) -> type[Plugin]:
    """Interpret an environment variable value as a Plugin subclass.

    Resolves a fully qualified import path to the Plugin subclass it refers to.

    Args:
        value: The environment variable value (e.g. "reflex.plugins.sitemap.SitemapPlugin").
        field_name: The field name.

    Returns:
        The Plugin subclass.

    Raises:
        EnvironmentVarValueError: If the value is invalid.
    """
    if "." not in value:
        msg = f"Invalid plugin value: {value!r} for {field_name}. Plugin name must be in the format 'package.module.PluginName'."
        raise EnvironmentVarValueError(msg)

    import_path, plugin_name = value.rsplit(".", 1)

    try:
        module = importlib.import_module(import_path)
    except ImportError as e:
        msg = f"Failed to import module {import_path!r} for {field_name}: {e}"
        raise EnvironmentVarValueError(msg) from e

    try:
        plugin_class = getattr(module, plugin_name)
    except Exception as e:
        msg = f"Failed to get plugin class {plugin_name!r} from module {import_path!r} for {field_name}: {e}"
        raise EnvironmentVarValueError(msg) from e

    if not isinstance(plugin_class, type) or not issubclass(plugin_class, Plugin):
        msg = f"Invalid plugin class: {plugin_name!r} for {field_name}. Must be a subclass of Plugin."
        raise EnvironmentVarValueError(msg)

    return plugin_class


def interpret_plugin_env(value: str, field_name: str) -> Plugin:
    """Interpret a plugin environment variable value.

    Resolves a fully qualified import path and returns an instance of the Plugin.
    On failure (bad import path or instantiation error) an ``_InvalidPlugin``
    recording the error is returned instead of raising, so callers can decide
    whether a bad entry is fatal.

    Args:
        value: The environment variable value (e.g. "reflex.plugins.sitemap.SitemapPlugin").
        field_name: The field name.

    Returns:
        An instance of the Plugin subclass, or an ``_InvalidPlugin`` on failure.
    """
    try:
        plugin_class = interpret_plugin_class_env(value, field_name)
    except EnvironmentVarValueError as e:
        return _InvalidPlugin(spec=value, error=str(e))

    try:
        return plugin_class()
    except Exception as e:
        return _InvalidPlugin(
            spec=value,
            error=f"failed to instantiate plugin {plugin_class.__name__!r}: {e}",
        )


_EnumT = TypeVar("_EnumT", bound=enum.Enum)


def interpret_enum_env(value: str, field_type: type[_EnumT], field_name: str) -> _EnumT:
    """Interpret an enum environment variable value.

    A member's value matches first, then a value that is not a string in the
    form ``EnvVar.set`` writes it, such as ``1`` for an ``IntEnum`` member.
    Failing those, a member's name matches, exactly or else ignoring case if
    that names only one member.

    Args:
        value: The environment variable value.
        field_type: The enum type.
        field_name: The field name.

    Returns:
        The matching member.

    Raises:
        EnvironmentVarValueError: If the value is invalid or matches the names
            of several members ignoring case.
    """
    try:
        return field_type(value)
    except ValueError as ve:
        value_error = ve
    members = field_type.__members__
    for member in members.values():
        if _serialize_env_value(member.value) == value:
            return member
    if (member := members.get(value)) is not None:
        return member
    folded = value.casefold()
    names = [name for name in members if name.casefold() == folded]
    matches = [members[name] for name in names]
    # Aliases of one member are no ambiguity. Compared by identity, since the
    # members of an enum with an unhashable mixin type cannot go in a set.
    if matches and all(match is matches[0] for match in matches):
        return matches[0]
    if matches:
        msg = f"Ambiguous enum value: {value!r} for {field_name} matches {', '.join(names)} ignoring case"
    else:
        msg = f"Invalid enum value: {value!r} for {field_name}"
    raise EnvironmentVarValueError(msg) from value_error


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class SequenceOptions:
    """Options for interpreting Sequence environment variables."""

    delimiter: str = ":"
    strip: bool = False


DEFAULT_SEQUENCE_OPTIONS = SequenceOptions()


def _get_sequence_delimiter(
    field_type: GenericType, options: SequenceOptions = DEFAULT_SEQUENCE_OPTIONS
) -> str:
    """Get the delimiter of a sequence environment variable.

    A colon is part of an absolute Windows path, so a sequence of paths without
    options of its own is separated by ``os.pathsep``, like ``REFLEX_ENV_FILE``.

    Args:
        field_type: The sequence type.
        options: The options of the sequence.

    Returns:
        The delimiter.
    """
    if options is DEFAULT_SEQUENCE_OPTIONS and get_args(field_type) == (Path,):
        return os.pathsep
    return options.delimiter


def _get_sequence_options(annotated_metadata: Sequence[Any]) -> SequenceOptions:
    """Get the sequence options from the metadata of an Annotated type.

    Args:
        annotated_metadata: The metadata of the Annotated type.

    Returns:
        The first SequenceOptions in the metadata, otherwise the default options.
    """
    for arg in annotated_metadata:
        if isinstance(arg, SequenceOptions):
            return arg
    return DEFAULT_SEQUENCE_OPTIONS


# A colon, unless it follows the drive letter that starts a path and precedes a slash.
_COLON_OUTSIDE_DRIVE = re.compile(r"(?<!^[A-Za-z])(?<!:[A-Za-z]):|:(?![\\/])")


def _split_sequence(
    value: str, field_type: GenericType, options: SequenceOptions
) -> list[str]:
    """Split the value of a sequence environment variable into its items.

    Path lists were separated by a colon on every platform before they followed
    ``os.pathsep``. Where the two differ, a value without ``os.pathsep`` is
    still split on the colons that are not part of a drive, so ``data:lib``
    keeps working on Windows.

    Args:
        value: The environment variable value.
        field_type: The sequence type.
        options: The options of the sequence.

    Returns:
        The items of the sequence.
    """
    delimiter = _get_sequence_delimiter(field_type, options)
    if delimiter != options.delimiter and delimiter not in value:
        return _COLON_OUTSIDE_DRIVE.split(value)
    return value.split(delimiter)


def interpret_env_var_value(
    value: str, field_type: GenericType, field_name: str
) -> Any:
    """Interpret an environment variable value based on the field type.

    Args:
        value: The environment variable value.
        field_type: The field type.
        field_name: The field name.

    Returns:
        The interpreted value.

    Raises:
        ValueError: If the value is invalid.
        EnvironmentVarValueError: If the value is invalid for the specific type.
    """
    field_type = value_inside_optional(field_type)

    # Unwrap Annotated to get the base type for env var interpretation.
    # Preserve SequenceOptions and PathExistsFlag markers.
    annotated_metadata: tuple[Any, ...] = ()
    if get_origin(field_type) is Annotated:
        annotated_args = get_args(field_type)
        annotated_metadata = annotated_args[1:]
        field_type = annotated_args[0]

    if is_union(field_type):
        errors = []
        for arg in (union_types := get_args(field_type)):
            try:
                return interpret_env_var_value(value, arg, field_name)
            except (ValueError, EnvironmentVarValueError) as e:
                errors.append(e)
        msg = f"Could not interpret {value!r} for {field_name} as any of {union_types}: {errors}"
        raise EnvironmentVarValueError(msg)

    value = value.strip()

    if field_type is bool:
        return interpret_boolean_env(value, field_name)
    if field_type is str:
        return value
    if field_type is LogLevel:
        loglevel = LogLevel.from_string(value)
        if loglevel is None:
            msg = f"Invalid log level value: {value} for {field_name}"
            raise EnvironmentVarValueError(msg)
        return loglevel
    if field_type is int:
        return interpret_int_env(value, field_name)
    if field_type is float:
        return interpret_float_env(value, field_name)
    if field_type is timedelta:
        return interpret_timedelta_env(value, field_name)
    if field_type is Path:
        if PathExistsFlag in annotated_metadata:
            return interpret_existing_path_env(value, field_name)
        return interpret_path_env(value, field_name)
    if field_type is ExistingPath:
        return interpret_existing_path_env(value, field_name)
    if field_type is Plugin:
        return interpret_plugin_env(value, field_name)
    if get_origin(field_type) is type:
        type_args = get_args(field_type)
        if (
            type_args
            and isinstance(type_args[0], type)
            and issubclass(type_args[0], Plugin)
        ):
            try:
                return interpret_plugin_class_env(value, field_name)
            except EnvironmentVarValueError as e:
                return _InvalidPlugin(spec=value, error=str(e))
    if get_origin(field_type) is Literal:
        literal_values = get_args(field_type)
        for literal_value in literal_values:
            if isinstance(literal_value, str) and literal_value == value:
                return literal_value
            if isinstance(literal_value, bool):
                try:
                    interpreted_bool = interpret_boolean_env(value, field_name)
                    if interpreted_bool == literal_value:
                        return interpreted_bool
                except EnvironmentVarValueError:
                    continue
            if isinstance(literal_value, int):
                try:
                    interpreted_int = interpret_int_env(value, field_name)
                    if interpreted_int == literal_value:
                        return interpreted_int
                except EnvironmentVarValueError:
                    continue
        msg = f"Invalid literal value: {value!r} for {field_name}, expected one of {literal_values}"
        raise EnvironmentVarValueError(msg)
    if get_origin(field_type) in (list, Sequence):
        sequence_options = _get_sequence_options(annotated_metadata)
        items = _split_sequence(value, field_type, sequence_options)
        if sequence_options.strip:
            items = [item.strip() for item in items]
        return [
            interpret_env_var_value(
                v,
                get_args(field_type)[0],
                f"{field_name}[{i}]",
            )
            for i, v in enumerate(items)
        ]
    if isinstance(field_type, type) and issubclass(field_type, enum.Enum):
        return interpret_enum_env(value, field_type, field_name)

    msg = f"Invalid type for environment variable {field_name}: {field_type}. This is probably an issue in Reflex."
    raise ValueError(msg)


T = TypeVar("T")

# Callbacks run after ``EnvVar.set`` changes the variable of the same name, or
# after env files are loaded, so values cached off the hot path stay in sync
# with in-process changes.
_SET_CALLBACKS: dict[str, list[Callable[[], object]]] = {}


def _on_env_var_set(name: str, callback: Callable[[], object]) -> None:
    """Run a callback whenever ``EnvVar.set`` or an env file changes the variable.

    Args:
        name: The environment variable name.
        callback: The function to call after the variable changes.
    """
    _SET_CALLBACKS.setdefault(name, []).append(callback)


def _serialize_env_value(value: Any) -> str:
    """Render a value in the form :func:`interpret_env_var_value` reads back.

    Serialize enum members by value. For durations, ``str(timedelta)`` is ``0:01:30``, and past a day or
    below zero it is ``1 day, 0:00:30`` / ``-1 day, 23:58:30``, none of which the
    interpreter accepts.

    Args:
        value: The value to render.

    Returns:
        The rendered value.
    """
    if isinstance(value, enum.Enum):
        value = value.value
    if isinstance(value, timedelta):
        # Not `total_seconds()`: it is a float, which drops microseconds on large
        # durations and renders small ones in scientific notation.
        seconds, fraction = divmod(value, timedelta(seconds=1))
        if not fraction:
            return f"{seconds}s"
        return f"{value // timedelta(microseconds=1)}us"
    return str(value)


def _serialize_env_item(
    value: Any, field_name: str, options: SequenceOptions | None = None
) -> str:
    """Prefer the serialized value and fall back to an unambiguous enum name.

    Args:
        value: A scalar setting or one item of a sequence.
        field_name: The environment variable being written.
        options: Delimiter and whitespace rules for a sequence item.

    Returns:
        Text that the enum parser resolves to the original member.

    Raises:
        EnvironmentVarValueError: If neither representation preserves the member.
    """
    raw = _serialize_env_value(value)
    if not isinstance(value, enum.Enum):
        return raw
    for candidate in (raw, value.name):
        if not candidate or not candidate.strip():
            continue
        if options and (
            options.delimiter in candidate
            or (options.strip and candidate != candidate.strip())
        ):
            continue
        if interpret_enum_env(candidate, type(value), field_name) is value:
            return candidate
    msg = f"Cannot serialize {type(value).__name__}.{value.name} for {field_name} without changing its value"
    raise EnvironmentVarValueError(msg)


def _serialize_env_var_value(
    value: Any, field_type: GenericType, field_name: str
) -> str:
    """Render a value of the given type in the form :func:`interpret_env_var_value` reads back.

    Args:
        value: The value to render.
        field_type: The type the value is read back as.
        field_name: The environment variable being written.

    Returns:
        The rendered value.
    """
    if not isinstance(value, list):
        return _serialize_env_item(value, field_name)
    field_type = value_inside_optional(field_type)
    annotated_metadata: tuple[Any, ...] = ()
    if get_origin(field_type) is Annotated:
        annotated_args = get_args(field_type)
        annotated_metadata = annotated_args[1:]
        field_type = annotated_args[0]
    options = _get_sequence_options(annotated_metadata)
    return _get_sequence_delimiter(field_type, options).join(
        _serialize_env_item(v, field_name, options) for v in value
    )


def _get_env_var_group_type(
    field_type: GenericType,
) -> type[DataclassInstance] | None:
    """Get the dataclass a grouped environment variable reads each key into.

    Args:
        field_type: The type of the environment variable.

    Returns:
        ``D`` for ``dict[str, D]`` or ``Mapping[str, D]`` (optionally ``| None``)
        where ``D`` is a dataclass, otherwise None.
    """
    # Most variables are a class, which a grouped type never is: plain reads stay cheap.
    if isinstance(field_type, type):
        return None
    field_type = value_inside_optional(field_type)
    if get_origin(field_type) not in (dict, Mapping):
        return None
    match get_args(field_type):
        case (key_type, group_type) if (
            key_type is str
            and isinstance(group_type, type)
            and dataclasses.is_dataclass(group_type)
        ):
            return group_type
    return None


def _is_required_field(field: dataclasses.Field) -> bool:
    """Check whether ``__init__`` requires a value for a dataclass field.

    Args:
        field: The field.

    Returns:
        True if the field has neither a default nor a default factory.
    """
    return (
        field.default is dataclasses.MISSING
        and field.default_factory is dataclasses.MISSING
    )


@lru_cache
def _get_env_var_group_fields(
    group_type: type[DataclassInstance],
) -> dict[str, tuple[dataclasses.Field, GenericType]]:
    """Get the fields of a group dataclass by the name they take in a variable.

    Types are resolved with their ``Annotated`` metadata, so a field's
    ``SequenceOptions`` survive ``from __future__ import annotations``.

    Args:
        group_type: The dataclass.

    Returns:
        The fields ``__init__`` takes, with their resolved types, by upper case name.
    """
    type_hints = get_type_hints(group_type, include_extras=True)
    return {
        field.name.upper(): (field, type_hints[field.name])
        for field in dataclasses.fields(group_type)
        if field.init
    }


def _interpret_env_var_groups(name: str, group_type: type[DataclassInstance]) -> Any:
    """Read the variables ``<name>__<KEY>__<FIELD>`` into one dataclass per key.

    Each value is interpreted as the type of the field whose upper case name is
    FIELD. Blank values count as unset.

    Args:
        name: The name of the grouped environment variable.
        group_type: The dataclass each key's fields are passed to.

    Returns:
        The dataclass instances by lower case key, or None if no variable is set.

    Raises:
        EnvironmentVarValueError: If a variable name is malformed or not upper
            case, names an unknown field, a value is invalid, or a key lacks a
            required field.
    """
    prefix = f"{name}__"
    fields = _get_env_var_group_fields(group_type)
    group_values: dict[str, dict[str, Any]] = {}
    # Sorted, so the first error reported does not depend on the environment's order.
    for env_name, value in sorted(
        (env_name, value)
        for env_name, value in os.environ.items()
        if env_name.startswith(prefix) and value.strip()
    ):
        rest = env_name.removeprefix(prefix)
        key, _, env_field = rest.partition("__")
        if not key or not env_field:
            msg = f"Invalid environment variable name {env_name!r}: expected {prefix}<KEY>__<FIELD>."
            raise EnvironmentVarValueError(msg)
        if rest != rest.upper():
            msg = f"Invalid environment variable name {env_name!r}: the key and field must be upper case."
            raise EnvironmentVarValueError(msg)
        if (field_info := fields.get(env_field)) is None:
            msg = f"Invalid environment variable name {env_name!r}: {env_field} is not a field of {group_type.__name__}, expected one of {', '.join(fields)}."
            raise EnvironmentVarValueError(msg)
        field, field_type = field_info
        group_values.setdefault(key, {})[field.name] = interpret_env_var_value(
            value, field_type, env_name
        )
    if not group_values:
        return None
    groups = {}
    for key, values in group_values.items():
        for env_field, (field, _) in fields.items():
            if field.name not in values and _is_required_field(field):
                msg = f"Missing environment variable {prefix}{key}__{env_field} for the required field {field.name!r} of {group_type.__name__}."
                raise EnvironmentVarValueError(msg)
        groups[key.lower()] = group_type(**values)
    return groups


def _serialize_env_var_groups(
    name: str, groups: Mapping[str, Any], group_type: type[DataclassInstance]
) -> dict[str, str]:
    """Render dataclasses by key as the variables ``<name>__<KEY>__<FIELD>``.

    A field whose value is None is left out, so it reads back as its default.

    Args:
        name: The name of the grouped environment variable.
        groups: The dataclass instances by lower case key.
        group_type: The dataclass of the instances.

    Returns:
        The rendered values by variable name.

    Raises:
        ValueError: If a key would not read back as itself, or a required field
            is None, which no variable can hold.
    """
    fields = _get_env_var_group_fields(group_type)
    rendered = {}
    for key, group in groups.items():
        env_key = key.upper()
        # The key of a variable ends at its first "__", so a "_" may not end it.
        if not key or "__" in key or key.endswith("_") or env_key.lower() != key:
            msg = f"Invalid key {key!r} for {name}: keys must be non-empty and lower case, and must neither contain '__' nor end with '_'."
            raise ValueError(msg)
        for env_field, (field, field_type) in fields.items():
            env_name = f"{name}__{env_key}__{env_field}"
            value = getattr(group, field.name)
            if value is not None:
                rendered[env_name] = _serialize_env_var_value(
                    value, field_type, env_name
                )
            elif _is_required_field(field):
                msg = f"Invalid value for {env_name}: the required field {field.name!r} of {group_type.__name__} is None, which no environment variable can hold."
                raise ValueError(msg)
    return rendered


class EnvVar(Generic[T]):
    """Environment variable.

    An environment variable of type ``dict[str, D]`` or ``Mapping[str, D]``,
    where ``D`` is a dataclass, is grouped: it reads every variable
    ``<NAME>__<KEY>__<FIELD>`` into a ``D`` per key, with each value interpreted
    as the type of the field whose upper case name is FIELD. Keys are returned
    in lower case, so ``NAME__MY_APP__TOKEN=abc`` reads as ``{"my_app": D(token="abc")}``.
    """

    name: str
    default: Any
    type_: TypeForm[T]

    def __init__(self, name: str, default: Any, type_: TypeForm[T]) -> None:
        """Initialize the environment variable.

        Args:
            name: The environment variable name.
            default: The default value.
            type_: The type of the value.
        """
        self.name = name
        self.default = default
        self.type_ = type_

    def interpret(self, value: str) -> T:
        """Interpret the environment variable value.

        Args:
            value: The environment variable value.

        Returns:
            The interpreted value.
        """
        return interpret_env_var_value(value, self.type_, self.name)

    def getenv(self) -> T | None:
        """Get the interpreted environment variable value.

        Returns:
            The environment variable value.
        """
        if (group_type := _get_env_var_group_type(self.type_)) is not None:
            return _interpret_env_var_groups(self.name, group_type)
        env_value = os.getenv(self.name, None)
        if env_value and env_value.strip():
            return self.interpret(env_value)
        return None

    def is_set(self) -> bool:
        """Check if the environment variable is set.

        A grouped variable is set when any of its variables is.

        Returns:
            True if the environment variable is set.
        """
        if _get_env_var_group_type(self.type_) is not None:
            prefix = f"{self.name}__"
            return any(
                env_name.startswith(prefix) and value.strip()
                for env_name, value in os.environ.items()
            )
        return bool(os.getenv(self.name, "").strip())

    def get(self) -> T:
        """Get the interpreted environment variable value or the default value if not set.

        Returns:
            The interpreted value.
        """
        env_value = self.getenv()
        if env_value is not None:
            return env_value
        return self.default

    def set(self, value: T | None) -> None:
        """Set the environment variable. None unsets the variable.

        A grouped variable replaces all its variables with the fields of the
        given dataclasses, by key. Fields that are None are left unset.

        Args:
            value: The value to set.

        Raises:
            TypeError: If a grouped variable is set to something other than a mapping.
        """
        if (group_type := _get_env_var_group_type(self.type_)) is None:
            self._set_raw(
                {}
                if value is None
                else {self.name: _serialize_env_var_value(value, self.type_, self.name)}
            )
            return
        if value is not None and not isinstance(value, Mapping):
            msg = f"{self.name} must be set to a mapping of {group_type.__name__} by key, not {type(value).__name__}."
            raise TypeError(msg)
        self._set_raw(
            {}
            if value is None
            else _serialize_env_var_groups(self.name, value, group_type)
        )

    @contextmanager
    def override(self, value: T | None) -> Iterator[None]:
        """Set the environment variable for the duration of a ``with`` block.

        The value is written like ``set`` writes it, so None unsets the variable.
        On exit the variable gets back its previous raw value, or is unset again,
        even when the block raises. A grouped variable gets back all its variables.

        Args:
            value: The value to set.

        Yields:
            None.
        """
        previous = self._get_raw()
        try:
            self.set(value)
            yield
        finally:
            self._set_raw(previous)

    def _get_raw(self) -> dict[str, str]:
        """Read the raw values of the variables this environment variable reads.

        Returns:
            The raw values by name: the variable itself if it is set, or every
            variable of a grouped variable.
        """
        if _get_env_var_group_type(self.type_) is None:
            value = os.environ.get(self.name)
            return {} if value is None else {self.name: value}
        prefix = f"{self.name}__"
        return {
            env_name: env_value
            for env_name, env_value in os.environ.items()
            if env_name.startswith(prefix)
        }

    def _set_raw(self, values: Mapping[str, str]) -> None:
        """Replace the raw values this environment variable reads and run its set callbacks.

        Args:
            values: The raw values to write by name. A variable left out is unset.

        Raises:
            ValueError: If the OS refuses a name or value. The previous values are kept.
        """
        previous = self._get_raw()
        for env_name in previous:
            del os.environ[env_name]
        try:
            os.environ.update(values)
        except ValueError:
            # A "=" in a name or a NUL anywhere is refused: keep the variables as they were.
            for env_name in values:
                _ = os.environ.pop(env_name, None)
            os.environ.update(previous)
            raise
        for callback in _SET_CALLBACKS.get(self.name, ()):
            callback()


@lru_cache
def get_type_hints_environment(cls: type) -> dict[str, Any]:
    """Get the type hints for the environment variables.

    Args:
        cls: The class.

    Returns:
        The type hints.
    """
    return get_type_hints(cls)


class env_var:  # noqa: N801 # pyright: ignore [reportRedeclaration]
    """Descriptor for environment variables."""

    name: str
    default: Any
    internal: bool = False

    def __init__(self, default: Any, internal: bool = False) -> None:
        """Initialize the descriptor.

        Args:
            default: The default value.
            internal: Whether the environment variable is reflex internal.
        """
        self.default = default
        self.internal = internal

    def __set_name__(self, owner: Any, name: str):
        """Set the name of the descriptor.

        Args:
            owner: The owner class.
            name: The name of the descriptor.
        """
        self.name = name

    def __get__(
        self, instance: EnvironmentVariables, owner: type[EnvironmentVariables]
    ):
        """Get the EnvVar instance.

        Args:
            instance: The instance.
            owner: The owner class.

        Returns:
            The EnvVar instance.
        """
        type_ = get_args(get_type_hints_environment(owner)[self.name])[0]
        env_name = self.name
        if self.internal:
            env_name = f"__{env_name}"
        return EnvVar(name=env_name, default=self.default, type_=type_)


if TYPE_CHECKING:

    def env_var(default: Any, internal: bool = False) -> EnvVar:
        """Typing helper for the env_var descriptor.

        Args:
            default: The default value.
            internal: Whether the environment variable is reflex internal.

        Returns:
            The EnvVar instance.
        """
        return default


class PathExistsFlag:
    """Flag to indicate that a path must exist."""


ExistingPath = Annotated[Path, PathExistsFlag]


class PerformanceMode(enum.Enum):
    """Performance mode for the app."""

    WARN = "warn"
    RAISE = "raise"
    OFF = "off"


class EnvironmentVariables:
    """Environment variables class to instantiate environment variables."""

    # Indicate the current command that was invoked in the reflex CLI.
    REFLEX_COMPILE_CONTEXT: EnvVar[constants.CompileContext] = env_var(
        constants.CompileContext.UNDEFINED, internal=True
    )

    # Whether to use npm over bun to install and run the frontend.
    REFLEX_USE_NPM: EnvVar[bool] = env_var(False)

    # Opt in to local reuse of deterministic production frontend builds.
    # External/time-dependent build inputs require a forced fresh build.
    REFLEX_FRONTEND_BUILD_CACHE: EnvVar[bool] = env_var(False)

    # Comma-separated environment variables the frontend build cache does not
    # count as build inputs, on top of its built-in list of session variables.
    REFLEX_FRONTEND_BUILD_CACHE_IGNORE_ENV: EnvVar[str | None] = env_var(None)

    # The npm registry to use.
    NPM_CONFIG_REGISTRY: EnvVar[str | None] = env_var(None)

    # Whether to use Granian for the backend. By default, the backend uses Uvicorn if available.
    REFLEX_USE_GRANIAN: EnvVar[bool] = env_var(False)

    # Whether to use the system installed bun. If set to false, bun will be bundled with the app.
    REFLEX_USE_SYSTEM_BUN: EnvVar[bool] = env_var(False)

    # Whether to write the lockfiles of a frontend install back to the app's
    # reflex.lock/ directory. They are always read from it. Disable when the app
    # runs from a checkout that must stay unchanged, e.g. under a test harness.
    # Generated lockfiles stay in .web and can be reused across compiles.
    REFLEX_PERSIST_LOCKFILES: EnvVar[bool] = env_var(True)

    # The working directory for the frontend directory.
    REFLEX_WEB_WORKDIR: EnvVar[Path] = env_var(Path(constants.Dirs.WEB))

    # The working directory for the states directory.
    REFLEX_STATES_WORKDIR: EnvVar[Path] = env_var(Path(constants.Dirs.STATES))

    # Path to the alembic config file
    ALEMBIC_CONFIG: EnvVar[ExistingPath] = env_var(Path(constants.ALEMBIC_CONFIG))

    # Include schemas in alembic migrations.
    ALEMBIC_INCLUDE_SCHEMAS: EnvVar[bool] = env_var(False)

    # Disable SSL verification for HTTPX requests.
    SSL_NO_VERIFY: EnvVar[bool] = env_var(False)

    # The directory to store uploaded files.
    REFLEX_UPLOADED_FILES_DIR: EnvVar[Path] = env_var(
        Path(constants.Dirs.UPLOADED_FILES)
    )

    # The directory to store reflex dependencies.
    REFLEX_DIR: EnvVar[Path] = env_var(constants.Reflex.DIR)

    # Whether to print the SQL queries if the log level is INFO or lower.
    SQLALCHEMY_ECHO: EnvVar[bool] = env_var(False)

    # Whether to check db connections before using them.
    SQLALCHEMY_POOL_PRE_PING: EnvVar[bool] = env_var(True)

    # The size of the database connection pool.
    SQLALCHEMY_POOL_SIZE: EnvVar[int] = env_var(5)

    # The maximum overflow size of the database connection pool.
    SQLALCHEMY_MAX_OVERFLOW: EnvVar[int] = env_var(10)

    # Recycle connections after this many seconds.
    SQLALCHEMY_POOL_RECYCLE: EnvVar[int] = env_var(-1)

    # The timeout for acquiring a connection from the pool.
    SQLALCHEMY_POOL_TIMEOUT: EnvVar[timedelta] = env_var(timedelta(seconds=30))

    # Cap on connections in each redis client's pool. At the cap, callers wait for a free connection instead of opening a new one. Pub/sub listeners hold a connection each, so leave headroom.
    REFLEX_REDIS_MAX_CONNECTIONS: EnvVar[int] = env_var(50)

    # How long to wait for a free redis connection once REFLEX_REDIS_MAX_CONNECTIONS is reached. Left unset, it is at most half of redis_lock_expiration.
    REFLEX_REDIS_POOL_TIMEOUT: EnvVar[timedelta] = env_var(timedelta(seconds=2))

    # Whether to ignore the redis config error. Some redis servers only allow out-of-band configuration.
    REFLEX_IGNORE_REDIS_CONFIG_ERROR: EnvVar[bool] = env_var(False)

    # Whether to skip purging the web directory in dev mode.
    REFLEX_PERSIST_WEB_DIR: EnvVar[bool] = env_var(False)

    # The execution mode of the app. `reflex run` and `reflex export` set it from
    # their `--env` option, so do not set it yourself.
    REFLEX_ENV_MODE: EnvVar[constants.Env] = env_var(constants.Env.DEV)

    # App secret keys, newest first, separated by commas. `reflex run` generates
    # one when unset; set it for any other launch, so all workers share keys.
    REFLEX_SECRET_KEY: EnvVar[str | None] = env_var(None)

    # The key Reflex generated because REFLEX_SECRET_KEY is not set.
    # Workers inherit it; an environment file cannot replace it.
    REFLEX_GENERATED_SECRET_KEY: EnvVar[str | None] = env_var(None, internal=True)

    # Rollout mode for session-bound client tokens.
    REFLEX_SESSION_TOKEN_MODE: EnvVar[Literal["off", "warn", "enforce"]] = env_var(
        "enforce"
    )

    # Whether to keep React's development-build owner-stack capture in dev mode.
    # Reflex disables it by default because the per-element Error() capture
    # dominates dev-mode render CPU on large pages; enable it to restore full
    # owner stacks in React DevTools and dev warnings.
    REFLEX_REACT_OWNER_STACKS: EnvVar[bool] = env_var(False)

    # Whether to run the backend only. Exclusive with REFLEX_FRONTEND_ONLY.
    REFLEX_BACKEND_ONLY: EnvVar[bool] = env_var(False)

    # Whether to run the frontend only. Exclusive with REFLEX_BACKEND_ONLY.
    REFLEX_FRONTEND_ONLY: EnvVar[bool] = env_var(False)

    # The port to run the frontend on.
    REFLEX_FRONTEND_PORT: EnvVar[int | None] = env_var(None)

    # The port to run the backend on.
    REFLEX_BACKEND_PORT: EnvVar[int | None] = env_var(None)

    # If this env var is set to "yes", App.compile will be a no-op
    REFLEX_SKIP_COMPILE: EnvVar[bool] = env_var(False, internal=True)

    # Experimental: incremental compile cache. A fresh compile process (e.g. a
    # reflex-run hot-reload worker) reuses each page's compiled output from an
    # on-disk manifest and recompiles only the pages whose source changed.
    # See reflex/compiler/disk_cache.py and reflex/compiler/page_cache.py.
    REFLEX_COMPILE_CACHE: EnvVar[bool] = env_var(False)

    # Set only in the compile daemon's own process (and its forked children):
    # marks the process that owns .web while a daemon runs, so backend reload
    # workers of the same `reflex run` skip frontend compilation.
    REFLEX_COMPILE_DAEMON: EnvVar[bool] = env_var(False, internal=True)

    # Set by the compile daemon for its compile children: a file the child
    # appends its telemetry events to instead of sending them, which the
    # daemon sends once the child exited (a forked child must not start the
    # telemetry thread, nor touch macOS's proxy lookup after fork).
    REFLEX_TELEMETRY_SPOOL: EnvVar[Path | None] = env_var(None, internal=True)

    # Inherited by uvicorn/granian reload workers so the backend can distinguish
    # dev reload-capable worker boots from other backend starts. Never set in prod.
    REFLEX_DEV_BACKEND_RELOAD_ACTIVE: EnvVar[bool] = env_var(False, internal=True)

    # Whether to run app harness tests in headless mode.
    APP_HARNESS_HEADLESS: EnvVar[bool] = env_var(False)

    # Which app harness driver to use.
    APP_HARNESS_DRIVER: EnvVar[str] = env_var("Chrome")

    # Arguments to pass to the app harness driver.
    APP_HARNESS_DRIVER_ARGS: EnvVar[str] = env_var("")

    # Whether to check for outdated package versions.
    REFLEX_CHECK_LATEST_VERSION: EnvVar[bool] = env_var(True)

    # In which performance mode to run the app.
    REFLEX_PERF_MODE: EnvVar[PerformanceMode] = env_var(PerformanceMode.WARN)

    # The maximum size of the reflex state in kilobytes.
    REFLEX_STATE_SIZE_LIMIT: EnvVar[int] = env_var(1000)

    # Additional paths to include in the hot reload. Separated by os.pathsep; a colon also separates paths where os.pathsep is absent from the value.
    REFLEX_HOT_RELOAD_INCLUDE_PATHS: EnvVar[list[Path]] = env_var([])

    # Paths to exclude from the hot reload. Takes precedence over include paths. Separated like the include paths.
    REFLEX_HOT_RELOAD_EXCLUDE_PATHS: EnvVar[list[Path]] = env_var([])

    # Paths to override in the hot reload. Takes precedence over include and exclude paths. Separated like the include paths.
    REFLEX_HOT_RELOAD_OVERRIDE_PATHS: EnvVar[list[Path]] = env_var([])

    # Enables different behavior for when the backend would do a cold start if it was inactive.
    REFLEX_DOES_BACKEND_COLD_START: EnvVar[bool] = env_var(False)

    # The timeout for the backend to do a cold start.
    REFLEX_BACKEND_COLD_START_TIMEOUT: EnvVar[timedelta] = env_var(
        timedelta(seconds=10)
    )

    # The address to bind the HTTP client to. You can set this to "::" to enable IPv6.
    REFLEX_HTTP_CLIENT_BIND_ADDRESS: EnvVar[str | None] = env_var(None)

    # Maximum size of the message in the websocket server in bytes.
    REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE: EnvVar[int] = env_var(
        constants.POLLING_MAX_HTTP_BUFFER_SIZE
    )

    # The interval to send a ping to the websocket server.
    REFLEX_SOCKET_INTERVAL: EnvVar[timedelta] = env_var(
        timedelta(seconds=constants.Ping.INTERVAL)
    )

    # The timeout to wait for a pong from the websocket server.
    REFLEX_SOCKET_TIMEOUT: EnvVar[timedelta] = env_var(
        timedelta(seconds=constants.Ping.TIMEOUT)
    )

    # Whether to run Granian in a spawn process. This enables Reflex to pick up on environment variable changes between hot reloads.
    REFLEX_STRICT_HOT_RELOAD: EnvVar[bool] = env_var(False)

    # The multiprocessing start method for production backend workers. Unset means "fork" wherever
    # the interpreter itself defaults to a fork-based method (Linux), so workers share the app
    # preloaded by the supervisor. Set to "spawn" for apps that are not fork-safe.
    REFLEX_BACKEND_START_METHOD: EnvVar[
        Literal["fork", "spawn", "forkserver"] | None
    ] = env_var(None)

    # The path to the reflex log file. If not set, the log file will be stored in the reflex user directory.
    REFLEX_LOG_FILE: EnvVar[Path | None] = env_var(None)

    # Enable full logging of debug messages to reflex user directory.
    REFLEX_ENABLE_FULL_LOGGING: EnvVar[bool] = env_var(False)

    # Emit logs as machine-readable JSON records instead of rich console output.
    REFLEX_LOG_JSON: EnvVar[bool] = env_var(False)

    # Whether to enable hot module replacement
    VITE_HMR: EnvVar[bool] = env_var(True)

    # Whether to force a full reload on changes.
    VITE_FORCE_FULL_RELOAD: EnvVar[bool] = env_var(False)

    # Serve React's production build under the Vite dev server (experimental).
    REFLEX_DEV_PROD_REACT: EnvVar[bool] = env_var(False)

    # Pre-transform all route modules when the Vite dev server starts (experimental).
    REFLEX_VITE_WARMUP_ROUTES: EnvVar[bool] = env_var(False)

    # Whether to enable Rolldown's experimental HMR.
    VITE_EXPERIMENTAL_HMR: EnvVar[bool] = env_var(False)

    # Whether to generate sourcemaps for the frontend.
    VITE_SOURCEMAP: EnvVar[Literal[False, True, "inline", "hidden"]] = env_var(False)  # noqa: RUF038

    # Whether to minify the frontend build output. Disabled by preview mode for readable bundles.
    VITE_MINIFY: EnvVar[bool] = env_var(True)

    # Read by the generated postcss.config.js to skip autoprefixer in preview mode.
    REFLEX_NO_AUTOPREFIXER: EnvVar[bool] = env_var(False)

    # Whether to enable SSR for the frontend.
    REFLEX_SSR: EnvVar[bool] = env_var(True)

    # Whether to mount the compiled frontend app in the backend server in production.
    REFLEX_MOUNT_FRONTEND_COMPILED_APP: EnvVar[bool] = env_var(False, internal=True)

    # How long to delay writing updated states to disk. (Higher values mean less writes, but more chance of lost data.)
    REFLEX_STATE_MANAGER_DISK_DEBOUNCE: EnvVar[timedelta] = env_var(
        timedelta(seconds=2)
    )

    # Deprecated in favour of REFLEX_STATE_MANAGER_DISK_DEBOUNCE.
    REFLEX_STATE_MANAGER_DISK_DEBOUNCE_SECONDS: EnvVar[float] = env_var(2.0)

    # How long to wait between automatic reload on frontend error to avoid reload loops.
    REFLEX_AUTO_RELOAD_COOLDOWN: EnvVar[timedelta] = env_var(timedelta(seconds=10))

    # Deprecated in favour of REFLEX_AUTO_RELOAD_COOLDOWN.
    REFLEX_AUTO_RELOAD_COOLDOWN_TIME_MS: EnvVar[int] = env_var(10_000)

    # Whether to enable debug logging for the redis state manager.
    REFLEX_STATE_MANAGER_REDIS_DEBUG: EnvVar[bool] = env_var(False)

    # Whether to opportunistically hold the redis lock to allow fast in-memory access while uncontended.
    REFLEX_OPLOCK_ENABLED: EnvVar[bool] = env_var(False)

    # How long to opportunistically hold the redis lock (must be less than the token expiration).
    REFLEX_OPLOCK_HOLD_TIME: EnvVar[timedelta] = env_var(timedelta(0))

    # Deprecated in favour of REFLEX_OPLOCK_HOLD_TIME.
    REFLEX_OPLOCK_HOLD_TIME_MS: EnvVar[int] = env_var(0)

    # Extra plugins to append to the config's plugins list.
    REFLEX_EXTRA_PLUGINS: EnvVar[list[type[Plugin]]] = env_var([])

    # Referrer identifier appended (urlencoded) to the "Built with Reflex"
    # badge link as https://reflex.dev/?ref=<value>. Read at compile time.
    REFLEX_REFERRER_PARAM: EnvVar[str | None] = env_var(None)


environment = EnvironmentVariables()

# Superseded settings already warned about. A setting has no call site, so the
# per-location dedupe in `console.deprecate` would repeat the warning from every
# code path that reads it.
_WARNED_SUPERSEDED: set[str] = set()


def _duration_setting(
    setting: EnvVar[timedelta],
    superseded: EnvVar[int] | EnvVar[float],
    unit: str,
) -> timedelta:
    """Read a duration setting, honouring the unit-suffixed name it replaced.

    *superseded* carried its unit in its name and its value as a bare number, so it
    cannot become a duration in place: ``10000`` would read as seconds rather than
    the milliseconds it means. It is read in *unit* instead, and only while it is
    still set.

    Args:
        setting: The duration setting to read.
        superseded: The setting it replaced, whose value is a count of *unit*.
        unit: The suffix of the unit *superseded* counts in, as
            :func:`interpret_timedelta_env` accepts it.

    Returns:
        The configured duration.
    """
    if not superseded.is_set():
        return setting.get()

    if superseded.name not in _WARNED_SUPERSEDED:
        _WARNED_SUPERSEDED.add(superseded.name)
        from reflex_base.utils import console

        # Spell out the exact replacement: renaming the variable without adding
        # the unit would silently read its value as seconds. The number comes
        # from the parsed value rather than the raw text, because the forms a
        # bare int or float accepts are wider than the duration parser's: `.5`,
        # `1_000` and `1e3` would all suggest a value that fails to parse.
        replacement = f"{superseded.get()}{unit}"
        console.deprecate(
            feature_name=superseded.name,
            reason=f"Set {setting.name}={replacement} instead.",
            deprecation_version="0.9.12",
            removal_version="1.0",
        )
    if setting.is_set():
        return setting.get()
    return superseded.get() * timedelta(**{_TIMEDELTA_UNITS[unit]: 1})


def auto_reload_cooldown() -> timedelta:
    """How long to wait between automatic reloads on a frontend error.

    Returns:
        The configured duration.
    """
    return _duration_setting(
        environment.REFLEX_AUTO_RELOAD_COOLDOWN,
        environment.REFLEX_AUTO_RELOAD_COOLDOWN_TIME_MS,
        "ms",
    )


def oplock_hold_time() -> timedelta:
    """How long to opportunistically hold the redis lock.

    Returns:
        The configured duration.
    """
    return _duration_setting(
        environment.REFLEX_OPLOCK_HOLD_TIME,
        environment.REFLEX_OPLOCK_HOLD_TIME_MS,
        "ms",
    )


def state_manager_disk_debounce() -> timedelta:
    """How long to delay writing updated states to disk.

    Returns:
        The configured duration.
    """
    return _duration_setting(
        environment.REFLEX_STATE_MANAGER_DISK_DEBOUNCE,
        environment.REFLEX_STATE_MANAGER_DISK_DEBOUNCE_SECONDS,
        "s",
    )


try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None


def _paths_from_env_files(env_files: str) -> list[Path]:
    """Convert a string of paths separated by os.pathsep into a list of Path objects.

    Args:
        env_files: The string of paths.

    Returns:
        A list of Path objects.
    """
    # load env files in reverse order
    return list(
        reversed([
            Path(path)
            for path_element in env_files.split(os.pathsep)
            if (path := path_element.strip())
        ])
    )


def _load_dotenv_from_files(files: list[Path]):
    """Load environment variables from a list of files.

    Args:
        files: A list of Path objects representing the environment variable files.
    """
    if not files:
        return

    if load_dotenv is None:
        logger.error(
            """The `python-dotenv` package is required to load environment variables from a file. Run `pip install "python-dotenv>=1.1.0"`."""
        )
        return

    loaded = False
    for env_file in files:
        if env_file.exists():
            load_dotenv(env_file, override=True)
            loaded = True
    if loaded:
        # The files write os.environ directly, so notify every registered var.
        for callbacks in _SET_CALLBACKS.values():
            for callback in callbacks:
                callback()


def _paths_from_environment() -> list[Path]:
    """Get the paths from the REFLEX_ENV_FILE environment variable.

    Returns:
        A list of Path objects.
    """
    env_files = os.environ.get("REFLEX_ENV_FILE")
    if not env_files:
        return []

    return _paths_from_env_files(env_files)


def _load_dotenv_from_env():
    """Load environment variables from paths specified in REFLEX_ENV_FILE."""
    _load_dotenv_from_files(_paths_from_environment())


# Load the env files at import time if they are set in the ENV_FILE environment variable.
_load_dotenv_from_env()
