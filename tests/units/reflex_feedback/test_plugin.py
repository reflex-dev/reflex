"""Tests for the feedback plugin: its compile hooks and its backend endpoint."""

import asyncio
import dataclasses
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pytest_mock import MockerFixture
from reflex_base.config import Config
from reflex_base.event import Event
from reflex_base.plugins import CompilerHooks, Plugin
from reflex_base.plugins.compiler import PageContext
from reflex_base.session import SessionToken, SessionTokenManager
from reflex_base.utils.exceptions import ConfigError
from reflex_feedback import (
    FeedbackArtifact,
    FeedbackMetadata,
    FeedbackPlugin,
    recorder,
    ui,
)
from reflex_feedback import plugin as feedback
from reflex_feedback.plugin import _Refused
from reflex_feedback.recorder import Refusal
from reflex_feedback.reflex_build import ReflexBuildFeedback
from starlette.applications import Starlette
from starlette.testclient import TestClient

import reflex as rx
from reflex.state import StateUpdate

RECEIVED_AT = datetime(2026, 12, 8, 12, 30, 15, tzinfo=UTC)
SUBMISSION_ID = "0" * 32
METADATA: dict[str, Any] = {
    "started_at": "2026-12-08T12:29:00.000Z",
    "duration_ms": 75000,
    "page": {
        "url": "http://localhost:3000/",
        "title": "App",
        "user_agent": "test",
        "viewport": {"width": 1200, "height": 800},
        "device_pixel_ratio": 2,
    },
    # A reload ended the first capture, and the user continued recording.
    "recordings": [
        {
            "time_ms": 0,
            "duration_ms": 40000,
            "mime_type": "video/webm;codecs=vp8,opus",
            "size": 5,
            "microphone": True,
            "tab_audio": False,
            "filename": "video-1.webm",
        },
        {
            "time_ms": 45000,
            "duration_ms": 30000,
            "mime_type": "video/webm;codecs=vp8,opus",
            "size": 6,
            "microphone": False,
            "tab_audio": False,
            "filename": "video-2.webm",
        },
    ],
    "navigations": [{"time_ms": 0, "url": "http://localhost:3000/"}],
    "comments": [
        {
            "id": 1,
            "time_ms": 1000,
            "text": "Too long",
            "url": "http://localhost:3000/",
            "rect": {"x": 1, "y": 2, "width": 30, "height": 40},
            "viewport": {"width": 1200, "height": 800},
            "anchor": {"selector": "#card", "x": 1, "y": 2},
            "frame": {
                "time_ms": 2000,
                "text": "Too long",
                "width": 1200,
                "height": 800,
                "mime_type": "image/webp",
                "size": 4,
                "filename": "comment-1.webp",
            },
        },
        {
            "id": 2,
            "time_ms": 3000,
            "text": "No frame",
            "url": "http://localhost:3000/",
            "rect": {"x": 1, "y": 2, "width": 30, "height": 40},
            "viewport": {"width": 1200, "height": 800},
            "anchor": {"selector": "body", "x": 1, "y": 2},
            "frame": None,
        },
    ],
}
BODY = json.dumps(METADATA)
VIDEO = ("video-1.webm", b"video", "video/webm;codecs=vp8,opus")
SECOND_VIDEO = ("video-2.webm", b"second", "video/webm;codecs=vp8,opus")
FRAME = ("comment-1.webp", b"webp", "image/webp")
FILES = [("video-1", VIDEO), ("video-2", SECOND_VIDEO), ("frame-1", FRAME)]


@dataclasses.dataclass(frozen=True, kw_only=True)
class AppMetadata(FeedbackMetadata):
    """An app's metadata class, which the endpoint builds for its handler."""


