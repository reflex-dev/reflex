"""Feedback plugin: users record the app with comments pinned to the page.

Every page gets a "Feedback" button. It records the current tab, with the
user's microphone when they allow it, while a toolbar lets them draw boxes over
the page and write a note for each. When they stop, the browser POSTs one
multipart form to the app's backend: ``metadata`` (JSON), ``video``, and
``frame-<comment id>`` for each comment's frame. The request carries the
session cookie and the tab's ``Reflex-Client-Token``, so only a session that
owns the tab can send it, and the backend dispatches the submission to the
background event handler named by ``on_feedback_received``, as an event of that
tab.
"""

from __future__ import annotations

import dataclasses
import importlib
import inspect
import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import IO, TYPE_CHECKING, Any, NamedTuple, TypedDict, TypeGuard

from reflex_base.components.component import Component
from reflex_base.config import get_config
from reflex_base.environment import environment
from reflex_base.event import Event, EventCallback, EventHandler
from reflex_base.utils.exceptions import ConfigError
from reflex_base.utils.format import format_event_handler

from .base import Plugin

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.responses import Response
    from typing_extensions import Unpack

    from reflex.app import App
    from reflex_base.plugins.base import CommonContext, PostCompileContext
    from reflex_base.plugins.compiler import PageContext

FEEDBACK_ENDPOINT = "/_reflex/feedback"
MAX_METADATA_SIZE = 1 << 20
VIDEO_TYPES = {"video/webm": "webm", "video/mp4": "mp4"}
FRAME_TYPES = {"image/webp": "webp", "image/jpeg": "jpg"}
# The form fields: the metadata, the video, and each comment's frame.
METADATA_FIELD = "metadata"
VIDEO_FIELD = "video"
FRAME_FIELD_PREFIX = "frame-"
# The parameters the feedback event handler receives.
_HANDLER_PARAMS = ("metadata", "artifacts")
# The most files a submission may hold: the video and a frame for each comment.
_MAX_FILES = 1000
# Wraps every page, just inside the app's providers.
_WRAP_KEY = (1, "FeedbackLauncher")


class FeedbackRect(TypedDict):
    """A comment's box, in document pixels when it was drawn."""

    x: int
    y: int
    width: int
    height: int


class FeedbackSize(TypedDict):
    """A width and height in CSS pixels."""

    width: int
    height: int


class FeedbackAnchor(TypedDict):
    """The page element a comment's box moved with, and the box's offset from it."""

    selector: str
    x: int
    y: int


class FeedbackFrame(TypedDict):
    """The recording's frame when the user finished writing a comment."""

    # The artifact holding the image.
    filename: str
    time_ms: int
    # The note's text in the image.
    text: str
    width: int
    height: int
    mime_type: str
    size: int


class FeedbackComment(TypedDict):
    """A box the user drew over the page, with their note."""

    id: int
    # When the box was drawn, from the start of the recording.
    time_ms: int
    text: str
    url: str
    rect: FeedbackRect
    viewport: FeedbackSize
    anchor: FeedbackAnchor
    frame: FeedbackFrame | None


class FeedbackPage(TypedDict):
    """The page the recording started on."""

    url: str
    title: str
    user_agent: str
    viewport: FeedbackSize
    device_pixel_ratio: float


class FeedbackRecording(TypedDict):
    """The recorded video."""

    # The artifact holding the video.
    filename: str
    mime_type: str
    size: int
    # Whether the user's microphone was recorded.
    microphone: bool
    # Whether the tab's own sound was recorded.
    tab_audio: bool


class FeedbackNavigation(TypedDict):
    """A page the user moved to while recording."""

    time_ms: int
    url: str


class FeedbackMetadata(TypedDict):
    """A feedback submission.

    The backend sets ``id``, ``received_at`` and the ``filename`` of the
    recording and frames. The browser reports the rest, and the backend only
    checks its shape where it relies on it.
    """

    id: str
    received_at: str
    started_at: str
    duration_ms: int
    page: FeedbackPage
    recording: FeedbackRecording
    navigations: list[FeedbackNavigation]
    comments: list[FeedbackComment]


class FeedbackArtifact(NamedTuple):
    """A file of a feedback submission: the video, or a comment's frame.

    ``file`` is a temporary file, kept in memory up to 1 MiB and on disk past
    that, and deleted once the event handler returns. Its reads block, so read
    a large one in a thread, or pass it to a client that streams it.
    """

    filename: str
    file: IO[bytes]
    content_type: str


class _FeedbackLauncher(Component):
    """Renders the app and the button that starts recording feedback."""

    library = "$/utils/feedback"
    tag = "FeedbackLauncher"


