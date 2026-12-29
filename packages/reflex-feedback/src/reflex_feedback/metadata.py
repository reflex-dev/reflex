"""The feedback a browser sends: dataclasses that validate it as they are built.

The plugin's endpoint builds a ``FeedbackMetadata`` from the JSON the browser
sends, with the ``id`` and ``received_at`` it sets itself, and each record checks
its fields in ``__post_init__``, so a malformed submission is refused before it
reaches the event handler. The checks hold wherever the metadata is built, such
as from the payload of an event a tab sends over its socket: an ``id`` is always
a hex uuid and a ``filename`` always one the plugin names its artifacts with.
"""

from __future__ import annotations

import dataclasses
import functools
import re
import types
from datetime import datetime
from typing import IO, Any, NamedTuple, Union, get_args, get_origin, get_type_hints

# The types of each artifact the browser sends, and their file extensions.
VIDEO_TYPES = {"video/webm": "webm", "video/mp4": "mp4"}
FRAME_TYPES = {"image/webp": "webp", "image/jpeg": "jpg"}

_ID = re.compile(r"[0-9a-f]{32}")


@functools.cache
def _field_hints(cls: type) -> tuple[tuple[str, Any], ...]:
    """Get the constructor fields of a record and their resolved types.

    Args:
        cls: The record class.

    Returns:
        Each field's name and type.
    """
    hints = get_type_hints(cls)
    return tuple((f.name, hints[f.name]) for f in dataclasses.fields(cls))


def _check_filename(where: str, filename: str, stem: str, types: dict[str, str]):
    """Check that an artifact's file name is its stem and one of its extensions.

    Args:
        where: The field, for the error.
        filename: The file name.
        stem: The name the artifact is stored under.
        types: The artifact's types and their extensions.

    Raises:
        ValueError: When the file name is not one of the artifact's.
    """
    if filename.partition(".") not in [(stem, ".", ext) for ext in types.values()]:
        msg = f"{where} must be {stem} with one of {sorted(types.values())}, not {filename!r}."
        raise ValueError(msg)


def _convert(value: Any, hint: Any, where: str) -> Any:
    """Check a field's value against its type, building records from objects.

    Args:
        value: The value, as decoded from JSON or already converted.
        hint: The field's type.
        where: The field, for the error.

    Returns:
        The value, with objects and arrays turned into records and tuples.

    Raises:
        TypeError: When the value does not have the type.
        ValueError: When a time is not an ISO 8601 time with a time zone.
    """
    origin = get_origin(hint)
    if origin in (Union, types.UnionType):
        (inner,) = (arg for arg in get_args(hint) if arg is not type(None))
        return None if value is None else _convert(value, inner, where)
    if origin is tuple and isinstance(value, list | tuple):
        item = get_args(hint)[0]
        return tuple(
            _convert(element, item, f"{where}[{index}]")
            for index, element in enumerate(value)
        )
    if isinstance(hint, type) and issubclass(hint, _Record):
        if isinstance(value, hint):
            return value
        if isinstance(value, dict):
            return hint(**value)
    elif hint is datetime and isinstance(value, str | datetime):
        # A time in JSON is an ISO 8601 string, which must say its time zone.
        try:
            time = datetime.fromisoformat(value) if isinstance(value, str) else value
        except ValueError:
            time = None
        # A tzinfo may still give no offset, which leaves the time naive.
        if time is not None and time.utcoffset() is not None:
            return time
        msg = f"{where} must be an ISO 8601 time with a time zone, not {value!r}."
        raise ValueError(msg)
    # JSON numbers: a float field takes an integer, and no field takes a bool
    # unless it is one.
    elif type(value) is hint or (hint is float and type(value) is int):
        return value
    msg = f"{where} must be {getattr(hint, '__name__', hint)}, not {value!r}."
    raise TypeError(msg)


@dataclasses.dataclass(frozen=True, kw_only=True)
class _Record:
    """A part of the feedback, whose fields are checked when it is built."""

    def __post_init__(self):
        """Check each field, building nested records from their objects."""
        cls = type(self)
        for name, hint in _field_hints(cls):
            value = _convert(getattr(self, name), hint, f"{cls.__name__}.{name}")
            object.__setattr__(self, name, value)


@dataclasses.dataclass(frozen=True, kw_only=True)
class FeedbackRect(_Record):
    """A comment's box, in document pixels when it was drawn."""

    x: int
    y: int
    width: int
    height: int


