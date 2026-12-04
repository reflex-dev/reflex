"""Form data submitted to event handlers."""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Iterable, Iterator, Mapping
from typing import Any, Literal, TypeVar, get_origin

from typing_extensions import is_typeddict

from reflex_base.utils import types

__all__ = [
    "FORM_DATA_ENTRIES_KEY",
    "FormData",
    "form_data_as_dict",
    "transform_form_data",
]

# Wire key wrapping a form's ordered ``[name, value]`` entries; must match
# ``FORM_DATA_ENTRIES_KEY`` in ``state.js``.
FORM_DATA_ENTRIES_KEY = "__reflex_form_data__"

# Suffix of field names that submit a list, like the ``range[]`` of a slider.
_LIST_KEY_SUFFIX = "[]"

# Values of a ``bool`` field that read as False, as for boolean environment
# variables, plus the "off" opposite to a checkbox's default "on".
_FALSE_STRINGS = frozenset({"", "0", "false", "n", "no", "off"})

_K = TypeVar("_K")
_V_co = TypeVar("_V_co", covariant=True)


def _is_list_key(key: object) -> bool:
    """Check whether a form field name holds a list, as names ending in ``[]`` do.

    Args:
        key: The field name.

    Returns:
        Whether the name ends in ``[]``.
    """
    return isinstance(key, str) and key.endswith(_LIST_KEY_SUFFIX)


def _form_bool(value: Any) -> bool:
    """Read a submitted value as a bool.

    Args:
        value: The submitted value.

    Returns:
        False for None or a false-like string such as ``"false"`` or ``"off"``,
        otherwise whether the value is truthy.
    """
    if isinstance(value, str):
        return value.strip().lower() not in _FALSE_STRINGS
    return bool(value)


