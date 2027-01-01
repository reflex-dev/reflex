"""Event namespaces bridging client sessions to the Reflex event loop."""

from __future__ import annotations

import asyncio
import collections
import contextlib
import dataclasses
import functools
import ipaddress
import json
import logging
import re
import time
import urllib.parse
import uuid
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Iterable, Mapping, MutableMapping, Sequence
from datetime import timedelta
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple

from reflex_base import constants, otel
from reflex_base.config import get_config
from reflex_base.environment import auto_reload_cooldown, environment
from reflex_base.event import _EVENT_FIELDS, Event
from reflex_base.event.context import EventContext
from reflex_base.event.processor.browser_calls import (
    RID_KEY,
    ClientToken,
    PageId,
    RequestId,
)
from reflex_base.event.processor.event_processor import _error_record
from reflex_base.session import SHARED_TOKEN_PREFIX, SessionToken, authorize
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.types import is_non_string_sequence
from starlette.websockets import WebSocket, WebSocketDisconnect
from typing_extensions import Buffer

from reflex.channels import MAX_MESSAGE_BUFFERS, ChannelSession, is_reserved_event
from reflex.istate.data import SessionData
from reflex.session_middleware import _clip, _trusted_forwarded_value
from reflex.state import StateUpdate
from reflex.utils import exceptions, format
from reflex.utils.exec import is_prod_mode
from reflex.utils.token_manager import RedisTokenManager, TokenManager

if TYPE_CHECKING:
    from reflex.app import App, _SocketOriginCheck

logger = logging.getLogger(__name__)

# Protocol-level message names for the plain WebSocket transport. These are
# reserved (underscore-prefixed) and never dispatched as application events.
# They must match the names in packages/reflex-frontend/src/utils/helpers/websocket.js.
CONNECT_MESSAGE = "_connect"
HANDSHAKE_MESSAGE = "_handshake"
PING_MESSAGE = "_ping"
PONG_MESSAGE = "_pong"
OPEN_MESSAGE = "_open"
OPENED_MESSAGE = "_opened"
CLOSE_MESSAGE = "_close"
CHANNEL_ERROR_MESSAGE = "_error"

# Close reason prefix of a connect frame refused for its size; the limit
# follows it. It must match the client's in websocket.js.
MAX_MESSAGE_SIZE_REASON = "max_message_size="

# Wire protocol version, announced in the handshake, so that a client can tell
# what the backend it reached speaks once the protocol changes.
PROTOCOL_VERSION = 2

# Binary channel frames align every attachment to this boundary so the client
# can view them as typed arrays without copying.
_FRAME_ALIGNMENT = 8

# Application-level socket event names, resolved once for the hot paths.
_EVENT = str(constants.SocketEvent.EVENT)
_PING = str(constants.SocketEvent.PING)
_CLIENT_ERROR = str(constants.SocketEvent.CLIENT_ERROR)
_SESSION_REFRESH = "session_refresh"
_RESULT = str(constants.SocketEvent.RESULT)
# The page load of a frontend that cannot return the results of the scripts
# the backend awaits.
_NO_PAGE = PageId("")
# A page load id longer than this, which the frontend's UUIDs never are, is
# ignored: the token manager stores it with the session's redis record.
_MAX_PAGE_ID_LENGTH = 64

# Frames carry no separator whitespace: it is pure overhead on the wire.
_COMPACT = (",", ":")

# The heartbeat frame is static; serialize it once.
_PING_FRAME = json.dumps([PING_MESSAGE], separators=_COMPACT)

# ASGI scope key holding the connection-scoped router_data.
_STATIC_ROUTER_DATA = "_reflex_static_router_data"

# ASGI scope key holding the backend url the browser reported at connect.
_BACKEND_URL = "_reflex_backend_url"


def _decode_header_octets(octets: bytes) -> str:
    """Decode a header name or value, as UTF-8 where it is valid.

    Args:
        octets: The raw header name or value.

    Returns:
        The decoded text.
    """
    try:
        return octets.decode()
    except UnicodeDecodeError:
        # Header octets need not be UTF-8; Latin-1 maps every byte, as ASGI
        # servers and Starlette decode them.
        return octets.decode("latin-1")


def _decode_asgi_headers(headers: Iterable[tuple[bytes, bytes]]) -> dict[str, str]:
    """Decode raw ASGI scope header pairs into a str-keyed dict.

    ASGI keeps a repeated header as separate pairs, so their values are combined in
    order: cookies with "; " (RFC 9113 section 8.2.3), any other field with ", "
    (RFC 9110 section 5.3).

    Args:
        headers: Raw (name, value) byte pairs from the ASGI scope.

    Returns:
        A dict mapping decoded header names to decoded values.
    """
    decoded: dict[str, str] = {}
    for raw_name, raw_value in headers:
        # The common all-UTF-8 case decodes without a function call per header.
        try:
            name = raw_name.decode()
            value = raw_value.decode()
        except UnicodeDecodeError:
            name = _decode_header_octets(raw_name)
            value = _decode_header_octets(raw_value)
        if name in decoded:
            decoded[name] += ("; " if name == "cookie" else ", ") + value
        else:
            decoded[name] = value
    return decoded


def _is_port(text: str) -> bool:
    """Return whether text is a port number.

    Args:
        text: The text after the ``:`` of an address.

    Returns:
        Whether the text is ASCII digits for a number from 0 to 65535.
    """
    return len(text) <= 5 and text.isascii() and text.isdigit() and int(text) < 65536


def _forwarded_client_ip(entry: str) -> str | None:
    """Normalize an ``X-Forwarded-For`` entry to an IP address.

    Args:
        entry: The entry, an IP address with an optional port and IPv6 brackets.

    Returns:
        The normalized address, or None when the entry is not an IP address.
    """
    if entry.startswith("["):
        entry, closed, rest = entry[1:].partition("]")
        port_ok = not rest or (rest.startswith(":") and _is_port(rest[1:]))
        if not closed or not port_ok:
            return None
    elif entry.count(":") == 1:
        entry, _, port = entry.partition(":")
        if not _is_port(port):
            return None
    if "%" in entry:
        # A zone index only means something on the proxy's own host, and
        # ``ipaddress`` keeps it without validating it.
        return None
    try:
        ip = ipaddress.ip_address(entry)
    except ValueError:
        return None
    # A dual-stack proxy writes an IPv4 client as ``::ffff:a.b.c.d``.
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return str(ip)


def build_static_router_data(sid: str, asgi_scope: Mapping[str, Any]) -> dict[str, Any]:
    """Build the router_data entries that are constant for a connection.

    Args:
        sid: The session id.
        asgi_scope: The ASGI scope of the client connection.

    Returns:
        The connection-scoped router_data entries.
    """
    headers = _decode_asgi_headers(asgi_scope["headers"])

    # Get the client IP.
    if client := asgi_scope.get("client"):
        client_ip = client[0]
        headers["asgi-scope-client"] = client_ip
    else:
        client_ip = "0.0.0.0"

    # X-Forwarded-For is client-controlled unless the request arrived through
    # a configured chain of trusted reverse proxies.
    forwarded_ip = _trusted_forwarded_value(
        headers.get("x-forwarded-for", ""), get_config().trusted_proxy_hops
    )
    if forwarded_ip is not None:
        if (normalized_ip := _forwarded_client_ip(forwarded_ip)) is not None:
            client_ip = normalized_ip
        else:
            logger.debug(
                f"Ignoring X-Forwarded-For entry {_clip(forwarded_ip)}: "
                "not an IP address."
            )
    return {
        constants.RouteVar.SESSION_ID: sid,
        constants.RouteVar.HEADERS: headers,
        constants.RouteVar.CLIENT_IP: client_ip,
        constants.RouteVar.BACKEND_URL: asgi_scope.get(_BACKEND_URL, ""),
    }


def connect_auth(auth: Any) -> tuple[Any, Any, str, PageId, str]:
    """Get the boot event, frontend state schema, client token, page load and backend url a session's connect carries.

    The frontend sends its client token and hydrate event with the connect, so
    the token stays out of the socket URL and the event is processed without
    waiting for the connect acknowledgement round trip.

    Args:
        auth: The connect payload.

    Returns:
        The boot event and the state schema hash, each None if not carried, the
        client token, empty if not carried, and the id of the page load the tab
        connects from, empty from a frontend that cannot return the results of
        the scripts the backend awaits, and in place of an id that is no string
        of at most _MAX_PAGE_ID_LENGTH characters. Last the backend url the
        browser reports, empty unless it is shaped like one.
    """
    if not isinstance(auth, dict):
        return None, None, "", _NO_PAGE, ""
    token = auth.get(constants.CompileVars.CONNECT_AUTH_TOKEN)
    page = auth.get(constants.CompileVars.CONNECT_AUTH_PAGE)
    return (
        auth.get(constants.CompileVars.CONNECT_AUTH_EVENT),
        auth.get(constants.CompileVars.CONNECT_AUTH_STATE_SCHEMA),
        token if isinstance(token, str) else "",
        PageId(page)
        if isinstance(page, str) and len(page) <= _MAX_PAGE_ID_LENGTH
        else _NO_PAGE,
        format.reported_backend_url(
            auth.get(constants.CompileVars.CONNECT_AUTH_BACKEND_URL)
        ),
    )


