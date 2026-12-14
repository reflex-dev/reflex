"""Feedback plugin: users record the app with comments pinned to the page.

Every page gets a "Feedback" button. It records the current tab, with the
user's microphone when they allow it, while a toolbar lets them draw boxes over
the page and write a note for each. When they stop, the browser POSTs one
multipart form to the app's backend: ``metadata`` (JSON), ``video-<n>`` for
each video (one per capture of the tab, as a reload ends a capture), and
``frame-<comment id>`` for each comment's frame. The request carries the
session cookie and the tab's ``Reflex-Client-Token``, so only a session that
owns the tab can send it, and the backend dispatches the submission to the
background event handler named by ``on_feedback_received``, as an event of that
tab. The tab cannot send that event over its socket itself: the plugin drops it.
"""

from __future__ import annotations

import dataclasses
import importlib
import json
import os
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from reflex_base.components.component import Component
from reflex_base.config import get_config
from reflex_base.event import Event, EventCallback, EventHandler
from reflex_base.plugins import Plugin
from reflex_base.utils.exceptions import ConfigError
from reflex_base.utils.format import format_event_handler

from .metadata import (
    FRAME_TYPES,
    VIDEO_TYPES,
    FeedbackArtifact,
    FeedbackFrame,
    FeedbackMetadata,
    FeedbackRecording,
)

if TYPE_CHECKING:
    from reflex_base.plugins.base import CommonContext, PostCompileContext
    from reflex_base.plugins.compiler import PageContext
    from starlette.datastructures import FormData
    from starlette.requests import Request
    from starlette.responses import Response
    from typing_extensions import Unpack

    from reflex.app import App
    from reflex.middleware import Middleware
    from reflex.state import BaseState

FEEDBACK_ENDPOINT = "/_reflex/feedback"
# The environment variable naming the handler when the plugin is given none.
HANDLER_ENV_VAR = "REFLEX_FEEDBACK_HANDLER"
MAX_METADATA_SIZE = 1 << 20
# The form fields: the metadata, each video, and each comment's frame.
METADATA_FIELD = "metadata"
VIDEO_FIELD_PREFIX = "video-"
FRAME_FIELD_PREFIX = "frame-"
# The most files a submission may hold: the videos and a frame for each comment.
_MAX_FILES = 1000
# Wraps every page, just inside the app's providers.
_WRAP_KEY = (1, "FeedbackLauncher")
# The browser module, written into each app's .web directory.
_BROWSER_MODULE = Path("utils/feedback.js")
_BROWSER_MODULE_SOURCE = Path(__file__).with_name("feedback.js")


class _FeedbackLauncher(Component):
    """Renders the app and the button that starts recording feedback."""

    library = "$/utils/feedback"
    tag = "FeedbackLauncher"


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
            # Only this module or a package it is in being missing means the
            # path names an attribute; any other missing module is the error.
            if error.name is None or not f"{module_name}.".startswith(f"{error.name}."):
                raise
            continue
        for name in parts[split:]:
            resolved = getattr(resolved, name)
        return resolved
    msg = f"No module named {parts[0]!r}"
    raise ImportError(msg)


def _resolve_handler(
    handler: EventHandler | EventCallback | str,
) -> tuple[EventHandler, type[FeedbackMetadata]]:
    """Get the configured feedback event handler, checking that it can take feedback.

    Args:
        handler: The handler, or its import path such as
            ``"my_app.state.FeedbackState.receive"``.

    Returns:
        The handler, and the class its ``metadata`` is annotated with.

    Raises:
        ConfigError: When the handler cannot be imported, or is not a background
            event handler taking ``metadata: FeedbackMetadata`` and ``artifacts``.
    """
    if isinstance(handler, str):
        try:
            resolved = _import_path(handler)
        except (ImportError, AttributeError, ValueError) as error:
            msg = f"FeedbackPlugin could not import the feedback handler {handler!r}: {error}"
            raise ConfigError(msg) from error
    else:
        resolved = handler
    name = repr(handler)
    if not isinstance(resolved, EventHandler) or not resolved.is_background:
        msg = (
            f"The feedback handler {name} must be a background event handler "
            "of a state, defined with @rx.event(background=True)."
        )
        raise ConfigError(msg)
    metadata_type = resolved._get_type_hints().get("metadata")
    if "artifacts" not in resolved._parameters or not (
        isinstance(metadata_type, type) and issubclass(metadata_type, FeedbackMetadata)
    ):
        msg = (
            f"The feedback handler {name} must take the parameters "
            "`metadata: FeedbackMetadata` and `artifacts: Sequence[FeedbackArtifact]`."
        )
        raise ConfigError(msg)
    return resolved, metadata_type


