"""A label: UI SDK's ``Label``, which names any control and reaches it on a press.

A native ``label`` names an input, a button or a select. UI SDK's names any
control it points at, a radio group or a slider among them, and a press on
it focuses, checks or clicks the control as a native label would.
"""

from __future__ import annotations

from typing import ClassVar, Literal

from reflex_base.components.component import field
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.label import LABEL
from reflex_components_ui.themes import LiteralAccentColor
from reflex_components_ui.typography.base import LiteralTextWeight


class Label(SDKPart, elements.Label):
    """Names a control, and moves focus to it, checks it or clicks it on a press."""

    library = entry("label")

    tag = "Label"

    styles: ClassVar[ComponentStyles] = LABEL

    html_for: Var[str] = field(
        doc="The id of the control the label names. Without it, the label names the control inside it."
    )

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc='The size of the text: "1" | "2" | "3". Defaults to "2".'
    )

    weight: Var[Responsive[LiteralTextWeight]] = field(
        doc='The weight of the text: "light" | "regular" | "medium" | "bold". Defaults to "medium".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="Overrides the accent color inherited from the theme."
    )

    high_contrast: Var[bool] = field(
        doc="Whether to print the text in the high contrast color of its accent."
    )


label = Label.create
