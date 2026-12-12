"""The values of the props the typography components share, and the props of text flow."""

from __future__ import annotations

from typing import ClassVar, Literal

from reflex_base.components.component import field
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.base import UIComponent
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.typography import TEXT_FLOW

LiteralTextWeight = Literal["light", "regular", "medium", "bold"]
LiteralTextAlign = Literal["left", "center", "right"]
LiteralTextSize = Literal["1", "2", "3", "4", "5", "6", "7", "8", "9"]
LiteralTextTrim = Literal["normal", "start", "end", "both"]
LiteralTextWrap = Literal["wrap", "nowrap", "pretty", "balance"]


class TextFlow(UIComponent):
    """How text runs onto its lines: the truncate and wrap props of Radix Themes."""

    # What the text does, not a look: it applies under every look.
    _structure: ClassVar[ComponentStyles | None] = {"variants": TEXT_FLOW}

    truncate: Var[bool] = field(
        doc="Whether to cut the text off at the end of one line, with an ellipsis"
    )

    wrap: Var[Responsive[LiteralTextWrap]] = field(
        doc='How the text wraps: "wrap" | "nowrap" | "pretty" | "balance"'
    )
