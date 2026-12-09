"""The feedback a browser sends: dataclasses that validate it as they are built.

The plugin's endpoint builds a ``FeedbackMetadata`` from the JSON the browser
sends, and each record checks its fields in ``__post_init__``, so a malformed
submission is refused before it reaches the event handler. The backend sets
``id``, ``received_at`` and the artifacts' ``filename`` after validating the
files; they are not constructor arguments, so metadata built anywhere else, such
as from the payload of an event a tab sends over its socket, never has them.
"""

from __future__ import annotations

import dataclasses
import functools
import types
from typing import IO, Any, NamedTuple, Union, get_args, get_origin, get_type_hints


@functools.cache
def _field_hints(cls: type) -> tuple[tuple[str, Any], ...]:
    """Get the constructor fields of a record and their resolved types.

    Args:
        cls: The record class.

    Returns:
        Each field's name and type.
    """
    hints = get_type_hints(cls)
    return tuple((f.name, hints[f.name]) for f in dataclasses.fields(cls) if f.init)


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
    """The recording's frame when the user finished writing a comment."""

    time_ms: int
    # The note's text in the image.
    text: str
    width: int
    height: int
    mime_type: str
    size: int
    # The artifact holding the image, set by the backend.
    filename: str = dataclasses.field(init=False)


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
    """The recorded video."""

    mime_type: str
    size: int
    # Whether the user's microphone was recorded.
    microphone: bool
    # Whether the tab's own sound was recorded.
    tab_audio: bool
    # The artifact holding the video, set by the backend.
    filename: str = dataclasses.field(init=False)


@dataclasses.dataclass(frozen=True, kw_only=True)
class FeedbackNavigation(_Record):
    """A page the user moved to while recording."""

    time_ms: int
    url: str


@dataclasses.dataclass(frozen=True, kw_only=True)
class FeedbackMetadata(_Record):
    """A feedback submission.

    Times are in milliseconds from the start of the recording. The browser
    reports every field but ``id``, ``received_at`` and the artifacts'
    ``filename``, which the backend sets once it has the files.
    """

    started_at: str
    duration_ms: int
    page: FeedbackPage
    recording: FeedbackRecording
    navigations: tuple[FeedbackNavigation, ...]
    comments: tuple[FeedbackComment, ...]
    # A hex uuid4, set by the backend.
    id: str = dataclasses.field(init=False)
    # When the backend received the submission, as an ISO 8601 UTC time.
    received_at: str = dataclasses.field(init=False)

    def __post_init__(self):
        """Check the fields, and that no two comments share an id.

        Raises:
            ValueError: When two comments share an id.
        """
        super().__post_init__()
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