class _SocketPolicy(NamedTuple):
    """The event socket's heartbeat and message size settings."""

    # Seconds between heartbeat pings.
    ping_interval: float

    # Seconds past the interval a client may stay silent.
    ping_timeout: float

    # The message size limit in bytes.
    max_message_size: int

    @property
    def silence_limit(self) -> float:
        """Seconds a client may stay silent before its session ends.

        Returns:
            The ping interval plus the ping timeout.
        """
        return self.ping_interval + self.ping_timeout


def _socket_policy() -> _SocketPolicy:
    """Read the event socket's settings, per connection.

    Returns:
        The settings currently configured.
    """
    return _SocketPolicy(
        environment.REFLEX_SOCKET_INTERVAL.get().total_seconds(),
        environment.REFLEX_SOCKET_TIMEOUT.get().total_seconds(),
        environment.REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE.get(),
    )


def _closing(sid: str, reason: str, code: int) -> int:
    """Log why a session is closing, at debug level.

    Every reason is client-driven, so logging louder would let a hostile
    client flood the logs.

    Args:
        sid: The session id.
        reason: Why the session closes.
        code: The websocket close code.

    Returns:
        The close code, to close the session with.
    """
    logger.debug("Closing session %s: %s.", sid, reason)
    return code


def _dumps(obj: Any) -> str:
    """Serialize a frame compactly, as text that is valid UTF-8.

    Args:
        obj: The frame to serialize.

    Returns:
        The JSON text.
    """
    text = format.json_dumps(obj, separators=_COMPACT)
    if not text.isascii():
        try:
            text.encode()
        except UnicodeEncodeError:
            # An unpaired surrogate (a non-UTF-8 file name decodes to one)
            # cannot travel as text; escape it, as ensure_ascii would.
            return text.encode(errors="backslashreplace").decode()
    return text


def _parse_frame(text: str) -> Any:
    """Parse a text frame.

    Args:
        text: The raw frame text.

    Returns:
        The decoded JSON, or None if the text is not JSON.
    """
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        # Besides a JSONDecodeError, the decoder raises a plain ValueError for
        # an integer past the digit limit and exhausts its stack on deeply
        # nested JSON; all are just a malformed frame here.
        return None


def utf8_size(data: str | bytes) -> int:
    """Size of a serialized message in UTF-8 bytes.

    ASCII payloads (the common case) are sized without encoding a copy.

    Args:
        data: The serialized message, text or binary.

    Returns:
        The number of bytes the message occupies on the wire.
    """
    if isinstance(data, bytes):
        return len(data)
    return len(data) if data.isascii() else len(data.encode())


def exceeds_message_limit(data: str | bytes, max_size: int) -> bool:
    """Whether a received message is over the policy limit.

    The limit counts UTF-8 bytes, and UTF-8 encodes 1-4 bytes per character:
    more characters than the limit is certainly over, a quarter or fewer
    certainly under, so only the range between is measured exactly -- and an
    ASCII payload, which is most of them, is measured without a copy. Mirrors
    ``exceedsMessageLimit`` in packages/reflex-frontend/src/utils/helpers/websocket.js.

    Args:
        data: The received message, text or binary.
        max_size: The limit in bytes.

    Returns:
        Whether the message exceeds it.
    """
    if isinstance(data, bytes):
        return len(data) > max_size
    length = len(data)
    return length > max_size or (length * 4 > max_size and utf8_size(data) > max_size)


def encode_channel_frame(
    event: str, data: Any, channel: str, buffers: Sequence[Buffer]
) -> bytes:
    """Serialize a channel message carrying binary attachments.

    The frame is a 4-byte little-endian header length, the JSON header
    ``[event, data, channel, [lengths]]``, then the attachments, each padded
    so every payload starts on an 8-byte boundary.

    Args:
        event: The message name.
        data: The JSON-serializable metadata.
        channel: The channel name.
        buffers: The binary attachments.

    Returns:
        The frame bytes.
    """
    # In bytes: len() counts items, which is not the size of a typed array.
    sizes = [memoryview(buffer).nbytes for buffer in buffers]
    header = _dumps([event, data, channel, sizes]).encode()
    parts: list[Buffer] = [len(header).to_bytes(4, "little"), header]
    offset = 4 + len(header)
    for buffer, size in zip(buffers, sizes, strict=True):
        padding = -offset % _FRAME_ALIGNMENT
        if padding:
            parts.append(bytes(padding))
        parts.append(buffer)
        offset += padding + size
    return b"".join(parts)


def decode_channel_frame(frame: bytes) -> tuple[str, Any, str, list[bytes]]:
    """Deserialize a binary channel frame.

    Args:
        frame: The raw frame bytes.

    Returns:
        The message name, metadata, channel name and binary attachments.

    Raises:
        ValueError: If the frame does not follow the binary channel format.
    """
    if len(frame) < 4:
        msg = "Binary frame is too short to hold a header length."
        raise ValueError(msg)
    header_size = int.from_bytes(frame[:4], "little")
    if 4 + header_size > len(frame):
        # The frame is the only bound the header needs: the transport rejects
        # one over the size limit before decoding it.
        msg = f"Binary frame declares an unusable header size {header_size}."
        raise ValueError(msg)
    try:
        header = json.loads(frame[4 : 4 + header_size])
    except RecursionError as ex:
        # The JSON decoder recurses per nesting level, so a header nested
        # deeper than its stack allows never parses. That is malformed input
        # like any other, and callers should not have to know that the
        # decoder signals it differently.
        msg = "Binary frame header is nested too deeply."
        raise ValueError(msg) from ex
    match header:
        case [str(event), data, str(channel), [*lengths]] if all(
            isinstance(length, int) and not isinstance(length, bool) and length >= 0
            for length in lengths
        ):
            pass
        case _:
            msg = "Binary frame header is malformed."
            raise ValueError(msg)
    if len(lengths) > MAX_MESSAGE_BUFFERS:
        msg = f"Binary frame carries more than {MAX_MESSAGE_BUFFERS} attachments."
        raise ValueError(msg)
    buffers: list[bytes] = []
    offset = 4 + header_size
    for length in lengths:
        offset += -offset % _FRAME_ALIGNMENT
        end = offset + length
        if end > len(frame):
            msg = "Binary frame is shorter than its declared attachments."
            raise ValueError(msg)
        buffers.append(frame[offset:end])
        offset = end
    return event, data, channel, buffers


# Size of the frames one connection may have waiting behind the one being
# written. Past it the client has stopped reading, and is dropped: it would
# otherwise buffer without bound until its heartbeat times out.
_MAX_SEND_BACKLOG = 16 * 1024 * 1024


class _Connection:
    """One client websocket, as the transport sends to and closes it.

    Sending only queues a frame for the connection's own writer task, so a
    client that stops reading cannot stall the coroutines emitting to it.
    Closing ends the session's receive loop, which closes the socket itself:
    a server may not complete a close sent while a receive is pending on it.
    """

    def __init__(self, websocket: WebSocket):
        """Start the connection's writer.

        Args:
            websocket: The client websocket connection.
        """
        self.websocket = websocket
        # When a frame last arrived, for the heartbeat's liveness check.
        self.last_received = time.monotonic()
        # The code to close with, once the connection is ending.
        self.close_code: int | None = None
        self._frames: collections.deque[str | bytes] = collections.deque()
        # Size of the frames waiting behind the one being written.
        self._backlog = 0
        self._ready = asyncio.Event()
        self._lifetime: asyncio.Timeout | None = None
        self._writer = asyncio.create_task(self._write())

    def send(self, frame: str | bytes) -> bool:
        """Queue a frame for the client, closing a connection that stopped reading.

        Args:
            frame: The serialized text or binary frame.

        Returns:
            Whether the frame was queued on a connection that is not closing.
        """
        if self.close_code is not None:
            return False
        frames = self._frames
        backlog = self._backlog + len(frame)
        # One frame may exceed the bound; frames piling up behind it may not.
        # Checked before queueing: the writer runs on until teardown stops it.
        if backlog > _MAX_SEND_BACKLOG and frames:
            logger.debug("Closing a session whose client stopped reading.")
            self.close(1008)
            return False
        frames.append(frame)
        self._backlog = backlog
        self._ready.set()
        return True

    async def _write(self) -> None:
        """Write the queued frames in order until the connection ends."""
        websocket = self.websocket
        frames = self._frames
        try:
            while True:
                await self._ready.wait()
                self._ready.clear()
                while frames:
                    frame = frames.popleft()
                    self._backlog -= len(frame)
                    if isinstance(frame, str):
                        await websocket.send_text(frame)
                    else:
                        await websocket.send_bytes(frame)
        except Exception:
            # The connection went away mid-write; its receive loop cleans up.
            logger.debug("Failed to write to a client websocket.", exc_info=True)

    def attach(self, lifetime: asyncio.Timeout) -> None:
        """Let close() end the receive loop running under a lifetime.

        Args:
            lifetime: The timeout the session's receive loop runs under.
        """
        self._lifetime = lifetime
        if self.close_code is not None:
            lifetime.reschedule(0)

    def close(self, code: int) -> None:
        """End the session with a close code, dropping further sends.

        Args:
            code: The websocket close code.
        """
        if self.close_code is not None:
            return
        self.close_code = code
        lifetime = self._lifetime
        if lifetime is not None and not lifetime.expired():
            # Fires at the receive loop's next await, which ends it.
            lifetime.reschedule(0)

    def stop(self) -> None:
        """Stop writing, dropping the frames not written yet."""
        self._lifetime = None
        self._writer.cancel()


