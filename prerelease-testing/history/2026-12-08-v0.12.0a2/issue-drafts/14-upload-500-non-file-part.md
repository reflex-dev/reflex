<!-- target: new issue in reflex-dev/reflex; labels: release-train, priority: P3 -->
# `/_upload` answers 500 with a traceback when a `files` part is a plain form field

## Problem

A buffered upload whose multipart body has a `files` part without a `filename` parameter (a plain form field, not a file) makes `/_upload` answer 500 and log a full traceback:

```
UploadValueError: Uploaded file is not an UploadFile.hello
```

Starlette parses such a part as a `str`, and `_create_upload_event` in `reflex_components_core/core/_upload.py` raises `UploadValueError("Uploaded file is not an UploadFile." + str(file))`. Nothing maps that to a 4xx, so the client gets a 500, and the logged message ends with the field's whole content (up to Starlette's 1 MB part limit). The chunked upload path already answers a `ValueError` with 400.

No browser sends this, and on 0.12 it needs a valid session, so it is a malformed-client case. The same happens on 0.11. A part with an explicit empty filename (`filename=""`) is accepted.

## Repro (0.12.0a2)

With a valid session cookie and client token for the page:

```
curl -X POST http://localhost:8000/_upload \
  -H 'Reflex-Client-Token: <token>' -H 'Reflex-Event-Handler: <state>.handle_upload' \
  -b '<session cookie>' -F 'files=hello'
```

The response is 500 and the backend logs the traceback above. httpx's `files=[("files", ("", b"hello"))]` does the same, because httpx leaves out an empty filename.

Details: [forms_upload/NOTES.md](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-04-v0.12.0a1/forms_upload/NOTES.md), "VERIFICATION / ISSUE 1".

## Fix direction

In `_create_upload_event`, answer a `files` part that is not an `UploadFile` with `HTTPException(status_code=400, detail="Each files part must be a file.")`, as the handler already does for malformed args, and leave the part's content out of the message. Add a unit test for the exact status and body.
