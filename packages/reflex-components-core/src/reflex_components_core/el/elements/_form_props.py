"""Read form props with the same precedence as rendered JSX."""

from typing import Any

from reflex_base.components.component import Component
from reflex_base.vars.base import LiteralVar, Var

_DYNAMIC_FORM_FIELD = object()


def _get_control_prop(component: Component, prop_name: str) -> Any:
    """Get a form control's prop, also when it is carried as a custom attribute.

    A DebounceInput carries the props of its input, such as ``name``, that it
    does not declare itself in its custom attributes.

    Args:
        component: The component being inspected.
        prop_name: The prop to get.

    Returns:
        The prop's value, or None when it is not set.
    """
    # Component._render applies custom attributes last.
    if prop_name in component.custom_attrs:
        return component.custom_attrs[prop_name]
    return getattr(component, prop_name, None)


def _get_static_string_prop(
    component: Component,
    prop_name: str,
) -> str | object | None:
    """Resolve a component prop when it is statically known to be a string.

    Args:
        component: The component being inspected.
        prop_name: The prop to resolve.

    Returns:
        The resolved string, ``_DYNAMIC_FORM_FIELD`` for dynamic vars, or ``None``.
    """
    value = _get_control_prop(component, prop_name)
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, LiteralVar):
        decoded = value._decode()
        if isinstance(decoded, str):
            return decoded
        return None
    if isinstance(value, Var):
        return _DYNAMIC_FORM_FIELD
    return None
