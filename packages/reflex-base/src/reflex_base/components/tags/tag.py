"""A React tag."""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, Self

from reflex_base.constants.compiler import ARIA_DASH, DATA_DASH
from reflex_base.event import EventChain
from reflex_base.utils import format
from reflex_base.vars.base import LiteralVar, Var


def _prop_name(name: str) -> str:
    """The name a prop is rendered under.

    React hands ``data-*`` and ``aria-*`` attributes to the DOM by the name it
    gets them, so they keep theirs, underscores included.

    Args:
        name: The prop's name.

    Returns:
        The name in camel case, or a ``data-*`` or ``aria-*`` name as it is.
    """
    if name.startswith((DATA_DASH, ARIA_DASH)):
        return name
    return format.to_camel_case(name, treat_hyphens_as_underscores=False)


def render_prop(value: Any) -> Any:
    """Render the prop.

    Args:
        value: The value to render.

    Returns:
        The rendered value.
    """
    if type(value) in (str, dict):
        return value

    from reflex_base.components.component import BaseComponent

    if isinstance(value, BaseComponent):
        return value.render()
    if isinstance(value, Sequence) and not isinstance(value, str):
        return [render_prop(v) for v in value]
    if callable(value) and not isinstance(value, Var):
        return None
    return value


@dataclasses.dataclass(frozen=True)
class CommonTag:
    """The fields and render protocol shared by every tag."""

    # The name of the tag.
    name: str = ""

    # The props of the tag.
    props: Mapping[str, Any] = dataclasses.field(default_factory=dict)

    # Special props that aren't key value pairs.
    special_props: Sequence[Var] = dataclasses.field(default_factory=list)

    # The children components.
    children: Sequence[Any] = dataclasses.field(default_factory=list)

    def format_props(self) -> list[str]:
        """Format the tag's props.

        Returns:
            The formatted props list.
        """
        return format.format_props(*self.special_props, **self.props)

    def render(self, children: Sequence[Any] | None = None) -> dict[str, Any]:
        """Render the tag into the dictionary consumed by the templates.

        Args:
            children: The already rendered children, or None to render the
                tag's own children.

        Returns:
            The rendered tag dictionary.
        """
        if children is not None:
            return dict(self.set(children=children))
        return dict(self)

    def set(self, **kwargs: Any):
        """Return a new tag with the given fields set.

        Args:
            **kwargs: The fields to set.

        Returns:
            The tag with the fields set.
        """
        return dataclasses.replace(self, **kwargs)

    def __iter__(self) -> Iterator[tuple[str, Any]]:
        """Iterate over the tag's fields.

        Yields:
            tuple[str, Any]: The field name and value.
        """
        for field in dataclasses.fields(self):
            if field.name == "props":
                yield "props", self.format_props()
            elif field.name != "special_props":
                rendered_value = render_prop(getattr(self, field.name))
                if rendered_value is not None:
                    yield field.name, rendered_value

    def add_props(self, **kwargs: Any | None) -> Self:
        """Return a new tag with the given props added.

        Args:
            **kwargs: The props to add.

        Returns:
            The tag with the props added.
        """
        return dataclasses.replace(
            self,
            props={
                **self.props,
                **{
                    _prop_name(name): (
                        prop
                        if isinstance(prop, (EventChain, Mapping))
                        else LiteralVar.create(prop)
                    )
                    for name, prop in kwargs.items()
                    if self.is_valid_prop(prop)
                },
            },
        )

    def remove_props(self, *args: str) -> Self:
        """Return a new tag with the given props removed.

        Args:
            *args: The names of the props to remove.

        Returns:
            The tag with the props removed.
        """
        formatted_args = [format.to_camel_case(arg) for arg in args]
        return dataclasses.replace(
            self,
            props={
                name: value
                for name, value in self.props.items()
                if name not in formatted_args
            },
        )

    @staticmethod
    def is_valid_prop(prop: Var | None) -> bool:
        """Check if the prop is valid.

        Args:
            prop: The prop to check.

        Returns:
            Whether the prop is valid.
        """
        return prop is not None and not (isinstance(prop, dict) and len(prop) == 0)


@dataclasses.dataclass(frozen=True)
class Tag(CommonTag):
    """A React tag."""

    def render(self, children: Sequence[Any] | None = None) -> dict[str, Any]:
        """Render the tag without going through the generic field protocol.

        Args:
            children: The already rendered children, or None to render the
                tag's own children.

        Returns:
            The rendered tag dictionary.
        """
        rendered: dict[str, Any] = {}
        if (name := render_prop(self.name)) is not None:
            rendered["name"] = name
        rendered["props"] = self.format_props()
        rendered["children"] = (
            children if children is not None else render_prop(self.children)
        )
        return rendered
