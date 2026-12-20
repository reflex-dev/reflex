"""Type names shared by web and Markdown component references."""

from types import UnionType
from typing import Any, Literal, Union, get_args, get_origin


def type_label(type_: Any) -> str:
    """Name a type the way a prop table shows it, without module paths.

    Args:
        type_: A class, union or parameterized generic.

    Returns:
        A short label, such as ``str | Var | Color``, ``dict[str, str]`` or
        ``Literal["left", "right"]``.
    """
    origin = get_origin(type_)
    if origin in (Union, UnionType):
        return " | ".join(map(type_label, get_args(type_)))
    if origin is Literal:
        values = ", ".join(
            f'"{value}"' if isinstance(value, str) else str(value)
            for value in get_args(type_)
        )
        return f"Literal[{values}]"
    if args := get_args(type_):
        return f"{type_label(origin)}[{', '.join(map(type_label, args))}]"
    if type_ is type(None):
        return "None"
    return getattr(type_, "__name__", str(type_))