class FormData(Mapping[_K, _V_co]):
    """The fields of a submitted form: an immutable mapping keeping every value.

    Indexing, iteration and ``len`` see each name once with its last value, so
    FormData reads like the dict built from the same items. ``getlist`` (or its
    alias ``getAll``, as in the browser's ``FormData``) and ``multi_items``
    expose every value of fields that share a name, in submission order.
    """

    __slots__ = ("_dict", "_items")

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Record a FormData subclass for the fast check of event arguments.

        Args:
            **kwargs: Arguments for the parent class.
        """
        super().__init_subclass__(**kwargs)
        _FORM_DATA_TYPES.add(cls)

    _dict: dict[_K, _V_co]
    _items: tuple[tuple[_K, _V_co], ...]

    def __init__(
        self,
        items: Mapping[_K, _V_co] | Iterable[tuple[_K, _V_co]] = (),
    ) -> None:
        """Build a FormData.

        Args:
            items: ``(key, value)`` pairs or a mapping; another FormData keeps
                every item.
        """
        if isinstance(items, FormData):
            pairs = items._items
        elif isinstance(items, Mapping):
            pairs = tuple(items.items())
        else:
            pairs = tuple((key, value) for key, value in items)
        object.__setattr__(self, "_items", pairs)
        object.__setattr__(self, "_dict", dict(pairs))

    def __setattr__(self, name: str, value: Any) -> None:
        """Reject attribute assignment.

        Args:
            name: The attribute name.
            value: The attribute value.

        Raises:
            AttributeError: Always, since a FormData is immutable.
        """
        msg = f"{type(self).__name__} is immutable"
        raise AttributeError(msg)

    def __getitem__(self, key: _K) -> _V_co:
        """Get the last value of a key.

        Args:
            key: The key.

        Returns:
            The key's last value.
        """
        return self._dict[key]

    def __iter__(self) -> Iterator[_K]:
        """Iterate over each key once, in order of first appearance.

        Returns:
            An iterator over the keys.
        """
        return iter(self._dict)

    def __len__(self) -> int:
        """Count the distinct keys.

        Returns:
            The number of distinct keys.
        """
        return len(self._dict)

    def __contains__(self, key: object) -> bool:
        """Check whether a key is present.

        Args:
            key: The key.

        Returns:
            Whether the key has at least one value.
        """
        return key in self._dict

    def __eq__(self, other: object) -> bool:
        """Compare to another mapping.

        Args:
            other: The object to compare to.

        Returns:
            For a FormData, whether both hold the same items in the same order;
            for another mapping, whether it equals this one's last values.
        """
        if isinstance(other, FormData):
            return self._items == other._items
        return super().__eq__(other)

    __hash__ = None  # pyright: ignore[reportAssignmentType]

    def __repr__(self) -> str:
        """Represent the FormData by its items.

        Returns:
            The representation.
        """
        return f"{type(self).__name__}({list(self._items)!r})"

    def __reduce__(self) -> tuple[type[FormData[_K, _V_co]], tuple[list]]:
        """Pickle the FormData by its items.

        Returns:
            The class and the arguments that rebuild it.
        """
        return type(self), (list(self._items),)

    def getlist(self, key: _K) -> list[_V_co]:  # ty:ignore[invalid-generic-class]
        """Get every value of a key.

        Args:
            key: The key.

        Returns:
            The key's values in order, empty when the key is absent.
        """
        return [value for item_key, value in self._items if item_key == key]

    getAll = getlist  # noqa: N815

    def multi_items(self) -> list[tuple[_K, _V_co]]:  # ty:ignore[invalid-generic-class]
        """Get every ``(key, value)`` item, repeated keys included.

        Returns:
            The items in order.
        """
        return list(self._items)


# FormData and its subclasses: checking an event argument's type against them is
# cheaper than an isinstance check against FormData, a Mapping ABC.
_FORM_DATA_TYPES: set[type] = {FormData}


@dataclasses.dataclass(frozen=True, slots=True)
class _CoercedFormField:
    """A TypedDict field that submitted form data is coerced into."""

    name: str
    # The names whose values fill the field: a list field also takes the
    # ``name[]`` entries a multi-value control such as a two-thumb slider
    # submits, unless ``name[]`` is a field of its own.
    names: tuple[str, ...]
    # "list" takes every value, "bool" whether the last value is not false-like, and
    # "last" the last value of a ``name[]`` field that is not a list.
    kind: Literal["list", "bool", "last"]
    # An unsubmitted list or bool field is left out unless it is required: then
    # it is None when its type allows None, otherwise an empty list or False.
    optional: bool
    required: bool


@functools.lru_cache(maxsize=256)
def _typed_dict_form_fields(typed_dict: Any) -> tuple[_CoercedFormField, ...]:
    """Find the TypedDict fields that form data is coerced into.

    Args:
        typed_dict: The TypedDict annotating the form data, or a specialization
            of a generic one.

    Returns:
        The ``list`` and ``bool`` fields, optional or not, and the ``name[]``
        fields of other types.
    """
    required = types.get_required_typed_dict_keys(typed_dict)
    field_types = types.get_typed_dict_field_types(typed_dict)
    fields = []
    for name, hint in field_types.items():
        field_type = types.value_inside_optional(hint)
        names = (name,)
        if (get_origin(field_type) or field_type) is list:
            kind = "list"
            if (bracketed := f"{name}{_LIST_KEY_SUFFIX}") not in field_types:
                names = (name, bracketed)
        elif field_type is bool:
            kind = "bool"
        elif _is_list_key(name):
            kind = "last"
        else:
            continue
        fields.append(
            _CoercedFormField(
                name=name,
                names=names,
                kind=kind,
                optional=field_type is not hint,
                required=name in required,
            )
        )
    return tuple(fields)


def _form_data_dict(entries: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    """Build the dict of submitted form data for a handler without FormData.

    Args:
        entries: The form's ``(name, value)`` entries, in submission order.

    Returns:
        Each name's last value, or the list of every value of a name ending in
        ``[]``, as a two-thumb slider submits.
    """
    result = {}
    for name, value in entries:
        if _is_list_key(name):
            result.setdefault(name, []).append(value)
        else:
            result[name] = value
    return result


def _form_data_as_typed_dict(form_data: FormData, typed_dict: Any) -> dict[str, Any]:
    """Build the dict for a TypedDict-annotated form data argument.

    Args:
        form_data: The submitted form data.
        typed_dict: The TypedDict annotating the argument.

    Returns:
        The dict of the form data, where ``list`` fields hold every value
        submitted under their name (or as ``name[]`` when that is not a field
        of its own), ``bool`` fields whether a value other than a false-like
        string such as ``"false"`` or ``"off"`` was submitted, and
        ``name[]`` fields of other types their last value. An unsubmitted list
        or bool field is left out when it is not required, and otherwise is
        None when its type allows None, else an empty list or False.
    """
    result = _form_data_dict(form_data._items)
    for field in _typed_dict_form_fields(typed_dict):
        if not any(name in form_data for name in field.names):
            if not field.required or field.kind == "last":
                continue
            if field.optional:
                result[field.name] = None
                continue
        if len(field.names) > 1:
            result[field.name] = [
                value for name, value in form_data._items if name in field.names
            ]
            result.pop(field.names[1], None)
        elif field.kind == "list":
            result[field.name] = form_data.getlist(field.name)
        elif field.kind == "bool":
            result[field.name] = _form_bool(form_data.get(field.name))
        else:
            result[field.name] = form_data[field.name]
    return result


def _form_data_entries(value: Any) -> list | None:
    """Get a form's wrapped ``[name, value]`` entries from an event argument.

    Args:
        value: The event argument.

    Returns:
        The entries, or None when the argument is not submitted form data.
    """
    return value.get(FORM_DATA_ENTRIES_KEY) if isinstance(value, dict) else None


@functools.lru_cache(maxsize=256)
def _form_data_annotation(hinted_args: Any) -> tuple[type[FormData] | None, Any]:
    """Find what an event argument's annotation asks of form data.

    Cached, since every dict event argument is checked against its annotation.

    Args:
        hinted_args: The type hint for the argument.

    Returns:
        The FormData class the annotation names, if any, and otherwise the
        TypedDict it names, if any.
    """
    hinted_args = types.resolve_type_alias(hinted_args)
    if types.is_union(hinted_args):
        hinted_args = types.value_inside_optional(hinted_args)
    hinted_type = get_origin(hinted_args) or hinted_args
    if isinstance(hinted_type, type) and issubclass(hinted_type, FormData):
        return hinted_type, None
    return None, hinted_args if is_typeddict(hinted_type) else None


def transform_form_data(value: Any, hinted_args: Any) -> Any:
    """Build an event argument's form data for the argument's annotation.

    Args:
        value: The event argument, possibly a form's wrapped ``[name, value]`` entries.
        hinted_args: The type hint for the argument.

    Returns:
        For a FormData annotation, a FormData of every entry (also built from a
        plain mapping); for a TypedDict annotation of form data, its coerced
        dict; for other form data, its dict; otherwise the value unchanged.
    """
    # Only a dict from the wire or a FormData passed on can hold form data.
    if isinstance(value, dict):
        entries = value.get(FORM_DATA_ENTRIES_KEY)
    elif type(value) in _FORM_DATA_TYPES:
        entries = None
    else:
        return value
    try:
        form_data_type, typed_dict = _form_data_annotation(hinted_args)
    except TypeError:
        # An unhashable annotation, such as Annotated with a dict as metadata.
        form_data_type, typed_dict = _form_data_annotation.__wrapped__(hinted_args)
    if form_data_type is not None:
        if isinstance(value, form_data_type):
            return value
        return form_data_type(value if entries is None else entries)
    if entries is not None:
        if typed_dict is not None:
            return _form_data_as_typed_dict(FormData(entries), typed_dict)
        return _form_data_dict(entries)
    # A FormData passed on from another handler, as it was submitted.
    if isinstance(value, FormData):
        if typed_dict is not None:
            return _form_data_as_typed_dict(value, typed_dict)
        return _form_data_dict(value._items)
    return value


def form_data_as_dict(value: Any) -> Any:
    """Convert submitted form data to a dict, whatever the annotation.

    Args:
        value: The event argument.

    Returns:
        The dict of submitted form data, otherwise the value unchanged.
    """
    entries = _form_data_entries(value)
    return value if entries is None else _form_data_dict(entries)
