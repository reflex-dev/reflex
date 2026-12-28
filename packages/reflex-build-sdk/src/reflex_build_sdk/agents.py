"""Typed, resumable agent steps for app workflows.

Install the ``agents`` extra for Pydantic and select an SDK HTTP transport.
An app supplies the tools. Reflex Build stores the conversation between wakes.
"""

from __future__ import annotations

import json
import os
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar
from uuid import UUID

from pydantic import BaseModel

from reflex_build_sdk import AsyncReflexBuild
from reflex_build_sdk.types import (
    AgentModel,
    AgentRequest,
    AgentRun,
    NativeTool,
    ToolCall,
)

__all__ = ["Agent", "AgentRun", "Tool", "ToolCall"]

_Input = TypeVar("_Input", bound=BaseModel)
_Output = TypeVar("_Output", bound=BaseModel)
_Args = TypeVar("_Args", bound=BaseModel)


class _WorkflowRow(Protocol):
    def as_parent(self) -> dict[str, Any]:
        """Return the workflow table and JSON primary key."""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class Tool(Generic[_Args]):
    """An app tool. Only its name, description and schema leave the app.

    The async handler receives validated arguments and a stable call ID.
    Deduplicate writes by that ID before returning a JSON value or Pydantic
    model. Omit the handler to have the app answer the call explicitly.
    """

    name: str
    description: str
    parameters: type[_Args]
    handler: Callable[[_Args, UUID], Awaitable[Any]] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Agent(Generic[_Input, _Output]):
    """A managed agent that can take several turns within one workflow step."""

    name: str
    instructions: str
    input_type: type[_Input]
    output_type: type[_Output]
    tools: tuple[Tool[Any], ...] = ()
    native_tools: tuple[NativeTool, ...] = ()
    model: AgentModel = "gpt-5.6-luna"
    max_turns: int = 8
    timeout_seconds: int = 600

    def __post_init__(self) -> None:
        """Check that each call identifies a single tool.

        Raises:
            ValueError: If two tools share a name.
        """
        names = [tool.name for tool in self.tools] + list(self.native_tools)
        if len(names) != len(set(names)):
            msg = "Tool names must be unique."
            raise ValueError(msg)

    async def advance(
        self,
        row: _WorkflowRow,
        *,
        step: str,
        input: _Input,
        iteration: int = 0,
        end_user: str | None = None,
        client: AsyncReflexBuild | None = None,
        app_id: UUID | str | None = None,
    ) -> AgentRun:
        """Start or resume an invocation and handle at most one pending call.

        Args:
            row: A persisted workflow row with a stable primary key.
            step: The workflow step invoking the agent.
            input: The same initial input on every wake.
            iteration: Increment only for an intentional repeat of the step.
            end_user: Opaque identifier of the initiating signed-in user.
            client: An open app client, otherwise one is created for this wake.
            app_id: The app's ID. Defaults to ``REFLEX_APP_ID``.

        Returns:
            Current progress. Schedule another wake until the run is done,
            or respond to an unhandled call with ``client.apps.agents.submit``.
        """
        parent = row.as_parent()
        request: AgentRequest = {
            "workflow": parent["table"],
            "key": parent["pk"],
            "step": step,
            "iteration": iteration,
            "name": self.name,
            "instructions": self.instructions,
            "model": self.model,
            "end_user": end_user,
            "input": self.input_type.model_validate(input).model_dump(
                mode="json", by_alias=True
            ),
            "input_schema": self.input_type.model_json_schema(),
            "output_schema": self.output_type.model_json_schema(),
            "tools": [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters.model_json_schema(),
                }
                for tool in self.tools
            ],
            "native_tools": list(self.native_tools),
            "max_turns": self.max_turns,
            "timeout_seconds": self.timeout_seconds,
        }
        if app_id is None:
            app_id = os.environ["REFLEX_APP_ID"]
        async with (
            nullcontext(client) if client is not None else AsyncReflexBuild()
        ) as sdk:
            agents = sdk.apps.agents
            run = await agents.start(app_id, request)
            call = run.pending
            if run.status != "waiting" or call is None:
                return run
            tool = next((tool for tool in self.tools if tool.name == call.name), None)
            if tool is None or tool.handler is None:
                return run

            try:
                args = tool.parameters.model_validate(call.arguments)
                output = await tool.handler(args, call.id)
                if isinstance(output, BaseModel):
                    output = output.model_dump(mode="json", by_alias=True)
                encoded = json.dumps(output, allow_nan=False, separators=(",", ":"))
            except Exception:
                # A handler exception can contain credentials. Only report failure.
                output = encoded = None
            if encoded is None or len(encoded) > 16_384:
                return await agents.submit(app_id, run.id, call.id, failed=True)
            return await agents.submit(app_id, run.id, call.id, output=output)

    def result(self, run: AgentRun) -> _Output:
        """Read a completed run's validated answer.

        Args:
            run: The invocation returned by advance.

        Returns:
            The output model for this agent.

        Raises:
            RuntimeError: If the run has no successful answer.
        """
        if run.status != "completed" or run.output is None:
            raise RuntimeError(run.error or run.status)
        return self.output_type.model_validate(run.output)