# The values a mismatch report names; past them, new values count as one.
_MAX_MISMATCH_VALUES = 32
# Longer reported values count as malformed, and their detail is cut to this.
_MAX_MISMATCH_VALUE_LENGTH = 64
# What a value of no valid shape, and one past the cap, are counted as.
_MALFORMED = "<malformed>"
_OTHER = "<other>"
# A PEP 440 version, as a release or a checkout of Reflex reports it.
_VERSION_SHAPE = re.compile(
    r"[0-9]+(\.[0-9]+)*((a|b|rc)[0-9]+)?(\.post[0-9]+)?(\.dev[0-9]+)?"
    r"(\+[a-z0-9]+(\.[a-z0-9]+)*)?",
    re.ASCII,
)
# The md5 hex digest a state schema is.
_SCHEMA_SHAPE = re.compile(r"[0-9a-f]{32}")
# An event handler's full name, and the longest one counted by name.
_EVENT_NAME_SHAPE = re.compile(r"[A-Za-z0-9_.]+", re.ASCII)
_MAX_EVENT_NAME_LENGTH = 256


@dataclasses.dataclass(slots=True)
class _MismatchCounts:
    """Counts the values frontends report that the backend does not match.

    Clients repeat a value, so each one is due a warning at its 1st, 10th,
    100th... report only. Past ``_MAX_MISMATCH_VALUES`` values, new ones count
    as one, so a client inventing values grows neither the counts nor the log.
    """

    # The shape of a value a frontend reports; any other counts as malformed.
    shape: re.Pattern[str]
    # Longer values count as malformed too.
    max_length: int = _MAX_MISMATCH_VALUE_LENGTH

    counts: dict[str, int] = dataclasses.field(default_factory=dict)
    # How many values are counted by name; the two catch-alls are not.
    named: int = 0

    def count(self, value: Any) -> tuple[str, int] | None:
        """Count a report of a value.

        Args:
            value: The value the frontend reported, client-controlled.

        Returns:
            The name the value counts under, which leaves nothing to sanitize,
            and its count so far, if the report is due a warning; else None.
        """
        if (
            not isinstance(value, str)
            or len(value) > self.max_length
            or not self.shape.fullmatch(value)
        ):
            value = _MALFORMED
        elif value not in self.counts:
            if self.named < _MAX_MISMATCH_VALUES:
                self.named += 1
            else:
                value = _OTHER
        count = self.counts[value] = self.counts.get(value, 0) + 1
        return (value, count) if str(count).rstrip("0") == "1" else None


def _quantity(count: int, noun: str) -> str:
    """Name a count of something.

    Args:
        count: How many.
        noun: What, in the singular.

    Returns:
        The count with the noun, in the plural unless it is one.
    """
    return f"1 {noun}" if count == 1 else f"{count} {noun}s"


@dataclasses.dataclass(slots=True)
class _MismatchReports:
    """Reports connects from frontends built with another value than the backend's.

    Each value is warned about at its 1st, 10th, 100th... connect with the
    count so far, and every connect is detailed at debug.
    """

    # What the value is, as the messages name it.
    subject: str
    counts: _MismatchCounts

    def report(self, sid: str, frontend: Any, backend: str) -> None:
        """Report a connect whose frontend was built with another value.

        Args:
            sid: The session id.
            frontend: The value the frontend reported, client-controlled.
            backend: The backend's value.
        """
        logger.debug(
            f"Frontend {self.subject} "
            f"{format.sanitize_client_log_value(frontend, _MAX_MISMATCH_VALUE_LENGTH)} "
            f"for session {sid} does not match the backend {self.subject} {backend}."
        )
        if (due := self.counts.count(frontend)) is not None:
            value, count = due
            logger.warning(
                f"Frontend {self.subject} {value} does not match the backend "
                f"{self.subject} {backend} ({_quantity(count, 'connect')} so far)."
            )


@dataclasses.dataclass
class _ErrorBudget:
    """Bounds error-level logging driven by one kind of client traffic.

    Per session, because one client must not fill the log; and per time
    window, because per-session budgets reset on reconnect and so do not stop
    scripted reconnect loops.
    """

    # What the budget covers, for the message that announces suppression.
    label: str

    max_per_session: int
    max_per_window: int
    window_seconds: float

    counts: dict[str, int] = dataclasses.field(default_factory=dict)
    window_start: float = 0.0
    window_count: int = 0

    def allows(self, sid: str) -> bool:
        """Whether another record for this session fits the budget.

        Args:
            sid: The session id.

        Returns:
            Whether the record may be written.
        """
        session_count = self.counts.get(sid, 0)
        if session_count >= self.max_per_session:
            return False
        now = time.monotonic()
        if now - self.window_start > self.window_seconds:
            self.window_start = now
            self.window_count = 0
        if self.window_count >= self.max_per_window:
            if self.window_count == self.max_per_window:
                # Warn once per window so suppression is visible in the logs
                # and a flooding client cannot silently starve reports from
                # other sessions.
                self.window_count += 1
                logger.warning(
                    f"More than {self.max_per_window} {self.label} in "
                    f"{self.window_seconds:.0f}s; suppressing further reports "
                    "for this window."
                )
            return False
        self.window_count += 1
        self.counts[sid] = session_count + 1
        return True

    def forget(self, sid: str) -> None:
        """Drop a disconnected session's counter.

        Args:
            sid: The session id.
        """
        self.counts.pop(sid, None)


@dataclasses.dataclass(slots=True)
class _SocketSession:
    """The browser session of one socket connection.

    Attributes:
        session: The session that authorizes the socket's events.
        refresh_at: When to ask the client to renew its credential.
        from_cookie: Whether the socket connected with a valid session cookie.
    """

    session: SessionToken
    refresh_at: float
    from_cookie: bool


