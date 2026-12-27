"""Backend upload helpers and routes for Reflex apps."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
from collections import deque
from collections.abc import (
    AsyncGenerator,
    AsyncIterator,
    Awaitable,
    Callable,
    MutableMapping,
)
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO, Self, cast

from python_multipart.multipart import MultipartParser, parse_options_header
from reflex_base.constants import RouteVar
from reflex_base.registry import RegistrationContext, scheme_digest
from reflex_base.session import authorize
from reflex_base.utils import exceptions
from reflex_base.utils.format import json_dumps, reported_backend_url
from reflex_base.utils.streaming_response import DisconnectAwareStreamingResponse
from starlette.datastructures import FormData, Headers
from starlette.datastructures import UploadFile as StarletteUploadFile
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartException
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response, StreamingResponse

if TYPE_CHECKING:
    from reflex_base.utils.types import ASGIApp, Message, Receive, Scope, Send

    from reflex.app import App


def _decode_form_text(src: bytes | bytearray, charset: str) -> str:
    """Decode client-supplied multipart text without raising.

    Args:
        src: The raw bytes of a field value, field name, filename or header.
        charset: The charset the request advertised.

    Returns:
        The text decoded as charset, or as latin-1 when charset is unknown or
        the bytes are not valid in it.
    """
    try:
        return src.decode(charset)
    except (UnicodeDecodeError, LookupError):
        return src.decode("latin-1")


@dataclasses.dataclass(frozen=True)
class UploadFile(StarletteUploadFile):
    """A file uploaded to the server.

    Args:
        file: The standard Python file object (non-async).
        filename: The original file name.
        size: The size of the file in bytes.
        headers: The headers of the request.
    """

    file: BinaryIO

    path: Path | None = dataclasses.field(default=None)

    size: int | None = dataclasses.field(default=None)

    headers: Headers = dataclasses.field(default_factory=Headers)

    @property
    def filename(self) -> str | None:
        """The name of the uploaded file.

        Returns:
            The name of the uploaded file.
        """
        return self.name

    @property
    def name(self) -> str | None:
        """The name of the uploaded file.

        Returns:
            The name of the uploaded file.
        """
        if self.path:
            return self.path.name
        return None


# A colon names a drive or an NTFS alternate data stream; control characters are
# invalid in Win32 names (and NUL in any path).
_UNSAFE_FILENAME_CHARS = str.maketrans(
    dict.fromkeys([*map(chr, range(0x20)), "\x7f", ":"], "_")
)

# Win32 opens these device names in place of a file, whatever the extension.
_WINDOWS_RESERVED_NAMES = frozenset({
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "CONIN$",
    "CONOUT$",
    *(f"{port}{n}" for port in ("COM", "LPT") for n in "0123456789\xb9\xb2\xb3"),
})


def _sanitize_upload_segment(segment: str) -> str:
    """Make one path segment of an upload filename inert on every platform.

    Args:
        segment: A path segment that is not empty and not only dots and spaces.

    Returns:
        The segment with unsafe characters replaced by ``"_"``, prefixed with
        ``"_"`` if it names a Win32 device.
    """
    segment = segment.translate(_UNSAFE_FILENAME_CHARS)
    # Win32 matches the device name before the first dot, ignoring trailing spaces.
    if segment.partition(".")[0].rstrip(" ").upper() in _WINDOWS_RESERVED_NAMES:
        return f"_{segment}"
    return segment


def _sanitize_upload_filename(filename: str) -> str:
    """Normalize a client-supplied upload filename or relative path.

    Absolute paths keep only their final name. Every remaining segment is kept
    relative to the upload directory: dot-only segments are dropped, and colons,
    control characters and Win32 device names are neutralized.

    Args:
        filename: The raw multipart filename.

    Returns:
        A safe relative upload path. Filenames that reduce to nothing usable
        (e.g. ``".."``) fall back to ``"upload"``.
    """
    segments = filename.replace("\\", "/").split("/")
    # Win32 strips trailing dots and spaces when it opens a path, so a segment
    # built only from those characters resolves to "." or ".." there even when
    # it is not literally one of those tokens (e.g. ".. ").
    parts = [part for part in segments if part.strip(". ")]
    # A leading separator (root or UNC share) or a drive on the first real
    # segment, even behind "./", makes the path absolute: keep only its name.
    has_drive = bool(parts) and parts[0][1:2] == ":"
    if not segments[0] or has_drive:
        name = segments[-1]
        if has_drive and len(parts) == 1:
            # The name is the drive segment itself (or a dot-only segment after
            # it, which stays dot-only); a colon elsewhere is replaced below.
            name = name[2:]
        parts = [name] if name.strip(". ") else []
    if not parts:
        # No usable segment survived; a bare name keeps the file in the upload dir.
        return "upload"
    return "/".join(map(_sanitize_upload_segment, parts))


def _upload_file_from_starlette(file: StarletteUploadFile) -> UploadFile:
    """Create a Reflex upload file from a Starlette upload file.

    Args:
        file: The Starlette upload file.

    Returns:
        The Reflex upload file.
    """
    return UploadFile(
        file=file.file,
        path=Path(_sanitize_upload_filename(file.filename)) if file.filename else None,
        size=file.size,
        headers=file.headers,
    )


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class UploadChunk:
    """A chunk of uploaded file data."""

    filename: str
    offset: int
    content_type: str
    data: bytes


class UploadChunkIterator(AsyncIterator[UploadChunk]):
    """An async iterator over uploaded file chunks."""

    __slots__ = (
        "_chunks",
        "_closed",
        "_condition",
        "_consumer_task",
        "_error",
        "_maxsize",
    )

    def __init__(self, *, maxsize: int = 8):
        """Initialize the iterator.

        Args:
            maxsize: Maximum number of chunks to buffer before blocking producers.
        """
        self._maxsize = maxsize
        self._chunks: deque[UploadChunk] = deque()
        self._condition = asyncio.Condition()
        self._closed = False
        self._error: Exception | None = None
        self._consumer_task: asyncio.Future[Any] | None = None

    def __aiter__(self) -> Self:
        """Return the iterator itself.

        Returns:
            The upload chunk iterator.
        """
        return self

    async def __anext__(self) -> UploadChunk:
        """Yield the next available upload chunk.

        Returns:
            The next upload chunk.

        Raises:
            _error: Any error forwarded from the upload producer.
            StopAsyncIteration: When all chunks have been consumed.
        """
        async with self._condition:
            while not self._chunks and not self._closed:
                await self._condition.wait()

            if self._chunks:
                chunk = self._chunks.popleft()
                self._condition.notify_all()
                return chunk

            if self._error is not None:
                raise self._error
            raise StopAsyncIteration

    def set_consumer_task(self, task: asyncio.Future[Any]) -> None:
        """Track the task consuming this iterator.

        Args:
            task: The background task consuming upload chunks.
        """
        self._consumer_task = task
        task.add_done_callback(self._wake_waiters)

    async def push(self, chunk: UploadChunk) -> None:
        """Push a new chunk into the iterator.

        Args:
            chunk: The chunk to push.

        Raises:
            RuntimeError: If the iterator is already closed or the consumer exited early.
        """
        async with self._condition:
            while len(self._chunks) >= self._maxsize and not self._closed:
                self._raise_if_consumer_finished()
                await self._condition.wait()

            if self._closed:
                msg = "Upload chunk iterator is closed."
                raise RuntimeError(msg)

            self._raise_if_consumer_finished()
            self._chunks.append(chunk)
            self._condition.notify_all()

    async def finish(self) -> None:
        """Mark the iterator as complete."""
        async with self._condition:
            if self._closed:
                return
            self._closed = True
            self._condition.notify_all()

    async def fail(self, error: Exception) -> None:
        """Mark the iterator as failed.

        Args:
            error: The error to raise from the iterator.
        """
        async with self._condition:
            if self._closed:
                return
            self._closed = True
            self._error = error
            self._condition.notify_all()

    def _raise_if_consumer_finished(self) -> None:
        """Raise if the consumer task exited before draining the iterator.

        Raises:
            RuntimeError: If the consumer task completed before draining the iterator.
        """
        if self._consumer_task is None or not self._consumer_task.done():
            return

        try:
            task_exc = self._consumer_task.exception()
        except asyncio.CancelledError as err:
            task_exc = err

        msg = "Upload handler returned before consuming all upload chunks."
        if task_exc is not None:
            raise RuntimeError(msg) from task_exc
        raise RuntimeError(msg)

    def _wake_waiters(self, task: asyncio.Future[Any]) -> None:
        """Wake any producers or consumers blocked on the iterator condition.

        Args:
            task: The completed consumer task.
        """
        task.get_loop().create_task(self._notify_waiters())

    async def _notify_waiters(self) -> None:
        """Notify tasks waiting on the iterator condition."""
        async with self._condition:
            self._condition.notify_all()


@dataclasses.dataclass(kw_only=True, slots=True)
class _UploadChunkPart:
    """Track the current multipart file part for upload streaming."""

    content_disposition: bytes | None = None
    field_name: str = ""
    filename: str | None = None
    content_type: str = ""
    item_headers: list[tuple[bytes, bytes]] = dataclasses.field(default_factory=list)
    offset: int = 0
    bytes_emitted: int = 0
    is_upload_chunk: bool = False
    is_text_field: bool = False


@dataclasses.dataclass(kw_only=True, slots=True)
class _UploadChunkMultipartParser:
    """Streaming multipart parser for streamed upload files."""

    headers: Headers
    stream: AsyncGenerator[bytes, None]
    chunk_iter: UploadChunkIterator
    # Dispatched with the raw bound-args field once it is parsed (before any file
    # chunk is pushed), or at end-of-parse if the upload carried no files.
    on_args_ready: Callable[[str | None], Awaitable[None]]
    _charset: str = ""
    _current_partial_header_name: bytes = b""
    _current_partial_header_value: bytes = b""
    _current_part: _UploadChunkPart = dataclasses.field(
        default_factory=_UploadChunkPart
    )
    _chunks_to_emit: deque[UploadChunk] = dataclasses.field(default_factory=deque)
    _args_buffer: bytearray = dataclasses.field(default_factory=bytearray)
    _extra_args_raw: str | None = None
    _started: bool = False
    _seen_upload_chunk: bool = False
    _part_count: int = 0
    _emitted_chunk_count: int = 0
    _emitted_bytes: int = 0
    _stream_chunk_count: int = 0

    def on_part_begin(self) -> None:
        """Reset parser state for a new multipart part."""
        self._current_part = _UploadChunkPart()

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        """Record streamed chunk data for the current part."""
        if self._current_part.is_text_field:
            self._args_buffer += data[start:end]
            if len(self._args_buffer) > MAX_UPLOAD_EVENT_ARGS_BYTES:
                msg = "Upload event args field is too large."
                raise MultiPartException(msg)
            return
        if (
            not self._current_part.is_upload_chunk
            or self._current_part.filename is None
        ):
            return

        message_bytes = data[start:end]
        self._chunks_to_emit.append(
            UploadChunk(
                filename=self._current_part.filename,
                offset=self._current_part.offset + self._current_part.bytes_emitted,
                content_type=self._current_part.content_type,
                data=message_bytes,
            )
        )
        self._current_part.bytes_emitted += len(message_bytes)
        self._emitted_chunk_count += 1
        self._emitted_bytes += len(message_bytes)

    def on_part_end(self) -> None:
        """Finalize the bound-args field, or emit a zero-byte chunk for empty files."""
        if self._current_part.is_text_field:
            # Use the same charset-tolerant decode as the file/field-name parsing
            # so a bogus request charset falls back instead of raising LookupError.
            self._extra_args_raw = _decode_form_text(self._args_buffer, self._charset)
            return
        if (
            self._current_part.is_upload_chunk
            and self._current_part.filename is not None
            and self._current_part.bytes_emitted == 0
        ):
            self._chunks_to_emit.append(
                UploadChunk(
                    filename=self._current_part.filename,
                    offset=self._current_part.offset,
                    content_type=self._current_part.content_type,
                    data=b"",
                )
            )
            self._emitted_chunk_count += 1

    def on_header_field(self, data: bytes, start: int, end: int) -> None:
        """Accumulate multipart header field bytes."""
        self._current_partial_header_name += data[start:end]

    def on_header_value(self, data: bytes, start: int, end: int) -> None:
        """Accumulate multipart header value bytes."""
        self._current_partial_header_value += data[start:end]

    def on_header_end(self) -> None:
        """Store the completed multipart header."""
        field = self._current_partial_header_name.lower()
        if field == b"content-disposition":
            self._current_part.content_disposition = self._current_partial_header_value
        self._current_part.item_headers.append((
            field,
            self._current_partial_header_value,
        ))
        self._current_partial_header_name = b""
        self._current_partial_header_value = b""

    def on_headers_finished(self) -> None:
        """Parse upload metadata from multipart headers."""
        disposition, options = parse_options_header(
            self._current_part.content_disposition
        )
        if disposition != b"form-data":
            msg = "Invalid upload chunk disposition."
            raise MultiPartException(msg)

        try:
            field_name = _decode_form_text(options[b"name"], self._charset)
        except KeyError as err:
            msg = 'The Content-Disposition header field "name" must be provided.'
            raise MultiPartException(msg) from err

        if b"filename" not in options:
            # Capture the bound-args field; ignore any other non-file field.
            if field_name == UPLOAD_EVENT_ARGS_FIELD:
                if self._seen_upload_chunk:
                    # The handler is dispatched at the first file part, so a late
                    # args field would be silently dropped; reject it loudly.
                    msg = "Upload event args must precede the file parts."
                    raise MultiPartException(msg)
                self._current_part.is_text_field = True
                self._args_buffer = bytearray()
            return
        if field_name == UPLOAD_EVENT_ARGS_FIELD:
            # A file under the args field name would otherwise be pushed as a
            # phantom file upload; reject it instead of silently dropping it.
            msg = "Upload event args must be a text field, not a file."
            raise MultiPartException(msg)
        filename = _sanitize_upload_filename(
            _decode_form_text(options[b"filename"], self._charset)
        )

        content_type = ""
        for header_name, header_value in self._current_part.item_headers:
            if header_name == b"content-type":
                content_type = _decode_form_text(header_value, self._charset)
                break

        self._current_part.field_name = field_name
        self._current_part.filename = filename
        self._current_part.content_type = content_type
        self._current_part.offset = 0
        self._current_part.bytes_emitted = 0
        self._current_part.is_upload_chunk = True
        # The args field precedes the files, so by the first file part the bound
        # args are fully parsed and the handler can be dispatched.
        self._seen_upload_chunk = True
        self._part_count += 1

    def on_end(self) -> None:
        """Finalize parser callbacks."""

    async def _flush_emitted_chunks(self) -> None:
        """Push parsed upload chunks into the handler iterator."""
        while self._chunks_to_emit:
            await self.chunk_iter.push(self._chunks_to_emit.popleft())

    async def _maybe_start_handler(self, *, force: bool = False) -> None:
        """Dispatch the handler once the bound args are parsed.

        Called before chunks are flushed so the consumer task is registered
        ahead of the first pushed chunk.

        Args:
            force: Dispatch even if no file part was seen (args-only/empty upload).
        """
        if self._started or not (self._seen_upload_chunk or force):
            return
        self._started = True
        await self.on_args_ready(self._extra_args_raw)

    async def parse(self) -> None:
        """Parse the incoming request stream and push chunks to the iterator.

        Raises:
            MultiPartException: If the request is not valid multipart upload data.
            RuntimeError: If the upload handler exits before consuming all chunks.
            HTTPException: If the bound-args field is not a valid JSON object.
        """
        _, params = parse_options_header(self.headers["Content-Type"])
        charset = params.get(b"charset", "utf-8")
        if isinstance(charset, bytes):
            charset = charset.decode("latin-1")
        self._charset = charset

        try:
            boundary = params[b"boundary"]
        except KeyError as err:
            msg = "Missing boundary in multipart."
            raise MultiPartException(msg) from err

        callbacks = {
            "on_part_begin": self.on_part_begin,
            "on_part_data": self.on_part_data,
            "on_part_end": self.on_part_end,
            "on_header_field": self.on_header_field,
            "on_header_value": self.on_header_value,
            "on_header_end": self.on_header_end,
            "on_headers_finished": self.on_headers_finished,
            "on_end": self.on_end,
        }
        parser = MultipartParser(boundary, cast(Any, callbacks))

        async for chunk in self.stream:
            self._stream_chunk_count += 1
            parser.write(chunk)
            await self._maybe_start_handler()
            await self._flush_emitted_chunks()

        parser.finalize()
        await self._maybe_start_handler(force=True)
        await self._flush_emitted_chunks()


def _require_upload_headers(request: Request) -> tuple[str, str]:
    """Extract and validate the required upload headers from a request.

    Args:
        request: The incoming request.

    Returns:
        The client token and event handler name.

    Raises:
        HTTPException: If the upload headers are missing, or the caller was
            built against a different wire-name scheme.
    """
    token = request.headers.get("reflex-client-token")
    handler = request.headers.get("reflex-event-handler")

    if not token or not handler:
        raise HTTPException(
            status_code=400,
            detail="Missing reflex-client-token or reflex-event-handler header.",
        )

    # Uploads bypass the socket handshake, and the handler name is resolved
    # against this backend's scheme, so a name minted by another one can pick
    # out a real -- but wrong -- handler here.
    client_scheme = request.headers.get("reflex-scheme", "")
    server_scheme = scheme_digest()
    if client_scheme != server_scheme:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Frontend minification scheme {client_scheme!r} does not match "
                f"the backend scheme {server_scheme!r}."
            ),
        )

    return token, handler


def _upload_router_data(request: Request) -> dict[str, str]:
    """Build the router data of an upload event from its request.

    Uploads bypass the websocket, so the browser reports the backend url it
    sent the upload to in a header, as it does in the socket's CONNECT packet.

    Args:
        request: The incoming request.

    Returns:
        The reported backend url, or no router data when there is none.
    """
    if backend_url := reported_backend_url(request.headers.get("reflex-backend-url")):
        return {RouteVar.BACKEND_URL: backend_url}
    return {}


# Multipart form field carrying the JSON-encoded extra bound handler args.
# Uploads travel over a REST endpoint instead of the socket, so args bound to
# the handler (e.g. ``State.on_drop(rx.upload_files(...), field)``) ride in this
# field. Kept in sync with the matching literal in the web upload template.
UPLOAD_EVENT_ARGS_FIELD = "__reflex_event_args"

# Cap on the buffered bound-args field for streaming uploads. The args are small
# identifiers, so this only bounds the in-memory buffer against a hostile client
# (file parts are backpressured via the chunk iterator; this field is not).
MAX_UPLOAD_EVENT_ARGS_BYTES = 1024 * 1024

# What the client is told when the upload handler raises; the details go to the
# backend exception handler, which may run in prod.
_UPLOAD_HANDLER_ERROR = "The upload handler raised an exception."


def _decode_event_args(encoded: str | None) -> dict[str, Any]:
    """Decode the extra bound handler args sent alongside an upload.

    Args:
        encoded: The JSON-encoded args form field value, or ``None`` if absent.

    Returns:
        The decoded extra args, or an empty mapping if none were sent.

    Raises:
        HTTPException: If the value is present but not a valid JSON object.
    """
    if not encoded:
        return {}
    try:
        decoded = json.loads(encoded)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=400, detail="Malformed upload event args."
        ) from exc
    if not isinstance(decoded, dict):
        raise HTTPException(
            status_code=400, detail="Upload event args must be a JSON object."
        )
    return decoded


def _buffered_upload_args(form_data: FormData) -> dict[str, Any]:
    """Decode the bound handler args from a buffered upload's form data.

    Args:
        form_data: The parsed multipart form data.

    Returns:
        The decoded extra args, or an empty mapping if none were sent.

    Raises:
        HTTPException: If the args field is a file or not a valid JSON object.
    """
    raw_args = form_data.get(UPLOAD_EVENT_ARGS_FIELD)
    if raw_args is not None and not isinstance(raw_args, str):
        raise HTTPException(
            status_code=400,
            detail="Upload event args must be a text field, not a file.",
        )
    return _decode_event_args(raw_args)


class _UploadStreamingResponse(DisconnectAwareStreamingResponse):
    """Upload response whose start goes out with its first body message."""

    async def stream_response(self, send: Send) -> None:
        """Stream the body, holding the response start until the first body message.

        A body iterator that raises before yielding then leaves the response
        unstarted, so the app can still answer with an error status.

        Args:
            send: The ASGI send callable.
        """
        start: Message | None = None

        async def send_start_with_body(message: Message) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                start = message
                return
            if start is not None:
                await send(start)
                start = None
            await send(message)

        await super().stream_response(send_start_with_body)


async def _upload_buffered_file(
    request: Request,
    app: App,
    *,
    token: str,
    handler_name: str,
    handler_upload_param: tuple[str, Any],
) -> Response:
    """Handle buffered uploads on the standard upload endpoint.

    Returns:
        A streaming response for the buffered upload.
    """
    from reflex_base.event import Event
    from reflex_base.event.processor.event_processor import QueueShutDown

    from reflex.state import StateUpdate

    try:
        form_data = await request.form()
    except ClientDisconnect:
        return Response()

    form_data_closed = False

    async def _close_form_data() -> None:
        """Close the parsed form data exactly once."""
        nonlocal form_data_closed
        if form_data_closed:
            return
        form_data_closed = True
        await form_data.close()

    def _create_upload_event() -> Event:
        """Create an upload event using the live Starlette temp files.

        Returns:
            The upload event backed by the parsed files.

        Raises:
            HTTPException: If a ``files`` part is a plain form field.
        """
        extra_args = _buffered_upload_args(form_data)
        files = form_data.getlist("files")
        file_uploads = []
        for file in files:
            if not isinstance(file, StarletteUploadFile):
                raise HTTPException(
                    status_code=400, detail="Each files part must be a file."
                )
            file_uploads.append(_upload_file_from_starlette(file))

        return Event(
            name=handler_name,
            router_data=_upload_router_data(request),
            payload={**extra_args, handler_upload_param[0]: file_uploads},
        )

    event: Event | None = None
    try:
        event = _create_upload_event()
    finally:
        if event is None:
            await _close_form_data()

    if event is None:
        msg = "Upload event was not created."
        raise RuntimeError(msg)

    disconnect_seen = False

    def _mark_disconnected() -> None:
        nonlocal disconnect_seen
        disconnect_seen = True

    async def _ndjson_updates():
        """Process the upload event, generating ndjson updates.

        If the handler raises after an update was sent, the stream ends with an
        ``{"error": ...}`` frame, which the web upload template reports.

        Yields:
            Each state update as newline-delimited JSON.

        Raises:
            HTTPException: A 500 if the handler raises before any update was sent.
        """
        # Let the disconnect watcher run before we enqueue the upload handler.
        await asyncio.sleep(0)
        if disconnect_seen:
            return
        # Enqueue the task on the main event loop, but emit deltas to the local queue.
        updates = app.event_processor.enqueue_stream_delta(
            token, event, session_token=request.scope.get("reflex.session")
        )
        sent = False
        while True:
            try:
                delta = await anext(updates)
            except StopAsyncIteration:
                return
            except QueueShutDown:
                # The processor is not running: nothing ran or reported the
                # handler, so let the server log it.
                raise
            except Exception as err:
                # The event processor already reported the handler's exception,
                # so answer the client instead of letting the server log it again.
                if not sent:
                    # The response starts with its first chunk, so it can still fail.
                    raise HTTPException(
                        status_code=500, detail=_UPLOAD_HANDLER_ERROR
                    ) from err
                yield json_dumps({"error": _UPLOAD_HANDLER_ERROR}) + "\n"
                return
            sent = True
            yield json_dumps(StateUpdate(delta=delta)) + "\n"

    return _UploadStreamingResponse(
        _ndjson_updates(),
        media_type="application/x-ndjson",
        on_finish=_close_form_data,
        on_disconnect=_mark_disconnected,
    )


def _background_upload_accepted_response() -> StreamingResponse:
    """Return a minimal ndjson response for background upload dispatch."""

    def _accepted_updates():
        yield "{}\n"

    return StreamingResponse(
        _accepted_updates(),
        media_type="application/x-ndjson",
        status_code=202,
    )


async def _upload_chunk_file(
    request: Request,
    app: App,
    *,
    token: str,
    handler_name: str,
    handler_upload_param: tuple[str, Any],
    acknowledge_on_upload_endpoint: bool,
) -> Response:
    """Handle a streaming upload request.

    Returns:
        The streaming upload response.
    """
    from reflex_base.event import Event

    chunk_iter = UploadChunkIterator(maxsize=8)
    task_future: asyncio.Future[Any] | None = None

    async def _start_handler(extra_args_raw: str | None) -> None:
        """Dispatch the streaming handler once the bound args are parsed.

        Args:
            extra_args_raw: The raw JSON args form field, or ``None`` if absent.
        """
        nonlocal task_future
        event = Event(
            name=handler_name,
            router_data=_upload_router_data(request),
            payload={
                **_decode_event_args(extra_args_raw),
                handler_upload_param[0]: chunk_iter,
            },
        )
        task_future = await app.event_processor.enqueue(
            token, event, session_token=request.scope.get("reflex.session")
        )
        chunk_iter.set_consumer_task(task_future)

    parser = _UploadChunkMultipartParser(
        headers=request.headers,
        stream=request.stream(),
        chunk_iter=chunk_iter,
        on_args_ready=_start_handler,
    )

    try:
        await parser.parse()
    except ClientDisconnect:
        if task_future is not None:
            task_future.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task_future
        return Response()
    except (MultiPartException, RuntimeError, ValueError) as err:
        await chunk_iter.fail(err)
        return JSONResponse({"detail": str(err)}, status_code=400)

    try:
        await chunk_iter.finish()
    except RuntimeError as err:
        return JSONResponse({"detail": str(err)}, status_code=400)

    if acknowledge_on_upload_endpoint:
        return _background_upload_accepted_response()
    return Response(status_code=202)


header_content_disposition = b"content-disposition"
header_content_type = b"content-type"
header_x_content_type_options = b"x-content-type-options"


class UploadedFilesHeadersMiddleware:
    """ASGI middleware that adds security headers to uploaded file responses."""

    def __init__(self, app: ASGIApp) -> None:
        """Wrap an ASGI application with upload security headers.

        Args:
            app: The ASGI application to wrap.
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Add Content-Disposition and X-Content-Type-Options headers.

        Args:
            scope: The ASGI scope.
            receive: The ASGI receive callable.
            send: The ASGI send callable.
        """
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: MutableMapping[str, Any]) -> None:
            if message["type"] == "http.response.start":
                content_disposition = None
                content_type = None
                headers = [(header_x_content_type_options, b"nosniff")]
                for header_name, header_value in message.get("headers", []):
                    lower_name = header_name.lower()
                    if lower_name == header_content_disposition:
                        content_disposition = header_value.lower()
                        # Always append content-disposition header if non-empty.
                        continue
                    if lower_name == header_x_content_type_options:
                        # Always replace this value with "nosniff", so ignore existing value.
                        continue
                    if lower_name == header_content_type:
                        content_type = header_value.lower()
                    headers.append((header_name, header_value))
                if content_type != b"application/pdf":
                    # Unknown content or non-PDF forces download.
                    content_disposition = b"attachment"
                if content_disposition:
                    headers.append((header_content_disposition, content_disposition))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


def upload(app: App):
    """Upload files, dispatching to buffered or streaming handling.

    Args:
        app: The app to upload the file for.

    Returns:
        The upload function.
    """

    async def upload_file(request: Request):
        """Upload a file.

        Args:
            request: The Starlette request object.

        Returns:
            The upload response.

        Raises:
            UploadValueError: If the handler does not have a supported annotation.
            UploadTypeError: If a non-streaming upload is wired to a background task.
            HTTPException: when the request does not include token / handler headers,
                when the handler header does not name a registered event handler,
                or when the caller was built against a different wire-name scheme.
        """
        from reflex_base.event import (
            resolve_upload_chunk_handler_param,
            resolve_upload_handler_param,
        )

        token, handler_name = _require_upload_headers(request)
        try:
            authorize(request.scope.get("reflex.session"), token)
        except exceptions.SessionAuthorizationError as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        registered_event_handler = RegistrationContext.get().event_handlers.get(
            handler_name
        )
        if registered_event_handler is None:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown upload event handler: {handler_name!r}.",
            )
        event_handler = registered_event_handler.handler

        if event_handler.is_background:
            try:
                handler_upload_param = resolve_upload_chunk_handler_param(event_handler)
            except exceptions.UploadValueError:
                pass
            else:
                return await _upload_chunk_file(
                    request,
                    app,
                    token=token,
                    handler_name=handler_name,
                    handler_upload_param=handler_upload_param,
                    acknowledge_on_upload_endpoint=True,
                )

        handler_upload_param = resolve_upload_handler_param(event_handler)
        return await _upload_buffered_file(
            request,
            app,
            token=token,
            handler_name=handler_name,
            handler_upload_param=handler_upload_param,
        )

    return upload_file
