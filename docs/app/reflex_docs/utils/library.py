"""Display helpers shared by the component library and Markdown exports."""

from __future__ import annotations

from functools import cache
from types import UnionType
from typing import TYPE_CHECKING, Any, Literal, Union, get_args, get_origin

from reflex.utils.format import to_snake_case, to_title_case
from reflex_base.utils.types import resolve_annotations, safe_issubclass
from reflex_base.vars.base import Var
from typing_extensions import Format, get_annotations

from reflex_docs.utils.acronyms import uppercase_acronyms

if TYPE_CHECKING:
    from reflex_base.components.component import Component
    from reflex_docgen import PropDocumentation


def get_display_name(name: str) -> str:
    """Turn a library category or component key into a display label.

    Args:
        name: A key such as ``Data-Display`` or ``data_table``.

    Returns:
        The title-cased label with acronyms kept, e.g. ``Data Display`` or
        ``HTML Embed``.
    """
    # Dashed keys like "Data-Display" snake-case to "data__display".
    normalized = to_snake_case(name).replace("__", "_")
    return uppercase_acronyms(to_title_case(normalized, sep=" "))


@cache
def _prop_annotations(owner: type) -> dict[str, Any]:
    """Read a class's annotation strings before typing caches generic arguments.

    Args:
        owner: The class declaring the props.

    Returns:
        Annotations in declaration order, including deferred annotations.
    """
    return get_annotations(owner, format=Format.STRING)


def prop_value_type(component: type[Component], prop: PropDocumentation) -> Any:
    """Return the displayed prop type in the component's declared order.

    Python can reuse a cached Var for equal Literals or unions with different
    argument orders. Resolving just the inner annotation avoids that cache
    when a partial build imports the components in a different order.

    Args:
        component: Component whose API is being documented.
        prop: Prop from the generated documentation.

    Returns:
        The unwrapped value type used for both tables and preview controls.
    """
    if not safe_issubclass(get_origin(prop.type), Var):
        return prop.type
    value = get_args(prop.type)[0]
    if get_origin(value) not in (Literal, Union, UnionType):
        return value

    for owner in component.__mro__:
        raw = _prop_annotations(owner).get(prop.name)
        if raw is None:
            continue
        if raw.startswith("Var[") and raw.endswith("]"):
            declared = resolve_annotations({prop.name: raw[4:-1]}, owner.__module__)
            if declared[prop.name] == value:
                return declared[prop.name]
        break
    return value