class BaseEventNamespace(ABC):
    """Transport-agnostic handler for client event sessions."""

    # The application object.
    app: App

    # Whether the transport carries channels (reflex.channels).
    supports_channels: ClassVar[bool] = False

    # Maximum error-level log entries a single session may produce, per kind
    # of client-triggered error, before further ones from it are dropped.
    _MAX_CLIENT_ERRORS_PER_SID = 5

    # Process-wide bound on those entries per time window; per-SID budgets
    # alone reset on reconnect, so scripted reconnects could otherwise flood
    # the logs.
    _CLIENT_ERROR_WINDOW_SECONDS = 60.0
    _MAX_CLIENT_ERRORS_PER_WINDOW = 20

    # Longest request id accepted on an event; the frontend's are far shorter.
    _MAX_REQUEST_ID_LENGTH = 64

    def __init__(self, namespace: str, app: App):
        """Initialize the event namespace.

        Args:
            namespace: The namespace.
            app: The application object.
        """
        self.namespace = namespace
        self.app = app

        # Use TokenManager for distributed duplicate tab prevention
        self._token_manager = TokenManager.create()

        # Client-reported errors and server-side handler failures are both
        # driven by client traffic, but a client chooses how many reports it
        # sends while a handler traceback means a real bug, so one cannot be
        # allowed to suppress the other.
        self._client_error_budget = self._error_budget("client_error reports")
        self._handler_error_budget = self._error_budget("handler errors")
        # Apart, so a flood of one cannot hide the other.
        self._version_mismatches = _MismatchReports(
            "version", _MismatchCounts(_VERSION_SHAPE)
        )
        self._schema_mismatches = _MismatchReports(
            "state schema", _MismatchCounts(_SCHEMA_SHAPE)
        )
        self._unknown_events = _MismatchCounts(
            _EVENT_NAME_SHAPE, _MAX_EVENT_NAME_LENGTH
        )

        # In dev, warn about values that handlers triggered from the frontend
        # return, which nothing receives. Read once: handle_event is the hot path.
        self._warn_dropped_results = not is_prod_mode()
        # The handlers already warned about, so each warns once.
        self._warned_dropped_results: set[str] = set()

        # The page load each SID connected from, dropped as soon as the socket
        # disconnects: a script a backend task awaits stops with its page.
        self._sid_pages: dict[str, PageId] = {}
        self._sessions: dict[str, _SocketSession] = {}

    @classmethod
    def _error_budget(cls, label: str) -> _ErrorBudget:
        """Build a budget for one kind of client-triggered error logging.

        Args:
            label: What the budget covers, for the suppression message.

        Returns:
            The budget.
        """
        return _ErrorBudget(
            label=label,
            max_per_session=cls._MAX_CLIENT_ERRORS_PER_SID,
            max_per_window=cls._MAX_CLIENT_ERRORS_PER_WINDOW,
            window_seconds=cls._CLIENT_ERROR_WINDOW_SECONDS,
        )

    @property
    def token_to_sid(self) -> Mapping[str, str]:
        """Token to SID mapping for backward compatibility.

        Note: this mapping is read-only.

        Returns:
            The token to SID mapping.
        """
        # For backward compatibility, expose the underlying dict
        return self._token_manager.token_to_sid

    @property
    def sid_to_token(self) -> dict[str, str]:
        """SID to token mapping for backward compatibility.

        Returns:
            The SID to token mapping dict.
        """
        # For backward compatibility, expose the underlying dict
        return self._token_manager.sid_to_token

    @abstractmethod
    async def emit(self, event: str, data: Any = None, to: str | None = None) -> None:
        """Emit an event to a connected client session, or to all of them.

        Args:
            event: The event name.
            data: The event payload.
            to: The session id to emit to; every connected session if None.
        """

    @abstractmethod
    async def _close_connection(self, sid: str, reason: str) -> None:
        """Close a session's connection, for its client to reconnect.

        Args:
            sid: The session id.
            reason: Why the session closes, for the debug log.
        """

    async def handle_connect(
        self,
        sid: str,
        token: str,
        subprotocol: str | None,
        frontend_schema: Any = None,
        *,
        session: SessionToken | None = None,
        update_state: bool = True,
        page: PageId = _NO_PAGE,
    ) -> None:
        """Handle a new client session connecting.

        Args:
            sid: The session id.
            token: The client token the connect carries, empty if none.
            subprotocol: The websocket subprotocol offered by the client.
            frontend_schema: The state schema hash the frontend was compiled
                for; None from a frontend too old to send one.
            session: The browser session its cookie authenticated, if any.
            update_state: Whether to record the new sid and token on the state;
                see link_token_to_sid.
            page: The page load the tab connects from; see connect_auth.

        Raises:
            Exception: Whatever made linking the token fail, once the session
                is undone.
        """
        if otel.enabled:
            otel.record_connection(1)
        if isinstance(self._token_manager, RedisTokenManager):
            # Make sure this instance is watching for updates from other instances.
            await self._token_manager.ensure_lost_and_found_subscribed(self.emit_update)
        issued_session = None
        if environment.REFLEX_SESSION_TOKEN_MODE.get() == "off":
            # A token in the namespace of shared states would open one.
            if not token or token.startswith(SHARED_TOKEN_PREFIX):
                token = str(uuid.uuid4())
                await self.emit("new_token", token, to=sid)
        else:
            manager = self.app._session_token_manager
            from_cookie = session is not None
            if session is None:
                session = issued_session = manager.create()
            self._sessions[sid] = _SocketSession(
                session, session.issued_at + manager.refresh_interval, from_cookie
            )
            if (bound_token := manager.client_token_for(session, token)) != token:
                token = bound_token
                await self.emit("new_token", token, to=sid)
        try:
            new_token = await self.link_token_to_sid(
                sid, token, update_state=update_state, page=page
            )
            if (processor := self.app._event_processor) is not None:
                # A tab that reloaded or left the page stopped its scripts;
                # one given a new token takes them along.
                processor._browser_calls.connecting(
                    ClientToken(token),
                    page,
                    None if new_token is None else ClientToken(new_token),
                )
            self._sid_pages[sid] = page
            if issued_session is not None:
                await self.emit(
                    "session_token",
                    self.app._session_token_manager.encode(
                        issued_session, exchange=True
                    ),
                    to=sid,
                )
        except Exception:
            # A failed connect may never reach handle_disconnect, so undo the
            # session and any token link made above before the error ends it.
            self._sid_pages.pop(sid, None)
            self._sessions.pop(sid, None)
            if (linked_token := self.sid_to_token.get(sid)) is not None:
                if (processor := self.app._event_processor) is not None:
                    # The tab's browser calls wait for it as after a disconnect.
                    processor._browser_calls.disconnect(
                        ClientToken(linked_token), processor.browser_call_grace_period
                    )
                await self._token_manager.disconnect_token(linked_token, sid)
            raise
        if subprotocol and subprotocol != constants.Reflex.VERSION:
            self._version_mismatches.report(sid, subprotocol, constants.Reflex.VERSION)
        # A frontend compiled for another state tree is told so before it
        # hydrates. The backend hash is cached on the state class.
        if (
            frontend_schema is not None
            and self.app._state is not None
            and frontend_schema
            != (backend_schema := self.app._state._to_frontend_schema())
        ):
            self._schema_mismatches.report(sid, frontend_schema, backend_schema)
            await self.emit(
                str(constants.SocketEvent.STATE_MISMATCH),
                {
                    "backend": backend_schema,
                    "reload_cooldown_ms": auto_reload_cooldown()
                    // timedelta(milliseconds=1),
                },
                to=sid,
            )

    async def _open_session(
        self,
        sid: str,
        auth: Any,
        subprotocol: str | None,
        asgi_scope: MutableMapping[str, Any] | None,
    ) -> tuple[bool, Any]:
        """Link a connecting session, reading the token and boot event its connect carries.

        Args:
            sid: The session id.
            auth: The connect payload.
            subprotocol: The websocket subprotocol offered by the client.
            asgi_scope: The ASGI scope of the client connection, if known. It
                holds the browser session its cookie authenticated, and keeps
                the backend url the connect reports for the session's events.

        Returns:
            Whether the session still holds the token it linked, and its boot
            event if any.
        """
        boot_event, frontend_schema, token, page, backend_url = connect_auth(auth)
        session = None
        if asgi_scope is not None:
            session = asgi_scope.get("reflex.session")
            asgi_scope[_BACKEND_URL] = backend_url
        await self.handle_connect(
            sid,
            token,
            subprotocol,
            frontend_schema,
            session=session,
            update_state=boot_event is None,
            page=page,
        )
        return sid in self._token_manager.sid_to_token, boot_event

    def _resume_browser_calls(self, sid: str) -> None:
        """End the grace period of the browser calls of a session's token, its connect accepted.

        Called once the session's boot event, if any, was dispatched: a connect
        refused for it disconnects again without restarting the grace period.

        Args:
            sid: The session id.
        """
        if (processor := self.app._event_processor) is not None and (
            token := self.sid_to_token.get(sid)
        ) is not None:
            processor._browser_calls.connected(ClientToken(token))

    async def _handle_boot_event(
        self, sid: str, dispatch: Awaitable[None]
    ) -> int | None:
        """Await the dispatch of a connect's boot event, the session's first event.

        A session whose boot event failed is ended: kept open, it would leave
        the client waiting for a hydrate that never comes instead of retrying.

        Args:
            sid: The session id.
            dispatch: The transport's dispatch of the boot event, raising
                whatever made it fail.

        Returns:
            None once dispatched, else the close code to end the session with.
        """
        try:
            await dispatch
        except Exception as exc:
            return self._handler_failed(sid, "the boot event", exc) or 1011
        return None

    def _handler_failed(self, sid: str, what: str, error: Exception) -> int | None:
        """Apply the failure policy to a handler that raised.

        Undeserializable input is client-controlled and a Reflex client never
        sends it, so it ends the session quietly; anything else is a
        server-side bug, logged within the session's error budget.

        Args:
            sid: The session id.
            what: What was being handled, for the log.
            error: The exception the handler raised.

        Returns:
            The close code the session must end with, or None to keep it.
        """
        if isinstance(error, exceptions.EventDeserializationError):
            return _closing(sid, f"{what} did not deserialize", 1002)
        self._log_handler_failure(
            sid, f"Error handling {what} for session {sid}.", error
        )
        return None

    def handle_disconnect(self, sid: str) -> asyncio.Task | None:
        """Handle a client session disconnecting.

        Args:
            sid: The session id.

        Returns:
            An asyncio Task for cleaning up the token, or None.
        """
        if otel.enabled:
            otel.record_connection(-1)
        self._client_error_budget.forget(sid)
        self._handler_error_budget.forget(sid)
        self._sessions.pop(sid, None)
        self._sid_pages.pop(sid, None)
        # Get token before cleaning up
        disconnect_token = self.sid_to_token.get(sid)
        if disconnect_token:
            socket_record = self._token_manager.token_to_socket.get(disconnect_token)
            if (
                socket_record is not None
                and socket_record.sid == sid
                and socket_record.instance_id == self._token_manager.instance_id
                and (processor := self.app._event_processor) is not None
            ):
                processor._on_disconnect(disconnect_token)
            # Use async cleanup through token manager
            task = asyncio.create_task(
                self._token_manager.disconnect_token(disconnect_token, sid),
                name=f"reflex_disconnect_token|{disconnect_token}|{time.time()}",
            )
            # Don't await to avoid blocking disconnect, but handle potential errors
            task.add_done_callback(
                lambda t: (
                    t.exception()
                    and logger.error(f"Token cleanup error: {t.exception()}")
                )
            )
            return task
        return None

    def _page_of(self, token: ClientToken) -> PageId | None:
        """Get the page load of a client's tab, while it is connected to this worker.

        Args:
            token: The client token.

        Returns:
            The page id the tab connected with, or None when the token has no
            session on this worker. A session loses its page as it disconnects,
            before the token's link to it is cleaned up.
        """
        socket_record = self._token_manager.token_to_socket.get(token)
        return None if socket_record is None else self._sid_pages.get(socket_record.sid)

    async def emit_update(
        self, update: StateUpdate, token: str, suppress_warnings: bool = False
    ) -> None:
        """Emit an update to the client.

        Args:
            update: The state update to send.
            token: The client token (tab) associated with the event.
            suppress_warnings: Whether to skip the warning when no client is
                connected with the token.
        """
        socket_record = self._token_manager.token_to_socket.get(token)
        if (
            socket_record is None
            or socket_record.instance_id != self._token_manager.instance_id
        ):
            if isinstance(self._token_manager, RedisTokenManager):
                # The socket belongs to another instance of the app, send it to the lost and found.
                await self._token_manager.emit_lost_and_found(token, update)
            elif not suppress_warnings:
                # If the socket record is None, we are not connected to a client. Prevent sending
                # updates to all clients.
                logger.warning(
                    f"Attempting to send delta to disconnected client {token!r}"
                )
            return
        # Awaiting a task wrapping the emit blocks just the same, so await it
        # directly and skip the task overhead.
        await self.emit(_EVENT, update, to=socket_record.sid)
        # The emit only queues the packet; yield a tick so the writer can flush
        # it before the caller potentially blocks the loop.
        await asyncio.sleep(0)

    async def handle_event(
        self, sid: str, data: Any, asgi_scope: MutableMapping[str, Any]
    ) -> None:
        """Handle an incoming front-end event.

        Args:
            sid: The session id.
            data: The event data.
            asgi_scope: The ASGI scope of the client connection.

        Raises:
            EventDeserializationError: If the event data is malformed.
        """
        # Determine the token for this SID, without the property's call.
        if (token := self._token_manager.sid_to_token.get(sid)) is None:
            # The mapping is dropped when another worker claims the token.
            # Both transports close such a connection before handing on its
            # frames, so only a claim landing in between reaches this. Log it
            # at debug, without the client-controlled payload: at warning
            # level it would be a log flood and an injection vector both.
            logger.debug(f"Ignoring event from session {sid} with no linked token.")
            return

        session = None
        if (socket_session := self._sessions.get(sid)) is not None:
            session = socket_session.session
            if time.time() >= socket_session.refresh_at:
                socket_session.refresh_at = (
                    time.time() + self.app._session_token_manager.refresh_interval
                )
                await self.emit(_SESSION_REFRESH, to=sid)

        # Both transports JSON-decode the frame, so a Reflex client's event
        # arrives as a dict; anything else (including a JSON-encoded string)
        # is rejected rather than logged per frame.
        if not isinstance(data, dict):
            msg = f"Event data must be a dictionary, but received {data} of type {type(data)}."
            raise exceptions.EventDeserializationError(msg)

        try:
            # Get the event.
            event = Event(**{k: v for k, v in data.items() if k in _EVENT_FIELDS})
        except (TypeError, ValueError) as ex:
            msg = f"Failed to deserialize event data: {data}."
            raise exceptions.EventDeserializationError(msg) from ex

        # The dataclass does not validate field types. A router_data that is
        # no dict fails its normalization below.
        if not isinstance(event.name, str) or not isinstance(event.payload, dict):
            msg = "Event fields have invalid types."
            raise exceptions.EventDeserializationError(msg)

        # The id the frontend gave this dispatch, to route the handler's
        # results back to it. A wire field, not part of the Event: events the
        # backend creates never carry one.
        request_id = data.get("id")
        if request_id is not None and (
            not isinstance(request_id, str)
            or not 0 < len(request_id) <= self._MAX_REQUEST_ID_LENGTH
        ):
            msg = f"Event request id must be a non-empty string of at most {self._MAX_REQUEST_ID_LENGTH} characters, got {request_id!r}."
            raise exceptions.EventDeserializationError(msg)

        if self.app._registration_context.event_handlers.get(event.name) is None:
            await self._drop_unknown_event(sid, event.name, request_id)
            return

        # Headers, client IP, session id and backend url cannot change for the
        # lifetime of the connection; derive them once and cache them on its
        # ASGI scope, which is per-connection state, instead of on every event.
        static_router_data = asgi_scope.get(_STATIC_ROUTER_DATA)
        if static_router_data is None:
            static_router_data = asgi_scope[_STATIC_ROUTER_DATA] = (
                build_static_router_data(sid, asgi_scope)
            )

        router_data = event.router_data
        try:
            router_data.update(static_router_data)
            # The cached headers reach the event, and from there
            # `state.router_data`, a plain mutable dict: sharing the mapping
            # would let a handler mutating `self.router_data["headers"]`
            # corrupt the connection cache for every later event on this
            # socket. The shallow copy is far cheaper than the per-event
            # header decode it replaced, so the cache still pays off.
            router_data[constants.RouteVar.HEADERS] = static_router_data[
                constants.RouteVar.HEADERS
            ].copy()
            # The nested values are still client-controlled.
            router_data.update({
                constants.RouteVar.QUERY: format.format_query_params(event.router_data),
                constants.RouteVar.CLIENT_TOKEN: token,
            })
            router_data[constants.RouteVar.PATH] = "/" + (
                self.app.router(path) or "404"
                if (path := router_data.get(constants.RouteVar.PATH))
                else "404"
            ).removeprefix("/")
        except (AttributeError, LookupError, TypeError, ValueError) as ex:
            msg = "Failed to normalize event router_data."
            raise exceptions.EventDeserializationError(msg) from ex
        if not otel.enabled:
            future = await self.app.event_processor.enqueue(
                token, event, request_id=request_id, session_token=session
            )
        else:
            with otel.remote_context(data):
                future = await self.app.event_processor.enqueue(
                    token, event, request_id=request_id, session_token=session
                )
        # With a request id the value goes back to the frontend caller. An event
        # the frontend sends on its own, such as on_load, has none and drops it.
        if request_id is None and self._warn_dropped_results:
            future.add_done_callback(
                functools.partial(self._warn_dropped_result, event.name)
            )

    async def _drop_unknown_event(
        self, sid: str, name: str, request_id: str | None
    ) -> None:
        """Drop an event that names no registered handler, failing its request.

        A page left on an older version of the app sends one for a handler
        since renamed or removed, and was told about the mismatch when it
        connected, so the session stays open for its other events. Its tabs
        repeat the name, so each name is warned about at its 1st, 10th,
        100th... event, as connect mismatches are, and every event is detailed
        at debug. Queued, the event would fail only in the event processor,
        which logs each one with its traceback.

        Args:
            sid: The session id.
            name: The event name, client-controlled.
            request_id: The frontend's id for the event, if it awaits a result.
        """
        logger.debug(
            "Dropped event "
            f"{format.sanitize_client_log_value(name, _MAX_EVENT_NAME_LENGTH)} "
            f"from session {sid}: no handler is registered under that name."
        )
        if (due := self._unknown_events.count(name)) is not None:
            counted, count = due
            logger.warning(
                f"Frontend event {counted} names no registered handler and is "
                f"dropped ({_quantity(count, 'event')} so far). The frontend was "
                "likely built for another version of the app."
            )
        if request_id is not None:
            error = KeyError(f"No registered handler found for event: {name}")
            await self.emit(
                _EVENT, StateUpdate(results=[_error_record(request_id, error)]), to=sid
            )

    def _warn_dropped_result(self, name: str, future: asyncio.Future) -> None:
        """Warn once per handler that a frontend event's return value is dropped.

        The frontend event discards its future, so only backend code awaiting
        the handler receives what it returns.

        Args:
            name: The name of the event the frontend sent.
            future: The event's future, done.
        """
        if future.cancelled() or future.exception() is not None:
            return
        result = future.result()
        # An empty list is how a handler said "no events" before return
        # values were results.
        if result is None or (is_non_string_sequence(result) and not result):
            return
        if name in self._warned_dropped_results:
            return
        self._warned_dropped_results.add(name)
        registered = self.app._registration_context.event_handlers.get(name)
        label = registered.handler.fn.__qualname__ if registered else name
        logger.warning(
            f"Event handler {label} returned a value, but it was "
            "triggered from the frontend, so the value is dropped: only backend "
            "code that awaits the handler receives its return value. Return None "
            "or events to chain from a handler used as an event trigger."
        )

    async def handle_ping(self, sid: str) -> None:
        """Handle an application-level ping test event.

        Args:
            sid: The session id.
        """
        # Emit the test event.
        await self.emit(_PING, "pong", to=sid)

    async def handle_session_refresh(self, sid: str) -> None:
        """Renew credentials for the session already authenticated by this socket.

        A socket that connected with a cookie renews that HttpOnly cookie at the
        session endpoint, so page scripts cannot read a credential from the
        socket. The endpoint renews a valid cookie and issues a new session for
        an expired one, also after the maximum session age. A socket that
        connected without a cookie gets a credential for one exchange.

        Args:
            sid: The session id requesting renewal.
        """
        if (socket_session := self._sessions.get(sid)) is None:
            return
        manager = self.app._session_token_manager
        session = socket_session.session
        if (
            socket_session.from_cookie
            or time.time() >= session.created_at + manager.max_age
        ):
            await self.emit("session_token", None, to=sid)
            return
        renewed = socket_session.session = manager.refresh(session)
        socket_session.refresh_at = renewed.issued_at + manager.refresh_interval
        await self.emit("session_token", manager.encode(renewed, exchange=True), to=sid)

    def _log_handler_failure(
        self, sid: str, message: str, error: BaseException
    ) -> None:
        """Report a handler that raised, within the session's error budget.

        A client can keep sending whatever made the handler raise, so the
        traceback is budgeted like any other client-triggered error.

        Args:
            sid: The session id.
            message: What failed.
            error: The exception to attach.
        """
        if self._handler_error_budget.allows(sid):
            logger.error(message, exc_info=error)
        else:
            logger.debug(f"Suppressed a repeated handler error for session {sid}.")

    async def handle_client_error(self, sid: str, data: Any) -> None:
        """Handle errors reported by the frontend.

        This is a dedicated socket event rather than a state event
        (``FrontendEventExceptionState.handle_frontend_exception``) because a
        state event is addressed by a handler name the frontend derives from
        its own state definitions. When those definitions are what disagree
        with the backend -- the case this handler exists to report -- the name
        may not resolve and the report is lost. A fixed socket event name
        cannot drift, and it still gets through after the frontend has stopped
        sending events on detecting the mismatch.

        Reports are routed through the app's ``frontend_exception_handler``,
        so frontend errors (especially state update processing errors) are
        visible in backend logs and reach custom exception handlers.

        Args:
            sid: The session id.
            data: The error data from the client.
        """
        if not isinstance(data, dict):
            logger.debug(f"Ignoring malformed client_error payload from SID {sid}.")
            return

        # Check the sender and the rate limits before sanitizing: sanitizing is
        # linear in the size of the client-supplied values, and reports that are
        # dropped here must not cost more than the check itself.
        if sid not in self.sid_to_token:
            # Sockets without a linked token are not known clients; don't let
            # them write error-level entries into the backend logs.
            logger.debug(f"Ignoring client_error report from unknown SID {sid}.")
            return

        if not self._client_error_budget.allows(sid):
            return

        error_type = format.sanitize_client_log_value(data.get("error_type", "unknown"))
        if error_type == constants.ClientErrorType.DISPATCH_MISSING:
            substate = format.sanitize_client_log_value(data.get("substate", ""))
            report = (
                f"[SID: {sid}] Skipped state update for unknown substate(s) "
                f"'{substate}': no dispatch function registered. "
                "This indicates a frontend/backend state mismatch. "
                "Rebuild the frontend or check that api_url points to the matching backend."
            )
        else:
            message = format.sanitize_client_log_value(
                data.get("message", "No error message provided")
            )
            report = f"[SID: {sid}] {error_type}: {message}"
        # Route through the app's frontend exception handler so custom
        # handlers (e.g. error trackers) receive client errors too.
        self.app.frontend_exception_handler(Exception(report))

    async def handle_result(self, sid: str, data: Any) -> None:
        """Settle a browser call the backend awaits with the result the browser sent.

        Args:
            sid: The session id.
            data: ``{"rid": <request id>, "json": <the result as UTF-8 JSON>}``,
                or ``{"rid": <request id>, "error": {...}}`` when the script
                failed.
        """
        if not isinstance(data, dict) or not isinstance(rid := data.get(RID_KEY), str):
            logger.debug(f"Ignoring malformed result payload from session {sid}.")
            return
        self.app.event_processor._browser_calls.resolve(RequestId(rid), data)

    async def link_token_to_sid(
        self,
        sid: str,
        token: str,
        *,
        update_state: bool = True,
        page: PageId = _NO_PAGE,
    ) -> str | None:
        """Link a token to a session id.

        A session from the page load of the session holding the token takes
        the token over, and the old session's connection is closed.

        Args:
            sid: The session id.
            token: The client token.
            update_state: Whether to record the new sid and token on the state
                now. A connect that carries the boot event skips it: processed
                as the session's first event, that records them without an
                extra load and save of the whole state tree.
            page: The page load the session connects from; see connect_auth.

        Returns:
            The new token the tab was given when its token is a duplicate, or None.
        """
        holder = self._token_manager.token_to_socket.get(token)
        # Use TokenManager for duplicate detection and Redis support
        socket_session = self._sessions.get(sid)
        session = socket_session.session if socket_session is not None else None
        if session is not None:
            # Validate before linking or loading any client state.
            try:
                context = dataclasses.replace(
                    EventContext.get(), token=token, session_token=session
                )
            except LookupError:
                # No request scope, for example a harness that connects directly.
                authorize(session, token)
                context = contextlib.nullcontext()
            with context:
                new_token = await self._token_manager.link_token_to_sid(
                    token,
                    sid,
                    token_factory=functools.partial(
                        self.app._session_token_manager.create_client_token, session
                    ),
                    page=page,
                )
        else:
            new_token = await self._token_manager.link_token_to_sid(
                token, sid, page=page
            )

        if new_token:
            # Duplicate detected, emit new token to client
            await self.emit("new_token", new_token, to=sid)
        elif (
            holder is not None
            and holder.sid != sid
            and holder.instance_id == self._token_manager.instance_id
        ):
            # The tab reconnected before its old session's disconnect was
            # handled, and took the token over. Another worker closes its own
            # session on that session's next frame.
            await self._close_connection(
                holder.sid, f"its tab reconnected as session {sid}"
            )

        # Update client state to apply new sid/token for running background tasks.
        if update_state and self.app._state is not None:
            ident = new_token or token
            state_token = BaseStateToken(ident=ident, cls=self.app._state)
            with self.app.set_contexts():
                try:
                    ctx = EventContext.get().fork(token=ident, session_token=session)
                except LookupError:
                    # No request scope and no event processor, for example a
                    # harness that connects directly: no event holds the state.
                    modify_state = self.app.state_manager.modify_state(state_token)
                else:
                    modify_state = ctx.modify_state(state_token, with_links=False)
            async with modify_state as state:
                state.router_data[constants.RouteVar.SESSION_ID] = sid
                # Record the identity the state was loaded under; duplicate-token
                # handling can hand back a fresh one here.
                state.router_data[constants.RouteVar.CLIENT_TOKEN] = ident
                # Rebuild from router_data to keep the session var in step with it.
                if (
                    router_session := SessionData.from_router_data(state.router_data)
                ) != state.rx_router_session:
                    state.rx_router_session = router_session
        return new_token


