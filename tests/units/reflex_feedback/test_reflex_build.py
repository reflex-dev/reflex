"""Tests for sending feedback to the app's owner on Reflex Build."""

import functools
import io
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from pytest_mock import MockerFixture
from reflex_base.config import Config
from reflex_base.plugins import Plugin
from reflex_build_sdk import AsyncReflexBuild, ConflictError
from reflex_feedback import FeedbackArtifact, FeedbackMetadata
from reflex_feedback.reflex_build import ReflexBuildFeedback

from tests.units.reflex_build_sdk.conftest import (
    AsyncMockTransport,
    MockAPI,
    json_body,
    reply,
)
from tests.units.reflex_feedback.test_plugin import METADATA, RECEIVED_AT, SUBMISSION_ID

APP_ID = "5f0c5e0e-8f6a-4d57-9a55-3c1c1d7b6a01"
RECORDING_ID = "0e7b9d2c-5a4f-4c3b-8e1d-6f2a9b8c7d10"
FEEDBACK_PATH = f"/api/v2/apps/{APP_ID}/feedback"
STORAGE = "https://storage.example.com"
FILES = {"video-1.webm": b"video", "video-2.webm": b"second", "comment-1.webp": b"webp"}
# The submission Reflex Build is sent for METADATA, but for its sender.
SUBMISSION = {
    **METADATA,
    "started_at": "2026-12-08T12:29:00+00:00",
    "id": SUBMISSION_ID,
    "received_at": "2026-12-08T12:30:15+00:00",
}


class AuthPlugin(Plugin):
    """Stands in for reflex-enterprise's sign-in plugin."""


@pytest.fixture
def enterprise(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Install a stand-in for ``reflex_enterprise.auth``.

    Args:
        monkeypatch: The pytest monkeypatch fixture.

    Returns:
        The claims of the signed-in user, as ``claims``, None when no one is.
    """
    signed_in = SimpleNamespace(claims=None)

    class AuthUserState:
        @classmethod
        async def current(cls) -> dict[str, Any] | None:
            return signed_in.claims

    auth = ModuleType("reflex_enterprise.auth")
    auth.AuthPlugin = AuthPlugin  # pyright: ignore[reportAttributeAccessIssue]
    auth.AuthUserState = AuthUserState  # pyright: ignore[reportAttributeAccessIssue]
    monkeypatch.setitem(
        sys.modules, "reflex_enterprise", ModuleType("reflex_enterprise")
    )
    monkeypatch.setitem(sys.modules, "reflex_enterprise.auth", auth)
    return signed_in


@pytest.fixture
def platform(mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch) -> MockAPI:
    """Run as an app Reflex Build deployed, sending to a mock of its API.

    Args:
        mocker: The pytest-mock fixture.
        monkeypatch: The pytest monkeypatch fixture.

    Returns:
        The mock API, which accepts a recording of FILES.
    """
    for name in ("REFLEX_BUILD_BACKEND_URL", "REFLEX_CLOUD_BACKEND_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REFLEX_APP_ID", APP_ID)
    monkeypatch.setenv("REFLEX_ACCESS_TOKEN", "app-token")
    api = MockAPI()
    mocker.patch(
        "reflex_feedback.reflex_build.AsyncReflexBuild",
        functools.partial(AsyncReflexBuild, transport=AsyncMockTransport(api)),
    )
    api.add(
        "POST",
        FEEDBACK_PATH,
        reply(
            201,
            json={
                "id": RECORDING_ID,
                "uploads": [
                    {"filename": name, "url": f"{STORAGE}/{name}", "headers": {}}
                    for name in FILES
                ],
            },
        ),
    )
    for name in FILES:
        api.add("PUT", f"/{name}", reply(200))
    api.add("POST", f"{FEEDBACK_PATH}/{RECORDING_ID}/complete", reply(200, json={}))
    return api


def _configure(mocker: MockerFixture, *plugins: Plugin):
    """Install a config with plugins for the handler to read.

    Args:
        mocker: The pytest-mock fixture.
        plugins: The app's plugins.
    """
    config = Config(app_name="app", plugins=list(plugins))
    mocker.patch("reflex_feedback.reflex_build.get_config", return_value=config)


async def _receive():
    """Send METADATA and FILES through the handler."""
    metadata = FeedbackMetadata(**{
        **METADATA,
        "id": SUBMISSION_ID,
        "received_at": RECEIVED_AT,
    })
    artifacts = [
        FeedbackArtifact(name, io.BytesIO(content), "application/octet-stream")
        for name, content in FILES.items()
    ]
    await ReflexBuildFeedback.receive.fn(None, metadata, artifacts)


async def test_sends_recording_with_apps_token(
    mocker: MockerFixture, platform: MockAPI
):
    """The recording is sent with the app's token, and its files go to storage."""
    _configure(mocker)
    await _receive()
    reserve, *uploads, complete = platform.requests
    assert json_body(reserve) == {**SUBMISSION, "sender": None}
    assert [reserve.headers["X-API-TOKEN"], complete.headers["X-API-TOKEN"]] == [
        "app-token"
    ] * 2
    assert [upload.url for upload in uploads] == [f"{STORAGE}/{name}" for name in FILES]
    assert platform.uploads == {
        f"{STORAGE}/{name}": data for name, data in FILES.items()
    }
    assert (
        complete.url
        == f"https://build.reflex.dev{FEEDBACK_PATH}/{RECORDING_ID}/complete"
    )


@pytest.mark.parametrize(
    ("claims", "sender"),
    [
        (
            {
                "sub": "user-1",
                "email": "a@example.com",
                "name": "x" * 400,
                "role": "admin",
            },
            {"sub": "user-1", "email": "a@example.com", "name": "x" * 320},
        ),
        ({"sub": "user-1", "email": "", "name": None}, {"sub": "user-1"}),
        ({"email": "a@example.com"}, None),
        (None, None),
    ],
)
async def test_names_signed_in_sender(
    mocker: MockerFixture,
    platform: MockAPI,
    enterprise: SimpleNamespace,
    claims: dict[str, Any] | None,
    sender: dict[str, str] | None,
):
    """A recording names who sent it, by their claims, when they are signed in."""
    _configure(mocker, AuthPlugin())
    enterprise.claims = claims
    await _receive()
    assert json_body(platform.requests[0]) == {**SUBMISSION, "sender": sender}


async def test_no_sender_without_sign_in(
    mocker: MockerFixture, platform: MockAPI, enterprise: SimpleNamespace
):
    """An app with reflex-enterprise but not its AuthPlugin names no sender."""
    _configure(mocker)
    enterprise.claims = {"sub": "user-1"}
    await _receive()
    assert json_body(platform.requests[0]) == {**SUBMISSION, "sender": None}


async def test_refusal_fails_the_handler(mocker: MockerFixture, platform: MockAPI):
    """A recording Reflex Build refuses fails the handler, so the browser offers a retry."""
    _configure(mocker)
    platform.add(
        "POST",
        FEEDBACK_PATH,
        reply(
            409,
            json={"detail": "This app is not collecting feedback."},
            reason_phrase="Conflict",
        ),
    )
    with pytest.raises(ConflictError) as error:
        await _receive()
    assert str(error.value) == "409 Conflict: This app is not collecting feedback."
    assert len(platform.requests) == 1
