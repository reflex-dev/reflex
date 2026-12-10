<!-- target: new issue in reflex-dev/reflex; labels: release-train, priority: P3 -->
# A backend started without `.web` does not serve `/_upload` when `rx.upload` appears only in an app wrap

## Problem

The implicit `UploadPlugin` serves `/_upload` when the app creates an `rx.upload`. A backend-only start that has no compiled `.web` evaluates the app's pages but builds none of its app wraps, so an `rx.upload` that appears only in an app wrap, such as one added with `extra_app_wraps`, is never seen. Every upload then fails with 404 (production shows "The server rejected the upload.").

A normal `reflex run`, `reflex compile` or `reflex export` writes `.web/backend/upload_is_used`, and a later backend start goes by that marker, so this hits only a backend started without that directory. The repo's own `docker-example/app-platform-backend/` is that shape: its `.dockerignore` leaves out `.web` and it runs `reflex run --env prod --backend-only`. `UploadPlugin.post_frontend_compile` already notes that such a start "cannot see an `rx.upload` ... in an app wrap", but `docs/api-reference/plugins.md` doesn't mention it. The same happens on 0.11.

## Repro (0.12.0a2)

```python
app = rx.App(
    extra_app_wraps={
        (45, "UploadWrap"): lambda stateful: rx.fragment(rx.upload(rx.text("drop"), id="ou"))
    }
)
app.add_page(index)  # index sends rx.upload_files("ou")
```

Copy the app without `.web`, start it with `reflex run --env prod --backend-only --backend-port 8961`, then `curl -X POST localhost:8961/_upload` returns 404, and `.web/backend/upload_is_used` is not written. With the `rx.upload` in an `@rx.memo` component on the page instead, it returns 400 (served). After a `reflex compile`, the marker is written and the endpoint is served.

Details: [forms_upload/NOTES.md](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-04-v0.12.0a1/forms_upload/NOTES.md), "VERIFICATION / ISSUE 2".

## Fix direction

When a backend-only start evaluates every page because there is no stateful-pages marker, also build the app wraps (`app_wraps` and `extra_app_wraps`, each called with `stateful=True`), so an `rx.upload` created there counts. Add a sentence to the UploadPlugin section of `plugins.md`: a backend started without `.web` sees only the uploads on the app's pages and memos, so an app whose only `rx.upload` is in an app wrap lists `rx.plugins.UploadPlugin()` in `plugins`.
