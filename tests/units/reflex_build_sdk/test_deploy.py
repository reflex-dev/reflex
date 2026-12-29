from __future__ import annotations

import asyncio
import io
import threading
from pathlib import Path

import pytest
from pytest_mock import MockerFixture
from reflex_build_sdk import InternalServerError, PermissionDeniedError
from reflex_build_sdk._deploy import (
    UPLOAD_CHUNK_SIZE,
    ArchiveUploader,
    AsyncArchiveUploader,
    UploadTarget,
    _Progress,
    _UploadAbandonedError,
    async_file_size,
    async_read_chunk,
    report_outcome,
    status_message_outcome,
)
from reflex_build_sdk.transports import Request, Response

from tests.units.reflex_build_sdk.conftest import reply


@pytest.mark.parametrize(
    ("message", "outcome"),
    [
        ("pending worker...", None),
        ("Building backend application...", None),
        ("deployment status: Pending", None),
        (
            "bad response: the deployment reports Running, but its status cache is unavailable",
            None,
        ),
        ("Deployment failed: boom", None),
        (
            "Deployment completed successfully! app running at https://a.reflex.run",
            "succeeded",
        ),
        ("AwaitingApproval", "awaiting_approval"),
        ("failed: build error | run reflex cloud apps build-logs x for logs", "failed"),
        ("Deployment error: the app ran out of memory", "failed"),
        ("deployment error: the build was rejected", "failed"),
        ("Internal server error occurred", "failed"),
        ("unable to find status for given id. could be an old deployment.", "failed"),
        ("Rejected", "failed"),
        ("Expired", "failed"),
        ("Superseded", "failed"),
        ("cancelled", "failed"),
    ],
)
def test_status_message_outcome(message: str, outcome: str | None):
    assert status_message_outcome(message) == outcome


@pytest.mark.parametrize(
    ("status", "outcome"),
    [
        ("Pending", None),
        ("Running", "succeeded"),
        ("AwaitingApproval", "awaiting_approval"),
        ("Failed", "failed"),
        ("Rejected", "failed"),
        ("Stopped", "failed"),
        ("Error: Out of Memory", "failed"),
    ],
)
def test_report_outcome(status: str, outcome: str | None):
    assert report_outcome(status) == outcome


def _archives(tmp_path: Path) -> list[tuple[Path, int, UploadTarget]]:
    archives = []
    for name, size in (("backend.zip", 3 * UPLOAD_CHUNK_SIZE), ("frontend.zip", 10)):
        path = tmp_path / name
        path.write_bytes(b"x" * size)
        target = UploadTarget(url=f"https://storage.example.com/{name}", headers={})
        archives.append((path, size, target))
    return archives


def test_upload_raises_the_first_failure(tmp_path: Path):
    class Storage:
        def send(self, request: Request) -> Response:
            if request.url.endswith("frontend.zip"):
                return reply(403)(request)
            assert not isinstance(request.content, bytes | None)
            for _ in request.content:  # pyright: ignore[reportGeneralTypeIssues]
                pass
            return reply(200)(request)

        def close(self) -> None:
            pass

    with pytest.raises(PermissionDeniedError):
        ArchiveUploader(Storage(), None, None).upload(_archives(tmp_path))


def test_upload_swallows_abandoned_archives(tmp_path: Path):
    class Storage:
        def send(self, request: Request) -> Response:
            if request.url.endswith("frontend.zip"):
                return reply(403)(request)
            # The backend's reader noticed the frontend failed and stopped.
            raise _UploadAbandonedError

        def close(self) -> None:
            pass

    # The failure that caused the abandonment is raised, not the abandonment.
    with pytest.raises(PermissionDeniedError):
        ArchiveUploader(Storage(), None, None).upload(_archives(tmp_path))


def test_upload_chunks_stop_once_abandoned(tmp_path: Path):
    (path, _, _), _ = _archives(tmp_path)
    abandoned = threading.Event()
    chunks = ArchiveUploader._chunks(path, _Progress(0, None), abandoned)
    next(chunks)
    # Another archive failed: the next chunk is not read.
    abandoned.set()
    with pytest.raises(_UploadAbandonedError):
        next(chunks)


