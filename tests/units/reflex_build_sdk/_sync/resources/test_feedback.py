# Generated from tests/units/reflex_build_sdk/_async/resources/test_feedback.py by packages/reflex-build-sdk/scripts/unasync.py. Do not edit.
from __future__ import annotations

import io
import uuid
from collections.abc import Iterator

import pytest
from reflex_build_sdk import ConflictError, PermissionDeniedError, ReflexBuild
from reflex_build_sdk._base import user_agent

from tests.units.reflex_build_sdk.conftest import (
    MockAPI,
    MockTransport,
    json_body,
    reply,
)

APP_ID = "5f0c5e0e-8f6a-4d57-9a55-3c1c1d7b6a01"
RECORDING_ID = "0e7b9d2c-5a4f-4c3b-8e1d-6f2a9b8c7d10"
FEEDBACK_PATH = f"/api/v2/apps/{APP_ID}/feedback"
COMPLETE_PATH = f"{FEEDBACK_PATH}/{RECORDING_ID}/complete"
STORAGE = "https://storage.example.com"
VIDEO_URL = f"{STORAGE}/feedback/{APP_ID}/{RECORDING_ID}/video-1.webm?X-Amz-Signature=s"
FRAME_URL = (
    f"{STORAGE}/feedback/{APP_ID}/{RECORDING_ID}/comment-1.webp?X-Amz-Signature=s"
)
SUBMISSION = {
    "started_at": "2026-12-16T12:00:00+00:00",
    "duration_ms": 5000,
    "page": {"url": "https://app.example.com/", "title": "App", "user_agent": "UA"},
    "recordings": [
        {
            "filename": "video-1.webm",
            "time_ms": 0,
            "duration_ms": 5000,
            "mime_type": "video/webm",
            "size": 6,
            "microphone": False,
            "tab_audio": False,
        }
    ],
    "comments": [
        {
            "id": 1,
            "time_ms": 1000,
            "text": "This is broken",
            "url": "https://app.example.com/",
            "frame": {
                "filename": "comment-1.webp",
                "mime_type": "image/webp",
                "size": 5,
            },
        }
    ],
    "sender": None,
}
RESERVATION = {
    "id": RECORDING_ID,
    "uploads": [
        {
            "filename": "video-1.webm",
            "url": VIDEO_URL,
            "headers": {"Content-Type": "video/webm"},
        },
        {
            "filename": "comment-1.webp",
            "url": FRAME_URL,
            "headers": {
                "Content-Type": "image/webp",
                "x-amz-server-side-encryption": "AES256",
            },
        },
    ],
    "expires_at": "2026-12-16T13:00:00Z",
}


@pytest.fixture
def client(mock_api: MockAPI) -> Iterator[ReflexBuild]:
    """A client talking to the mock API.

    Args:
        mock_api: The mock API.

    Yields:
        The client.
    """
    with ReflexBuild(token="test-token", transport=MockTransport(mock_api)) as client:
        yield client


def _files() -> dict[str, io.BytesIO]:
    # The video is read from its start whatever its position.
    video = io.BytesIO(b"video!")
    video.seek(3)
    return {"video-1.webm": video, "comment-1.webp": io.BytesIO(b"frame")}


def test_send(client: ReflexBuild, mock_api: MockAPI):
    """A recording is reserved, its files go to storage, and it is completed."""
    mock_api.add("POST", FEEDBACK_PATH, reply(201, json=RESERVATION))
    mock_api.add("PUT", VIDEO_URL.split("?")[0].removeprefix(STORAGE), reply(200))
    mock_api.add("PUT", FRAME_URL.split("?")[0].removeprefix(STORAGE), reply(200))
    mock_api.add("POST", COMPLETE_PATH, reply(200, json={"id": RECORDING_ID}))

    assert client.apps.feedback.send(APP_ID, SUBMISSION, _files()) == uuid.UUID(
        RECORDING_ID
    )

    reserve, video, frame, complete = mock_api.requests
    assert [(r.method, r.url) for r in mock_api.requests] == [
        ("POST", f"https://build.reflex.dev{FEEDBACK_PATH}"),
        ("PUT", VIDEO_URL),
        ("PUT", FRAME_URL),
        ("POST", f"https://build.reflex.dev{COMPLETE_PATH}"),
    ]
    assert json_body(reserve) == SUBMISSION
    # Reflex Build's firewall refuses requests without a client's own User-Agent.
    for request in (reserve, complete):
        assert request.headers["X-API-TOKEN"] == "test-token"
        assert request.headers["User-Agent"] == user_agent()
    # The signature is the uploads' credential: they carry no token.
    assert dict(video.headers) == {
        "Content-Type": "video/webm",
        "Content-Length": "6",
        "User-Agent": user_agent(),
    }
    assert dict(frame.headers) == {
        "Content-Type": "image/webp",
        "x-amz-server-side-encryption": "AES256",
        "Content-Length": "5",
        "User-Agent": user_agent(),
    }
    assert mock_api.uploads == {VIDEO_URL: b"video!", FRAME_URL: b"frame"}


def test_send_refused(client: ReflexBuild, mock_api: MockAPI):
    """A recording Reflex Build refuses uploads nothing."""
    mock_api.add(
        "POST",
        FEEDBACK_PATH,
        reply(
            409,
            json={"detail": "This app is not collecting feedback."},
            headers={"x-reflex-error-code": "feedback_off"},
            reason_phrase="Conflict",
        ),
    )
    with pytest.raises(ConflictError) as exc_info:
        client.apps.feedback.send(APP_ID, SUBMISSION, _files())
    assert str(exc_info.value) == "409 Conflict: This app is not collecting feedback."
    assert exc_info.value.code == "feedback_off"
    assert len(mock_api.requests) == 1


def test_send_upload_refused(client: ReflexBuild, mock_api: MockAPI):
    """A file storage refuses fails the send, which completes nothing."""
    mock_api.add("POST", FEEDBACK_PATH, reply(201, json=RESERVATION))
    mock_api.add(
        "PUT",
        VIDEO_URL.split("?")[0].removeprefix(STORAGE),
        reply(403, text="Request has expired", reason_phrase="Forbidden"),
    )
    with pytest.raises(PermissionDeniedError) as exc_info:
        client.apps.feedback.send(APP_ID, SUBMISSION, _files())
    assert str(exc_info.value) == "403 Forbidden: Request has expired"
    assert [(r.method, r.url) for r in mock_api.requests] == [
        ("POST", f"https://build.reflex.dev{FEEDBACK_PATH}"),
        ("PUT", VIDEO_URL),
    ]
