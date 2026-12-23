# Generated from packages/reflex-build-sdk/src/reflex_build_sdk/_async/resources/feedback.py by packages/reflex-build-sdk/scripts/unasync.py. Do not edit.
"""The endpoints a running app sends the feedback its users record to."""

from __future__ import annotations

import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import IO, TYPE_CHECKING, Any

from reflex_build_sdk._base import connection_error, path_segment
from reflex_build_sdk._deploy import (
    UploadTarget,
    check_upload,
    file_size,
    read_chunk,
    upload_request,
)
from reflex_build_sdk.transports._base import TransportError

if TYPE_CHECKING:
    from reflex_build_sdk._sync._client import ReflexBuild


@dataclass(frozen=True, slots=True, kw_only=True)
class _FeedbackUpload(UploadTarget):
    """Where to upload one of a recording's files."""

    filename: str


@dataclass(frozen=True, slots=True, kw_only=True)
class _FeedbackReservation:
    """A reserved recording, and where its files go."""

    id: uuid.UUID
    uploads: list[_FeedbackUpload]


class Feedback:
    """Send the feedback an app's users record in it to the app's owner.

    A running app sends it with its own access token, which Reflex Build gives
    every app it deploys or previews as ``REFLEX_ACCESS_TOKEN``. Reflex Build
    refuses feedback for an app whose owner has not turned it on, and feedback
    without a sender for an app that takes it from signed-in users only.
    """

    def __init__(self, client: ReflexBuild) -> None:
        """Bind the resource to a client.

        Args:
            client: The client that sends the requests.
        """
        self._client = client

    def send(
        self,
        app_id: uuid.UUID | str,
        submission: Mapping[str, Any],
        files: Mapping[str, IO[bytes]],
    ) -> uuid.UUID:
        """Send a recording: reserve it, upload its files to storage and complete it.

        Args:
            app_id: The app the feedback was recorded in.
            submission: The recording as JSON: ``started_at``, ``duration_ms``,
                ``page``, ``recordings`` and ``comments``, as
                ``reflex_feedback.FeedbackMetadata`` names them, and ``sender``,
                the signed-in user who recorded it (``sub``, ``email`` and
                ``name``), or None.
            files: Each file the submission names, by its filename. Each is read
                from its start.

        Returns:
            The recording's id.
        """
        path = f"api/v2/apps/{path_segment(app_id)}/feedback"
        reservation = self._client._request(
            "POST", path, _FeedbackReservation, json=submission, from_root=True
        )
        for upload in reservation.uploads:
            self._put(upload, files[upload.filename])
        self._client._request(
            "POST", f"{path}/{reservation.id}/complete", None, from_root=True
        )
        return reservation.id

    def _put(self, upload: _FeedbackUpload, file: IO[bytes]) -> None:
        """Upload a file to its signed URL.

        Args:
            upload: Where to upload it.
            file: The file.

        Raises:
            APIConnectionError: If the upload failed without a response.
        """
        request = upload_request(
            upload,
            file_size(file),
            self._chunks(file),
            self._client._timeout,
        )
        try:
            response = self._client._transport.send(request)
        except TransportError as ex:
            raise connection_error(ex) from ex
        check_upload(response)

    @staticmethod
    def _chunks(file: IO[bytes]) -> Iterator[bytes]:
        """Read a file in chunks.

        Args:
            file: The file.

        Yields:
            Its chunks.
        """
        while chunk := read_chunk(file):
            yield chunk