class FeedbackTestState(rx.State):
    """A state with handlers the plugin can and cannot dispatch feedback to."""

    @rx.event(background=True)
    async def receive(
        self,
        metadata: FeedbackMetadata,
        artifacts: Sequence[FeedbackArtifact],
    ):
        """Receive a submission.

        Args:
            metadata: The submission.
            artifacts: Its files.
        """

    @rx.event
    async def not_background(
        self,
        metadata: FeedbackMetadata,
        artifacts: Sequence[FeedbackArtifact],
    ):
        """Take feedback without being a background handler.

        Args:
            metadata: The submission.
            artifacts: Its files.
        """

    @rx.event(background=True)
    async def no_artifacts(self, metadata: FeedbackMetadata):
        """Take only the metadata.

        Args:
            metadata: The submission.
        """

    @rx.event(background=True)
    async def untyped(self, metadata: dict, artifacts: Sequence[FeedbackArtifact]):
        """Take the metadata as a plain dict.

        Args:
            metadata: The submission.
            artifacts: Its files.
        """

    @rx.event(background=True)
    async def receive_app_metadata(
        self, metadata: AppMetadata, artifacts: Sequence[FeedbackArtifact]
    ):
        """Receive a submission as the app's own metadata class.

        Args:
            metadata: The submission.
            artifacts: Its files.
        """


# The import path naming the handler.
HANDLER_PATH = f"{__name__}.FeedbackTestState.receive"
# The name of the handler's events.
EVENT_NAME = f"{FeedbackTestState.get_full_name()}.receive"


