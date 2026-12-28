"""Tests for the feedback metadata: validated as it is built, wherever it is built."""

import copy
from datetime import UTC, datetime, tzinfo
from typing import Any

import pytest
from reflex_base.event.processor.base_state_processor import _prepare_event_payload
from reflex_feedback import (
    FeedbackAnchor,
    FeedbackMetadata,
    FeedbackNavigation,
    FeedbackPage,
    FeedbackRect,
    FeedbackSize,
)

from tests.units.reflex_feedback.test_plugin import (
    METADATA,
    SUBMISSION_ID,
    FeedbackTestState,
)

# The feedback handler, as the event processor looks it up.
RECEIVE = FeedbackTestState.event_handlers["receive"]
RECEIVED_AT = "2026-12-08T12:30:15+00:00"


class _NoOffset(tzinfo):
    """A time zone that gives no offset, which leaves a time naive."""

    def utcoffset(self, dt: datetime | None) -> None:
        """Give no offset.

        Args:
            dt: The time.
        """

    def dst(self, dt: datetime | None) -> None:
        """Give no daylight saving offset.

        Args:
            dt: The time.
        """

    def tzname(self, dt: datetime | None) -> None:
        """Give no name.

        Args:
            dt: The time.
        """

    def __repr__(self) -> str:
        """Name the time zone.

        Returns:
            The name.
        """
        return "_NoOffset()"


def _metadata(**changes: Any) -> dict[str, Any]:
    """Copy the browser's metadata with the backend's fields, changing some top-level fields.

    Args:
        changes: The fields to replace.

    Returns:
        The metadata as decoded JSON.
    """
    return {
        **copy.deepcopy(METADATA),
        "id": SUBMISSION_ID,
        "received_at": RECEIVED_AT,
        **changes,
    }


def _comment(**changes: Any) -> dict[str, Any]:
    """Copy the metadata's first comment, changing some of its fields.

    Args:
        changes: The fields to replace.

    Returns:
        The comment as decoded JSON.
    """
    return {**copy.deepcopy(METADATA["comments"][0]), **changes}


def _page(**changes: Any) -> dict[str, Any]:
    """Copy the metadata's page, changing some of its fields.

    Args:
        changes: The fields to replace.

    Returns:
        The page as decoded JSON.
    """
    return {**copy.deepcopy(METADATA["page"]), **changes}


def test_built_from_browser_json():
    """Objects become records and arrays tuples, with the JSON's values."""
    metadata = FeedbackMetadata(**_metadata())
    viewport = FeedbackSize(width=1200, height=800)
    assert metadata.page == FeedbackPage(
        url="http://localhost:3000/",
        title="App",
        user_agent="test",
        viewport=viewport,
        device_pixel_ratio=2,
    )
    assert metadata.navigations == (
        FeedbackNavigation(time_ms=0, url="http://localhost:3000/"),
    )
    first, second = metadata.comments
    assert (first.id, first.rect, first.viewport, first.anchor) == (
        1,
        FeedbackRect(x=1, y=2, width=30, height=40),
        viewport,
        FeedbackAnchor(selector="#card", x=1, y=2),
    )
    assert first.frame is not None
    assert (first.frame.time_ms, first.frame.size, second.frame) == (2000, 4, None)
    first_video, second_video = metadata.recordings
    assert (first_video.time_ms, first_video.mime_type, second_video.time_ms) == (
        0,
        "video/webm;codecs=vp8,opus",
        45000,
    )
    assert (
        metadata.id,
        metadata.started_at,
        metadata.received_at,
        second_video.filename,
        first.frame.filename,
    ) == (
        SUBMISSION_ID,
        datetime(2026, 12, 8, 12, 29, tzinfo=UTC),
        datetime(2026, 12, 8, 12, 30, 15, tzinfo=UTC),
        "video-2.webm",
        "comment-1.webp",
    )
    assert metadata == FeedbackMetadata(**_metadata())


