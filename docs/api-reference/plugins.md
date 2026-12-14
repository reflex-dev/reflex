```python exec
import reflex as rx
```

# Plugins

Reflex supports a plugin system that allows you to extend the framework's functionality during the compilation process. Plugins can add frontend dependencies, modify build configurations, generate static assets, and perform custom tasks before compilation.

## Configuring Plugins

Plugins are configured in your `rxconfig.py` file using the `plugins` parameter:

```python
import reflex as rx

config = rx.Config(
    app_name="my_app",
    plugins=[
        rx.plugins.SitemapPlugin(),
        rx.plugins.TailwindV4Plugin(),
    ],
)
```

## Built-in Plugins

Reflex comes with several built-in plugins that provide common functionality.

### SitemapPlugin

The `SitemapPlugin` automatically generates a sitemap.xml file for your application, which helps search engines discover and index your pages.

```python
import reflex as rx

config = rx.Config(
    app_name="my_app",
    plugins=[
        rx.plugins.SitemapPlugin(),
    ],
)
```

The sitemap plugin automatically includes all your app's routes. For dynamic routes or custom configuration, you can add sitemap metadata to individual pages:

```python
@rx.page(
    route="/blog/[slug]", context={"sitemap": {"changefreq": "weekly", "priority": 0.8}}
)
def blog_post():
    return rx.text("Blog post content")


@rx.page(
    route="/about", context={"sitemap": {"changefreq": "monthly", "priority": 0.5}}
)
def about():
    return rx.text("About page")
```

The sitemap configuration supports the following options:

- `loc`: Custom URL for the page (required for dynamic routes)
- `lastmod`: Last modification date (datetime object)
- `changefreq`: How frequently the page changes (`"always"`, `"hourly"`, `"daily"`, `"weekly"`, `"monthly"`, `"yearly"`, `"never"`)
- `priority`: Priority of this URL relative to other URLs (0.0 to 1.0)

### TailwindV4Plugin

The `TailwindV4Plugin` provides support for Tailwind CSS v4, which is the recommended version for new projects and includes performance improvements and new features.

```python
import reflex as rx

# Basic configuration
config = rx.Config(
    app_name="my_app",
    plugins=[
        rx.plugins.TailwindV4Plugin(),
    ],
)
```

You can customize the Tailwind configuration by passing a config dictionary:

```python
import reflex as rx

tailwind_config = {
    "theme": {
        "extend": {
            "colors": {
                "brand": {
                    "50": "#eff6ff",
                    "500": "#3b82f6",
                    "900": "#1e3a8a",
                }
            }
        }
    },
    "plugins": ["@tailwindcss/typography"],
}

config = rx.Config(
    app_name="my_app",
    plugins=[
        rx.plugins.TailwindV4Plugin(tailwind_config),
    ],
)
```

### TailwindV3Plugin

The `TailwindV3Plugin` integrates Tailwind CSS v3 into your Reflex application. While still supported, TailwindV4Plugin is recommended for new projects.

```python
import reflex as rx

# Basic configuration
config = rx.Config(
    app_name="my_app",
    plugins=[
        rx.plugins.TailwindV3Plugin(),
    ],
)
```

You can customize the Tailwind configuration by passing a config dictionary:

```python
import reflex as rx

tailwind_config = {
    "theme": {
        "extend": {
            "colors": {
                "primary": "#3b82f6",
                "secondary": "#64748b",
            }
        }
    },
    "plugins": ["@tailwindcss/typography", "@tailwindcss/forms"],
}

config = rx.Config(
    app_name="my_app",
    plugins=[
        rx.plugins.TailwindV3Plugin(tailwind_config),
    ],
)
```

### UploadPlugin

The `UploadPlugin` serves the upload endpoint, `/_upload`. The endpoint receives the files that `rx.upload_files` sends, and serves the files saved in `rx.get_upload_dir()`.

| Config | `/_upload` | `rx.upload`, `rx.get_upload_url` |
| --- | --- | --- |
| Neither `plugins` nor `disable_plugins` (default) | Served when the app uses uploads | Work |
| `plugins=[rx.plugins.UploadPlugin()]` | Always served | Work |
| `disable_plugins=[rx.plugins.UploadPlugin]` | Never served, even when `plugins` also lists it | Raise a `ConfigError` |

By default, the app uses uploads if it creates an `rx.upload` or calls `rx.get_upload_dir` or `rx.get_upload_url` when it is built. A call from an event handler does not count.

Add the plugin to `plugins` when the app sends `rx.upload_files` from a component of its own and does none of these. Otherwise each upload fails: in development with the message `The server rejected the upload (404): Not Found`, and in production with `The server rejected the upload.`:

