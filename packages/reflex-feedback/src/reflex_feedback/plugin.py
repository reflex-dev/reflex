"""Feedback plugin: users record the app with comments pinned to the page.

Every page gets a "Feedback" button. It records the current tab, with the
user's microphone when they allow it, while a toolbar lets them draw boxes over
the page and write a note for each. That UI is the one in ``ui.py``, or the app's
own, over the browser module's recorder. When the user stops, the browser POSTs one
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
import functools
import importlib
import json
import os
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from reflex_base.config import get_config
from reflex_base.event import Event, EventCallback, EventHandler
from reflex_base.plugins import CompilerHooks, Plugin
from reflex_base.utils.exceptions import ConfigError
from reflex_base.utils.format import format_event_handler

import reflex as rx

from .metadata import (
    FRAME_TYPES,
    VIDEO_TYPES,
    FeedbackArtifact,
    FeedbackFrame,
    FeedbackMetadata,
    FeedbackRecording,
)
from .recorder import Refusal, _FeedbackRoot
from .ui import feedback_ui

if TYPE_CHECKING:
    from reflex_base.components.component import Component
    from reflex_base.plugins.base import (
        CommonContext,
        PostCompileContext,
        PreCompileContext,
    )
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
# The environment variables Reflex Build sets in every app it deploys or
# previews: the app's id and its own access token.
APP_ID_ENV_VAR = "REFLEX_APP_ID"
ACCESS_TOKEN_ENV_VAR = "REFLEX_ACCESS_TOKEN"
# The handler of an app Reflex Build runs that names none, which sends the
# feedback to the app's owner on Reflex Build.
_REFLEX_BUILD_MODULE = "reflex_feedback.reflex_build"
REFLEX_BUILD_HANDLER = f"{_REFLEX_BUILD_MODULE}.ReflexBuildFeedback.receive"
MAX_METADATA_SIZE = 1 << 20
# The form fields: the metadata, each video, and each comment's frame.
METADATA_FIELD = "metadata"
VIDEO_FIELD_PREFIX = "video-"
FRAME_FIELD_PREFIX = "frame-"
# The most files a submission may hold: the videos and a frame for each comment.
_MAX_FILES = 1000
# Follows the app's pages, inside its providers: the innermost wraps share the
# priority of the one that holds the pages, and come after them.
_WRAP_KEY = (0, "FeedbackUI")
# The browser module, written into each app's .web directory.
_BROWSER_ASSETS = ("feedback.js", "feedback_controls.js", "feedback.css")
# How the endpoint answers each refusal a handler returns: its status and detail.
_REFUSALS: dict[Refusal, tuple[int, str]] = {
    "not_accepting": (409, "The app is not accepting feedback now."),
    "sign_in_required": (403, "Sending feedback requires signing in."),
    "too_large": (413, "The feedback is too large."),
    "refused": (422, "The feedback was refused."),
}


@dataclasses.dataclass(frozen=True)
class _Refused:
    """What a handler returns for a submission it refuses on purpose.

    Raising would report an expected outcome to the app's exception handler.
    The endpoint answers it with a status the browser does not retry.
    """

    # Why, which tells the browser what to show: a key of ``_REFUSALS``.
    refusal: Refusal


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


def _in_reflex_build() -> bool:
    """Check whether Reflex Build deploys or previews this app.

    Returns:
        Whether the app's id and its own access token are set.
    """
    return bool(os.environ.get(APP_ID_ENV_VAR) and os.environ.get(ACCESS_TOKEN_ENV_VAR))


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
    # it, else an app Reflex Build runs sends it to the app's owner there
    # (``reflex_build``). A string is an import path, read when the backend
    # starts, so the handler may live in the app's own module.
    on_feedback_received: EventHandler | EventCallback | str | None = None
    # Seconds after which a recording stops and is submitted on its own.
    max_duration: int = 600
    # Whether to ask for the microphone, so users can narrate.
    microphone: bool = True
    # The largest submission the backend accepts, in bytes. The backend spools
    # each file to disk past 1 MiB.
    max_upload_size: int = 512 << 20
    # Returns the UI shown on every page, in place of ``ui.feedback_ui``. Write
    # it with the Vars and actions of ``recorder``, and any of the parts in
    # ``ui``. A string is its import path, read when the app compiles and when
    # the backend starts.
    ui: Callable[[], Component] | str | None = None

    @functools.cached_property
    def _root(self) -> Component:
        """The element that holds the UI, created once per app.

        Raises:
            ConfigError: When the UI cannot be imported.
        """
        # Reflex may still be importing when it loads the plugin.
        from reflex.compiler.compiler import into_component

        ui: Any = feedback_ui if self.ui is None else self.ui
        if isinstance(ui, str):
            try:
                ui = _import_path(ui)
            except (ImportError, AttributeError, ValueError) as error:
                msg = f"FeedbackPlugin could not import the feedback UI {ui!r}: {error}"
                raise ConfigError(msg) from error
        return _FeedbackRoot.create(into_component(ui))

    def get_static_assets(
        self, **context: Unpack[CommonContext]
    ) -> list[tuple[Path, str]]:
        """Get the recorder and the default controls.

        Args:
            context: The context for the plugin.

        Returns:
            Each asset's path in ``.web`` and its source.
        """
        return [
            (Path("utils") / name, Path(__file__).with_name(name).read_text())
            for name in _BROWSER_ASSETS
        ]

    def compile_page(self, page_ctx: PageContext, /, **kwargs: Any) -> None:
        """Render the feedback UI beside the pages, so it survives navigation.

        Args:
            page_ctx: The page being compiled.
            kwargs: The compiler's context.
        """
        compile_context = kwargs["compile_context"]
        # The first page brings it to the app.
        if _WRAP_KEY in compile_context.app_wrap_components:
            return
        # Unlike a page's, an app wrap's components are not styled by the compiler.
        root = self._root._add_style_recursive(compile_context.app.style)
        # Nor are they among the components that turn Radix Themes on, for an app
        # whose config does not: show them to its plugin, as a page's are.
        for plugin in compile_context.hooks.plugins:
            if isinstance(plugin, rx.plugins.RadixThemesPlugin) and not plugin.enabled:
                CompilerHooks(plugins=(plugin,)).compile_component(
                    root, page_context=page_ctx, compile_context=compile_context
                )
        # In a fragment, as any wrap after it becomes its child.
        page_ctx.app_wrap_components[_WRAP_KEY] = rx.fragment(root)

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

    def _named_handler(self) -> EventHandler | EventCallback | str | None:
        """Get the handler the app names, or its import path.

        Returns:
            ``on_feedback_received``, else the one ``REFLEX_FEEDBACK_HANDLER``
            names, else None.
        """
        return self.on_feedback_received or os.environ.get(HANDLER_ENV_VAR)

    def _handler(self) -> EventHandler | EventCallback | str:
        """Get the handler to dispatch submissions to, or its import path.

        Returns:
            The handler the app names, else Reflex Build's in an app Reflex
            Build runs.

        Raises:
            ConfigError: When there is none.
        """
        if handler := self._named_handler():
            return handler
        if _in_reflex_build():
            return REFLEX_BUILD_HANDLER
        msg = (
            "FeedbackPlugin needs an event handler to send feedback to: pass "
            f"on_feedback_received or set {HANDLER_ENV_VAR}."
        )
        raise ConfigError(msg)

    def pre_compile(self, **context: Unpack[PreCompileContext]) -> None:
        """Import the feedback handler, so the frontend is compiled for its state.

        The compiler writes a hash of the state tree into the frontend after
        this hook, and the backend tells a tab compiled for another tree to
        reload. The backend imports the handler when it starts, so the compile
        imports it first. With no handler named, that is Reflex Build's: a
        build may run without the variables only its backend needs.

        Args:
            context: The context for the plugin.
        """
        _resolve_handler(self._named_handler() or REFLEX_BUILD_HANDLER)

    def post_compile(self, **context: Unpack[PostCompileContext]) -> None:
        """Add the feedback endpoint to the backend.

        A backend that starts without compiling the app creates the UI here, for
        the states the UI defines.

        Args:
            context: The context for the plugin.

        Raises:
            ConfigError: When no usable feedback handler or UI is configured.
        """
        app = context["app"]
        if app._api is None:
            return
        _ = self._root
        resolved, metadata_type = _resolve_handler(self._handler())
        if resolved.fn.__module__ == _REFLEX_BUILD_MODULE and not _in_reflex_build():
            msg = (
                f"The feedback handler {format_event_handler(resolved)} sends "
                f"feedback to Reflex Build, which needs {APP_ID_ENV_VAR} and "
                f"{ACCESS_TOKEN_ENV_VAR} set."
            )
            raise ConfigError(msg)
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


def _refuse(status: int, detail: str, refusal: Refusal = "refused") -> Response:
    """Answer a submission the app refuses, which the browser keeps rather than retries.

    Args:
        status: The status code, a 4xx.
        detail: What went wrong, for the app's developers.
        refusal: What the browser tells the user.

    Returns:
        The response.
    """
    # Starlette comes with reflex, which runs the backend.
    from starlette.responses import JSONResponse

    return JSONResponse({"detail": detail, "refusal": refusal}, status_code=status)


def _match_artifacts(
    form: FormData, metadata: FeedbackMetadata
) -> list[FeedbackArtifact] | Response:
    """Pair each file of the form with its record in the metadata.

    Args:
        form: The submission's form.
        metadata: The submission's metadata, naming the files it has.

    Returns:
        The artifacts, or the response refusing the submission.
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
        return _refuse(400, f"Expected the files {sorted(expected)}.")
    artifacts = []
    for name, file in files:
        types, record = expected[name]
        if (
            not isinstance(file, UploadFile)
            or (content_type := (file.content_type or "").partition(";")[0])
            not in types
        ):
            return _refuse(415, f"{name} must be one of {sorted(types)}.")
        # The metadata checked the name, so only its extension can differ.
        if record.filename.partition(".")[2] != types[content_type]:
            return _refuse(415, f"{name} must have the type of {record.filename}.")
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
            return _refuse(403, "Sending feedback requires a session of this app.")
        length = request.headers.get("content-length", "")
        if not length.isdigit():
            return _refuse(411, "The feedback needs a Content-Length.")
        if int(length) > max_upload_size:
            return _refuse(*_REFUSALS["too_large"], "too_large")
        # Closing the form closes its files, which deletes them.
        async with request.form(
            max_files=_MAX_FILES, max_fields=1, max_part_size=MAX_METADATA_SIZE
        ) as form:
            metadata = _parse_metadata(form.get(METADATA_FIELD), metadata_type)
            if metadata is None:
                return _refuse(400, "The feedback metadata is malformed.")
            artifacts = _match_artifacts(form, metadata)
            if not isinstance(artifacts, list):
                return artifacts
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
                result = await future
            except Exception:
                return JSONResponse(
                    {"detail": "The feedback could not be stored."}, status_code=500
                )
        if isinstance(result, _Refused):
            return _refuse(*_REFUSALS[result.refusal], result.refusal)
        return JSONResponse({"id": metadata.id})

    return receive_feedback
