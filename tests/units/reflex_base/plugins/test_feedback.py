"""Tests for the feedback plugin: its compile hooks and its backend endpoints."""

import contextlib
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from pytest_mock import MockerFixture
from reflex_base.config import Config
from reflex_base.plugins import feedback
from reflex_base.plugins.compiler import PageContext
from reflex_base.plugins.feedback import (
    FeedbackArtifact,
    FeedbackMetadata,
    FeedbackPlugin,
    decode_upload_token,
    encode_upload_token,
)
from reflex_base.session import SessionToken, SessionTokenManager
from reflex_base.utils.exceptions import ConfigError
from reflex_base.utils.imports import ImportVar
from starlette.applications import Starlette
from starlette.testclient import TestClient

KEY = "k" * 32
OLD_KEY = "o" * 32
RECEIVED_AT = datetime(2026, 12, 8, 12, 30, 15, tzinfo=UTC)
METADATA = {
    "started_at": "2026-12-08T12:29:00.000Z",
    "duration_ms": 75000,
    "page": {
        "url": "http://localhost:3000/",
        "title": "App",
        "user_agent": "test",
        "viewport": {"width": 1200, "height": 800},
        "device_pixel_ratio": 2,
    },
    "recording": {
        "mime_type": "video/webm;codecs=vp9,opus",
        "size": 5,
        "microphone": True,
        "tab_audio": False,
    },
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
VIDEO = ("video.webm", b"video", "video/webm;codecs=vp9,opus")
FRAME = ("comment-1.webp", b"webp", "image/webp")
# What the handler got: the metadata, each artifact's name, content and type,
# and the cookies.
Received = tuple[FeedbackMetadata, list[tuple[str, bytes, str]], dict[str, str]]


@pytest.fixture(autouse=True)
def secret_key(monkeypatch: pytest.MonkeyPatch):
    """Sign with a fixed key ring.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_SECRET_KEY", KEY)
    monkeypatch.delenv("REFLEX_FEEDBACK_HANDLER", raising=False)


def _app(api: Starlette) -> Any:
    """Stand in for the app the plugin adds its routes to.

    Args:
        api: The app's Starlette app.

    Returns:
        The stand-in.
    """
    return SimpleNamespace(_api=api, set_contexts=contextlib.nullcontext)


def _configure(mocker: MockerFixture, **kwargs: Any) -> Config:
    """Install a config for the plugin to read.

    Args:
        mocker: The pytest-mock fixture.
        kwargs: Config fields.

    Returns:
        The config.
    """
    config = Config(app_name="app", api_url="http://localhost:8000", **kwargs)
    mocker.patch("reflex_base.plugins.feedback.get_config", return_value=config)
    return config


class _FakeRedis:
    """Stands in for the app's redis client, for the one command the plugin sends."""

    def __init__(self):
        """Start with no keys."""
        self.keys: dict[str, tuple[Any, int]] = {}

    async def set(self, name: str, value: Any, *, nx: bool, exat: int) -> bool | None:
        """Set a key that expires at a unix time, only if it is not set.

        Args:
            name: The key.
            value: Its value.
            nx: Must be True: the plugin only sets missing keys.
            exat: When the key expires.

        Returns:
            True when the key was set, None when it existed.
        """
        assert nx
        if name in self.keys:
            return None
        self.keys[name] = (value, exat)
        return True


class _Backend:
    """The plugin's endpoints, behind a stand-in for the session middleware."""

    def __init__(
        self,
        mocker: MockerFixture,
        plugin: FeedbackPlugin,
        redis: _FakeRedis | None = None,
    ):
        """Register the plugin's routes on a backend.

        Args:
            mocker: The pytest-mock fixture.
            plugin: The plugin.
            redis: The app's redis client, None for an app without redis.
        """
        self.received: list[Received] = []
        self.manager = SessionTokenManager("app", secrets=(b"s" * 32,))
        self.session: SessionToken | None = self.manager.create()
        self.client_token = self.manager.create_client_token(self.session)
        api = Starlette()
        mocker.patch("reflex.utils.prerequisites.get_redis", return_value=redis)
        plugin.post_compile(app=_app(api))
        frozen = mocker.patch("reflex_base.plugins.feedback.datetime")
        frozen.now.return_value = RECEIVED_AT

        async def with_session(scope, receive, send):
            scope["reflex.session"] = self.session
            await api(scope, receive, send)

        self.client = TestClient(with_session)

    async def handler(
        self,
        metadata: FeedbackMetadata,
        artifacts: Sequence[FeedbackArtifact],
        cookies: Mapping[str, str],
    ) -> None:
        """Record a submission, reading its files before they are deleted.

        Args:
            metadata: The submission.
            artifacts: Its files.
            cookies: The upload request's cookies.
        """
        self.received.append((
            metadata,
            [(a.filename, a.file.read(), a.content_type) for a in artifacts],
            dict(cookies),
        ))

    def request_upload(self, body: str = BODY, client_token: str | None = None):
        """Ask for an upload URL.

        Args:
            body: The metadata.
            client_token: The client token sent, the session's by default.

        Returns:
            The response.
        """
        return self.client.post(
            "/_reflex/feedback",
            content=body,
            headers={
                "Content-Type": "application/json",
                "Reflex-Client-Token": self.client_token
                if client_token is None
                else client_token,
            },
        )

    def upload(
        self,
        url: str,
        files: list[tuple[str, tuple[str, bytes, str]]],
        metadata: str = BODY,
    ):
        """Send a submission's files.

        Args:
            url: The upload URL.
            files: The form's files.
            metadata: The metadata field.

        Returns:
            The response.
        """
        return self.client.post(url, data={"metadata": metadata}, files=files)

    def upload_url(self) -> str:
        """Get an upload URL for the standard metadata.

        Returns:
            The URL.
        """
        response = self.request_upload()
        assert response.status_code == 200
        return response.json()["upload_url"]


@pytest.fixture
def backend(mocker: MockerFixture) -> _Backend:
    """A backend with the plugin's endpoints.

    Args:
        mocker: The pytest-mock fixture.

    Returns:
        The backend.
    """
    _configure(mocker)
    plugin = FeedbackPlugin(on_feedback_received=lambda *args: backend.handler(*args))
    backend = _Backend(mocker, plugin)
    return backend


def test_upload_token_round_trip_and_rotation(monkeypatch: pytest.MonkeyPatch):
    """Tokens verify under any key of the ring, and not once tampered with or expired."""
    claims = {"sub": "a", "exp": 4102444800}
    token = encode_upload_token(claims)
    assert decode_upload_token(token) == claims
    body, _, signature = token.partition(".")
    assert decode_upload_token(f"{body}x.{signature}") is None
    assert decode_upload_token(f"{body}.{signature[:-2]}") is None
    assert decode_upload_token("") is None
    assert decode_upload_token(encode_upload_token({"exp": 1})) is None

    # A token signed before a key rotation still verifies; one signed by a
    # retired key does not.
    monkeypatch.setenv("REFLEX_SECRET_KEY", f"{OLD_KEY},{KEY}")
    assert decode_upload_token(token) == claims
    monkeypatch.setenv("REFLEX_SECRET_KEY", OLD_KEY)
    assert decode_upload_token(token) is None


def test_submission_reaches_handler(backend: _Backend):
    """A session's metadata, files and cookies reach the handler with the backend's fields."""
    backend.client.cookies.set("id_token", "the-id-token")
    response = backend.request_upload()
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    url = response.json()["upload_url"]
    assert url.startswith("/_reflex/feedback/upload?token=")

    uploaded = backend.upload(url, [("video", VIDEO), ("frame-1", FRAME)])
    assert uploaded.status_code == 200
    submission_id = uploaded.json()["id"]
    claims = decode_upload_token(url.partition("token=")[2])
    assert claims is not None

    expected = json.loads(BODY)
    expected["recording"]["filename"] = "video.webm"
    expected["comments"][0]["frame"]["filename"] = "comment-1.webp"
    expected.update(
        id=submission_id,
        received_at="2026-12-08T12:30:15+00:00",
        session_id=backend.session.id if backend.session else None,
        client_token=backend.client_token,
    )
    assert backend.received == [
        (
            expected,
            [
                ("video.webm", b"video", "video/webm"),
                ("comment-1.webp", b"webp", "image/webp"),
            ],
            {"id_token": "the-id-token"},
        )
    ]
    assert claims == {
        "sub": submission_id,
        "sid": expected["session_id"],
        "tok": backend.client_token,
        "mh": claims["mh"],
        "exp": claims["exp"],
    }


@pytest.mark.parametrize(
    ("has_session", "client_token"),
    [(False, None), (True, ""), (True, "0" * 32 + "." + "0" * 32)],
)
def test_upload_url_requires_session_owning_token(
    backend: _Backend, has_session: bool, client_token: str | None
):
    """Without a session that owns the client token, no upload URL is handed out."""
    if not has_session:
        backend.session = None
    response = backend.request_upload(client_token=client_token)
    assert response.status_code == 403
    assert response.json() == {
        "detail": "Sending feedback requires a session of this app."
    }


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        "[]",
        json.dumps({**METADATA, "recording": None}),
        json.dumps({**METADATA, "comments": {}}),
        json.dumps({**METADATA, "comments": [{"id": "1", "frame": None}]}),
        json.dumps({**METADATA, "comments": [{"id": True, "frame": None}]}),
        json.dumps({**METADATA, "comments": [{"id": 1}, {"id": 1}]}),
        json.dumps({**METADATA, "comments": [{"id": 1, "frame": "x"}]}),
    ],
)
def test_upload_url_rejects_malformed_metadata(backend: _Backend, body: str):
    """Metadata without the shape the upload relies on is refused."""
    response = backend.request_upload(body)
    assert response.status_code == 400
    assert response.json() == {"detail": "The feedback metadata is malformed."}