@pytest.fixture(autouse=True)
def no_handler_env(monkeypatch: pytest.MonkeyPatch):
    """Configure no feedback handler in the environment, and no Reflex Build app.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    for name in ("REFLEX_FEEDBACK_HANDLER", "REFLEX_APP_ID", "REFLEX_ACCESS_TOKEN"):
        monkeypatch.delenv(name, raising=False)


def _configure(mocker: MockerFixture, **kwargs: Any) -> Config:
    """Install a config for the plugin to read.

    Args:
        mocker: The pytest-mock fixture.
        kwargs: Config fields.

    Returns:
        The config.
    """
    config = Config(app_name="app", api_url="http://localhost:8000", **kwargs)
    mocker.patch("reflex_feedback.plugin.get_config", return_value=config)
    return config


def _app(api: Starlette, enqueue: Any = None, middleware: list | None = None) -> Any:
    """Stand in for the app the plugin adds its route and middleware to.

    Args:
        api: The app's Starlette app.
        enqueue: The event processor's enqueue.
        middleware: Collects the middleware added to the app.

    Returns:
        The stand-in.
    """
    return SimpleNamespace(
        _api=api,
        event_processor=SimpleNamespace(enqueue=enqueue),
        add_middleware=(middleware if middleware is not None else []).append,
    )


class _Backend:
    """The plugin's endpoint, behind a stand-in for the session middleware.

    The app's event processor is a stand-in too: it records each event, reading
    the files while the endpoint keeps them open, and fails the handler or
    returns its result when told to.
    """

    def __init__(self, mocker: MockerFixture, plugin: FeedbackPlugin):
        """Register the plugin's route on a backend.

        Args:
            mocker: The pytest-mock fixture.
            plugin: The plugin.
        """
        # Each enqueued event: the client token, the event name, the metadata's
        # class and its fields as JSON (times in ISO 8601), each artifact's
        # name, content and type, and the session.
        self.enqueued: list[
            tuple[str, str, type, Any, list[tuple[str, bytes, str]], Any]
        ] = []
        self.handler_error: Exception | None = None
        self.handler_result: Any = None
        # The events themselves, as enqueued.
        self.events: list[Event] = []
        self.middleware: list[Any] = []
        self.manager = SessionTokenManager("app", secrets=(b"s" * 32,))
        self.session: SessionToken | None = self.manager.create()
        self.client_token = self.manager.create_client_token(self.session)
        api = Starlette()
        plugin.post_compile(app=_app(api, self.enqueue, self.middleware))
        frozen = mocker.patch("reflex_feedback.plugin.datetime")
        frozen.now.return_value = RECEIVED_AT
        mocker.patch(
            "reflex_feedback.plugin.uuid.uuid4",
            return_value=SimpleNamespace(hex=SUBMISSION_ID),
        )

        async def with_session(scope, receive, send):
            scope["reflex.session"] = self.session
            await api(scope, receive, send)

        self.client = TestClient(with_session)

    async def enqueue(
        self, token: str, event: Event, *, session_token: Any
    ) -> asyncio.Future:
        """Record an event, as the event processor would run it.

        Args:
            token: The client token the event is for.
            event: The event.
            session_token: The session that sent it.

        Returns:
            A future of the handler, failed when ``handler_error`` is set, else
            resolved with ``handler_result``.
        """
        self.events.append(event)
        metadata = event.payload["metadata"]
        self.enqueued.append((
            token,
            event.name,
            type(metadata),
            json.loads(
                json.dumps(dataclasses.asdict(metadata), default=datetime.isoformat)
            ),
            [
                (a.filename, a.file.read(), a.content_type)
                for a in event.payload["artifacts"]
            ],
            session_token,
        ))
        future = asyncio.get_running_loop().create_future()
        if self.handler_error is None:
            future.set_result(self.handler_result)
        else:
            future.set_exception(self.handler_error)
        return future

    def send(
        self,
        files: list[tuple[str, tuple[str, bytes, str]]] = FILES,
        metadata: str = BODY,
        client_token: str | None = None,
    ):
        """Send a submission.

        Args:
            files: The form's files.
            metadata: The metadata field.
            client_token: The client token sent, the session's by default.

        Returns:
            The response.
        """
        return self.client.post(
            "/_reflex/feedback",
            data={"metadata": metadata},
            files=files,
            headers={
                "Reflex-Client-Token": self.client_token
                if client_token is None
                else client_token
            },
        )


@pytest.fixture
def backend(mocker: MockerFixture) -> _Backend:
    """A backend with the plugin's endpoint.

    Args:
        mocker: The pytest-mock fixture.

    Returns:
        The backend.
    """
    _configure(mocker)
    return _Backend(
        mocker, FeedbackPlugin(on_feedback_received=FeedbackTestState.receive)
    )


@pytest.mark.parametrize(
    "body",
    [
        BODY,
        json.dumps({
            **METADATA,
            "id": "f" * 32,
            "received_at": "2020-01-01T00:00:00+00:00",
        }),
    ],
)
def test_submission_dispatched_to_handler(backend: _Backend, body: str):
    """A session's submission is dispatched to the handler as an event of its tab.

    The backend gives it its id and time, replacing any the browser sent.
    """
    response = backend.send(metadata=body)
    assert response.status_code == 200
    assert response.json() == {"id": SUBMISSION_ID}

    expected = {
        **METADATA,
        "id": SUBMISSION_ID,
        "started_at": "2026-12-08T12:29:00+00:00",
        "received_at": "2026-12-08T12:30:15+00:00",
    }
    assert backend.enqueued == [
        (
            backend.client_token,
            EVENT_NAME,
            FeedbackMetadata,
            expected,
            [
                ("video-1.webm", b"video", "video/webm"),
                ("video-2.webm", b"second", "video/webm"),
                ("comment-1.webp", b"webp", "image/webp"),
            ],
            backend.session,
        )
    ]


@pytest.mark.parametrize(
    ("has_session", "client_token"),
    [(False, None), (True, ""), (True, "0" * 32 + "." + "0" * 32)],
)
def test_submission_requires_session_owning_token(
    backend: _Backend, has_session: bool, client_token: str | None
):
    """Without a session that owns the client token, nothing is dispatched."""
    if not has_session:
        backend.session = None
    response = backend.send(client_token=client_token)
    assert response.status_code == 403
    assert response.json() == {
        "detail": "Sending feedback requires a session of this app.",
        "refusal": "refused",
    }
    assert backend.enqueued == []


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        "[]",
        json.dumps({**METADATA, "recordings": None}),
        json.dumps({**METADATA, "recordings": []}),
        json.dumps({**METADATA, "comments": {}}),
        json.dumps({**METADATA, "comments": [{"id": "1", "frame": None}]}),
        json.dumps({**METADATA, "comments": [{"id": True, "frame": None}]}),
        json.dumps({**METADATA, "comments": [{"id": 1}, {"id": 1}]}),
        json.dumps({**METADATA, "comments": [{"id": 1, "frame": "x"}]}),
        json.dumps({
            **METADATA,
            "recordings": [
                {**METADATA["recordings"][0], "filename": "../video-1.webm"}
            ],
        }),
    ],
)
def test_submission_rejects_malformed_metadata(backend: _Backend, body: str):
    """Metadata without the shape the backend relies on is refused."""
    response = backend.send(metadata=body)
    assert response.status_code == 400
    assert response.json() == {
        "detail": "The feedback metadata is malformed.",
        "refusal": "refused",
    }
    assert backend.enqueued == []


@pytest.mark.parametrize(
    "files",
    [
        [("video-1", VIDEO), ("frame-1", FRAME)],
        [*FILES, ("frame-2", FRAME)],
        [*FILES, ("video-1", VIDEO)],
        [*FILES, ("video-3", VIDEO)],
    ],
)
def test_submission_requires_declared_files(
    backend: _Backend, files: list[tuple[str, tuple[str, bytes, str]]]
):
    """The submission holds the video and exactly the frames the metadata declares."""
    response = backend.send(files)
    assert response.status_code == 400
    assert response.json() == {
        "detail": "Expected the files ['frame-1', 'video-1', 'video-2'].",
        "refusal": "refused",
    }
    assert backend.enqueued == []


@pytest.mark.parametrize(
    ("files", "detail"),
    [
        (
            [
                ("video-1", ("v.gif", b"x", "image/gif")),
                ("video-2", SECOND_VIDEO),
                ("frame-1", FRAME),
            ],
            "video-1 must be one of ['video/mp4', 'video/webm'].",
        ),
        (
            [
                ("video-1", VIDEO),
                ("video-2", SECOND_VIDEO),
                ("frame-1", ("f.png", b"x", "image/png")),
            ],
            "frame-1 must be one of ['image/jpeg', 'image/webp'].",
        ),
        (
            [
                ("video-1", VIDEO),
                ("video-2", ("video-2.mp4", b"x", "video/mp4")),
                ("frame-1", FRAME),
            ],
            "video-2 must have the type of video-2.webm.",
        ),
    ],
)
def test_submission_rejects_unexpected_types(
    backend: _Backend, files: list[tuple[str, tuple[str, bytes, str]]], detail: str
):
    """The video and frames must be of the types the browser records."""
    response = backend.send(files)
    assert response.status_code == 415
    assert response.json() == {"detail": detail, "refusal": "refused"}
    assert backend.enqueued == []


def test_submission_rejects_large_upload(mocker: MockerFixture):
    """A submission larger than max_upload_size is refused before it is read."""
    _configure(mocker)
    backend = _Backend(
        mocker,
        FeedbackPlugin(on_feedback_received=HANDLER_PATH, max_upload_size=10),
    )
    response = backend.send()
    assert response.status_code == 413
    assert response.json() == {
        "detail": "The feedback is too large.",
        "refusal": "too_large",
    }
    assert backend.enqueued == []


def test_handler_failure_is_reported(backend: _Backend):
    """A failing handler answers 500, so the browser offers to retry."""
    backend.handler_error = RuntimeError("the store is down")
    response = backend.send()
    assert response.status_code == 500
    assert response.json() == {"detail": "The feedback could not be stored."}


@pytest.mark.parametrize(
    ("refusal", "status", "detail"),
    [
        ("not_accepting", 409, "The app is not accepting feedback now."),
        ("sign_in_required", 403, "Sending feedback requires signing in."),
        ("too_large", 413, "The feedback is too large."),
        ("refused", 422, "The feedback was refused."),
    ],
)
def test_handler_refusal_is_answered(
    backend: _Backend, refusal: Refusal, status: int, detail: str
):
    """A refusal the handler returns answers a 4xx naming it, which the browser tells the user."""
    backend.handler_result = _Refused(refusal)
    response = backend.send()
    assert response.status_code == status
    assert response.json() == {"detail": detail, "refusal": refusal}


async def test_socket_events_for_the_handler_are_dropped(backend: _Backend):
    """Only the endpoint calls the handler: an event for it from a tab's socket is dropped.

    Over the socket the metadata arrives as JSON, which only the endpoint builds
    into a ``FeedbackMetadata``, after checking the session and the files.
    """
    assert backend.send().status_code == 200
    [guard] = backend.middleware
    [sent] = backend.events
    forged = Event(
        name=EVENT_NAME,
        payload={"metadata": {**METADATA, "id": SUBMISSION_ID}, "artifacts": []},
    )
    other = Event(
        name=f"{FeedbackTestState.get_full_name()}.not_background",
        payload=forged.payload,
    )
    assert [
        await guard.preprocess(app=None, state=None, event=event)
        for event in (forged, sent, other)
    ] == [StateUpdate(), None, None]


def test_handler_resolved_from_path_and_environment(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """A handler may be given, or named by its import path in the plugin or the environment."""
    _configure(mocker)
    endpoint = mocker.spy(feedback, "_endpoint")
    app = _app(Starlette())
    FeedbackPlugin(on_feedback_received=FeedbackTestState.receive).post_compile(app=app)
    FeedbackPlugin(on_feedback_received=HANDLER_PATH).post_compile(app=app)
    monkeypatch.setenv("REFLEX_FEEDBACK_HANDLER", HANDLER_PATH)
    FeedbackPlugin().post_compile(app=app)
    assert [call.args[1:3] for call in endpoint.call_args_list] == [
        (EVENT_NAME, FeedbackMetadata)
    ] * 3


def test_reflex_build_handler_by_default_in_its_apps(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """An app Reflex Build runs sends its feedback there, unless it names a handler."""
    _configure(mocker)
    endpoint = mocker.spy(feedback, "_endpoint")
    app = _app(Starlette())
    monkeypatch.setenv("REFLEX_APP_ID", "5f0c5e0e-8f6a-4d57-9a55-3c1c1d7b6a01")
    monkeypatch.setenv("REFLEX_ACCESS_TOKEN", "app-token")
    FeedbackPlugin().post_compile(app=app)
    FeedbackPlugin(on_feedback_received=HANDLER_PATH).post_compile(app=app)
    monkeypatch.setenv("REFLEX_FEEDBACK_HANDLER", HANDLER_PATH)
    FeedbackPlugin().post_compile(app=app)
    assert [call.args[1:3] for call in endpoint.call_args_list] == [
        (f"{ReflexBuildFeedback.get_full_name()}.receive", FeedbackMetadata),
        (EVENT_NAME, FeedbackMetadata),
        (EVENT_NAME, FeedbackMetadata),
    ]


@pytest.mark.parametrize("variable", ["REFLEX_APP_ID", "REFLEX_ACCESS_TOKEN"])
def test_reflex_build_handler_needs_app_and_token(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch, variable: str
):
    """Without both the app's id and its token, the plugin has no handler."""
    _configure(mocker)
    monkeypatch.setenv(variable, "set")
    with pytest.raises(ConfigError) as error:
        FeedbackPlugin().post_compile(app=_app(Starlette()))
    assert str(error.value) == (
        "FeedbackPlugin needs an event handler to send feedback to: pass "
        "on_feedback_received or set REFLEX_FEEDBACK_HANDLER."
    )


