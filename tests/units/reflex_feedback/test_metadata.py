"""Tests for the feedback metadata: validated as it is built, unforgeable over the socket."""

import copy
import dataclasses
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

from tests.units.reflex_feedback.test_plugin import METADATA, FeedbackTestState

# The feedback handler, as the event processor looks it up.
RECEIVE = FeedbackTestState.event_handlers["receive"]


def _metadata(**changes: Any) -> dict[str, Any]:
    """Copy the browser's metadata, changing some of its top-level fields.

    Args:
        changes: The fields to replace.

    Returns:
        The metadata as decoded JSON.
    """
    return {**copy.deepcopy(METADATA), **changes}


def _comment(**changes: Any) -> dict[str, Any]:
    """Copy the metadata's first comment, changing some of its fields.

    Args:
        changes: The fields to replace.

    Returns:
        The comment as decoded JSON.
    """
    return {**copy.deepcopy(METADATA["comments"][0]), **changes}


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
    assert (metadata.recording.mime_type, metadata.recording.tab_audio) == (
        "video/webm;codecs=vp8,opus",
        False,
    )


def test_backend_fields_unset_until_received():
    """Only the backend sets the id, the time and the artifacts' file names."""
    metadata = FeedbackMetadata(**_metadata())
    for record, name in [
        (metadata, "id"),
        (metadata, "received_at"),
        (metadata.recording, "filename"),
        (metadata.comments[0].frame, "filename"),
    ]:
        with pytest.raises(AttributeError) as error:
            getattr(record, name)
        assert str(error.value) == (
            f"'{type(record).__name__}' object has no attribute '{name}'"
        )


@pytest.mark.parametrize(
    ("metadata", "error", "message"),
    [
        (
            _metadata(id="0" * 32),
            TypeError,
            "FeedbackMetadata.__init__() got an unexpected keyword argument 'id'",
        ),
        (
            _metadata(recording={**METADATA["recording"], "filename": "../x"}),
            TypeError,
            "FeedbackRecording.__init__() got an unexpected keyword argument 'filename'",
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
            _metadata(recording=None),
            TypeError,
            "FeedbackMetadata.recording must be FeedbackRecording, not None.",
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
    page = _metadata()["page"]
    assert FeedbackPage(**{**page, "device_pixel_ratio": 3}).device_pixel_ratio == 3
    with pytest.raises(TypeError) as error:
        FeedbackPage(**{**page, "device_pixel_ratio": "2"})
    assert str(error.value) == "FeedbackPage.device_pixel_ratio must be float, not '2'."


def test_socket_event_cannot_name_a_submission():
    """An event a tab sends over its socket never carries backend-set fields.

    Metadata with an id fails to build, so the handler gets the raw dict; one
    without builds, but has no id for the handler to trust.
    """
    forged = {"metadata": _metadata(id="../../elsewhere"), "artifacts": []}
    assert _prepare_event_payload(RECEIVE, forged) == forged

    payload = _prepare_event_payload(
        RECEIVE, {"metadata": _metadata(), "artifacts": []}
    )
    metadata = payload["metadata"]
    assert type(metadata) is FeedbackMetadata
    with pytest.raises(AttributeError):
        _ = metadata.id
    with pytest.raises(AttributeError):
        dataclasses.asdict(metadata)