@dataclasses.dataclass(frozen=True, kw_only=True)
class FeedbackSize(_Record):
    """A width and height in CSS pixels."""

    width: int
    height: int


@dataclasses.dataclass(frozen=True, kw_only=True)
class FeedbackAnchor(_Record):
    """The page element a comment's box moved with, and the box's offset from it."""

    selector: str
    x: int
    y: int


@dataclasses.dataclass(frozen=True, kw_only=True)
class FeedbackFrame(_Record):
    """The recording's frame when the user finished writing a comment.

    When a navigation, a reload or a pause followed too soon for that, it is
    from when they drew or last moved the box, with the note painted on it.
    """

    time_ms: int
    # The note's text in the image.
    text: str
    width: int
    height: int
    mime_type: str
    size: int
    # The artifact holding the image: comment-<id>.<extension>.
    filename: str


@dataclasses.dataclass(frozen=True, kw_only=True)
class FeedbackComment(_Record):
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

    def __post_init__(self):
        """Check the fields, and that the frame is named for this comment."""
        super().__post_init__()
        if self.frame is not None:
            _check_filename(
                "FeedbackComment.frame.filename",
                self.frame.filename,
                f"comment-{self.id}",
                FRAME_TYPES,
            )


@dataclasses.dataclass(frozen=True, kw_only=True)
class FeedbackPage(_Record):
    """The page the recording started on."""

    url: str
    title: str
    user_agent: str
    viewport: FeedbackSize
    device_pixel_ratio: float


@dataclasses.dataclass(frozen=True, kw_only=True)
class FeedbackRecording(_Record):
    """A video of the tab.

    A submission has one for each time the tab was captured: reloading the
    page ends a capture, and continuing the recording starts the next.
    """

    # When it started, from the start of the recording.
    time_ms: int
    duration_ms: int
    mime_type: str
    size: int
    # Whether the user's microphone was recorded.
    microphone: bool
    # Whether the tab's own sound was recorded.
    tab_audio: bool
    # The artifact holding the video: video-<number>.<extension>, from 1.
    filename: str


@dataclasses.dataclass(frozen=True, kw_only=True)
class FeedbackNavigation(_Record):
    """A page the user moved to while recording."""

    time_ms: int
    url: str


@dataclasses.dataclass(frozen=True, kw_only=True)
class FeedbackMetadata(_Record):
    """A feedback submission.

    Times are in milliseconds from the start of the recording. The browser
    reports every field but ``id`` and ``received_at``, which the backend sets.
    ``started_at`` and ``received_at`` are aware datetimes, built from ISO 8601
    strings when the metadata is built from JSON.
    """

    started_at: datetime
    duration_ms: int
    page: FeedbackPage
    recordings: tuple[FeedbackRecording, ...]
    navigations: tuple[FeedbackNavigation, ...]
    comments: tuple[FeedbackComment, ...]
    # A hex uuid4, set by the backend.
    id: str
    # When the backend received the submission, in UTC.
    received_at: datetime

    def __post_init__(self):
        """Check the fields: a hex id, numbered videos and distinct comment ids.

        Raises:
            ValueError: When the id is not a hex uuid, there is no video, a
                video is misnamed, or two comments share an id.
        """
        super().__post_init__()
        if not self.recordings:
            msg = "FeedbackMetadata.recordings must not be empty."
            raise ValueError(msg)
        for number, recording in enumerate(self.recordings, 1):
            _check_filename(
                f"FeedbackMetadata.recordings[{number - 1}].filename",
                recording.filename,
                f"video-{number}",
                VIDEO_TYPES,
            )
        if not _ID.fullmatch(self.id):
            msg = f"FeedbackMetadata.id must be 32 hex digits, not {self.id!r}."
            raise ValueError(msg)
        if len({comment.id for comment in self.comments}) != len(self.comments):
            msg = "FeedbackMetadata.comments must have distinct ids."
            raise ValueError(msg)


class FeedbackArtifact(NamedTuple):
    """A file of a feedback submission: the video, or a comment's frame.

    ``file`` is a temporary file, kept in memory up to 1 MiB and on disk past
    that, and deleted once the event handler returns. Its reads block, so read
    a large one in a thread, or pass it to a client that streams it.
    """

    filename: str
    file: IO[bytes]
    content_type: str
