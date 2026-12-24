"""Run managed agents with the app's own access token."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from reflex_build_sdk._base import path_segment
from reflex_build_sdk.types import AgentRequest, AgentRun

if TYPE_CHECKING:
    from reflex_build_sdk._async._client import AsyncReflexBuild


class AsyncAgents:
    """Start and inspect agent runs and answer their app tool calls."""

    def __init__(self, client: AsyncReflexBuild) -> None:
        """Bind the resource to a client.

        Args:
            client: The client that sends the requests.
        """
        self._client = client

    async def start(self, app_id: uuid.UUID | str, request: AgentRequest) -> AgentRun:
        """Start or recover a workflow's agent run.

        Args:
            app_id: The app running the workflow.
            request: The same definition and input for each retry of a workflow
                key, step and iteration. Increment the iteration to start again.

        Returns:
            The current run, including any outstanding tool call.
        """
        return await self._client._request(
            "POST",
            f"apps/{path_segment(app_id)}/agent-runs",
            AgentRun,
            json=request,
            idempotent=True,
        )

    async def get(self, app_id: uuid.UUID | str, run_id: uuid.UUID | str) -> AgentRun:
        """Read an invocation's progress.

        Args:
            app_id: The app running the workflow.
            run_id: The invocation returned by start.

        Returns:
            The current run.
        """
        return await self._client._request(
            "GET",
            f"apps/{path_segment(app_id)}/agent-runs/{path_segment(run_id)}",
            AgentRun,
        )

    async def submit(
        self,
        app_id: uuid.UUID | str,
        run_id: uuid.UUID | str,
        call_id: uuid.UUID | str,
        *,
        output: Any = None,
        failed: bool = False,
    ) -> AgentRun:
        """Answer a pending tool call. Retrying an identical reply is safe.

        Args:
            app_id: The app running the workflow.
            run_id: The invocation returned by start.
            call_id: The pending tool call's stable identifier.
            output: A JSON result of at most 16 KiB, omitted on failure.
            failed: Stop the run without sharing an exception with the model.

        Returns:
            The updated run.

        Raises:
            ValueError: If a failure includes output.
        """
        if failed and output is not None:
            msg = "A failed tool call cannot include output."
            raise ValueError(msg)
        return await self._client._request(
            "POST",
            f"apps/{path_segment(app_id)}/agent-runs/{path_segment(run_id)}/tools/{path_segment(call_id)}",
            AgentRun,
            idempotent=True,
            json={"failed": True} if failed else {"output": output},
        )

    async def cancel(
        self, app_id: uuid.UUID | str, run_id: uuid.UUID | str
    ) -> AgentRun:
        """Stop future turns. A turn already in flight can still incur usage.

        Args:
            app_id: The app running the workflow.
            run_id: The invocation returned by start.

        Returns:
            The updated run.
        """
        return await self._client._request(
            "POST",
            f"apps/{path_segment(app_id)}/agent-runs/{path_segment(run_id)}/cancel",
            AgentRun,
            idempotent=True,
        )