def test_upload_url_rejects_large_metadata(backend: _Backend):
    """Metadata larger than the limit is refused before it is parsed."""
    response = backend.request_upload(" " * (feedback.MAX_METADATA_SIZE + 1))
    assert response.status_code == 413
    assert response.json() == {"detail": "The feedback metadata is too large."}


def test_upload_rejects_other_session(backend: _Backend):
    """An upload URL works only for the session it was signed for."""
    url = backend.upload_url()
    backend.session = backend.manager.create()
    response = backend.upload(url, [("video", VIDEO), ("frame-1", FRAME)])
    assert response.status_code == 403
    assert response.json() == {"detail": "The upload URL is invalid or expired."}
    assert backend.received == []


def test_upload_url_works_once(backend: _Backend):
    """A used upload URL is refused, even when the first upload failed."""
    url = backend.upload_url()
    assert backend.upload(url, [("video", VIDEO)]).status_code == 400
    response = backend.upload(url, [("video", VIDEO), ("frame-1", FRAME)])
    assert response.status_code == 403
    assert response.json() == {"detail": "The upload URL was already used."}
    assert backend.received == []


def test_used_upload_urls_shared_through_redis(mocker: MockerFixture):
    """With redis, a used upload URL is marked there until it expires, for every worker."""
    _configure(mocker)
    redis = _FakeRedis()
    plugin = FeedbackPlugin(on_feedback_received=lambda *args: backend.handler(*args))
    backend = _Backend(mocker, plugin, redis)
    url = backend.upload_url()
    files = [("video", VIDEO), ("frame-1", FRAME)]
    assert backend.upload(url, files).status_code == 200
    response = backend.upload(url, files)
    assert response.status_code == 403
    assert response.json() == {"detail": "The upload URL was already used."}
    claims = decode_upload_token(url.partition("token=")[2])
    assert claims is not None
    assert redis.keys == {f"reflex:feedback-upload:{claims['sub']}": (1, claims["exp"])}
    assert len(backend.received) == 1


