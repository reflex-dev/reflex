"""A toolbar: a row of buttons, links and fields with one tab stop.

The parts are those of ``@ui-sdk/react/toolbar``: UI SDK gives the toolbar
its role and orientation, keeps one tab stop, moves the focus with the arrow
keys, Home and End, and leaves a field's caret its own keys.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui.components._as_child import AsChildPart
from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.components.button import LiteralButtonSize
from reflex_components_ui.components.text_field import DebouncedControl
from reflex_components_ui.props import LiteralVariant, style_before
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.toolbar import (
    TOOLBAR,
    TOOLBAR_BUTTON,
    TOOLBAR_GROUP,
    TOOLBAR_INPUT,
    TOOLBAR_SEPARATOR,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("toolbar")

LiteralToolbarSize = Literal["1", "2", "3"]


class ToolbarRoot(SDKPart, elements.Div):
    """A row of controls with one tab stop and arrow keys between them."""

    library = _LIBRARY

    tag = "Toolbar"

    styles: ClassVar[ComponentStyles] = TOOLBAR

    orientation: Var[Literal["horizontal", "vertical"]] = field(
        doc="Which arrow keys move between items: left and right, or up and down."
    )

    loop: Var[bool] = field(
        doc="Whether arrow keys wrap from the last item to the first."
    )

    disabled: Var[bool] = field(
        doc="Stops every item from being used. Items stay focusable with aria-disabled."
    )

    size: Var[Responsive[LiteralToolbarSize]] = field(
        doc='The size of the toolbar and of the items not given one: "1" - "3".'
    )

    variant: Var[Literal["surface", "soft", "ghost"]] = field(
        doc='The panel the items sit on: "surface" (a raised panel), "soft" (a gray fill) or "ghost" (none).'
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the toolbar, and give its items without a size its own.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        size = self.size if self.size is not None else Var.create("2")
        for item in descendants(self, ToolbarItem, ToolbarRoot):
            if item.size is None:
                item.size = size
                item._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]


class ToolbarItem(AsChildPart):
    """A button or a link of the toolbar, drawn as a button of rx.ui."""

    library = _LIBRARY

    styles: ClassVar[ComponentStyles] = TOOLBAR_BUTTON

    size: Var[Responsive[LiteralButtonSize]] = field(
        doc='The size of the item: "1" - "4". The toolbar\'s by default.'
    )

    variant: Var[LiteralVariant] = field(
        doc='The look of the item, as the one of rx.ui.button: "ghost" by default.'
    )

    color_scheme: Var[LiteralAccentColor] = field(doc="The accent color of the item.")

    high_contrast: Var[bool] = field(
        doc="Whether the item has a higher contrast color against its background."
    )

    radius: Var[LiteralRadius] = field(doc="The radius of the item's corners.")

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the item, which keeps to its own room in the toolbar.

        Args:
            *children: What the item shows, or the element it renders as.
            **props: The properties of the item.

        Returns:
            The item: a ghost button of rx.ui reaches beyond its box, which in
            a toolbar would cover its neighbours.
        """
        style_before(props, {"margin": "0"})
        return super().create(*children, **props)


class ToolbarButton(ToolbarItem, elements.Button):
    """A button in the toolbar. Render a menu or select trigger through it with as_child."""

    tag = "ToolbarButton"

    disabled: Var[bool] = field(
        doc="Stops the item from being used. It stays focusable with aria-disabled."
    )

    focusable_when_disabled: Var[bool] = field(
        doc="Whether a disabled item stays reachable with arrow keys. Turn it off to skip it, natively disabled."
    )


class ToolbarLink(ToolbarItem, elements.A):
    """A link in the toolbar."""

    tag = "ToolbarLink"


class ToolbarInput(SDKPart, elements.Input):
    """A text field. Arrows move its caret, and leave it only from the end they point at."""

    library = _LIBRARY

    tag = "ToolbarInput"

    styles: ClassVar[ComponentStyles] = TOOLBAR_INPUT

    focusable_when_disabled: Var[bool] = field(
        doc="Whether a disabled field stays reachable with arrow keys. Turn it off to skip it, natively disabled."
    )

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create a field, wrapped to keep what is typed if a state controls it.

        Args:
            *children: The children of the field.
            **props: The props of the field, and of its wrapper.

        Returns:
            The field, in a wrapper if it has a value and an ``on_change``.
        """
        wrapper = DebouncedControl.take_props(props)
        return DebouncedControl.bind(super().create(*children, **props), props, wrapper)


class ToolbarGroup(SDKPart, elements.Div):
    """A group of related items. Name it with aria_label."""

    library = _LIBRARY

    tag = "ToolbarGroup"

    styles: ClassVar[ComponentStyles] = TOOLBAR_GROUP

    disabled: Var[bool] = field(
        doc="Disables every item in the group. They stay focusable with aria-disabled."
    )


class ToolbarSeparator(SDKPart):
    """A line between groups of items, across the toolbar."""

    library = _LIBRARY

    tag = "ToolbarSeparator"

    styles: ClassVar[ComponentStyles] = TOOLBAR_SEPARATOR


class Toolbar(ComponentNamespace):
    """A row of controls with one tab stop."""

    root = __call__ = staticmethod(ToolbarRoot.create)
    button = staticmethod(ToolbarButton.create)
    link = staticmethod(ToolbarLink.create)
    input = staticmethod(ToolbarInput.create)
    group = staticmethod(ToolbarGroup.create)
    separator = staticmethod(ToolbarSeparator.create)


toolbar = Toolbar()
