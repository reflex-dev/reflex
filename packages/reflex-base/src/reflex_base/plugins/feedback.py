"""Feedback plugin: users record the app with comments pinned to the page.

Every page gets a "Feedback" button. It records the current tab, with the
user's microphone when they allow it, while a toolbar lets them draw boxes over
the page and write a note for each. When they stop, the browser sends the
recording to the app's own backend, which hands it to ``on_feedback_received``:

    POST /_reflex/feedback          the metadata as JSON, with the session cookie
                                    and the tab's Reflex-Client-Token header
    <- 200 {"upload_url": ...}      a URL signed for this session and metadata
    POST upload_url                 a multipart form: ``metadata`` (the same
                                    JSON), ``video``, and ``frame-<comment id>``
                                    for each comment's frame

Both requests go to the app's backend, whose CORS policy already admits the
app's frontend, and only a browser session that owns the client token it names
gets an upload URL. An upload URL works once.
"""

from __future__ import annotations

import base64
import binascii
import dataclasses
import functools
import hashlib
import heapq
import hmac
import importlib
import inspect
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import IO, TYPE_CHECKING, Any, NamedTuple, Protocol, TypedDict, cast

from reflex_base.components.component import Component
from reflex_base.config import get_config
from reflex_base.environment import environment
from reflex_base.event.context import EventContext
from reflex_base.session import SessionToken, ensure_secret_key
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.exceptions import ConfigError

from .base import Plugin

if TYPE_CHECKING:
    from redis.asyncio import Redis
    from starlette.requests import Request
    from starlette.responses import Response
    from typing_extensions import Unpack

    from reflex.app import App
    from reflex.state import State
    from reflex_base.plugins.base import CommonContext, PostCompileContext
    from reflex_base.plugins.compiler import PageContext

logger = logging.getLogger(__name__)

FEEDBACK_ENDPOINT = "/_reflex/feedback"
UPLOAD_ENDPOINT = "/_reflex/feedback/upload"
# Seconds an upload URL stays valid: long enough to send a large recording.
UPLOAD_TTL = 15 * 60
MAX_METADATA_SIZE = 1 << 20
VIDEO_TYPES = {"video/webm": "webm", "video/mp4": "mp4"}
FRAME_TYPES = {"image/webp": "webp", "image/jpeg": "jpg"}
# The most files an upload may hold: the video and a frame for each comment.
_MAX_FILES = 1000
_KEY_PURPOSE = b"reflex-feedback-upload"
# Redis keys marking upload URLs that were used, until they expire.
_SPENT_KEY_PREFIX = "reflex:feedback-upload:"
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

    The backend sets ``id``, ``received_at``, ``session_id``, ``client_token``
    and the ``filename`` of the recording and frames. The browser reports the
    rest, and the backend only checks its shape where it relies on it.
    """

    id: str
    received_at: str
    # The non-secret id of the browser session that sent the feedback.
    session_id: str
    # The tab's client token, for reading its state with ``app.modify_state``.
    client_token: str
    started_at: str
    duration_ms: int
    page: FeedbackPage
    recording: FeedbackRecording
    navigations: list[FeedbackNavigation]
    comments: list[FeedbackComment]


class FeedbackArtifact(NamedTuple):
    """A file of a feedback submission: the video, or a comment's frame.

    ``file`` is a temporary file, kept in memory up to 1 MiB and on disk past
    that, and deleted when the handler returns. Its reads block, so read a large
    one in a thread, or pass it to a client that streams it.
    """

    filename: str
    file: IO[bytes]
    content_type: str


class _StatefulFeedbackHandler(Protocol):
    """A feedback handler that also takes the sender's state."""

    def __call__(
        self,
        metadata: FeedbackMetadata,
        artifacts: Sequence[FeedbackArtifact],
        cookies: Mapping[str, str],
        /,
        *,
        state: State,
    ) -> Awaitable[Any]:
        """Receive a submission.

        Args:
            metadata: The submission.
            artifacts: Its files.
            cookies: The cookies of the upload request.
            state: The root state of the tab that sent it.
        """
        ...


# Called with the submission, its files, and the cookies of the upload request,
# which carry an auth plugin's id token when there is one. A handler with a
# keyword parameter ``state`` also gets the root state of the tab that sent it.
FeedbackHandler = (
    Callable[
        [FeedbackMetadata, Sequence[FeedbackArtifact], Mapping[str, str]],
        Awaitable[Any],
    ]
    | _StatefulFeedbackHandler
)


