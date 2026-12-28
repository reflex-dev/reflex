"""A callout: a short message to attract the attention of the user."""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import (
    Component,
    ComponentNamespace,
    ComponentVar,
    field,
)
from reflex_base.components.tags import CommonTag
from reflex_base.vars.base import Var
from reflex_components_core.base.fragment import fragment
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements
from reflex_components_lucide.icon import Icon

from reflex_components_ui.base import UIComponent
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles import ui_sdk
from reflex_components_ui.styles.callout import CALLOUT_ICON, CALLOUT_ROOT, CALLOUT_TEXT
from reflex_components_ui.themes import LiteralAccentColor

CalloutVariant = Literal["soft", "surface", "outline"]


class CalloutRoot(UIComponent, elements.Div):
    """Groups Icon and Text parts of a Callout."""

    ui_sdk_styles: ClassVar[ComponentStyles | None] = ui_sdk.CALLOUT

    _ui_slot: ClassVar[str | None] = "callout"

    tag = "div"

    styles: ClassVar[ComponentStyles] = CALLOUT_ROOT

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior."
    )

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(doc='Size "1" - "3"')

    variant: Var[CalloutVariant] = field(
        doc='Variant of button: "soft" | "surface" | "outline"'
    )

    color_scheme: Var[LiteralAccentColor] = field(doc="Override theme color for button")

    high_contrast: Var[bool] = field(
        doc="Whether to render the button with higher contrast color against background"
    )

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the root, marked for what the base stylesheet says of it.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: whatever is inside but the icon is in the last column,
            which a class on the root cannot say of its children.
        """
        return super()._render(props).add_props(**{"data-rx-callout": ""})


class CalloutIcon(UIComponent, elements.Div):
    """Provides width and height for the icon associated with the callout."""

    tag = "div"

    styles: ClassVar[ComponentStyles] = CALLOUT_ICON


class CalloutText(UIComponent, elements.P):
    """Renders the callout text. This component is based on the p element."""

    tag = "p"

    styles: ClassVar[ComponentStyles] = CALLOUT_TEXT


class Callout(CalloutRoot):
    """A short message to attract user's attention."""

    text: Var[str] = field(doc="The text of the callout.")

    icon: Var[Component | str] = field(
        doc="The icon of the callout: a Lucide icon name or a component."
    )

    @classmethod
    def create(cls, text: str | Var[str], **props) -> Component:
        """Create a callout component.

        Args:
            text: The text of the callout.
            **props: The properties of the component.

        Returns:
            The callout component.
        """
        icon = props.pop("icon", None)
        if icon is not None and not isinstance(icon, (Component, ComponentVar)):
            icon = Icon.create(tag=icon)

        return CalloutRoot.create(
            CalloutIcon.create(icon) if icon is not None else fragment(),
            CalloutText.create(text),
            **props,
        )


class CalloutNamespace(ComponentNamespace):
    """Callout components namespace."""

    root = staticmethod(CalloutRoot.create)
    icon = staticmethod(CalloutIcon.create)
    text = staticmethod(CalloutText.create)
    __call__ = staticmethod(Callout.create)


callout = CalloutNamespace()
