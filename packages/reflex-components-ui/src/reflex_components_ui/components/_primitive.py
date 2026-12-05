"""The base of the parts ``createParts`` of UI SDK makes, for `rx.ui.define_primitive`."""

from __future__ import annotations

from typing import Any, ClassVar

from reflex_components_ui.components._template import TemplatePart, argument
from reflex_components_ui.constants import UI_SDK_CORE, UI_SDK_REACT


class PrimitivePart(TemplatePart):
    """A part of a primitive: a component ``createParts`` made.

    Its children may be a Python function, which UI SDK calls with the state
    the slot shows: ``parts.root(lambda state: rx.ui.text(state.value))``.
    """

    lib_dependencies: list[str] = [UI_SDK_CORE, UI_SDK_REACT]

    _signature: ClassVar[str] = f"(({argument('state')}) => ({{body}}))"

    _arguments: ClassVar[tuple[tuple[str, Any], ...]] = (("state", dict[str, Any]),)

    # The prefix of the name the part is imported under, which no part of
    # rx.ui's own components has.
    _alias_prefix: ClassVar[str] = "UIPrimitive"

    def _post_init(self, *args, **kwargs):
        """Initialize the part, imported under a name of its own.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        self.alias = f"{self._alias_prefix}{self.tag}"