async def test_used_upload_urls_forgotten_once_expired(mocker: MockerFixture):
    """Without redis, the process forgets a used URL once it has expired."""
    spent = feedback._SpentUploads(None)
    clock = mocker.patch("reflex_base.plugins.feedback.time.time", return_value=100)
    assert await spent.spend("a", 110)
    assert await spent.spend("b", 120)
    assert not await spent.spend("a", 110)
    clock.return_value = 110
    assert await spent.spend("c", 130)
    assert spent._spent == {"b", "c"}
    assert spent._expiries == [(120, "b"), (130, "c")]


def test_upload_rejects_expired_url(backend: _Backend, mocker: MockerFixture):
    """An upload URL stops working once it expires."""
    url = backend.upload_url()
    mocker.patch("reflex_base.plugins.feedback.time.time", return_value=4102444800)
    response = backend.upload(url, [("video", VIDEO), ("frame-1", FRAME)])
    assert response.status_code == 403
    assert response.json() == {"detail": "The upload URL is invalid or expired."}


def test_upload_rejects_changed_metadata(backend: _Backend):
    """The upload must carry the metadata the URL was signed for."""
    url = backend.upload_url()
    changed = json.dumps({**METADATA, "comments": []})
    response = backend.upload(url, [("video", VIDEO)], metadata=changed)
    assert response.status_code == 400
    assert response.json() == {
        "detail": "The metadata differs from the metadata signed."
    }


