"""The look of a label: text of the second size, of medium weight, that names a control."""

from __future__ import annotations

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.text import TEXT_BASE
from reflex_components_ui.styles.typography import (
    COLOR,
    COLOR_HIGH_CONTRAST,
    SIZE,
    WEIGHT,
)

LABEL: ComponentStyles = {
    "base": {
        **TEXT_BASE,
        "display": "inline-flex",
        "align_items": "center",
        "gap": tokens.space[2],
        "cursor": "default",
    },
    "variants": {
        "size": {step: SIZE[step] for step in ("1", "2", "3")},
        "weight": WEIGHT,
        **COLOR,
    },
    "defaults": {"size": "2", "weight": "medium"},
    "compound": [COLOR_HIGH_CONTRAST],
}
