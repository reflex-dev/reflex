"""A part of UI SDK that renders its own element, or its child with ``as_child``."""

from __future__ import annotations

from reflex_base.components.component import field
from reflex_base.vars.base import Var

from reflex_components_ui.components._sdk import SDKPart


class AsChildPart(SDKPart):
    """A part that renders its own element unless told to render as its child.

    With ``as_child=True`` the part renders as its only child, such as an
    ``rx.link`` that navigates inside the app, through UI SDK's ``render``:
    ``SDKPart.create`` reads the prop.
    """

    as_child: Var[bool] = field(
        doc="Render as the only child, such as an rx.link, merging their props and behavior."
    )

    def _exclude_props(self) -> list[str]:
        """Keep ``as_child`` off the element.

        Returns:
            The props read as styles, and ``as_child``.
        """
        return [*super()._exclude_props(), "as_child"]
