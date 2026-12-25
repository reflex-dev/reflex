"""Sample responses shared by the agent resources and the workflow helper."""

from __future__ import annotations

from uuid import UUID

APP_ID = UUID("cb919331-b5db-4f21-bbfb-46a7e3bda78b")
RUN_ID = UUID("a8d1d687-c64f-4ece-b55f-d22271a81675")
CALL_ID = UUID("344b3e48-a708-4057-a58b-c86c600af6dd")
START = f"/api/v1/apps/{APP_ID}/agent-runs"
RUN = f"{START}/{RUN_ID}"
CALL = f"{RUN}/tools/{CALL_ID}"
WAITING = {
    "id": str(RUN_ID),
    "status": "waiting",
    "turns": 1,
    "input_tokens": 21,
    "output_tokens": 6,
    "pending": {"id": str(CALL_ID), "name": "lookup", "arguments": {"item": "42"}},
    "output": None,
    "error": None,
    "created_at": "2026-08-01T12:00:00Z",
    "expires_at": "2026-08-01T12:10:00Z",
    "finished_at": None,
}
RUNNING = {**WAITING, "status": "running", "pending": None}
COMPLETED = {
    **RUNNING,
    "status": "completed",
    "turns": 3,
    "output": {"available": 7},
    "finished_at": "2026-08-01T12:00:10Z",
}