def _well_formed(metadata: Any) -> TypeGuard[dict[str, Any]]:
    """Check the parts of browser-sent metadata the backend relies on.

    Args:
        metadata: The decoded JSON.

    Returns:
        Whether it has a ``recording`` object and a list of ``comments``, each
        with a distinct integer ``id`` and a ``frame`` that is an object or null.
    """
    if not isinstance(metadata, dict) or not isinstance(
        metadata.get("recording"), dict
    ):
        return False
    comments = metadata.get("comments")
    if not isinstance(comments, list):
        return False
    ids = set()
    for comment in comments:
        if (
            not isinstance(comment, dict)
            or type(comment.get("id")) is not int
            or comment["id"] in ids
            or not isinstance(comment.get("frame"), dict | None)
        ):
            return False
        ids.add(comment["id"])
    return True


def _import_path(path: str) -> Any:
    """Import the object an import path names, such as ``app.state.State.handler``.

    Args:
        path: Module names, then attribute names, joined by dots.

    Returns:
        The object.

    Raises:
        ImportError: When no prefix of the path is a module.
        AttributeError: When the module has no such attribute.
    """
    parts = path.split(".")
    for split in range(len(parts) - 1, 0, -1):
        module_name = ".".join(parts[:split])
        try:
            resolved = importlib.import_module(module_name)
        except ModuleNotFoundError as error:
            # A module the named one imports being missing is the real error.
            if error.name is None or not module_name.startswith(error.name):
                raise
            continue
        for name in parts[split:]:
            resolved = getattr(resolved, name)
        return resolved
    msg = f"No module named {parts[0]!r}"
    raise ImportError(msg)


def _resolve_handler(handler: EventHandler | EventCallback | str) -> EventHandler:
    """Get the configured feedback event handler, checking that it can take feedback.

    Args:
        handler: The handler, or its import path such as
            ``"my_app.state.FeedbackState.receive"``.

    Returns:
        The handler.

    Raises:
        ConfigError: When the handler cannot be imported, or is not a background
            event handler taking ``metadata`` and ``artifacts``.
    """
    if isinstance(handler, str):
        try:
            resolved = _import_path(handler)
        except (ImportError, AttributeError, ValueError) as error:
            msg = f"FeedbackPlugin could not import the feedback handler {handler!r}: {error}"
            raise ConfigError(msg) from error
    else:
        resolved = handler
    if not isinstance(resolved, EventHandler) or not resolved.is_background:
        msg = (
            f"The feedback handler {handler!r} must be a background event handler "
            "of a state, defined with @rx.event(background=True)."
        )
        raise ConfigError(msg)
    parameters = inspect.signature(resolved.fn).parameters
    if any(name not in parameters for name in _HANDLER_PARAMS):
        msg = (
            f"The feedback handler {handler!r} must take the parameters "
            "`metadata` and `artifacts`."
        )
        raise ConfigError(msg)
    return resolved


@dataclasses.dataclass(kw_only=True, frozen=True)
class FeedbackPlugin(Plugin):
    """Lets users record the app and pin comments to the page, as feedback.

    Enable it in ``rxconfig.py``, or for a deployment with
    ``REFLEX_EXTRA_PLUGINS=reflex.plugins.FeedbackPlugin``. Listing it in
    ``disable_plugins`` (or ``REFLEX_DISABLE_PLUGINS``) turns it off even when
    ``rxconfig.py`` configures it.
    """

    # The background event handler each submission is dispatched to, as an
    # event of the tab that sent it. When unset, REFLEX_FEEDBACK_HANDLER names
    # it. A string is an import path, read when the backend starts, so the
    # handler may live in the app's own module.
    on_feedback_received: EventHandler | EventCallback | str | None = None
    # Seconds after which a recording stops and is submitted on its own.
    max_duration: int = 600
    # Whether to ask for the microphone, so users can narrate.
    microphone: bool = True
    # The largest submission the backend accepts, in bytes. The backend spools
    # each file to disk past 1 MiB.
    max_upload_size: int = 512 << 20

    def _enabled(self) -> bool:
        """Whether the config leaves the plugin on.

        Returns:
            False when ``disable_plugins`` lists the plugin's type.
        """
        return not any(
            isinstance(self, disabled) for disabled in get_config().disable_plugins
        )

    def compile_page(self, page_ctx: PageContext, /, **kwargs: Any) -> None:
        """Render the feedback button around every page, so it survives navigation.

        Args:
            page_ctx: The page being compiled.
            kwargs: The compiler's context.
        """
        if self._enabled():
            page_ctx.app_wrap_components[_WRAP_KEY] = _FeedbackLauncher.create()

    def update_env_json(
        self, **context: Unpack[CommonContext]
    ) -> dict[str, Any] | None:
        """Tell the browser where to send feedback and how to record it.

        Args:
            context: The context for the plugin.

        Returns:
            The ``FEEDBACK`` entry the feedback module reads.
        """
        if not self._enabled():
            return None
        config = get_config()
        return {
            "FEEDBACK": {
                "endpoint": config.api_url
                + config.prepend_backend_path(FEEDBACK_ENDPOINT),
                "max_duration": self.max_duration,
                "microphone": self.microphone,
            }
        }

    def post_compile(self, **context: Unpack[PostCompileContext]) -> None:
        """Add the feedback endpoint to the backend.

        Args:
            context: The context for the plugin.

        Raises:
            ConfigError: When no usable feedback handler is configured.
        """
        app = context["app"]
        if app._api is None or not self._enabled():
            return
        handler = self.on_feedback_received or environment.REFLEX_FEEDBACK_HANDLER.get()
        if handler is None:
            msg = (
                "FeedbackPlugin needs an event handler to send feedback to: pass "
                "on_feedback_received or set REFLEX_FEEDBACK_HANDLER."
            )
            raise ConfigError(msg)
        app._api.add_route(
            get_config().prepend_backend_path(FEEDBACK_ENDPOINT),
            _endpoint(
                app,
                format_event_handler(_resolve_handler(handler)),
                max_upload_size=self.max_upload_size,
            ),
            methods=["POST"],
        )