@pytest.mark.parametrize("variable", ["REFLEX_APP_ID", "REFLEX_ACCESS_TOKEN"])
def test_named_reflex_build_handler_needs_app_and_token(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch, variable: str
):
    """Naming Reflex Build's handler outside an app it runs fails at startup."""
    _configure(mocker)
    monkeypatch.setenv(variable, "set")
    with pytest.raises(ConfigError) as error:
        FeedbackPlugin(on_feedback_received=ReflexBuildFeedback.receive).post_compile(
            app=_app(Starlette())
        )
    assert str(error.value) == (
        f"The feedback handler {ReflexBuildFeedback.get_full_name()}.receive sends "
        "feedback to Reflex Build, which needs REFLEX_APP_ID and "
        "REFLEX_ACCESS_TOKEN set."
    )


def test_submission_built_as_handlers_metadata_class(mocker: MockerFixture):
    """A handler annotated with a FeedbackMetadata subclass gets an instance of it."""
    _configure(mocker)
    backend = _Backend(
        mocker,
        FeedbackPlugin(on_feedback_received=FeedbackTestState.receive_app_metadata),
    )
    assert backend.send().status_code == 200
    ((_, name, metadata_type, *_),) = backend.enqueued
    assert (name, metadata_type) == (
        f"{FeedbackTestState.get_full_name()}.receive_app_metadata",
        AppMetadata,
    )


