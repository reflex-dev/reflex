"""What hides content from the page and not from assistive technology."""

from __future__ import annotations

from reflex_components_ui.style import ComponentStyles

# A box of one pixel, clipped to nothing and out of the flow: a screen reader
# reads its text, which the page does not show.
VISUALLY_HIDDEN: ComponentStyles = {
    "base": {
        "position": "absolute",
        "border_width": "0",
        "width": "1px",
        "height": "1px",
        "padding": "0",
        "margin": "-1px",
        "overflow": "hidden",
        "clip": "rect(0, 0, 0, 0)",
        "white_space": "nowrap",
        "word_wrap": "normal",
    },
}