```python
import reflex as rx

config = rx.Config(
    app_name="my_app",
    plugins=[
        rx.plugins.UploadPlugin(),
    ],
)
```

Add the plugin to `disable_plugins` when the app stores files elsewhere and must not accept files through the backend:

```python
import reflex as rx

config = rx.Config(
    app_name="my_app",
    disable_plugins=[rx.plugins.UploadPlugin],
)
```

With the plugin disabled:

- `rx.upload` and `rx.get_upload_url` raise a `ConfigError` where the app calls them. For `rx.upload`, the message is: `rx.upload needs the upload endpoint, /_upload, but UploadPlugin is in disable_plugins. Remove the rx.upload call, or remove UploadPlugin from disable_plugins.`
- `rx.upload_files` on a component of your own does not raise. Each upload fails with the 404 rejection: `The server rejected the upload (404): Not Found` in development, `The server rejected the upload.` in production.
- `rx.get_upload_dir()` still returns the directory.

After you remove uploads from an app, run `reflex run`, `reflex compile` or `reflex export` once to update the setting. The backend stops serving `/_upload` on its next start; a backend already running keeps it until restarted. `reflex export --backend-only` does not compile, so it keeps the previous setting.

## Add-on Plugins

These plugins come in packages of their own: install the package to use one.

### FeedbackPlugin

```bash
pip install reflex-feedback
```

The `FeedbackPlugin` adds a **Feedback** button to the corner of every page. It records the current tab, with the user's microphone if they allow it. While recording, a toolbar lets the user draw boxes over parts of the page and write a note for each. Navigating between pages keeps the recording going. Reloading the page ends the browser's capture of the tab, so the browser asks first; if the user reloads anyway, the recording is kept in the browser, and the reloaded page offers to continue it, send it or discard it. When the user stops, the browser sends the recording to the app's backend, which passes it to your `on_feedback_received` event handler.

The handler is a background event handler of a state, taking `metadata: FeedbackMetadata` and `artifacts: Sequence[FeedbackArtifact]`. It runs in the state of the tab that sent the feedback, so `self.router.session.client_token` identifies the tab and other states, such as the one that knows who is signed in, are a `get_state` away:

```python
import dataclasses
import json
from collections.abc import Sequence
from datetime import datetime

import httpx

import reflex as rx
from reflex_feedback import FeedbackArtifact, FeedbackMetadata


class FeedbackState(rx.State):
    sent: int = 0

    @rx.event(background=True)
    async def receive(
        self,
        metadata: FeedbackMetadata,
        artifacts: Sequence[FeedbackArtifact],
    ):
        user = await self.get_state(UserState)
        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://feedback.example.com/submissions",
                data={
                    "metadata": json.dumps(
                        dataclasses.asdict(metadata), default=datetime.isoformat
                    ),
                    "user_id": user.id,
                },
                # httpx streams each file instead of reading it into memory.
                files=[
                    ("attachments", (a.filename, a.file, a.content_type))
                    for a in artifacts
                ],
            )
            response.raise_for_status()
        async with self:
            self.sent += 1
```

```python
import reflex as rx
from reflex_feedback import FeedbackPlugin

config = rx.Config(
    app_name="my_app",
    plugins=[
        FeedbackPlugin(on_feedback_received="my_app.state.FeedbackState.receive"),
    ],
)
```

`on_feedback_received` takes the event handler itself or its import path. Use an import path when the state lives in a module that `rxconfig.py` cannot import, such as the app's own module. The backend imports it when it starts, and fails to start if it cannot, or if the handler is not a background event handler taking `metadata` annotated with `FeedbackMetadata` (or a subclass of it, which the backend then builds) and `artifacts`.

As in any background event handler, the state is read-only until the handler enters it with `async with self:`, and the changes reach the tab when the block ends.

`FeedbackMetadata` is a frozen dataclass describing the submission: the `page`, the `recordings`, the `navigations` the user made, and each of the `comments`, with its text, its box and the CSS selector of the element the box was drawn on. Times are in milliseconds from the start of the recording. `recordings` has a video for each time the tab was captured: one, unless the user reloaded the page and continued, and each video's `time_ms` and `duration_ms` place it on that timeline. The metadata checks every field as it is built, and the backend refuses a submission that does not match. The backend sets `id`, a new hex uuid, and `received_at`. `started_at` and `received_at` are `datetime`s with a time zone. The `filename` of each recording and of each comment's `frame` names the matching artifact. The artifacts are the videos (`video-1.webm`, `video-2.webm` and so on, or `.mp4` in Safari) and an image of the tab for each comment (`comment-<id>.webp`, or `.jpg` in Safari), taken when the user finished writing it.

Each artifact's `file` is a temporary file: the backend keeps up to 1 MiB of it in memory and the rest on disk, and deletes it when the handler returns. Reading it blocks, so copy a large file in a thread (`asyncio.to_thread`) or hand it to a client that streams it, as above.