# Each handler the plugin refuses, and why.
_NOT_BACKGROUND = (
    "must be a background event handler of a state, defined with "
    "@rx.event(background=True)."
)
_WRONG_PARAMETERS = (
    "must take the parameters `metadata: FeedbackMetadata` and "
    "`artifacts: Sequence[FeedbackArtifact]`."
)


@pytest.mark.parametrize(
    ("handler", "message"),
    [
        (
            None,
            (
                "FeedbackPlugin needs an event handler to send feedback to: pass "
                "on_feedback_received or set REFLEX_FEEDBACK_HANDLER."
            ),
        ),
        (
            f"{__name__}.Missing.receive",
            (
                "FeedbackPlugin could not import the feedback handler "
                f"'{__name__}.Missing.receive': module '{__name__}' has no "
                "attribute 'Missing'"
            ),
        ),
        (
            "no_such_module.State.receive",
            (
                "FeedbackPlugin could not import the feedback handler "
                "'no_such_module.State.receive': No module named 'no_such_module'"
            ),
        ),
        (
            f"{__name__}.SUBMISSION_ID",
            f"The feedback handler '{__name__}.SUBMISSION_ID' {_NOT_BACKGROUND}",
        ),
        (
            f"{__name__}.FeedbackTestState.not_background",
            (
                f"The feedback handler '{__name__}.FeedbackTestState.not_background' "
                f"{_NOT_BACKGROUND}"
            ),
        ),
        (
            f"{__name__}.FeedbackTestState.no_artifacts",
            (
                f"The feedback handler '{__name__}.FeedbackTestState.no_artifacts' "
                f"{_WRONG_PARAMETERS}"
            ),
        ),
        (
            f"{__name__}.FeedbackTestState.untyped",
            (
                f"The feedback handler '{__name__}.FeedbackTestState.untyped' "
                f"{_WRONG_PARAMETERS}"
            ),
        ),
    ],
)
def test_backend_start_fails_without_usable_handler(
    mocker: MockerFixture, handler: str | None, message: str
):
    """A backend with the plugin does not start without a usable handler."""
    _configure(mocker)
    with pytest.raises(ConfigError) as error:
        FeedbackPlugin(on_feedback_received=handler).post_compile(app=_app(Starlette()))
    assert str(error.value) == message


