"""The base component for Radix primitives."""

from typing import Any

from reflex_base.components.component import Component, field
from reflex_base.components.tags.tag import CommonTag
from reflex_base.utils import format
from reflex_base.vars.base import Var


class RadixPrimitiveComponent(Component):
    """Basic component for radix Primitives."""

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child."
    )


class RadixPrimitiveComponentWithClassName(RadixPrimitiveComponent):
    """Basic component for radix Primitives with a class name prop."""

    def _render(self) -> CommonTag:
        class_name = "" if self.class_name is None else self.class_name
        return (
            super()
            ._render()
            .add_props(
                class_name=f"{format.to_title_case(self.tag or '')} {class_name}"
            )
        )


class RadixPrimitiveTriggerComponent(RadixPrimitiveComponent):
    """Base class for Trigger, Close, Cancel, and Accept components.

    These components trigger some action in an overlay component that depends on the
    on_click event, and thus if a child is provided and has on_click specified, it
    will overtake the internal action, unless it is wrapped in some inert component,
    in this case, a Flex.
    """

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a new RadixPrimitiveTriggerComponent instance.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The new RadixPrimitiveTriggerComponent instance.
        """
        from reflex_components_core.el.elements.typography import Div

        for child in children:
            if "on_click" in getattr(child, "event_triggers", {}):
                children = (Div.create(*children),)
                break
        return super().create(*children, **props)
