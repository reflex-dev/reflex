"""Content that only assistive technology reads."""

from __future__ import annotations

from typing import ClassVar

from reflex_components_core.el import elements

from reflex_components_ui.base import UIComponent
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.visually_hidden import VISUALLY_HIDDEN


class VisuallyHidden(UIComponent, elements.Span):
    """Content a screen reader reads that the page does not show.

    Such as the title a dialog or a drawer needs to be named by, where the
    design shows none, or the text of a button that shows an icon alone. It
    takes no room, under every look.
    """

    tag = "span"

    # What hides the content, which is no look: it applies under every look.
    _look_free: ClassVar[bool] = True

    styles: ClassVar[ComponentStyles] = VISUALLY_HIDDEN


visually_hidden = VisuallyHidden.create