class _FeedbackLauncher(Component):
    """Renders the app and the button that starts recording feedback."""

    library = "$/utils/feedback"
    tag = "FeedbackLauncher"


def _b64encode(value: bytes) -> str:
    """Encode bytes as unpadded base64url.

    Args:
        value: The bytes.

    Returns:
        The encoded text.
    """
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    """Decode unpadded base64url.

    Args:
        value: The encoded text.

    Returns:
        The bytes.
    """
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


@functools.cache
def _signing_keys(key_ring: str) -> tuple[bytes, ...]:
    """Derive the upload URL signing keys from the app's secret key ring.

    Args:
        key_ring: REFLEX_SECRET_KEY, newest key first.

    Returns:
        The keys, the signing one first.
    """
    return tuple(
        hmac.digest(key.strip().encode(), _KEY_PURPOSE, "sha256")
        for key in key_ring.split(",")
    )


def _signature(key: bytes, body: str) -> bytes:
    """Sign an upload token's claims.

    Args:
        key: The signing key.
        body: The encoded claims.

    Returns:
        The signature.
    """
    return hmac.digest(key, body.encode("ascii"), "sha256")


def encode_upload_token(claims: dict[str, Any]) -> str:
    """Sign the claims of an upload URL with REFLEX_SECRET_KEY.

    Args:
        claims: The claims, including their expiry ``exp``.

    Returns:
        The token.
    """
    body = _b64encode(json.dumps(claims, separators=(",", ":")).encode())
    key = _signing_keys(ensure_secret_key())[0]
    return f"{body}.{_b64encode(_signature(key, body))}"


def decode_upload_token(token: str) -> dict[str, Any] | None:
    """Verify an upload token signed with any key of REFLEX_SECRET_KEY.

    Args:
        token: The untrusted token.

    Returns:
        The claims, or None when the token is forged, malformed or expired.
    """
    body, _, signature = token.partition(".")
    try:
        signature_bytes = _b64decode(signature)
        if not any(
            hmac.compare_digest(_signature(key, body), signature_bytes)
            for key in _signing_keys(ensure_secret_key())
        ):
            return None
        claims = json.loads(_b64decode(body))
    except (ValueError, UnicodeError, binascii.Error):
        return None
    if not isinstance(claims, dict) or not claims.get("exp", 0) > time.time():
        return None
    return claims


