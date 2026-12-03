"""A component of UI SDK whose value the state controls, typed into without lag.

The state sends a value back a round trip after the component reported it,
so a text the state controls would lose the keys typed meanwhile. A root
given both ``value`` and ``on_value_change`` renders through
``ReflexUIControlled``, which shows what was typed and takes from the state
only what is not the echo of it: what ``rx.ui.input`` does for its native
input with a debounced input.
"""

from __future__ import annotations

from typing import Any

from reflex_base.components.tags import CommonTag
from reflex_base.utils.imports import ImportDict, ImportVar
from reflex_base.vars.base import Var

from reflex_components_ui.components._sdk import SDKPart
from reflex_components_ui.constants import WEB_DIR

CONTROLLED = "ReflexUIControlled"
CONTROLLED_MODULE = f"$/{WEB_DIR}/controlled-value.js"


class ControlledRoot(SDKPart):
    """The root of a component whose value can be bound to state."""

    def _is_controlled(self) -> bool:
        """Tell whether the state controls the value.

        Returns:
            Whether the root has a value and a handler of its changes.
        """
        return (
            getattr(self, "value", None) is not None
            and "on_value_change" in self.event_triggers
        )

    def add_imports(self) -> ImportDict | list[ImportDict]:
        """Import what renders a value the state controls, where it does.

        Returns:
            The imports of the part, and the wrapper's.
        """
        own = super().add_imports()
        if not self._is_controlled():
            return own
        wrapper: ImportDict = {CONTROLLED_MODULE: ImportVar(tag=CONTROLLED)}
        return [*own, wrapper] if isinstance(own, list) else [own, wrapper]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the root, through the wrapper when the state controls its value.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        tag = super()._render(props)
        if not self._is_controlled():
            return tag
        return tag.set(name=CONTROLLED).add_props(rxAs=Var(tag.name))
