"""Experimental: the primitives of UI SDK in Reflex, styled with rx.ui.

Opt in with `UISDKPlugin` beside ``rx.plugins.UIPlugin`` in ``rxconfig.py``.
Then compose UI SDK's components from their parts (`rating`, `toggle`), or
define a primitive in Python with `define_primitive` and render its parts.
The api follows UI SDK's own and may change with it.
"""

from reflex_components_ui_sdk import js
from reflex_components_ui_sdk.components import (
    Rating,
    RatingItem,
    Toggle,
    rating,
    rating_item,
    toggle,
)
from reflex_components_ui_sdk.parts import ChangeDetails, SDKPart
from reflex_components_ui_sdk.plugin import UISDKPlugin
from reflex_components_ui_sdk.primitive import (
    Parts,
    Primitive,
    PrimitiveError,
    Slot,
    core,
    define_primitive,
    slot,
)

__all__ = [
    "ChangeDetails",
    "Parts",
    "Primitive",
    "PrimitiveError",
    "Rating",
    "RatingItem",
    "SDKPart",
    "Slot",
    "Toggle",
    "UISDKPlugin",
    "core",
    "define_primitive",
    "js",
    "rating",
    "rating_item",
    "slot",
    "toggle",
]