def _well_formed(metadata: Any) -> bool:
    """Check the parts of browser-sent metadata the upload relies on.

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


async def _read_body(request: Request, limit: int) -> bytes | None:
    """Read a request body, giving up past a size limit.

    Args:
        request: The request.
        limit: The most bytes to accept.

    Returns:
        The body, or None when it is larger than ``limit``.
    """
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            return None
    return bytes(body)


class _SpentUploads:
    """The upload URLs used so far, remembered until they expire.

    With redis, every worker of the app sees them; otherwise only this process.
    """

    def __init__(self, redis: Redis | None):
        """Remember used upload URLs in redis, or in this process without it.

        Args:
            redis: The app's redis client, if it has one.
        """
        self._redis = redis
        # The URLs used in this process, and a heap of when each expires.
        self._spent: set[str] = set()
        self._expiries: list[tuple[int, str]] = []

    async def spend(self, sub: str, exp: int) -> bool:
        """Mark an upload URL used.

        Args:
            sub: The URL's submission id.
            exp: When the URL expires, as a unix time.

        Returns:
            False when the URL was used before.
        """
        if self._redis is not None:
            return bool(
                await self._redis.set(f"{_SPENT_KEY_PREFIX}{sub}", 1, nx=True, exat=exp)
            )
        # An expired URL is refused for its expiry, so it can be forgotten.
        now = time.time()
        while self._expiries and self._expiries[0][0] <= now:
            self._spent.discard(heapq.heappop(self._expiries)[1])
        if sub in self._spent:
            return False
        self._spent.add(sub)
        heapq.heappush(self._expiries, (exp, sub))
        return True


# The kinds of parameter an argument may be passed to by name.
_KEYWORD_KINDS = (
    inspect.Parameter.POSITIONAL_OR_KEYWORD,
    inspect.Parameter.KEYWORD_ONLY,
)


def _accepts_state(handler: FeedbackHandler) -> bool:
    """Whether a handler takes the sender's state.

    Args:
        handler: The handler.

    Returns:
        Whether it accepts a ``state`` keyword argument.
    """
    parameters = inspect.signature(handler).parameters.values()
    return any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        or (parameter.name == "state" and parameter.kind in _KEYWORD_KINDS)
        for parameter in parameters
    )


async def _load_state(session: SessionToken, client_token: str) -> State:
    """Load a tab's state, read-only like a background event handler's.

    The tree is loaded under the lock of an event context for the tab, then
    released: ``async with state`` takes the lock again and emits the changes
    made inside it to the tab.

    Args:
        session: The browser session that owns the tab.
        client_token: The tab's client token.

    Returns:
        The root state.
    """
    from reflex.state import State

    ctx = EventContext.get().fork(token=client_token, session_token=session)
    async with ctx.modify_state(BaseStateToken(ident=client_token, cls=State)) as root:
        return root


def _resolve_handler(handler: FeedbackHandler | str) -> FeedbackHandler:
    """Import a handler given by its import path.

    Args:
        handler: The handler, or its path such as ``"my_app.feedback.store"``.

    Returns:
        The handler.

    Raises:
        ConfigError: When the path does not name a callable.
    """
    if not isinstance(handler, str):
        return handler
    module_name, _, name = handler.rpartition(".")
    try:
        resolved = getattr(importlib.import_module(module_name), name)
    except (ImportError, AttributeError, ValueError) as error:
        msg = (
            f"FeedbackPlugin could not import the feedback handler {handler!r}: {error}"
        )
        raise ConfigError(msg) from error
    if not callable(resolved):
        msg = f"The feedback handler {handler!r} is not callable."
        raise ConfigError(msg)
    return cast("FeedbackHandler", resolved)


@dataclasses.dataclass(kw_only=True, frozen=True)
class FeedbackPlugin(Plugin):
    """Lets users record the app and pin comments to the page, as feedback.

    Enable it in ``rxconfig.py``, or for a deployment with
    ``REFLEX_EXTRA_PLUGINS=reflex.plugins.FeedbackPlugin``. Listing it in
    ``disable_plugins`` (or ``REFLEX_DISABLE_PLUGINS``) turns it off even when
    ``rxconfig.py`` configures it.
    """

    # Called with each submission. When unset, REFLEX_FEEDBACK_HANDLER names it.
    # A string is an import path, read when the backend starts, so the handler
    # may live in the app's own module.
    on_feedback_received: FeedbackHandler | str | None = None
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
        """Add the feedback endpoints to the backend.

        Args:
            context: The context for the plugin.

        Raises:
            ConfigError: When no feedback handler is configured.
        """
        app = context["app"]
        if app._api is None or not self._enabled():
            return
        handler = self.on_feedback_received or environment.REFLEX_FEEDBACK_HANDLER.get()
        if handler is None:
            msg = (
                "FeedbackPlugin needs a function to send feedback to: pass "
                "on_feedback_received or set REFLEX_FEEDBACK_HANDLER."
            )
            raise ConfigError(msg)
        # The backend runs with reflex, which reflex-base alone does not have.
        from reflex.utils.prerequisites import get_redis

        config = get_config()
        feedback, upload = _endpoints(
            app,
            _resolve_handler(handler),
            upload_path=config.prepend_backend_path(UPLOAD_ENDPOINT),
            max_upload_size=self.max_upload_size,
            spent=_SpentUploads(get_redis()),
        )
        app._api.add_route(
            config.prepend_backend_path(FEEDBACK_ENDPOINT), feedback, methods=["POST"]
        )
        app._api.add_route(
            config.prepend_backend_path(UPLOAD_ENDPOINT), upload, methods=["POST"]
        )


def _endpoints(
    app: App,
    handler: FeedbackHandler,
    *,
    upload_path: str,
    max_upload_size: int,
    spent: _SpentUploads,
) -> tuple[
    Callable[[Request], Awaitable[Response]], Callable[[Request], Awaitable[Response]]
]:
    """Create the endpoints that receive feedback.

    Args:
        app: The app, whose state a handler may take.
        handler: Where submissions go.
        upload_path: The path of the upload endpoint.
        max_upload_size: The largest upload accepted, in bytes.
        spent: The upload URLs already used.

    Returns:
        The endpoint handing out upload URLs, and the upload endpoint.
    """
    # Starlette comes with reflex, which runs the backend; reflex-base alone has none.
    from starlette.datastructures import UploadFile
    from starlette.responses import JSONResponse

    wants_state = _accepts_state(handler)

    def error(status: int, detail: str) -> JSONResponse:
        """An error response.

        Args:
            status: The status code.
            detail: What went wrong.

        Returns:
            The response.
        """
        return JSONResponse(
            {"detail": detail},
            status_code=status,
            headers={"Cache-Control": "no-store"},
        )

    async def request_upload(request: Request) -> Response:
        """Hand a session that owns its client token a URL to upload feedback to.

        Args:
            request: The metadata, as JSON.

        Returns:
            The upload URL, or an error.
        """
        session = request.scope.get("reflex.session")
        client_token = request.headers.get("reflex-client-token", "")
        if session is None or not session.authorizes(client_token):
            return error(403, "Sending feedback requires a session of this app.")
        body = await _read_body(request, MAX_METADATA_SIZE)
        if body is None:
            return error(413, "The feedback metadata is too large.")
        try:
            metadata = json.loads(body)
        except (ValueError, RecursionError):
            metadata = None
        if not _well_formed(metadata):
            return error(400, "The feedback metadata is malformed.")
        token = encode_upload_token({
            "sub": uuid.uuid4().hex,
            "sid": session.id,
            "tok": client_token,
            "mh": hashlib.sha256(body).hexdigest(),
            "exp": int(time.time()) + UPLOAD_TTL,
        })
        return JSONResponse(
            {"upload_url": f"{upload_path}?token={token}"},
            headers={"Cache-Control": "no-store"},
        )

    async def receive_upload(request: Request) -> Response:
        """Receive a submission's files and hand them to the handler.

        Args:
            request: The multipart form.

        Returns:
            An empty success, or an error.
        """
        claims = decode_upload_token(request.query_params.get("token", ""))
        session = request.scope.get("reflex.session")
        if claims is None or session is None or session.id != claims["sid"]:
            return error(403, "The upload URL is invalid or expired.")
        length = request.headers.get("content-length", "")
        if not length.isdigit():
            return error(411, "The upload needs a Content-Length.")
        if int(length) > max_upload_size:
            return error(413, "The feedback is too large.")
        # Spent before the form is read, so a URL cannot carry two uploads at once.
        if not await spent.spend(claims["sub"], claims["exp"]):
            return error(403, "The upload URL was already used.")
        # The one field besides the files is the metadata.
        async with request.form(
            max_files=_MAX_FILES, max_fields=1, max_part_size=MAX_METADATA_SIZE
        ) as form:
            text = form.get("metadata")
            if (
                not isinstance(text, str)
                or hashlib.sha256(text.encode()).hexdigest() != claims["mh"]
            ):
                return error(400, "The metadata differs from the metadata signed.")
            # Its shape was checked before it was signed.
            metadata = json.loads(text)
            # Each file's form field: its file name, its types, and the record
            # of it in the metadata.
            expected = {"video": ("video", VIDEO_TYPES, metadata["recording"])}
            for comment in metadata["comments"]:
                if (frame := comment.get("frame")) is not None:
                    expected[f"frame-{comment['id']}"] = (
                        f"comment-{comment['id']}",
                        FRAME_TYPES,
                        frame,
                    )
            files = [item for item in form.multi_items() if item[0] != "metadata"]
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
                id=claims["sub"],
                received_at=datetime.now(UTC).isoformat(timespec="seconds"),
                session_id=claims["sid"],
                client_token=claims["tok"],
            )
            # Within the form, whose files are deleted when it closes.
            try:
                with app.set_contexts():
                    extra = (
                        {"state": await _load_state(session, claims["tok"])}
                        if wants_state
                        else {}
                    )
                    await handler(metadata, artifacts, request.cookies, **extra)
            except Exception:
                logger.exception("The feedback handler failed.")
                return error(500, "The feedback could not be stored.")
        return JSONResponse(
            {"id": claims["sub"]}, headers={"Cache-Control": "no-store"}
        )

    return request_upload, receive_upload