Only a tab with a session of the app can send feedback. The browser posts the metadata, the videos and the images in one multipart form, with the session cookie and the tab's client token, and the backend refuses a token the session does not own. The browser waits for the handler to finish: if it raises, the user is offered a retry or a download of the videos.

Only the backend's endpoint calls the feedback handler. A tab could otherwise send an event for it over its socket, as for any event handler, and skip the endpoint's checks: the plugin drops such an event, so the handler always gets metadata the backend built and the files it names.

| Option | Default | |
| --- | --- | --- |
| `on_feedback_received` | `REFLEX_FEEDBACK_HANDLER` | The background event handler that receives each submission, or its import path. |
| `max_duration` | `600` | Seconds of video after which the recording stops and is sent. The toolbar counts down. |
| `microphone` | `True` | Whether to ask for the microphone. |
| `max_upload_size` | 512 MiB | The largest submission the backend accepts. |

To turn the plugin on for a deployment without editing `rxconfig.py`, set `REFLEX_EXTRA_PLUGINS=reflex_feedback.FeedbackPlugin` and `REFLEX_FEEDBACK_HANDLER` to the handler's import path.

Recording uses `getDisplayMedia` and `MediaRecorder`. The button does not appear in browsers without them, such as mobile browsers. Chromium browsers offer the current tab first. Firefox and Safari ask the user to pick a window or screen.

## Plugin Management

### Default Plugins

Some plugins are enabled by default. Currently, the `SitemapPlugin` is enabled automatically. If you want to disable a default plugin, use the `disable_plugins` parameter:

```python
import reflex as rx

config = rx.Config(
    app_name="my_app",
    disable_plugins=["reflex.plugins.sitemap.SitemapPlugin"],
)
```

### Plugin Order

Plugins are executed in the order they appear in the `plugins` list. This can be important if plugins have dependencies on each other or modify the same files.

```python
import reflex as rx

config = rx.Config(
    app_name="my_app",
    plugins=[
        rx.plugins.TailwindV4Plugin(),  # Runs first
        rx.plugins.SitemapPlugin(),  # Runs second
    ],
)
```

## Plugin Architecture

All plugins inherit from the base `Plugin` class and can implement several lifecycle methods:

```python
class Plugin:
    def get_frontend_development_dependencies(self, **context) -> list[str]:
        """Get NPM packages required by the plugin for development."""
        return []

    def get_frontend_dependencies(self, **context) -> list[str]:
        """Get NPM packages required by the plugin."""
        return []

    def get_static_assets(self, **context) -> Sequence[tuple[Path, str | bytes]]:
        """Get static assets required by the plugin."""
        return []

    def get_stylesheet_paths(self, **context) -> Sequence[str]:
        """Get paths to stylesheets required by the plugin."""
        return []

    def register_route(self, **context) -> None:
        """Contribute pages before the app's first compilation."""
        pass

    def pre_compile(self, **context) -> None:
        """Called before compilation to perform custom tasks."""
        pass

    def encode_state_update(self, update: dict, /) -> dict:
        """Encode a state update on its way to the browser."""
        return update

    def get_state_update_decoder(self, **context) -> str | None:
        """Get the JS module that decodes the encoded state updates."""
        return None

    def post_frontend_compile(self, **context) -> None:
        """Called once a compile has built the whole frontend, except a dry run."""
        pass

    def post_compile(self, **context) -> None:
        """Called on every backend start, after the app is compiled."""
        pass
```

`post_frontend_compile` and `post_compile` run at different times:

| Hook | Runs |
| --- | --- |
| `post_frontend_compile(app=...)` | Once a compile has written the whole frontend: every page, the app wraps and the initial state. It does not run on a dry run (`reflex compile --dry`), or on a backend start that skips the frontend compile. |
| `post_compile(app=...)` | On every backend start. |

A production backend start skips the frontend compile, and may evaluate only the pages that use state. To keep something that only the full compile can see, save it in `post_frontend_compile` and read it in `post_compile`.

### Creating Custom Plugins

You can create custom plugins by inheriting from the base `Plugin` class:

```python
from reflex.plugins.base import Plugin
from pathlib import Path


class CustomPlugin(Plugin):
    def get_frontend_dependencies(self, **context):
        return ["my-custom-package@1.0.0"]

    def pre_compile(self, **context):
        # Custom logic before compilation
        print("Running custom plugin logic...")

        # Add a custom task
        context["add_save_task"](self.create_custom_file)

    def create_custom_file(self):
        return "public/custom.txt", "Custom content"
```

Then use it in your configuration:

```python
import reflex as rx
from my_plugins import CustomPlugin

config = rx.Config(
    app_name="my_app",
    plugins=[
        CustomPlugin(),
    ],
)
```