def test_upload_reports_progress(tmp_path: Path):
    class Storage:
        def send(self, request: Request) -> Response:
            assert not isinstance(request.content, bytes | None)
            b"".join(request.content)  # pyright: ignore[reportArgumentType]
            return reply(200)(request)

        def close(self) -> None:
            pass

    progress = []
    ArchiveUploader(
        Storage(), lambda sent, total: progress.append((sent, total)), 5.0
    ).upload(_archives(tmp_path))
    total = 3 * UPLOAD_CHUNK_SIZE + 10
    assert progress[-1] == (total, total)
    assert len(progress) == 4


def test_upload_requests(tmp_path: Path):
    requests = []

    class Storage:
        def send(self, request: Request) -> Response:
            requests.append(request)
            assert not isinstance(request.content, bytes | None)
            b"".join(request.content)  # pyright: ignore[reportArgumentType]
            return reply(200)(request)

        def close(self) -> None:
            pass

    archives = _archives(tmp_path)
    ArchiveUploader(Storage(), None, 7.0).upload(archives)
    by_url = {request.url: request for request in requests}
    for _, size, target in archives:
        request = by_url[target.url]
        assert request.method == "PUT"
        assert request.timeout == pytest.approx(7.0)
        assert request.headers["Content-Length"] == str(size)
        assert "X-API-TOKEN" not in request.headers


async def test_async_upload_cancels_other_archives_after_a_failure(tmp_path: Path):
    backend_cancelled = asyncio.Event()

    class Storage:
        async def send(self, request: Request) -> Response:
            if request.url.endswith("frontend.zip"):
                return reply(500)(request)
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                backend_cancelled.set()
                raise
            return reply(200)(request)

        async def aclose(self) -> None:
            pass

    with pytest.raises(InternalServerError):
        await AsyncArchiveUploader(Storage(), None, None).upload(_archives(tmp_path))
    assert backend_cancelled.is_set()


class _ThreadRecordingFile(io.BytesIO):
    """A file that records the thread of each operation on it."""

    def __init__(self, content: bytes) -> None:
        super().__init__(content)
        self.threads: set[threading.Thread] = set()

    def seek(self, offset: int, whence: int = 0) -> int:
        self.threads.add(threading.current_thread())
        return super().seek(offset, whence)

    def read(self, size: int | None = -1) -> bytes:
        self.threads.add(threading.current_thread())
        return super().read(size)


async def test_async_file_io_runs_off_the_event_loop():
    """Measuring and reading a file to upload never blocks the event loop.

    Any operation on a file on a network file system can block for long.
    """
    content = b"x" * (UPLOAD_CHUNK_SIZE + 1)
    file = _ThreadRecordingFile(content)
    file.seek(5)
    file.threads.clear()
    assert await async_file_size(file) == len(content)
    assert [
        await async_read_chunk(file),
        await async_read_chunk(file),
        await async_read_chunk(file),
    ] == [content[:UPLOAD_CHUNK_SIZE], content[UPLOAD_CHUNK_SIZE:], b""]
    assert file.threads
    assert threading.current_thread() not in file.threads


class _BlockingArchive(io.BytesIO):
    """An archive whose reads block until released, recording the closing thread."""

    def __init__(self) -> None:
        super().__init__(b"archive")
        self.reading = threading.Event()
        self.release = threading.Event()
        self.closed_in: threading.Thread | None = None

    def read(self, size: int | None = -1) -> bytes:
        self.reading.set()
        self.release.wait(5)
        return super().read(size)

    def close(self) -> None:
        self.closed_in = threading.current_thread()
        super().close()


async def test_cancelled_archive_upload_closes_off_the_event_loop(
    mocker: MockerFixture,
):
    """Cancelling an upload mid-read closes its archive without blocking the loop.

    Closing a buffered file waits for a read still running in a worker thread.
    """
    archive = _BlockingArchive()
    path = mocker.Mock(spec=Path)
    path.open.return_value = archive
    chunks = AsyncArchiveUploader._chunks(path, _Progress(7, None))
    read = asyncio.ensure_future(anext(chunks))
    assert await asyncio.to_thread(archive.reading.wait, 5)
    read.cancel()
    with pytest.raises(asyncio.CancelledError):
        await read
    archive.release.set()
    assert archive.closed
    assert archive.closed_in not in (None, threading.current_thread())
