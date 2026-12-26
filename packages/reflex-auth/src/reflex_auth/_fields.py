"""Helpers for reading and updating the declared fields of a state class."""

from __future__ import annotations

import copy
import sys
from collections.abc import Mapping
from dataclasses import MISSING
from functools import partial
from typing import Any

from reflex_base.utils.types import is_immutable

from reflex.state import BaseState

_FRAMEWORK_FIELD_NAMES = frozenset(BaseState.get_fields())


def get_backend_var_default(state_cls: type[BaseState], name: str) -> Any:
    """Read a backend-var default without copying it.

    Args:
        state_cls: The state class whose default to read.
        name: The backend var's name.

    Returns:
        The declared default, or the result of its default factory. Callers
        must copy static defaults before mutating or assigning them to instances.
    """
    return state_cls.get_fields()[name].default_value()


def get_backend_var_names(
    state_cls: type[BaseState], *, own_only: bool = False
) -> set[str]:
    """Find backend vars without evaluating defaults or factories.

    Args:
        state_cls: The state class whose backend vars to find.
        own_only: Exclude vars owned by a parent state.

    Returns:
        Backend-var names, excluding framework bookkeeping and
        user descriptors such as HTTP cookies.
    """
    return {
        name
        for name, field in state_cls.get_fields().items()
        if field._backend
        and name not in _FRAMEWORK_FIELD_NAMES
        and (not own_only or field._owner is state_cls)
    }


def set_backend_var_default(state_cls: type[BaseState], name: str, value: Any) -> None:
    """Update a backend-var default without replacing a field descriptor.

    Args:
        state_cls: The state class whose default to update.
        name: The backend var's name.
        value: The new default.
    """
    field = state_cls.get_fields()[name]
    if is_immutable(value):
        field.default = value
        field.default_factory = None
    else:
        field.default = MISSING
        field.default_factory = partial(copy.deepcopy, value)


def namespace_annotations(namespace: Mapping[str, Any]) -> dict[str, Any]:
    """The annotations a class body declared, from its namespace.

    On 3.14 a class body without ``from __future__ import annotations``
    stores them lazily, as ``__annotate__``, and has no ``__annotations__`` to
    extend: one a metaclass creates is empty, and replaces them all.

    Args:
        namespace: The class namespace, before the class is created.

    Returns:
        The annotations, unevaluated names as forward references.
    """
    if sys.version_info >= (3, 14) and "__annotations__" not in namespace:
        from annotationlib import (
            Format,
            call_annotate_function,
            get_annotate_from_class_namespace,
        )

        if annotate := get_annotate_from_class_namespace(namespace):
            return dict(call_annotate_function(annotate, format=Format.FORWARDREF))
    return dict(namespace.get("__annotations__", {}))
