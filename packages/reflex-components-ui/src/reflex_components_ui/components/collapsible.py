"""A collapsible: a trigger that shows and hides one panel.

The parts are those of ``@ui-sdk/react/collapsible``: UI SDK opens and closes
the panel on a press, Enter or Space, says so with ``aria-expanded``, measures
the panel for its animation and opens it when the browser finds text in it.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.components._handed import HandedPart, HandingRoot
from reflex_components_ui.components._sdk import entry
from reflex_components_ui.components.select import (
    _CHEVRON,  # pyright: ignore[reportAttributeAccessIssue]
    _icon,  # pyright: ignore[reportAttributeAccessIssue]
)
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.collapsible import (
    COLLAPSIBLE,
    COLLAPSIBLE_PANEL,
    COLLAPSIBLE_TRIGGER,
)
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("collapsible")

LiteralCollapsibleSize = Literal["1", "2", "3"]
LiteralCollapsibleVariant = Literal["ghost", "surface", "soft"]


class CollapsibleRoot(HandingRoot):
    """Shows and hides one panel, keeping what it holds."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "open",
            "open",
            "onOpenChange",
            "on_open_change",
        ),
    )

    library = _LIBRARY

    tag = "Collapsible"

    styles: ClassVar[ComponentStyles] = COLLAPSIBLE

    open: Var[bool] = field(
        doc="Whether the panel is open. Pass it with on_open_change to control the collapsible."
    )

    default_open: Var[bool] = field(
        doc="Whether the panel is open at first, when uncontrolled."
    )

    disabled: Var[bool] = field(
        doc="Stops the trigger from opening or closing the panel. The trigger stays focusable."
    )

    size: Var[Responsive[LiteralCollapsibleSize]] = field(
        doc='The size of the trigger and the panel: "1" - "3".'
    )

    variant: Var[LiteralCollapsibleVariant] = field(
        doc='The look: "ghost" (no surface), "surface" (a bordered card) or "soft" (a tinted card).'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the soft variant."
    )

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the panel opens or closes, with whether it is open."
    )

    on_open_change_complete: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Fired once the panel has finished opening or closing, after its animation."
    )


class CollapsibleTrigger(HandedPart):
    """The button that opens and closes the panel, with a chevron after its text."""

    library = _LIBRARY

    tag = "CollapsibleTrigger"

    styles: ClassVar[ComponentStyles] = COLLAPSIBLE_TRIGGER

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the trigger, its text followed by the chevron that turns over.

        Args:
            *children: What the trigger shows.
            **props: The properties of the trigger.

        Returns:
            The trigger.
        """
        return super().create(*children, _icon("icon", _CHEVRON), **props)


class CollapsiblePanel(HandedPart):
    """The panel the trigger shows and hides."""

    library = _LIBRARY

    tag = "CollapsiblePanel"

    styles: ClassVar[ComponentStyles] = COLLAPSIBLE_PANEL

    keep_mounted: Var[bool] = field(
        doc="Whether the panel stays in the page, hidden, while closed: a field in it keeps what was typed."
    )

    hidden_until_found: Var[bool] = field(
        doc='Keep the closed panel in the page as hidden="until-found", so the browser\'s find in page can match its text and open it.'
    )


class Collapsible(ComponentNamespace):
    """Shows and hides one panel."""

    root = __call__ = staticmethod(CollapsibleRoot.create)
    trigger = staticmethod(CollapsibleTrigger.create)
    panel = staticmethod(CollapsiblePanel.create)


collapsible = Collapsible()
