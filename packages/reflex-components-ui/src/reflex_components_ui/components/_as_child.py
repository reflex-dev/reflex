"""A part of UI SDK that renders its own element, or its child with ``as_child``."""

from __future__ import annotations

from typing import Any

from reflex_base.components.component import Component, field
from reflex_base.vars.base import Var

from reflex_components_ui.components._group import literal
from reflex_components_ui.components._sdk import SDKPart
from reflex_components_ui.style import StyleError


class AsChildPart(SDKPart):
    """A part that renders its own element unless told to render as its child.

    With ``as_child=True`` the part renders as its only child, such as an
    ``rx.link`` that navigates inside the app, through UI SDK's ``render``.
    """

    as_child: Var[bool] = field(
        doc="Render as the only child, such as an rx.link, merging their props and behavior."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the part, as its own element or as its child.

        Args:
            *children: Its children, or the one element it renders as.
            **props: The properties of the part.

        Returns:
            The part.

        Raises:
            StyleError: If a part told to render as its child is not given
                exactly one element.
        """
        if literal(props.get("as_child")) is not True:
            return super().create(*children, **props)
        if len(children) != 1 or not isinstance(children[0], Component):
            msg = (
                f"{cls._display_name()}: with as_child it is rendered as its "  # pyright: ignore[reportAttributeAccessIssue]
                "child, so it needs exactly one child that is an element."
            )
            raise StyleError(msg)
        part = super().create(**props)
        part._child = children[0]  # pyright: ignore[reportAttributeAccessIssue]
        return part

    def _exclude_props(self) -> list[str]:
        """Keep ``as_child`` off the element.

        Returns:
            The props read as styles, and ``as_child``.
        """
        return [*super()._exclude_props(), "as_child"]
