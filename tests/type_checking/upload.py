"""Calling an upload handler with the upload spec reflex fills with the uploaded files."""

from typing import assert_type

from reflex_base.event import EventSpec, event

import reflex as rx
from reflex.state import State


class _UploadState(State):
    @event
    async def files(self, files: list[rx.UploadFile]) -> None: ...

    @event(background=True)
    async def chunks(self, chunks: rx.UploadChunkIterator) -> None: ...

    @event
    def failed(self, error: rx.event.UploadErrorInfo) -> None: ...


# The upload spec stands in for the files, or the chunks, the handler receives.
assert_type(_UploadState.files(rx.upload_files(upload_id="upload")), EventSpec)
assert_type(
    _UploadState.chunks(rx.upload_files_chunk(upload_id="upload")),
    EventSpec,
)

# on_upload_error takes what the event trigger of a component takes.
rx.upload_files(on_upload_error=_UploadState.failed)
rx.upload_files_chunk(on_upload_error=[_UploadState.failed, rx.toast.error("Failed")])
