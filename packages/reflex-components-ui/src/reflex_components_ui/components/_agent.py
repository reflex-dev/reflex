"""The element that makes the root of an app import the agent bridge."""

from __future__ import annotations

from reflex_base.utils.imports import ImportDict, ImportVar
from reflex_components_core.base.fragment import Fragment

from reflex_components_ui.agent import AGENT_MODULE
from reflex_components_ui.constants import UI_SDK_CORE, UI_SDK_REACT, WEB_DIR


class AgentBridge(Fragment):
    """What makes the root of the app import the module that creates the bridge.

    It renders its children alone: the import is all it adds.
    """

    lib_dependencies: list[str] = [UI_SDK_REACT, UI_SDK_CORE]

    def add_imports(self) -> ImportDict:
        """Import the module that creates the bridge, for what it does.

        Returns:
            The import of the module.
        """
        # A library of no name imports its modules for what they do.
        return {"": ImportVar(tag=f"$/{WEB_DIR}/{AGENT_MODULE}")}