class WebsocketEventNamespace(BaseEventNamespace):
    """Default event transport over a plain WebSocket.

    Text frames are JSON arrays ``[event_name, payload]``, or
    ``[event_name, payload, channel]`` for a channel message; binary frames
    carry channel messages with attachments (see ``encode_channel_frame``).
    """

    supports_channels = True

    def __init__(
        self,
        namespace: str,
        app: App,
        origin_check: _SocketOriginCheck | None = None,
    ):
        """Initialize the websocket event namespace.

        Args:
            namespace: The namespace.
            app: The application object.
            origin_check: Decides which browser origins may connect; None
                accepts any.
        """
        super().__init__(namespace, app)
        self._origin_check = origin_check
        self._connections: dict[str, _Connection] = {}
        # Open channel sessions per connection, by session id and channel name.
        self._channel_sessions: dict[str, dict[str, ChannelSession]] = {}

    def _deliver(self, sids: Iterable[str], payload: str | bytes, label: str) -> bool:
        """Queue one serialized frame for connected client sessions.

        Args:
            sids: The session ids to send to.
            payload: The serialized text or binary frame.
            label: The message name, for diagnostics.

        Returns:
            Whether any session's connection queued the frame.
        """
        size = utf8_size(payload) if otel.enabled else 0
        queued = False
        for sid in sids:
            if (connection := self._connections.get(sid)) is None:
                # Routine race: the client disconnected while an event was
                # still being processed, so its remaining updates have nowhere
                # to go.
                logger.debug(f"Attempted to emit {label!r} to unknown session {sid!r}.")
                continue
            if otel.enabled:
                otel.record_message_size(size, "transmit")
            if connection.send(payload):
                queued = True
        return queued

    async def emit(self, event: str, data: Any = None, to: str | None = None) -> None:
        """Emit an event to a connected client session, or to all of them.

        Args:
            event: The event name.
            data: The event payload.
            to: The session id to emit to; every connected session if None,
                like Socket.IO's emit without a recipient.
        """
        self._deliver(
            self._connections if to is None else (to,), _dumps([event, data]), event
        )

    async def _close_connection(self, sid: str, reason: str) -> None:
        """Close a session's connection, for its client to reconnect.

        Args:
            sid: The session id.
            reason: Why the session closes, for the debug log.
        """
        if (connection := self._connections.get(sid)) is not None:
            connection.close(_closing(sid, reason, 1008))

    async def _send_channel_message(
        self,
        sids: Sequence[str],
        channel: str,
        event: str,
        data: Any,
        buffers: Sequence[Buffer],
    ) -> bool:
        """Send one channel message to connected client sessions.

        The frame is serialized once for every recipient: a room broadcast
        costs one encode and one buffer, not one per member.

        Args:
            sids: The session ids to send to.
            channel: The channel name.
            event: The message name.
            data: The JSON-serializable metadata.
            buffers: The binary attachments.

        Returns:
            Whether a session still linked to its token queued the frame.
        """
        payload = (
            encode_channel_frame(event, data, channel, buffers)
            if buffers
            else _dumps([event, data, channel])
        )
        linked = self._token_manager.sid_to_token
        recipients = []
        for sid in sids:
            if sid in linked:
                recipients.append(sid)
            elif (connection := self._connections.get(sid)) is not None:
                # Its token moved to another socket, which drops the link but
                # not the connection. Close it, as its next frame would; the
                # teardown forgets its channel sessions.
                connection.close(1008)
        return self._deliver(recipients, payload, event)

    async def _send_channel_error(
        self, sid: str, channel: str, code: str, message: str
    ) -> None:
        """Report a channel-level failure to a client session.

        Args:
            sid: The session id.
            channel: The channel name.
            code: The machine-readable error code.
            message: The human-readable explanation.
        """
        await self._send_channel_message(
            (sid,),
            channel,
            CHANNEL_ERROR_MESSAGE,
            {"code": code, "message": message},
            (),
        )

    async def _open_channel_session(self, sid: str, channel_name: str) -> None:
        """Open a channel session for a connection, answering the client.

        Args:
            sid: The session id.
            channel_name: The channel the client is opening.
        """
        if channel_name in self._channel_sessions.get(sid, ()):
            # Opening twice would orphan the first session in its rooms; the
            # client only opens once per connection, so answer and move on.
            await self._send_channel_message(
                (sid,), channel_name, OPENED_MESSAGE, None, ()
            )
            return
        channel = self.app._channels.get(channel_name)
        if channel is None:
            await self._send_channel_error(
                sid,
                channel_name,
                "unknown_channel",
                f"No channel named {channel_name!r} is registered.",
            )
            return
        token = self.sid_to_token.get(sid)
        if token is None:
            # The token was unlinked while the frame was in flight.
            logger.debug(f"Ignoring channel open from session {sid} with no token.")
            return
        session = channel.open_session(sid, token, self._send_channel_message)
        # Track the session before the hook runs: on_open may join rooms, and
        # if it is interrupted the disconnect cleanup must still find it.
        sessions = self._channel_sessions.setdefault(sid, {})
        sessions[channel_name] = session
        try:
            await channel.on_open(session)
        except Exception as exc:
            self._drop_channel_session(sid, channel_name)
            self._log_handler_failure(
                sid, f"Error opening channel {channel_name!r} for session {sid}.", exc
            )
            await self._send_channel_error(
                sid, channel_name, "open_failed", "The channel failed to open."
            )
            return
        await self._send_channel_message((sid,), channel_name, OPENED_MESSAGE, None, ())

    async def _close_channel_session(self, sid: str, channel_name: str) -> None:
        """Close one open channel session.

        Args:
            sid: The session id.
            channel_name: The channel to close.
        """
        session = self._drop_channel_session(sid, channel_name)
        if session is not None:
            await self._notify_channel_close(sid, channel_name, session)

    def _drop_channel_session(
        self, sid: str, channel_name: str
    ) -> ChannelSession | None:
        """Remove one session from the connection, along with its rooms.

        Args:
            sid: The session id.
            channel_name: The channel to drop.

        Returns:
            The dropped session, or None if it was not open.
        """
        sessions = self._channel_sessions.get(sid)
        session = sessions.pop(channel_name, None) if sessions is not None else None
        if session is None:
            return None
        if not sessions:
            del self._channel_sessions[sid]
        session.channel.forget_session(session)
        return session

    async def _close_channel_sessions(self, sid: str) -> None:
        """Close every channel session of a disconnected connection.

        Args:
            sid: The session id.
        """
        sessions = self._channel_sessions.pop(sid, None)
        if not sessions:
            return
        # Drop rooms and tracking for all of them first: this runs during
        # teardown, where a cancellation at the first await would otherwise
        # leave the remaining sessions reachable by fan-out forever.
        for session in sessions.values():
            session.channel.forget_session(session)
        for channel_name, session in sessions.items():
            await self._notify_channel_close(sid, channel_name, session)

    async def _notify_channel_close(
        self, sid: str, channel_name: str, session: ChannelSession
    ) -> None:
        """Run a channel's close hook, logging a failure instead of raising.

        Args:
            sid: The session id.
            channel_name: The channel being closed.
            session: The session being closed.
        """
        try:
            await session.channel.on_close(session)
        except Exception as exc:
            self._log_handler_failure(
                sid, f"Error closing channel {channel_name!r} for session {sid}.", exc
            )

    async def _handle_channel_message(
        self, sid: str, channel_name: str, event: str, data: Any, buffers: list[bytes]
    ) -> None:
        """Dispatch one inbound channel frame.

        Never raises: a channel failing is a bug in that channel, not a reason
        to drop the app's connection.

        Args:
            sid: The session id.
            channel_name: The channel the frame is addressed to.
            event: The message name.
            data: The message metadata.
            buffers: The binary attachments.
        """
        try:
            if event == OPEN_MESSAGE:
                await self._open_channel_session(sid, channel_name)
                return
            sessions = self._channel_sessions.get(sid)
            session = sessions.get(channel_name) if sessions is not None else None
            if session is None:
                await self._send_channel_error(
                    sid,
                    channel_name,
                    "channel_not_open",
                    f"Channel {channel_name!r} is not open on this connection.",
                )
                return
            if event == CLOSE_MESSAGE:
                await self._close_channel_session(sid, channel_name)
                return
            if is_reserved_event(event):
                # The reservation holds in both directions, so a handler that
                # relays what it receives cannot be made to attempt a send the
                # channel API refuses.
                await self._send_channel_error(
                    sid,
                    channel_name,
                    "reserved_event",
                    f"Channel message name {event!r} is reserved.",
                )
                return
            if buffers and not session.channel.accepts_binary:
                await self._send_channel_error(
                    sid,
                    channel_name,
                    "binary_not_accepted",
                    f"Channel {channel_name!r} does not accept binary attachments.",
                )
                return
            await session.channel.on_message(session, event, data, buffers)
        except Exception as exc:
            self._log_handler_failure(
                sid,
                f"Error handling {event!r} on channel {channel_name!r} "
                f"for session {sid}.",
                exc,
            )

    async def _handle_binary_frame(
        self, sid: str, frame: bytes, max_size: int
    ) -> int | None:
        """Validate and dispatch one inbound binary channel frame.

        Args:
            sid: The session id.
            frame: The raw frame bytes.
            max_size: The message size limit in bytes.

        Returns:
            The websocket close code the session must end with, or None to
            keep serving it.
        """
        if (close_code := self._accept_inbound(sid, frame, max_size)) is not None:
            return close_code
        try:
            event, data, channel_name, buffers = decode_channel_frame(frame)
        except ValueError:
            # A Reflex client never sends malformed frames; close instead of
            # logging per frame.
            return _closing(sid, "malformed binary frame", 1002)
        await self._handle_channel_message(sid, channel_name, event, data, buffers)
        return None

    @staticmethod
    async def _close_quietly(
        websocket: WebSocket, code: int, reason: str | None = None
    ) -> None:
        """Close a connection, tolerating one that is already closed.

        The client can close its side while the server decides to close, and
        starlette refuses a close after the connection has ended.

        Args:
            websocket: The client websocket connection.
            code: The close code.
            reason: The close reason, at most 123 UTF-8 bytes.
        """
        try:
            await websocket.close(code=code, reason=reason)
        except RuntimeError:
            logger.debug("Connection was already closed.", exc_info=True)

    @staticmethod
    def _accept_inbound(sid: str, payload: str | bytes, max_size: int) -> int | None:
        """Apply the message size policy to a received frame, and account for it.

        ASGI delivers complete messages, so the server has already buffered
        the frame; its protocol-level caps (enforced during frame reassembly)
        bound that allocation. This applies the Reflex policy limit on top.

        Args:
            sid: The session id.
            payload: The received frame, text or binary.
            max_size: The message size limit in bytes.

        Returns:
            The close code the session must end with, or None to dispatch it.
        """
        if exceeds_message_limit(payload, max_size):
            return _closing(sid, f"message over {max_size} bytes", 1009)
        if otel.enabled:
            otel.record_message_size(utf8_size(payload), "receive")
        return None

    def _origin_allowed(self, origin: str | None, headers: Mapping[str, str]) -> bool:
        """Check a connection's Origin header against the app's origin policy.

        Args:
            origin: The Origin header value, if any.
            headers: The connection's request headers.

        Returns:
            Whether the connection is allowed.
        """
        # Non-browser clients don't send an Origin header.
        if origin is None or self._origin_check is None:
            return True
        return self._origin_check.allows(
            origin,
            headers.get("host"),
            headers.get("x-forwarded-host"),
            headers.get("x-forwarded-proto", ""),
        )

    async def _handle_frame(
        self, sid: str, text: str, scope: MutableMapping[str, Any], max_size: int
    ) -> int | None:
        """Validate and dispatch one inbound text frame.

        Args:
            sid: The session id.
            text: The raw frame text.
            scope: The ASGI scope of the client connection.
            max_size: The message size limit in bytes.

        Returns:
            The websocket close code the session must end with, or None to
            keep serving it.
        """
        if (close_code := self._accept_inbound(sid, text, max_size)) is not None:
            return close_code
        message = _parse_frame(text)
        if (
            not isinstance(message, list)
            or not message
            or not isinstance(message[0], str)
        ):
            # A Reflex client never sends malformed frames; close instead of
            # logging per frame, which a hostile client could use to flood
            # the logs.
            return _closing(sid, "malformed frame", 1002)
        event = message[0]
        data = message[1] if len(message) > 1 else None
        if len(message) > 2:
            if not isinstance(message[2], str):
                return _closing(sid, "malformed channel frame", 1002)
            await self._handle_channel_message(sid, message[2], event, data, [])
            return None
        try:
            # Ordered by frequency: events are the hot path, heartbeat pongs
            # arrive once per ping interval.
            if event == _EVENT:
                await self.handle_event(sid, data, scope)
            elif event == PONG_MESSAGE:
                # Receiving it already refreshed the liveness deadline.
                pass
            elif event == _PING:
                await self.handle_ping(sid)
            elif event == _RESULT:
                await self.handle_result(sid, data)
            elif event == _CLIENT_ERROR:
                await self.handle_client_error(sid, data)
            elif event == _SESSION_REFRESH:
                await self.handle_session_refresh(sid)
            else:
                logger.debug(
                    f"Ignoring unknown socket event {event!r} from session {sid}."
                )
        except Exception as exc:
            return self._handler_failed(sid, f"socket event {event!r}", exc)
        return None

    async def _settle_result(self, sid: str, text: str, max_size: int) -> None:
        """Settle the browser call a result frame answers, dropping any other frame.

        For a session whose token is gone: the call went out to the tab before
        its token moved, and a result settles it from any session, as on the
        Socket.IO transport.

        Args:
            sid: The session id.
            text: The raw frame text.
            max_size: The message size limit in bytes.
        """
        if self._accept_inbound(sid, text, max_size) is not None:
            return
        message = _parse_frame(text)
        # Three items make a channel message, which serves no call.
        if not isinstance(message, list) or len(message) != 2 or message[0] != _RESULT:
            return
        try:
            await self.handle_result(sid, message[1])
        except Exception as exc:
            self._handler_failed(sid, f"socket event {_RESULT!r}", exc)

    async def _receive_connect(
        self, sid: str, websocket: WebSocket, timeout: float, max_size: int
    ) -> list[Any] | None:
        """Read the frame that opens a session, closing the socket on anything else.

        Args:
            sid: The session id.
            websocket: The client websocket connection.
            timeout: Seconds to wait for the frame.
            max_size: The message size limit in bytes.

        Returns:
            The connect frame, or None once the socket is closed.
        """
        try:
            received = await asyncio.wait_for(websocket.receive(), timeout)
        except TimeoutError:
            await self._close_quietly(
                websocket, _closing(sid, "no connect frame", 1008)
            )
            return None
        if received["type"] == "websocket.disconnect":
            return None
        if (text := received.get("text")) is not None:
            if (close_code := self._accept_inbound(sid, text, max_size)) is not None:
                # The client reports the oversized hydrate this carries, with
                # the limit named here.
                await self._close_quietly(
                    websocket, close_code, f"{MAX_MESSAGE_SIZE_REASON}{max_size}"
                )
                return None
            message = _parse_frame(text)
            if isinstance(message, list) and message and message[0] == CONNECT_MESSAGE:
                return message
        # A Reflex client opens every session with a connect frame.
        await self._close_quietly(
            websocket, _closing(sid, "expected a connect frame", 1002)
        )
        return None

    async def handle_websocket(self, websocket: WebSocket) -> None:
        """Serve one client websocket connection for its full lifetime.

        Args:
            websocket: The client websocket connection.
        """
        headers = websocket.headers
        if not self._origin_allowed(headers.get("origin"), headers):
            # Reject cross-origin connections before accepting.
            await websocket.close(code=1008)
            return
        if b"EIO" in urllib.parse.parse_qs(websocket.scope.get("query_string", b"")):
            # A Socket.IO client -- a tab or bundle from before this transport
            # -- cannot speak it; refuse it at once rather than leave it
            # waiting for an engine.io handshake.
            await websocket.close(code=1008)
            return
        subprotocols = websocket.scope.get("subprotocols") or []
        # Echo the client's offered subprotocol (the Reflex version); browsers
        # abort the connection if the server selects none.
        await websocket.accept(subprotocol=subprotocols[0] if subprotocols else None)

        sid = str(uuid.uuid4())
        policy = _socket_policy()
        # The client sends its connect frame on open, without waiting for the
        # handshake, so the boot event it carries saves that round trip. A
        # socket that never sends one ends within the heartbeat window.
        connect_frame = await self._receive_connect(
            sid, websocket, policy.silence_limit, policy.max_message_size
        )
        if connect_frame is None:
            return
        connection = _Connection(websocket)
        self._connections[sid] = connection
        heartbeat_task = asyncio.create_task(
            self._heartbeat(connection, policy),
            name=f"reflex_heartbeat|{sid}",
        )
        lifetime = asyncio.timeout(None)
        try:
            async with lifetime:
                connection.attach(lifetime)
                await self._serve_session(
                    sid,
                    connection,
                    connect_frame[1] if len(connect_frame) > 1 else None,
                    subprotocols[0] if subprotocols else None,
                    policy,
                )
        except TimeoutError:
            # The lifetime firing is how connection.close() ends the loop.
            if not lifetime.expired():
                raise
        except WebSocketDisconnect:
            pass
        finally:
            heartbeat_task.cancel()
            connection.stop()
            self._connections.pop(sid, None)
            # Start the token cleanup before any teardown await: a cancelled
            # shutdown must not leave the token linked to a dead session.
            cleanup_task = self.handle_disconnect(sid)
            await self._close_channel_sessions(sid)
            # A close hook that raised logged through the handler budget,
            # which recreated the counter handle_disconnect had just dropped.
            self._handler_error_budget.forget(sid)
            if cleanup_task is not None:
                # Await the token cleanup so the client's reconnect after the
                # close is not treated as a duplicate tab; shielded so
                # cancellation (e.g. server shutdown) cannot abort it. Errors
                # are logged by the task's done callback.
                with contextlib.suppress(Exception):
                    await asyncio.shield(cleanup_task)
            if connection.close_code is not None:
                await self._close_quietly(websocket, connection.close_code)

    @staticmethod
    async def _heartbeat(connection: _Connection, policy: _SocketPolicy) -> None:
        """Ping a session's client, closing the session once it stops answering.

        Args:
            connection: The client connection.
            policy: The socket's heartbeat settings.
        """
        while True:
            await asyncio.sleep(policy.ping_interval)
            if time.monotonic() - connection.last_received > policy.silence_limit:
                connection.close(1001)
                return
            connection.send(_PING_FRAME)

    async def _serve_session(
        self,
        sid: str,
        connection: _Connection,
        auth: Any,
        subprotocol: str | None,
        policy: _SocketPolicy,
    ) -> None:
        """Open a session and dispatch its frames until it ends.

        Args:
            sid: The session id.
            connection: The client connection.
            auth: The payload its connect frame carried, if any.
            subprotocol: The websocket subprotocol offered by the client.
            policy: The socket's heartbeat and message size settings.
        """
        websocket = connection.websocket
        linked, boot_event = await self._open_session(
            sid, auth, subprotocol, websocket.scope
        )
        if not linked:
            # The token moved to another socket while the connect was handled.
            # Acknowledged, the client would wait for updates that go
            # elsewhere; closed, it reconnects.
            connection.close(_closing(sid, "its token is gone", 1008))
            return
        # The handshake acknowledges the connect and carries the heartbeat
        # settings for the client's connection watchdog.
        connection.send(
            _dumps([
                HANDSHAKE_MESSAGE,
                {
                    "ping_interval": policy.ping_interval,
                    "ping_timeout": policy.ping_timeout,
                    "protocol": PROTOCOL_VERSION,
                    # So a client can refuse an oversized frame itself
                    # rather than lose the connection to one.
                    "max_message_size": policy.max_message_size,
                },
            ])
        )
        if (
            boot_event is not None
            and (
                close_code := await self._handle_boot_event(
                    sid, self.handle_event(sid, boot_event, websocket.scope)
                )
            )
            is not None
        ):
            connection.close(close_code)
            return
        self._resume_browser_calls(sid)
        while connection.close_code is None:
            received = await websocket.receive()
            if received["type"] == "websocket.disconnect":
                return
            connection.last_received = time.monotonic()
            if sid not in self._token_manager.sid_to_token:
                # Another worker claimed the token, which drops its link here.
                # Nothing this session sends can be served -- not events, not
                # channel messages, which would otherwise keep invoking
                # handlers under a token that has moved on -- and a reconnect
                # is how it gets a working session back. Only a browser call's
                # result still settles the call.
                if (text := received.get("text")) is not None:
                    await self._settle_result(sid, text, policy.max_message_size)
                connection.close(_closing(sid, "its token is gone", 1008))
                return
            text = received.get("text")
            if text is not None:
                close_code = await self._handle_frame(
                    sid, text, websocket.scope, policy.max_message_size
                )
            elif (frame := received.get("bytes")) is not None and self.app._channels:
                close_code = await self._handle_binary_frame(
                    sid, frame, policy.max_message_size
                )
            else:
                # Binary frame with no channel to carry it.
                close_code = _closing(sid, "received a binary frame", 1003)
            if close_code is not None:
                connection.close(close_code)