@dataclasses.dataclass(kw_only=True, frozen=True)
class FeedbackPlugin(Plugin):
    """Lets users record the app and pin comments to the page, as feedback.

    Enable it in ``rxconfig.py``, or for a deployment with
    ``REFLEX_EXTRA_PLUGINS=reflex_feedback.FeedbackPlugin``.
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

    def get_static_assets(
        self, **context: Unpack[CommonContext]
    ) -> list[tuple[Path, str]]:
        """Get the browser module that records feedback.

        Args:
            context: The context for the plugin.

        Returns:
            The module's path in ``.web`` and its source.
        """
        return [(_BROWSER_MODULE, _BROWSER_MODULE_SOURCE.read_text())]

    def compile_page(self, page_ctx: PageContext, /, **kwargs: Any) -> None:
        """Render the feedback button around every page, so it survives navigation.

        Args:
            page_ctx: The page being compiled.
            kwargs: The compiler's context.
        """
        page_ctx.app_wrap_components[_WRAP_KEY] = _FeedbackLauncher.create()

    def update_env_json(self, **context: Unpack[CommonContext]) -> dict[str, Any]:
        """Tell the browser where to send feedback and how to record it.

        Args:
            context: The context for the plugin.

        Returns:
            The ``FEEDBACK`` entry the feedback module reads.
        """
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
        if app._api is None:
            return
        handler = self.on_feedback_received or os.environ.get(HANDLER_ENV_VAR)
        if not handler:
            msg = (
                "FeedbackPlugin needs an event handler to send feedback to: pass "
                f"on_feedback_received or set {HANDLER_ENV_VAR}."
            )
            raise ConfigError(msg)
        resolved, metadata_type = _resolve_handler(handler)
        event_name = format_event_handler(resolved)
        app._api.add_route(
            get_config().prepend_backend_path(FEEDBACK_ENDPOINT),
            _endpoint(
                app, event_name, metadata_type, max_upload_size=self.max_upload_size
            ),
            methods=["POST"],
        )
        app.add_middleware(_socket_guard(event_name))


def _socket_guard(event_name: str) -> Middleware:
    """Create the middleware that drops the feedback events tabs send over their socket.

    Only the endpoint, having checked the session and the files, can call the
    handler: a tab's own event for it carries the metadata as JSON, which only
    the endpoint builds into a ``FeedbackMetadata``.

    Args:
        event_name: The name of the feedback event handler.

    Returns:
        The middleware.
    """
    # Reflex runs the backend the middleware is added to.
    from reflex.middleware import Middleware
    from reflex.state import StateUpdate

    class SocketGuard(Middleware):
        """Drops the feedback events the endpoint did not send."""

        async def preprocess(
            self, app: App, state: BaseState, event: Event
        ) -> StateUpdate | None:
            """Drop a feedback event a tab sent over its socket.

            Args:
                app: The app.
                state: The tab's state.
                event: The event about to run.

            Returns:
                An empty update, which drops the event, for a feedback event
                the endpoint did not send; None otherwise.
            """
            if event.name == event_name and not isinstance(
                event.payload.get("metadata"), FeedbackMetadata
            ):
                return StateUpdate()
            return None

    return SocketGuard()


def _parse_metadata(
    text: Any, metadata_type: type[FeedbackMetadata]
) -> FeedbackMetadata | None:
    """Build the metadata from the form's JSON field, with a new id and time.

    Args:
        text: The form field.
        metadata_type: The class the handler takes.

    Returns:
        The metadata, or None when it is not valid.
    """
    if not isinstance(text, str):
        return None
    try:
        data = json.loads(text)
        if not isinstance(data, dict):
            return None
        fields: dict[str, Any] = {
            **data,
            "id": uuid.uuid4().hex,
            "received_at": datetime.now(UTC),
        }
        return metadata_type(**fields)
    except (TypeError, ValueError, RecursionError):
        return None


def _match_artifacts(
    form: FormData, metadata: FeedbackMetadata
) -> list[FeedbackArtifact] | tuple[int, str]:
    """Pair each file of the form with its record in the metadata.

    Args:
        form: The submission's form.
        metadata: The submission's metadata, naming the files it has.

    Returns:
        The artifacts, or the status and reason to refuse the submission with.
    """
    # Starlette comes with reflex, which runs the backend.
    from starlette.datastructures import UploadFile

    # Each file's form field: its types, and the record of it in the metadata.
    expected: dict[str, tuple[dict[str, str], FeedbackRecording | FeedbackFrame]] = {
        f"{VIDEO_FIELD_PREFIX}{number}": (VIDEO_TYPES, recording)
        for number, recording in enumerate(metadata.recordings, 1)
    }
    for comment in metadata.comments:
        if comment.frame is not None:
            expected[f"{FRAME_FIELD_PREFIX}{comment.id}"] = (FRAME_TYPES, comment.frame)
    files = [item for item in form.multi_items() if item[0] != METADATA_FIELD]
    if sorted(name for name, _ in files) != sorted(expected):
        return 400, f"Expected the files {sorted(expected)}."
    artifacts = []
    for name, file in files:
        types, record = expected[name]
        if (
            not isinstance(file, UploadFile)
            or (content_type := (file.content_type or "").partition(";")[0])
            not in types
        ):
            return 415, f"{name} must be one of {sorted(types)}."
        # The metadata checked the name, so only its extension can differ.
        if record.filename.partition(".")[2] != types[content_type]:
            return 415, f"{name} must have the type of {record.filename}."
        artifacts.append(FeedbackArtifact(record.filename, file.file, content_type))
    return artifacts


def _endpoint(
    app: App,
    event_name: str,
    metadata_type: type[FeedbackMetadata],
    *,
    max_upload_size: int,
) -> Callable[[Request], Awaitable[Response]]:
    """Create the endpoint that receives feedback.

    Args:
        app: The app, whose event processor runs the handler.
        event_name: The name of the feedback event handler.
        metadata_type: The class the handler's ``metadata`` is annotated with.
        max_upload_size: The largest submission accepted, in bytes.

    Returns:
        The endpoint.
    """
    # Starlette comes with reflex, which runs the backend.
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
        # Closing the form closes its files, which deletes them.
        async with request.form(
            max_files=_MAX_FILES, max_fields=1, max_part_size=MAX_METADATA_SIZE
        ) as form:
            metadata = _parse_metadata(form.get(METADATA_FIELD), metadata_type)
            if metadata is None:
                return error(400, "The feedback metadata is malformed.")
            artifacts = _match_artifacts(form, metadata)
            if isinstance(artifacts, tuple):
                return error(*artifacts)
            event = Event(
                name=event_name,
                payload={"metadata": metadata, "artifacts": artifacts},
            )
            future = await app.event_processor.enqueue(
                token, event, session_token=session
            )
            # Within the form, so the files outlive the handler. The event
            # processor reports a failure to the app's exception handler.
            try:
                await future
            except Exception:
                return error(500, "The feedback could not be stored.")
        return JSONResponse({"id": metadata.id})

    return receive_feedback