@pytest.mark.parametrize(
    "files",
    [
        [("video", VIDEO)],
        [("video", VIDEO), ("frame-1", FRAME), ("frame-2", FRAME)],
        [("video", VIDEO), ("video", VIDEO), ("frame-1", FRAME)],
    ],
)
def test_upload_requires_declared_files(
    backend: _Backend, files: list[tuple[str, tuple[str, bytes, str]]]
):
    """The upload holds the video and exactly the frames the metadata declares."""
    response = backend.upload(backend.upload_url(), files)
    assert response.status_code == 400
    assert response.json() == {"detail": "Expected the files ['frame-1', 'video']."}


@pytest.mark.parametrize(
    ("files", "detail"),
    [
        (
            [("video", ("v.gif", b"x", "image/gif")), ("frame-1", FRAME)],
            "video must be one of ['video/mp4', 'video/webm'].",
        ),
        (
            [("video", VIDEO), ("frame-1", ("f.png", b"x", "image/png"))],
            "frame-1 must be one of ['image/jpeg', 'image/webp'].",
        ),
    ],
)
def test_upload_rejects_unexpected_types(
    backend: _Backend, files: list[tuple[str, tuple[str, bytes, str]]], detail: str
):
    """The video and frames must be of the types the browser records."""
    response = backend.upload(backend.upload_url(), files)
    assert response.status_code == 415
    assert response.json() == {"detail": detail}


def test_upload_rejects_large_upload(mocker: MockerFixture):
    """An upload larger than max_upload_size is refused."""
    _configure(mocker)
    plugin = FeedbackPlugin(
        on_feedback_received=lambda *args: backend.handler(*args), max_upload_size=10
    )
    backend = _Backend(mocker, plugin)
    response = backend.upload(backend.upload_url(), [("video", VIDEO)])
    assert response.status_code == 413
    assert response.json() == {"detail": "The feedback is too large."}


def test_handler_failure_is_reported(mocker: MockerFixture):
    """A failing handler answers 500, so the browser offers to retry."""
    _configure(mocker)

    async def fail(*args: Any) -> None:  # noqa: RUF029
        raise RuntimeError

    backend = _Backend(mocker, FeedbackPlugin(on_feedback_received=fail))
    response = backend.upload(
        backend.upload_url(), [("video", VIDEO), ("frame-1", FRAME)]
    )
    assert response.status_code == 500
    assert response.json() == {"detail": "The feedback could not be stored."}


