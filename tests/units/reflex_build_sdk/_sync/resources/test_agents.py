# Generated from tests/units/reflex_build_sdk/_async/resources/test_agents.py by packages/reflex-build-sdk/scripts/unasync.py. Do not edit.
from __future__ import annotations

import datetime

import pytest
from reflex_build_sdk import ConflictError, ReflexBuild
from reflex_build_sdk.types import AgentRequest, AgentRun, ToolCall

from tests.units.reflex_build_sdk.agent_runs import (
    APP_ID,
    CALL,
    CALL_ID,
    RUN,
    RUN_ID,
    RUNNING,
    START,
    WAITING,
)
from tests.units.reflex_build_sdk.conftest import (
    MockAPI,
    MockTransport,
    json_body,
    reply,
)

REQUEST: AgentRequest = {
    "workflow": "inventory",
    "key": [41, "east"],
    "step": "find",
    "name": "stock",
    "instructions": "Check stock.",
    "input": {"item": "42"},
    "input_schema": {"type": "object"},
    "output_schema": {"type": "object"},
    "tools": [
        {
            "name": "lookup",
            "description": "Read an item.",
            "parameters": {"type": "object"},
        }
    ],
}


def test_agent_lifecycle(mock_api: MockAPI):
    mock_api.add("POST", START, reply(503), reply(200, json=WAITING))
    mock_api.add("GET", RUN, reply(200, json=WAITING))
    mock_api.add("POST", CALL, reply(503), reply(200, json=RUNNING))
    mock_api.add(
        "POST", f"{RUN}/cancel", reply(200, json={**RUNNING, "status": "cancelled"})
    )
    with ReflexBuild(token="app-token", transport=MockTransport(mock_api)) as client:
        agents = client.apps.agents
        run = agents.start(APP_ID, REQUEST)
        assert run == AgentRun(
            id=RUN_ID,
            status="waiting",
            turns=1,
            input_tokens=21,
            output_tokens=6,
            pending=ToolCall(id=CALL_ID, name="lookup", arguments={"item": "42"}),
            output=None,
            error=None,
            created_at=datetime.datetime(2026, 8, 1, 12, tzinfo=datetime.UTC),
            expires_at=datetime.datetime(2026, 8, 1, 12, 10, tzinfo=datetime.UTC),
            finished_at=None,
        )
        assert not run.done
        assert agents.get(str(APP_ID), str(RUN_ID)) == run
        resumed = agents.submit(APP_ID, RUN_ID, CALL_ID, output={"sku": "BP42"})
        assert resumed.status == "running"
        assert resumed.pending is None
        cancelled = agents.cancel(APP_ID, RUN_ID)
        assert cancelled.done
        assert cancelled.status == "cancelled"

    assert [
        json_body(request) if request.content else None for request in mock_api.requests
    ] == [
        REQUEST,
        REQUEST,
        None,
        {"output": {"sku": "BP42"}},
        {"output": {"sku": "BP42"}},
        None,
    ]
    assert all(
        request.headers["X-API-TOKEN"] == "app-token" for request in mock_api.requests
    )


def test_conflicting_invocation_and_failed_tool(mock_api: MockAPI):
    mock_api.add("POST", START, reply(409))
    mock_api.add(
        "POST",
        CALL,
        reply(200, json={**RUNNING, "status": "failed", "error": "tool_failed"}),
    )
    with ReflexBuild(token="app-token", transport=MockTransport(mock_api)) as client:
        agents = client.apps.agents
        with pytest.raises(ConflictError):
            agents.start(APP_ID, REQUEST)
        with pytest.raises(ValueError) as error:
            agents.submit(APP_ID, RUN_ID, CALL_ID, failed=True, output="private")
        assert str(error.value) == "A failed tool call cannot include output."
        failed = agents.submit(APP_ID, RUN_ID, CALL_ID, failed=True)
        assert failed.done
        assert failed.error == "tool_failed"
    assert [json_body(request) for request in mock_api.requests] == [
        REQUEST,
        {"failed": True},
    ]
