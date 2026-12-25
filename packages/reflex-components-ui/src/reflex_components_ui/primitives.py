"""The primitives of UI SDK's own components, whose behaviour an app renders with parts of its own.

Each is the primitive ``@ui-sdk/core`` exports from the entry point of its
component, such as ``slider`` from ``@ui-sdk/core/slider``, named in snake
case: ``rx.ui.primitives.slider``, ``rx.ui.primitives.checkbox_group``. Its
options and slots are read from UI SDK at the version rx.ui pins.

    knob = rx.ui.primitives.slider.create_parts(
        root="div", control="div", track="div", thumb="div", thumb_input="input"
    )
"""

from __future__ import annotations

from reflex_components_ui._ui_sdk_primitives import SDK_PRIMITIVES
from reflex_components_ui.primitive import SDK, Primitive


def __getattr__(name: str) -> Primitive:
    """Get a primitive of UI SDK.

    Args:
        name: Its name in snake case, such as ``slider``.

    Returns:
        The primitive.

    Raises:
        AttributeError: When UI SDK has no primitive of that name.
    """
    primitive = SDK.get(name)
    if primitive is None:
        msg = f"rx.ui.primitives has no {name!r}: UI SDK's primitives are {', '.join(SDK_PRIMITIVES)}."
        raise AttributeError(msg)
    return primitive


def __dir__() -> list[str]:
    """List the primitives of UI SDK.

    Returns:
        Their names.
    """
    return list(SDK_PRIMITIVES)