async def handler_by_path(
    metadata: FeedbackMetadata,
    artifacts: Sequence[FeedbackArtifact],
    cookies: Mapping[str, str],
) -> None:
    """A handler named by its import path.

    Args:
        metadata: The submission.
        artifacts: Its files.
        cookies: The upload request's cookies.
    """


async def _plain(metadata, artifacts, cookies): ...


async def _with_state(metadata, artifacts, cookies, *, state): ...


async def _with_kwargs(metadata, artifacts, cookies, **kwargs): ...


async def _with_positional_state(metadata, artifacts, cookies, state, /): ...


@pytest.mark.parametrize(
    ("handler", "accepts"),
    [
        (_plain, False),
        (lambda *args: None, False),
        (_with_state, True),
        (_with_kwargs, True),
        (_with_positional_state, False),
    ],
)
def test_state_passed_only_to_handlers_taking_it(handler: Any, accepts: bool):
    """Only a handler with a ``state`` keyword parameter is given the state."""
    assert feedback._accepts_state(handler) is accepts


def test_handler_resolved_from_path_and_environment(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """A handler may be an import path, given to the plugin or in the environment."""
    _configure(mocker)
    path = f"{__name__}.handler_by_path"
    resolve = mocker.spy(feedback, "_endpoints")
    FeedbackPlugin(on_feedback_received=path).post_compile(app=_app(Starlette()))
    monkeypatch.setenv("REFLEX_FEEDBACK_HANDLER", path)
    FeedbackPlugin().post_compile(app=_app(Starlette()))
    assert [call.args[1] for call in resolve.call_args_list] == [
        handler_by_path,
        handler_by_path,
    ]


@pytest.mark.parametrize(
    ("handler", "message"),
    [
        (
            None,
            (
                "FeedbackPlugin needs a function to send feedback to: pass "
                "on_feedback_received or set REFLEX_FEEDBACK_HANDLER."
            ),
        ),
        (
            f"{__name__}.missing",
            (
                f"FeedbackPlugin could not import the feedback handler "
                f"'{__name__}.missing': module '{__name__}' has no attribute 'missing'"
            ),
        ),
        (
            f"{__name__}.KEY",
            f"The feedback handler '{__name__}.KEY' is not callable.",
        ),
    ],
)
def test_backend_start_fails_without_handler(
    mocker: MockerFixture, handler: str | None, message: str
):
    """A backend with the plugin does not start without a usable handler."""
    _configure(mocker)
    with pytest.raises(ConfigError) as error:
        FeedbackPlugin(on_feedback_received=handler).post_compile(app=_app(Starlette()))
    assert str(error.value) == message


def test_frontend_hooks(mocker: MockerFixture):
    """The plugin wraps every page in the launcher and configures it in env.json."""
    _configure(mocker, backend_path="/api")
    plugin = FeedbackPlugin(max_duration=90, microphone=False)
    page_ctx = PageContext(name="index", route="/", root_component=mocker.Mock())
    plugin.compile_page(page_ctx)
    ((key, launcher),) = page_ctx.app_wrap_components.items()
    assert key == (1, "FeedbackLauncher")
    assert str(launcher) == "jsx(FeedbackLauncher,{},)"
    assert launcher._get_imports() == {
        "$/utils/feedback": [ImportVar(tag="FeedbackLauncher")]
    }
    assert plugin.update_env_json() == {
        "FEEDBACK": {
            "endpoint": "http://localhost:8000/api/_reflex/feedback",
            "max_duration": 90,
            "microphone": False,
        }
    }


def test_disabled_plugin_does_nothing(mocker: MockerFixture):
    """Listed in disable_plugins, the plugin adds no button, settings or routes."""
    _configure(mocker, disable_plugins=[FeedbackPlugin])
    plugin = FeedbackPlugin()
    page_ctx = PageContext(name="index", route="/", root_component=mocker.Mock())
    plugin.compile_page(page_ctx)
    api = Starlette()
    plugin.post_compile(app=_app(api))
    assert page_ctx.app_wrap_components == {}
    assert plugin.update_env_json() is None
    assert api.routes == []
