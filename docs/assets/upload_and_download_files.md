```python exec
import reflex as rx
```

# Files

Use `rx.download` to send a file to the browser. To receive files from a user, pair `rx.upload` with a Python event handler.

## Assets vs Upload Directory

Choose a location based on when the file becomes available.

| | Static assets | User uploads |
| --- | --- | --- |
| Example | A logo shipped with your app | A photo selected by a user |
| Available | At build time | At runtime, after your handler saves the file |
| Location | `assets/` or next to a component | `rx.get_upload_dir()` (default `uploaded_files/`) |
| Public URL | `rx.asset("logo.svg")` or `/logo.svg` | `rx.get_upload_url("photo.jpg")` |

See [Assets](/docs/assets/overview/) for shared files and apps served under a URL prefix.

````md guide-callout warning
### Keep private files out of public directories

Anyone with a file’s public URL can request it. For private uploads, store the file separately and check access before returning it.
````

## Download

Use a link to open a file or trigger a download from an event.

### With a regular link

For some basic usage, simply providing the path to your resource in a `rx.link` will work, and clicking the link will download or display the resource.

```python demo
rx.link("Download", href="/reflex_banner.webp")
```

### With `rx.download` event

Using the `rx.download` event will always prompt the browser to download the file, even if it could be displayed in the browser.

The `rx.download` event also allows the download to be triggered from another backend event handler.

```python demo
rx.button(
    "Download",
    on_click=rx.download(url="/reflex_banner.webp"),
)
```

`rx.download` lets you specify a name for the file that will be downloaded, if you want it to be different from the name on the server side.

```python demo
rx.button(
    "Download and Rename",
    on_click=rx.download(url="/reflex_banner.webp", filename="different_name_logo.png"),
)
```

If the data to download is not already available at a known URL, pass the `data` directly to the `rx.download` event from the backend.

```python demo exec
import random


class DownloadState(rx.State):
    @rx.event
    def download_random_data(self):
        return rx.download(
            data=",".join([str(random.randint(0, 100)) for _ in range(10)]),
            filename="random_numbers.csv",
        )


def download_random_data_button():
    return rx.button(
        "Download random numbers", on_click=DownloadState.download_random_data
    )
```

The `data` arg accepts `str` or `bytes` data, a `data:` URI, `PIL.Image`, or any state Var. If the Var is not already a string, it will be converted to a string using `JSON.stringify`. This allows complex state structures to be offered as JSON downloads.

See the [download event reference](/docs/api-reference/special-events/#rx.download).

## Upload

Selecting files in `rx.upload` queues them in the browser. The button sends the selection to an async handler using the same upload ID. This example counts the files without saving them.

```python
import reflex as rx


class UploadState(rx.State):
    received: int = 0

    @rx.event
    async def handle_upload(self, files: list[rx.UploadFile]):
        self.received = len(files)


def index():
    return rx.vstack(
        rx.upload(rx.text("Select files"), id="documents"),
        rx.button(
            "Upload",
            on_click=UploadState.handle_upload(rx.upload_files(upload_id="documents")),
        ),
        rx.text("Files received: ", UploadState.received),
    )
```

````md guide-callout tip
### Check the upload

Select two small files together. The count stays at zero until you click **Upload**, then changes to **2**. Submitting a surrounding form does not send the files.
````

For detailed information, see the [upload component reference](/docs/library/forms/upload/).
