"""The workflow helper makes one bounded advance on each wake."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any
from uuid import UUID

import pytest
from reflex_build_sdk import AsyncReflexBuild, ConflictError
from reflex_build_sdk._async import _client

from tests.units.reflex_build_sdk.agent_runs import (
    APP_ID,
    CALL,
    CALL_ID,
    COMPLETED,
    RUN,
    RUN_ID,
    RUNNING,
    START,
    WAITING,
)
from tests.units.reflex_build_sdk.conftest import (
    AsyncMockTransport,
    MockAPI,
    json_body,
    reply,
)

pytest.importorskip("pydantic")

from pydantic import BaseModel, ValidationError
from reflex_build_sdk.agents import Agent, Tool, ToolCall


class Item(BaseModel):
    """Product lookup request."""

    item: str


class Product(BaseModel):
    """Validated tool result and stock query."""

    sku: str


class Answer(BaseModel):
    """Final inventory answer."""

    available: int


class Row:
    """The workflow row identity used on each wake."""

    def as_parent(self) -> dict[str, Any]:
        """Identify the run.

        Returns:
            The workflow table and composite key.
        """
        return {"table": "inventory", "pk": [41, "east"]}


INVENTORY = Agent(
    name="inventory",
    instructions="Look up the product and check its stock.",
    input_type=Item,
    output_type=Answer,
)
ITEM = Item(item="42")


async def test_two_tools_on_successive_wakes(
    mock_api: MockAPI, monkeypatch: pytest.MonkeyPatch
):
    calls = []
    second_id = UUID("8317454e-9be9-4ee1-97a3-5fa32138af39")

    async def lookup(item: Item, call_id: UUID):
        await asyncio.sleep(0)
        calls.append((item, call_id))
        return Product(sku="BP42")

    async def stock(product: Product, call_id: UUID):
        await asyncio.sleep(0)
        calls.append((product, call_id))
        return {"available": 7}

    agent = replace(
        INVENTORY,
        tools=(
            Tool(
                name="lookup",
                description="Find a product.",
                parameters=Item,
                handler=lookup,
            ),
            Tool(
                name="stock",
                description="Read stock.",
                parameters=Product,
                handler=stock,
            ),
        ),
    )
    monkeypatch.setenv("REFLEX_ACCESS_TOKEN", "app-token")
    monkeypatch.setenv("REFLEX_APP_ID", str(APP_ID))
    monkeypatch.setattr(
        _client, "async_default_transport", lambda: AsyncMockTransport(mock_api)
    )
    second = {
        **WAITING,
        "turns": 2,
        "pending": {
            "id": str(second_id),
            "name": "stock",
            "arguments": {"sku": "BP42"},
        },
    }
    mock_api.add(
        "POST",
        START,
        reply(200, json=WAITING),
        reply(200, json=second),
        reply(200, json=COMPLETED),
    )
    mock_api.add("POST", CALL, reply(200, json=RUNNING))
    mock_api.add(
        "POST", f"{RUN}/tools/{second_id}", reply(200, json={**RUNNING, "turns": 2})
    )

    for turn in (1, 2, 3):
        run = await agent.advance(
            Row(), step="find", input=ITEM, iteration=2, end_user="user-1"
        )
        assert run.id == RUN_ID
        assert run.turns == turn
        assert run.done == (turn == 3)
        assert len(calls) == min(turn, 2)

    assert agent.result(run) == Answer(available=7)
    assert calls == [(ITEM, CALL_ID), (Product(sku="BP42"), second_id)]
    assert mock_api.closed
    request = {
        "workflow": "inventory",
        "key": [41, "east"],
        "step": "find",
        "iteration": 2,
        "name": "inventory",
        "instructions": INVENTORY.instructions,
        "input": {"item": "42"},
        "input_schema": Item.model_json_schema(),
        "output_schema": Answer.model_json_schema(),
        "tools": [
            {
                "name": "lookup",
                "description": "Find a product.",
                "parameters": Item.model_json_schema(),
            },
            {
                "name": "stock",
                "description": "Read stock.",
                "parameters": Product.model_json_schema(),
            },
        ],
        "native_tools": [],
        "model": "gpt-5.6-luna",
        "end_user": "user-1",
        "max_turns": 8,
        "timeout_seconds": 600,
    }
    assert [json_body(req) for req in mock_api.requests] == [
        request,
        {"output": {"sku": "BP42"}},
        request,
        {"output": {"available": 7}},
        request,
    ]


async def test_manual_approval_survives_a_new_client(mock_api: MockAPI):
    agent = replace(
        INVENTORY,
        tools=(Tool(name="lookup", description="Find a product.", parameters=Item),),
    )
    mock_api.add("POST", START, reply(200, json=WAITING))
    mock_api.add("POST", CALL, reply(200, json=RUNNING))
    for _ in range(2):
        async with AsyncReflexBuild(
            token="app-token", transport=AsyncMockTransport(mock_api)
        ) as client:
            run = await agent.advance(
                Row(), step="find", input=ITEM, client=client, app_id=APP_ID
            )
            assert run.pending == ToolCall(
                id=CALL_ID, name="lookup", arguments={"item": "42"}
            )
            assert not run.done
    assert len(mock_api.requests) == 2
    assert json_body(mock_api.requests[0]) == json_body(mock_api.requests[1])
    async with AsyncReflexBuild(
        token="app-token", transport=AsyncMockTransport(mock_api)
    ) as client:
        for _ in range(2):
            resumed = await client.apps.agents.submit(
                APP_ID, RUN_ID, CALL_ID, output=True
            )
            assert resumed.status == "running"
    assert [json_body(req) for req in mock_api.requests[2:]] == [{"output": True}] * 2


@pytest.mark.parametrize(
    "failure", ["exception", "bad_arguments", "too_large", "not_json"]
)
async def test_tool_failure_shares_no_exception_or_output(
    mock_api: MockAPI, failure: str
):
    calls = []

    async def lookup(item: Item, call_id: UUID):
        await asyncio.sleep(0)
        calls.append((item, call_id))
        if failure == "exception":
            message = "sensitive details"
            raise RuntimeError(message)
        if failure == "too_large":
            return "x" * 16383
        return float("nan")

    agent = replace(
        INVENTORY,
        tools=(
            Tool(
                name="lookup",
                description="Find a product.",
                parameters=Item,
                handler=lookup,
            ),
        ),
    )
    waiting = dict(WAITING)
    if failure == "bad_arguments":
        waiting["pending"] = {"id": str(CALL_ID), "name": "lookup", "arguments": {}}
    mock_api.add("POST", START, reply(200, json=waiting))
    mock_api.add(
        "POST",
        CALL,
        reply(200, json={**RUNNING, "status": "failed", "error": "app_tool_failed"}),
    )
    async with AsyncReflexBuild(
        token="app-token", transport=AsyncMockTransport(mock_api)
    ) as client:
        run = await agent.advance(
            Row(), step="find", input=ITEM, client=client, app_id=APP_ID
        )
    assert run.done
    assert run.error == "app_tool_failed"
    assert calls == ([] if failure == "bad_arguments" else [(ITEM, CALL_ID)])
    assert len(mock_api.requests) == 2
    assert json_body(mock_api.requests[-1]) == {"failed": True}


async def test_submission_conflict_and_worker_cancellation_propagate(mock_api: MockAPI):
    calls = []

    async def lookup(item: Item, call_id: UUID):
        await asyncio.sleep(0)
        calls.append(call_id)
        if len(calls) == 1:
            raise asyncio.CancelledError
        return item

    agent = replace(
        INVENTORY,
        tools=(
            Tool(
                name="lookup",
                description="Find a product.",
                parameters=Item,
                handler=lookup,
            ),
        ),
    )
    mock_api.add("POST", START, reply(200, json=WAITING))
    mock_api.add("POST", CALL, reply(409))
    async with AsyncReflexBuild(
        token="app-token", transport=AsyncMockTransport(mock_api)
    ) as client:
        with pytest.raises(asyncio.CancelledError):
            await agent.advance(
                Row(), step="find", input=ITEM, client=client, app_id=APP_ID
            )
        assert len(mock_api.requests) == 1
        with pytest.raises(ConflictError):
            await agent.advance(
                Row(), step="find", input=ITEM, client=client, app_id=APP_ID
            )
    assert calls == [CALL_ID, CALL_ID]
    assert len(mock_api.requests) == 3
    assert json_body(mock_api.requests[-1]) == {"output": {"item": "42"}}


@pytest.mark.parametrize(
    ("status", "error", "done"),
    [
        ("queued", None, False),
        ("cancelled", None, True),
        ("failed", "tool_timeout", True),
    ],
)
async def test_incomplete_or_unsuccessful_result(
    mock_api: MockAPI, status: str, error: str | None, done: bool
):
    mock_api.add(
        "POST", START, reply(200, json={**RUNNING, "status": status, "error": error})
    )
    async with AsyncReflexBuild(
        token="app-token", transport=AsyncMockTransport(mock_api)
    ) as client:
        run = await INVENTORY.advance(
            Row(), step="find", input=ITEM, client=client, app_id=APP_ID
        )
    assert run.done is done
    with pytest.raises(RuntimeError) as exc:
        INVENTORY.result(run)
    assert str(exc.value) == (error or status)


async def test_validates_answer_and_rejects_duplicate_names(mock_api: MockAPI):
    mock_api.add("POST", START, reply(200, json={**COMPLETED, "output": {}}))
    async with AsyncReflexBuild(
        token="app-token", transport=AsyncMockTransport(mock_api)
    ) as client:
        run = await INVENTORY.advance(
            Row(), step="find", input=ITEM, client=client, app_id=APP_ID
        )
    with pytest.raises(ValidationError):
        INVENTORY.result(run)
    with pytest.raises(ValueError) as exc:
        replace(
            INVENTORY,
            native_tools=("linear_search_issues",),
            tools=(
                Tool(
                    name="linear_search_issues", description="Search.", parameters=Item
                ),
            ),
        )
    assert str(exc.value) == "Tool names must be unique."
