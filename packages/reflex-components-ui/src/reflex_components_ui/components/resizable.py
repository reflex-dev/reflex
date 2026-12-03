"""A resizable group: panels side by side, and handles that resize them.

The parts are those of ``@ui-sdk/react/resizable``: UI SDK lays the panels
out, moves a handle with the pointer and the arrow keys, collapses a panel
on Enter or a double-click, says each handle's place with the ARIA of a
window splitter and saves the layout under ``auto_save_id``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import ClassVar, Literal

from reflex_base.components.component import ComponentNamespace, field
from reflex_base.event import EventHandler
from reflex_base.vars.base import Var

from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.resizable import (
    RESIZABLE,
    RESIZABLE_HANDLE,
    RESIZABLE_PANEL,
)
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("resizable")

LiteralResizableOrientation = Literal["horizontal", "vertical"]
LiteralResizableVariant = Literal["ghost", "surface"]


def layout_event(layout: Var[list[float]]) -> tuple[Var[list[float]]]:
    """Hand over the layout of a group: each panel's size in percent.

    Args:
        layout: The sizes, in the order of the panels.

    Returns:
        The sizes.
    """
    return (layout,)


class ResizableRoot(SDKPart):
    """The group: lays its panels out along its orientation."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "layout",
            "layout",
            "onLayoutChange",
            "on_layout_change",
        ),
    )

    library = _LIBRARY

    tag = "Resizable"

    styles: ClassVar[ComponentStyles] = RESIZABLE

    layout: Var[Sequence[float]] = field(
        doc="Each panel's size in percent, in panel order, like [25, 75]. Pass it with on_layout_change to control the group."
    )

    default_layout: Var[Sequence[float]] = field(
        doc="The layout at first, when uncontrolled. A panel's own default_size is what a server renders."
    )

    orientation: Var[LiteralResizableOrientation] = field(
        doc='The direction panels are laid out in: "horizontal" side by side, "vertical" stacked.'
    )

    disabled: Var[bool] = field(
        doc="Stops every handle: no drags, no keys, and handles leave the tab order."
    )

    step: Var[float] = field(doc="How far an arrow key moves a handle, in percent.")

    large_step: Var[float] = field(
        doc="How far Shift with an arrow key moves a handle, in percent."
    )

    auto_save_id: Var[str] = field(
        doc="Saves the layout in local storage when an interaction completes, and restores it on the next visit, under this key."
    )

    variant: Var[LiteralResizableVariant] = field(
        doc='The look: "ghost" (no surface) or "surface" (a bordered card).'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of a handle that is moved, hovered or focused."
    )

    on_layout_change: EventHandler[with_details(layout_event)] = field(
        doc="Fired while the layout changes, on every frame of a drag and every key, with each panel's size in percent."
    )

    on_layout_commit: EventHandler[with_details(layout_event)] = field(
        doc="Fired once an interaction that changed the layout ends, with each panel's size in percent. For saving."
    )


class ResizablePanel(SDKPart):
    """A panel, whose share of the group is ``--resizable-panel-size``."""

    library = _LIBRARY

    tag = "ResizablePanel"

    styles: ClassVar[ComponentStyles] = RESIZABLE_PANEL

    default_size: Var[float | str] = field(
        doc='Where the panel starts, in percent or with a unit, like 30 or "240px". Without one, panels share what is left evenly.'
    )

    min_size: Var[float | str] = field(
        doc="The smallest the panel gets while open, in percent or with a unit."
    )

    max_size: Var[float | str] = field(
        doc="The largest the panel gets, in percent or with a unit."
    )

    collapsible: Var[bool] = field(
        doc="Lets the panel collapse below its minimum to collapsed_size: by dragging past half the way there, or with Enter or a double-click on its handle."
    )

    collapsed_size: Var[float | str] = field(
        doc="The size a collapsible panel collapses to. At 0, its content leaves the tab order and the accessibility tree."
    )


class ResizableHandle(SDKPart):
    """The handle between two panels: a focusable separator to drag or move with the arrow keys."""

    library = _LIBRARY

    tag = "ResizableHandle"

    styles: ClassVar[ComponentStyles] = RESIZABLE_HANDLE

    disabled: Var[bool] = field(
        doc="Stops this handle: no drags and no keys, and it leaves the tab order."
    )


class Resizable(ComponentNamespace):
    """Panels side by side, and handles that resize them."""

    root = __call__ = staticmethod(ResizableRoot.create)
    panel = staticmethod(ResizablePanel.create)
    handle = staticmethod(ResizableHandle.create)


resizable = Resizable()