### Contributing Pages

A plugin can contribute pages by overriding `register_route`. The hook runs
once for each `App`, after app-defined pages have been collected and before any
page is evaluated. A fresh app created by development reload or a new process
runs the hooks again.

Use the provided `add_page` capability rather than calling `app.add_page`
directly. The framework collects every plugin's calls first and commits them
only after all route hooks succeed, so a failing hook cannot leave partial pages
or dynamic route arguments on the app:

```python
class DashboardPlugin(Plugin):
    def __init__(self, route="/dashboard"):
        self.route = route

    def register_route(self, *, add_page, has_app_page, **context):
        # Let an app-defined page override this optional default.
        if not has_app_page(self.route):
            add_page(dashboard_page, route=self.route, title="Dashboard")
```

`add_page` accepts the same page options as `App.add_page` (`title`,
`on_load`, `meta`, ...) but takes them as keyword arguments only; its signature
is described by the `AddPageProtocol` in the hook context. It uses the app's
normal page-preparation path while collecting the descriptor, then the
framework commits the prepared descriptors together.
Adding a route already defined by the app or by another plugin raises a
`RouteValueError` identifying the owner.
`has_app_page(route)` checks only app-defined pages; it intentionally ignores
pages staged by earlier plugins so plugin conflicts do not silently depend on
configuration order.

The hook also receives `app_type`, which supports concrete-app compatibility
checks without exposing the mutable `App` instance.

An `App` subclass that adds page-registration keyword arguments must normalize
them in its protected `_prepare_page` override and return the base prepared-page
descriptor. That method must not mutate app route state: plugin hooks call it
during collection, while the framework owns the final batch commit. The public
`add_page` and protected `_commit_page` overrides remain the direct-registration
API but are intentionally not dispatched during a staged plugin batch, so an
override cannot make the batch commit partially.

### Encoding State Updates

A plugin can change how state updates travel to the browser, for example to
send an object that several vars hold only once. `encode_state_update` gets the
fields of each update the backend sends (`delta`, `events`, `results`) and
returns them encoded. An empty field is not sent, so any of them may be
missing.
`get_state_update_decoder` names the JavaScript module whose default export
reverses the encoding in the browser:

```python
from pathlib import Path

from reflex.plugins.base import Plugin

DECODER_SOURCE = Path(__file__).with_name("dedupe.js").read_text()


class DedupePlugin(Plugin):
    def encode_state_update(self, update, /):
        if "delta" not in update:
            return update
        # Replace values that occur more than once, and send them once in a
        # field of the plugin's own.
        delta, shared = dedupe(update["delta"])
        return {**update, "delta": delta, "dedupe_shared": shared}

    def get_state_update_decoder(self, **context):
        return "$/utils/dedupe.js"

    def get_static_assets(self, **context):
        return [(Path("utils/dedupe.js"), DECODER_SOURCE)]
```

The encoder runs once per update, where it is sent: after the backend is done
comparing and merging deltas, on the instance holding the browser's
connection, so it never has to survive a diff. It receives the values as
the backend holds them, before serialization (`Event` objects, models,
components), and the deprecated `final` when it is set. The compiled initial
state goes through it as well, as an update whose `delta` is the initial state,
and the decoders undo it before the frontend first reads it. Plugins encode in
configuration order and decode in reverse order.

A decoder takes the received update and returns the decoded one,
synchronously, before any of its delta is applied:

```javascript
export default function decode({ dedupe_shared, ...update }) {
  if (dedupe_shared === undefined) {
    return update;
  }
  const delta = restore(update.delta, dedupe_shared);
  return { ...update, delta, shared_substates: Object.keys(delta) };
}
```

A decoded delta may hold one object in several places, or contain cycles. A
decoder that leaves such objects lists every substate holding one in the
update's `shared_substates`: the frontend merges those keeping each object one,
and compares every other substate structurally, which is faster.

A decoder has to follow two rules:

- Return new objects for whatever changed, and never mutate an object it
  returned for an earlier update. The frontend compares values by identity, so
  an object changed in place counts as unchanged and nothing re-renders.
- Never throw. The decoders also run when the compiled context module loads
  the initial state, in the browser and while prerendering, and an exception
  there keeps the app from loading.

### Looking Up Configured Plugins

Use `rx.plugins.get_plugin(PluginType)` when runtime behavior needs the plugin
instance declared in `rxconfig.py`. It returns the single configured instance
matching that type (including subclasses), returns `None` when none matches,
and raises `ConfigError` when the lookup is ambiguous. Runtime-readable values
should be derived from the plugin's constructor arguments so every process can
recreate the same behavior from `rxconfig.plugins` without a separate binding
step.
