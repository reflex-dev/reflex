"""The agent bridge of UI SDK, which lets an agent in the page read and drive it.

An app turns it on with ``UIPlugin(agent=True)`` or ``UIPlugin(agent=rx.ui.Agent(...))``.
The bridge is created by a module the root of the app imports, before the
page hydrates, so it knows every component UI SDK renders. An agent reads
the page with ``snapshot()`` and acts on it with ``act()``; a change it makes
reaches the handlers of rx.ui as one a person makes, with ``"agent"`` as the
source in its details.
"""

from __future__ import annotations

import dataclasses
import json

from reflex_base.utils.imports import ImportDict, ImportVar
from reflex_base.vars.base import Var
from reflex_components_core.base.fragment import Fragment

from reflex_components_ui.constants import UI_SDK_CORE, UI_SDK_REACT, WEB_DIR

# The module that creates the bridge, written into the web directory.
AGENT_MODULE = "agent.js"

# The global the bridge is set on, for an agent or a test driving the page.
AGENT_GLOBAL = "reflexUIAgent"


class AgentError(ValueError):
    """An option of the agent bridge that cannot be applied."""


@dataclasses.dataclass(frozen=True)
class Agent:
    """The options of the agent bridge.

    Attributes:
        webmcp: Whether the bridge registers its tools with the browser's
            WebMCP (``document.modelContext``), where the browser has it.
        allow: A javascript function that decides whether an agent may take
            a step, ``(step, { signal }) => boolean | Promise<boolean>``. A
            step on an element marked ``data-agent-confirm`` reaches it with
            the sentence as ``step.confirm``; without the function such a step
            needs a person. It also decides the steps WebMCP asks for, which
            are all refused without it.
        timeout: How long a step may wait for the page, in milliseconds.
    """

    webmcp: bool = False
    allow: str | Var | None = None
    timeout: int | None = None

    def __post_init__(self):
        """Check the options.

        Raises:
            AgentError: If ``allow`` needs code of the page, or the timeout
                is not a positive number of milliseconds.
        """
        if isinstance(self.allow, Var) and self.allow._get_all_var_data():
            msg = (
                "rx.ui.Agent: allow runs before the page renders, so it can "
                "use no state, hook or import. Give it a javascript function "
                "that stands alone."
            )
            raise AgentError(msg)
        if self.timeout is not None and (
            self.timeout.__class__ is not int or self.timeout <= 0
        ):
            msg = (
                "rx.ui.Agent: timeout is a positive number of milliseconds, "
                f"not {self.timeout!r}."
            )
            raise AgentError(msg)


def module(agent: Agent) -> str:
    """Write the module that creates the bridge.

    Args:
        agent: The options of the bridge.

    Returns:
        The javascript of the module.
    """
    allow = "undefined" if agent.allow is None else str(agent.allow)
    options = "{ allow" + (
        "" if agent.timeout is None else f", timeout: {json.dumps(agent.timeout)}"
    )
    lines = [
        "// Written by rx.plugins.UIPlugin from its agent option.",
        'import { createAgent, registerTools } from "@ui-sdk/react/agent";',
        "",
        f"const allow = {allow};",
        "",
        "// The bridge finds the components a page renders from here on, so it",
        "// is created when the root of the app imports this module, before the",
        "// page hydrates. A server render has no page to watch.",
        "export const agent =",
        '  typeof document === "undefined"',
        "    ? null",
        f"    : createAgent({options} }});",
        "",
        "if (agent !== null) {",
        f"  window.{AGENT_GLOBAL} = agent;",
    ]
    if agent.webmcp:
        lines.append("  registerTools(agent, { allow: allow ?? (() => false) });")
    lines.append("}")
    return "\n".join(lines) + "\n"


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


def options(agent: bool | Agent) -> Agent | None:
    """Read the agent option of the plugin.

    Args:
        agent: The option, as the plugin was given it.

    Returns:
        The options of the bridge, or None when it is off.

    Raises:
        AgentError: If the option is neither a bool nor an ``rx.ui.Agent``.
    """
    if isinstance(agent, Agent):
        return agent
    if agent is True:
        return Agent()
    if agent is False:
        return None
    msg = (
        "rx.plugins.UIPlugin: agent must be True, False or an "
        f"rx.ui.Agent(...), not {type(agent).__name__}."
    )
    raise AgentError(msg)