@pytest.mark.parametrize(
    ("metadata", "error", "message"),
    [
        (
            _metadata(id="../../elsewhere"),
            ValueError,
            "FeedbackMetadata.id must be 32 hex digits, not '../../elsewhere'.",
        ),
        (
            _metadata(received_at="2026-12-08T12:30:15"),
            ValueError,
            "FeedbackMetadata.received_at must be an ISO 8601 time with a time zone, not '2026-12-08T12:30:15'.",
        ),
        (
            _metadata(started_at="yesterday"),
            ValueError,
            "FeedbackMetadata.started_at must be an ISO 8601 time with a time zone, not 'yesterday'.",
        ),
        (
            _metadata(started_at=datetime(2026, 12, 8, 12, 29)),
            ValueError,
            "FeedbackMetadata.started_at must be an ISO 8601 time with a time zone, not datetime.datetime(2026, 12, 8, 12, 29).",
        ),
        (
            _metadata(started_at=datetime(2026, 12, 8, 12, 29, tzinfo=_NoOffset())),
            ValueError,
            "FeedbackMetadata.started_at must be an ISO 8601 time with a time zone, not datetime.datetime(2026, 12, 8, 12, 29, tzinfo=_NoOffset()).",
        ),
        (
            _metadata(started_at=1765196940000),
            TypeError,
            "FeedbackMetadata.started_at must be datetime, not 1765196940000.",
        ),
        (
            _metadata(
                recordings=[
                    {**METADATA["recordings"][0], "filename": "../video-1.webm"}
                ]
            ),
            ValueError,
            "FeedbackMetadata.recordings[0].filename must be video-1 with one of ['mp4', 'webm'], not '../video-1.webm'.",
        ),
        (
            _metadata(
                recordings=[
                    METADATA["recordings"][0],
                    {**METADATA["recordings"][1], "filename": "video-2.gif"},
                ]
            ),
            ValueError,
            "FeedbackMetadata.recordings[1].filename must be video-2 with one of ['mp4', 'webm'], not 'video-2.gif'.",
        ),
        (
            _metadata(recordings=[METADATA["recordings"][1]]),
            ValueError,
            "FeedbackMetadata.recordings[0].filename must be video-1 with one of ['mp4', 'webm'], not 'video-2.webm'.",
        ),
        (
            _metadata(recordings=[]),
            ValueError,
            "FeedbackMetadata.recordings must not be empty.",
        ),
        (
            _metadata(comments=[_comment(id=2)]),
            ValueError,
            "FeedbackComment.frame.filename must be comment-2 with one of ['jpg', 'webp'], not 'comment-1.webp'.",
        ),
        (
            _metadata(duration_ms="1"),
            TypeError,
            "FeedbackMetadata.duration_ms must be int, not '1'.",
        ),
        (
            _metadata(duration_ms=True),
            TypeError,
            "FeedbackMetadata.duration_ms must be int, not True.",
        ),
        (
            _metadata(duration_ms=1.5),
            TypeError,
            "FeedbackMetadata.duration_ms must be int, not 1.5.",
        ),
        (
            _metadata(recordings=None),
            TypeError,
            "FeedbackMetadata.recordings must be tuple, not None.",
        ),
        (
            _metadata(comments={}),
            TypeError,
            "FeedbackMetadata.comments must be tuple, not {}.",
        ),
        (
            _metadata(comments=[_comment(frame="x")]),
            TypeError,
            "FeedbackComment.frame must be FeedbackFrame, not 'x'.",
        ),
        (
            _metadata(comments=[_comment(rect={"x": 1, "y": 2, "width": 3})]),
            TypeError,
            "FeedbackRect.__init__() missing 1 required keyword-only argument: 'height'",
        ),
        (
            _metadata(comments=[_comment(), _comment()]),
            ValueError,
            "FeedbackMetadata.comments must have distinct ids.",
        ),
    ],
)
def test_rejects_malformed(
    metadata: dict[str, Any], error: type[Exception], message: str
):
    """Metadata that is not what the browser sends is refused as it is built."""
    with pytest.raises(error) as raised:
        FeedbackMetadata(**metadata)
    assert str(raised.value) == message


def test_float_field_takes_an_integer():
    """JSON writes a whole float as an integer, which a float field accepts."""
    assert FeedbackPage(**_page(device_pixel_ratio=3)).device_pixel_ratio == 3
    with pytest.raises(TypeError) as error:
        FeedbackPage(**_page(device_pixel_ratio="2"))
    assert str(error.value) == "FeedbackPage.device_pixel_ratio must be float, not '2'."


def test_socket_event_metadata_is_checked():
    """An event a tab sends over its socket gets the same checks.

    Metadata that fails them is left a dict, which has no attributes for the
    handler to read; metadata that passes has a well-formed id and file names.
    """
    forged = {"metadata": _metadata(id="../../elsewhere"), "artifacts": []}
    assert _prepare_event_payload(RECEIVE, forged) == forged

    payload = _prepare_event_payload(
        RECEIVE, {"metadata": _metadata(), "artifacts": []}
    )
    assert payload == {"metadata": FeedbackMetadata(**_metadata()), "artifacts": []}
