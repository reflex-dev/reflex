<!-- target: new issue in reflex-dev/reflex; labels: release-train, priority: P2 -->
# An event payload over 1 MB is dropped with no message on either side

## Problem

An event whose Socket.IO message is larger than `REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE` (1,000,000 bytes by default) never reaches its handler. The server closes the websocket, the client reconnects on its next send, and nothing is reported anywhere: no console error, no toast, no server log line even at `--loglevel debug`. The user's click or submit just disappears.

Two ways to hit it:

- A form with more than about 1 MB of text, for example a large `rx.text_area` (closed #3081 was the same limit). This drops silently on 0.11.0 too.
- A form with a named file input (`type="file"`, `name="doc"`) and a file over about 1 MB. Since 0.12, `getFormData` passes a file input's `File` through, so its bytes ride in the event as a binary attachment. On 0.11.0 the same form sent the `C:\fakepath\...` string when the input's `id` equalled its `name`, so this path is new in 0.12. The upload docs say "A form's on_submit event never includes uploaded file data", which no longer holds for a named file input.

## Repro (0.12.0a1 dev)

1. A form with a file input named `doc` and an `on_submit` handler that increments a counter.
2. Choose a 3 MB file and submit. The counter stays at 0, the websocket closes and reopens on the next send, and neither side logs anything.
3. With a 100 KB file the handler runs, and `form_data["doc"]` is `bytes` with no file name.

Drivers (`drive_formextra.py`, `probe_bigfile_form.py`, `probe_bigtext_form.py`) and results: [forms_upload/NOTES.md (0.12.0a1)](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-04-v0.12.0a1/forms_upload/NOTES.md).

## Cause

- The server: engine.io `max_http_buffer_size` comes from `REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE` (`reflex/app.py`). An oversized websocket message closes the connection, and nothing logs it.
- The client: `getFormData` in `utils/state.js` passes the `File` entries of `new FormData(form)` straight into the event payload.

## Fix direction

- Client: measure an event before sending it, as `checkResultSize` in `utils/state.js` already does for awaited script results (it reads the limit the server sent in the Engine.IO handshake). If the event is over the limit, don't send it: log a console error and show the error toast, naming the handler, the size and `REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE`.
- Server: log a warning when a socket closes because a message exceeded the buffer size, if engine.io exposes that.
- Restore the 0.11 behavior for named file inputs: `getFormData` submits the input's value (the `C:\fakepath\<file name>` string), not the `File`, so a form's `on_submit` never carries file content, as the upload docs say. File content goes through `rx.upload`.