def test_handler_module_missing_a_dependency(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """A module the handler's module imports being missing is reported as such.

    The missing module's name is a prefix of the handler's module name, but not
    a package it is in.
    """
    _configure(mocker)
    package = tmp_path / "feedback_app"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "feedbackstate.py").write_text("import feedback_app.feed\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "feedback_app", raising=False)
    path = "feedback_app.feedbackstate.State.receive"
    with pytest.raises(ConfigError) as error:
        FeedbackPlugin(on_feedback_received=path).post_compile(app=_app(Starlette()))
    assert str(error.value) == (
        f"FeedbackPlugin could not import the feedback handler {path!r}: "
        "No module named 'feedback_app.feed'"
    )


def _pre_compile(plugin: Plugin) -> None:
    """Run a plugin's pre-compile hook, as the compiler does before the contexts.

    Args:
        plugin: The plugin.
    """

    def add_save_task(task: Any, /, *args: Any, **kwargs: Any) -> None:
        pass

    plugin.pre_compile(
        add_save_task=add_save_task,
        add_modify_task=lambda *_args: None,
        radix_themes_plugin=None,
        unevaluated_pages=[],
    )


@pytest.mark.parametrize("source", ["plugin", "environment"])
def test_handler_state_in_compiled_state_schema(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    source: str,
):
    """The frontend is compiled for the state of a handler named by import path.

    The compiler writes the state schema after the pre-compile hooks, and the
    backend compares it with its own after the post-compile hooks: a state the
    backend only imports on start would tell every tab to reload.
    """
    _configure(mocker)
    package = tmp_path / f"feedback_{source}_app"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "handlers.py").write_text(
        "from collections.abc import Sequence\n"
        "import reflex as rx\n"
        "from reflex_feedback import FeedbackArtifact, FeedbackMetadata\n"
        "class HandlerState(rx.State):\n"
        "    @rx.event(background=True)\n"
        "    async def receive(\n"
        "        self, metadata: FeedbackMetadata, artifacts: Sequence[FeedbackArtifact]\n"
        "    ):\n"
        "        pass\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    path = f"{package.name}.handlers.HandlerState.receive"
    plugin = FeedbackPlugin(on_feedback_received=path if source == "plugin" else None)
    if source == "environment":
        monkeypatch.setenv("REFLEX_FEEDBACK_HANDLER", path)
    _pre_compile(plugin)
    compiled = rx.State._to_frontend_schema()
    plugin.post_compile(app=_app(Starlette()))
    assert rx.State._to_frontend_schema() == compiled


@pytest.mark.parametrize(
    "environment",
    [
        {},
        {
            "REFLEX_APP_ID": "5f0c5e0e-8f6a-4d57-9a55-3c1c1d7b6a01",
            "REFLEX_ACCESS_TOKEN": "app-token",
        },
    ],
    ids=["outside-reflex-build", "in-reflex-build"],
)
def test_reflex_build_handler_imported_before_compile(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch, environment: dict
):
    """With no handler named, the frontend is compiled for Reflex Build's state.

    The build may run without Reflex Build's variables, which only the deployed
    backend needs.
    """
    resolve = mocker.spy(feedback, "_resolve_handler")
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    _pre_compile(FeedbackPlugin())
    assert [call.args for call in resolve.call_args_list] == [
        ("reflex_feedback.reflex_build.ReflexBuildFeedback.receive",)
    ]
    assert resolve.spy_return == (ReflexBuildFeedback.receive, FeedbackMetadata)


def test_frontend_hooks(mocker: MockerFixture):
    """The plugin writes its module and configures it."""
    _configure(mocker, backend_path="/api")
    plugin = FeedbackPlugin(max_duration=90, microphone=False)
    assert plugin.get_static_assets() == [
        (Path("utils") / name, Path(feedback.__file__).with_name(name).read_text())
        for name in ("feedback.js", "feedback_controls.js", "feedback.css")
    ]
    assert plugin.update_env_json() == {
        "FEEDBACK": {
            "endpoint": "http://localhost:8000/api/_reflex/feedback",
            "max_duration": 90,
            "microphone": False,
        }
    }


def feedback_ui() -> rx.Component:
    """A feedback UI of the app's own.

    Returns:
        The UI.
    """
    return rx.el.button("Tell us", on_click=recorder.start)


def _compile_pages(
    mocker: MockerFixture,
    plugin: FeedbackPlugin,
    style: dict | None = None,
    plugins: tuple[Plugin, ...] = (),
) -> dict[tuple[int, str], rx.Component]:
    """Run the plugin's hook on two pages of an app, as the compiler does.

    Args:
        mocker: The pytest-mock fixture.
        plugin: The plugin.
        style: The app's style.
        plugins: The other plugins of the app.

    Returns:
        The app wraps the pages brought.
    """
    context = SimpleNamespace(
        app=SimpleNamespace(style=style or {}),
        app_wrap_components={},
        hooks=CompilerHooks(plugins=plugins),
    )
    for route in ("/", "/other"):
        page_ctx = PageContext(name="page", route=route, root_component=mocker.Mock())
        plugin.compile_page(page_ctx, compile_context=context)
        context.app_wrap_components.update(page_ctx.app_wrap_components)
    return context.app_wrap_components


@pytest.mark.parametrize("app_ui", [feedback_ui, f"{__name__}.feedback_ui"])
def test_app_ui_replaces_default(mocker: MockerFixture, app_ui: Any):
    """The app's UI, given or named by its import path, is shown with the app's style."""
    wraps = _compile_pages(
        mocker, FeedbackPlugin(ui=app_ui), {rx.el.button: {"color": "red"}}
    )
    assert {key: str(wrap) for key, wrap in wraps.items()} == {
        (0, "FeedbackUI"): (
            'jsx(Fragment,{},jsx(FeedbackRoot,{},jsx("button",'
            '{css:({ ["color"] : "red" }),'
            'onClick:((_e) => (startFeedback(_e)))},"Tell us")))'
        )
    }


def test_default_ui(mocker: MockerFixture):
    """Without a UI of the app's own, the plugin shows the default one."""
    ((_, wrap),) = _compile_pages(mocker, FeedbackPlugin()).items()
    expected = FeedbackPlugin(ui=ui.feedback_ui)._root._add_style_recursive({})
    assert str(wrap) == f"jsx(Fragment,{{}},{expected})"


def test_ui_created_once_per_app(mocker: MockerFixture):
    """Compiling the pages and starting the backend create the UI once.

    A state the UI defines as it is created is then the same in both. A backend
    that starts without compiling creates the UI as well.
    """
    _configure(mocker)
    create = mocker.Mock(side_effect=feedback_ui)
    compiled = FeedbackPlugin(on_feedback_received=HANDLER_PATH, ui=create)
    _compile_pages(mocker, compiled)
    compiled.post_compile(app=_app(Starlette()))
    assert create.call_count == 1

    started = FeedbackPlugin(on_feedback_received=HANDLER_PATH, ui=create)
    started.post_compile(app=_app(Starlette()))
    assert create.call_count == 2


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        (
            f"{__name__}.no_such_ui",
            f"module '{__name__}' has no attribute 'no_such_ui'",
        ),
        ("", "No module named ''"),
    ],
)
def test_missing_ui(mocker: MockerFixture, path: str, reason: str):
    """A UI that cannot be imported fails the compile, naming it."""
    with pytest.raises(ConfigError) as error:
        _compile_pages(mocker, FeedbackPlugin(ui=path))
    assert str(error.value) == (
        f"FeedbackPlugin could not import the feedback UI {path!r}: {reason}"
    )


@pytest.mark.parametrize(
    ("create", "enabled"),
    [
        (lambda: rx.match(recorder.status, ("idle", rx.button("Go")), rx.el.p()), True),
        (feedback_ui, False),
    ],
)
def test_radix_component_in_ui_enables_radix(
    mocker: MockerFixture, create: Any, enabled: bool
):
    """A UI with a Radix component turns Radix Themes on, as a page with one does."""
    deprecate = mocker.patch("reflex_components_radix.plugin.console.deprecate")
    radix = rx.plugins.RadixThemesPlugin.create_implicit()
    _compile_pages(mocker, FeedbackPlugin(ui=create), plugins=(radix,))
    assert radix.enabled is enabled
    assert [call.kwargs["feature_name"] for call in deprecate.call_args_list] == (
        ["Implicit Radix Themes enablement"] if enabled else []
    )
