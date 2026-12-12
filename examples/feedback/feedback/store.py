"""Where the example keeps feedback: one folder per submission under the upload directory."""

import dataclasses
import json
import logging
import shutil
from collections.abc import Sequence
from datetime import datetime
from operator import itemgetter
from pathlib import Path
from typing import Any

import reflex as rx
from reflex_feedback import FeedbackArtifact, FeedbackMetadata

METADATA_FILE = "metadata.json"

logger = logging.getLogger(__name__)


@dataclasses.dataclass(frozen=True)
class Comment:
    """A comment as the review page shows it."""

    number: int
    time: str
    text: str
    url: str
    selector: str
    frame_time: str
    frame_path: str


@dataclasses.dataclass(frozen=True)
class Submission:
    """A feedback submission as the review page shows it."""

    id: str
    received_at: str
    page_url: str
    duration: str
    microphone: bool
    # One video for each time the tab was captured: a reload ends a capture.
    video_paths: list[str]
    comments: list[Comment]


def submissions_dir() -> Path:
    """The folder holding one subfolder per submission.

    Returns:
        The path, which may not exist yet.
    """
    return rx.get_upload_dir() / "feedback"


def save(
    metadata: FeedbackMetadata, artifacts: Sequence[FeedbackArtifact]
) -> Submission:
    """Store a submission: its metadata and its files, in a folder of its own.

    Args:
        metadata: The submission.
        artifacts: The video and the comments' frames.

    Returns:
        The submission as the review page shows it.
    """
    # FeedbackMetadata checks the id and the file names, so they are safe as
    # paths, and an existing folder is never overwritten.
    folder = submissions_dir() / metadata.id
    # Times are stored as ISO 8601, as the browser sent them.
    stored = json.dumps(
        dataclasses.asdict(metadata), indent=2, default=datetime.isoformat
    )
    folder.mkdir(parents=True)
    for artifact in artifacts:
        with (folder / artifact.filename).open("wb") as file:
            shutil.copyfileobj(artifact.file, file)
    (folder / METADATA_FILE).write_text(stored)
    return _submission(folder, json.loads(stored))


def _upload_path(folder: Path, filename: str) -> str:
    """The path of a stored file below the upload directory.

    Args:
        folder: The submission's folder.
        filename: The file's name.

    Returns:
        The path, for ``rx.get_upload_url``.
    """
    return (folder / filename).relative_to(rx.get_upload_dir()).as_posix()


def _clock(ms: int) -> str:
    """Format a duration for display.

    Args:
        ms: The duration in milliseconds.

    Returns:
        The duration as ``m:ss``.
    """
    minutes, seconds = divmod(ms // 1000, 60)
    return f"{minutes}:{seconds:02d}"


def _submission(folder: Path, metadata: dict[str, Any]) -> Submission:
    """Describe a stored submission for the review page.

    Args:
        folder: The submission's folder.
        metadata: The submission's fields, as stored.

    Returns:
        The submission as the review page shows it.
    """
    return Submission(
        id=metadata["id"],
        received_at=datetime.fromisoformat(metadata["received_at"]).strftime(
            "%Y-%m-%d %H:%M:%S UTC"
        ),
        page_url=metadata["page"]["url"],
        duration=_clock(metadata["duration_ms"]),
        microphone=any(video["microphone"] for video in metadata["recordings"]),
        video_paths=[
            _upload_path(folder, video["filename"]) for video in metadata["recordings"]
        ],
        comments=[
            Comment(
                number=comment["id"],
                time=_clock(comment["time_ms"]),
                text=comment["text"],
                url=comment["url"],
                selector=comment["anchor"]["selector"],
                frame_time=_clock(frame["time_ms"]) if frame else "",
                frame_path=_upload_path(folder, frame["filename"]) if frame else "",
            )
            for comment in metadata["comments"]
            for frame in [comment["frame"]]
        ],
    )


def list_submissions() -> list[Submission]:
    """Read every stored submission, newest first.

    Returns:
        The submissions.
    """
    # Each submission, with the time it was received to the microsecond.
    submissions: list[tuple[datetime, Submission]] = []
    for path in submissions_dir().glob(f"*/{METADATA_FILE}"):
        try:
            metadata = json.loads(path.read_text())
            submissions.append((
                datetime.fromisoformat(metadata["received_at"]),
                _submission(path.parent, metadata),
            ))
        except (ValueError, KeyError, TypeError):
            logger.warning("Skipping the unreadable submission %s", path.parent.name)
    submissions.sort(key=itemgetter(0), reverse=True)
    return [submission for _, submission in submissions]