def _endpoint(
    app: App, event_name: str, *, max_upload_size: int
) -> Callable[[Request], Awaitable[Response]]:
    """Create the endpoint that receives feedback.

    Args:
        app: The app, whose event processor runs the handler.
        event_name: The name of the feedback event handler.
        max_upload_size: The largest submission accepted, in bytes.

    Returns:
        The endpoint.
    """
    # Starlette comes with reflex, which runs the backend; reflex-base alone has none.
    from starlette.datastructures import UploadFile
    from starlette.responses import JSONResponse

    def error(status: int, detail: str) -> JSONResponse:
        """An error response.

        Args:
            status: The status code.
            detail: What went wrong.

        Returns:
            The response.
        """
        return JSONResponse({"detail": detail}, status_code=status)

    async def receive_feedback(request: Request) -> Response:
        """Receive a submission and dispatch it to the feedback event handler.

        Args:
            request: The multipart form, from a session that owns the
                ``Reflex-Client-Token`` it names.

        Returns:
            The submission's id, or an error.
        """
        session = request.scope.get("reflex.session")
        token = request.headers.get("reflex-client-token", "")
        if session is None or not session.authorizes(token):
            return error(403, "Sending feedback requires a session of this app.")
        length = request.headers.get("content-length", "")
        if not length.isdigit():
            return error(411, "The feedback needs a Content-Length.")
        if int(length) > max_upload_size:
            return error(413, "The feedback is too large.")
        async with request.form(
            max_files=_MAX_FILES, max_fields=1, max_part_size=MAX_METADATA_SIZE
        ) as form:
            text = form.get(METADATA_FIELD)
            try:
                metadata = json.loads(text) if isinstance(text, str) else None
            except (ValueError, RecursionError):
                metadata = None
            if not _well_formed(metadata):
                return error(400, "The feedback metadata is malformed.")
            # Each file's form field: its file name, its types, and the record
            # of it in the metadata.
            expected = {VIDEO_FIELD: ("video", VIDEO_TYPES, metadata["recording"])}
            for comment in metadata["comments"]:
                if (frame := comment["frame"]) is not None:
                    expected[f"{FRAME_FIELD_PREFIX}{comment['id']}"] = (
                        f"comment-{comment['id']}",
                        FRAME_TYPES,
                        frame,
                    )
            files = [item for item in form.multi_items() if item[0] != METADATA_FIELD]
            if sorted(name for name, _ in files) != sorted(expected):
                return error(400, f"Expected the files {sorted(expected)}.")
            artifacts = []
            for name, file in files:
                stem, types, record = expected[name]
                if (
                    not isinstance(file, UploadFile)
                    or (content_type := (file.content_type or "").partition(";")[0])
                    not in types
                ):
                    return error(415, f"{name} must be one of {sorted(types)}.")
                record["filename"] = f"{stem}.{types[content_type]}"
                artifacts.append(
                    FeedbackArtifact(record["filename"], file.file, content_type)
                )
            metadata.update(
                id=uuid.uuid4().hex,
                received_at=datetime.now(UTC).isoformat(timespec="seconds"),
            )
            event = Event(
                name=event_name,
                payload={"metadata": metadata, "artifacts": artifacts},
            )
            future = await app.event_processor.enqueue(
                token, event, session_token=session
            )
            # Within the form, whose files are deleted when it closes. The event
            # processor reports a failure to the app's exception handler.
            try:
                await future
            except Exception:
                return error(500, "The feedback could not be stored.")
        return JSONResponse({"id": metadata["id"]})

    return receive_feedback
