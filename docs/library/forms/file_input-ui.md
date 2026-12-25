---
components:
  - rx.ui.file_input
  - rx.ui.file_input.root
  - rx.ui.file_input.dropzone
  - rx.ui.file_input.trigger
  - rx.ui.file_input.list
  - rx.ui.file_input.item
  - rx.ui.file_input.item_remove
---
```python exec
import reflex as rx
```

# File Input

`rx.ui.file_input` renders the parts of a UI SDK file input: people choose files with a button, drop them on a zone or paste them, the input checks them against your rules, lists the accepted ones and submits them with a form. Its styles are compiled at build time; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

`on_value_change` gets the files the input holds, each a dict of `name`, `size` in bytes, MIME `type` and `last_modified` time in milliseconds. `on_reject` gets the files that failed a check, each a dict of the `file` and its `reasons`: `"file-type"`, `"file-too-large"`, `"file-too-small"` or `"too-many-files"`.

```python demo exec
class UIFileInputState(rx.State):
    files: list[str] = []
    rejected: list[str] = []

    @rx.event
    def set_files(self, files: list[dict]):
        self.files = [f"{file['name']} ({file['size']} bytes)" for file in files]

    @rx.event
    def set_rejected(self, rejected: list[dict]):
        self.rejected = [
            f"{item['file']['name']}: {', '.join(item['reasons'])}" for item in rejected
        ]


def ui_file_input_example():
    return rx.ui.flex(
        rx.ui.file_input(
            multiple=True,
            accept=["image/*", ".pdf"],
            max_size=5_000_000,
            on_value_change=UIFileInputState.set_files,
            on_reject=UIFileInputState.set_rejected,
        ),
        rx.foreach(UIFileInputState.files, rx.ui.text),
        rx.foreach(
            UIFileInputState.rejected, lambda text: rx.ui.text(text, color_scheme="red")
        ),
        direction="column",
        spacing="3",
        style={"width": "100%"},
    )
```

```python test
def test_ui_file_input_accepts_and_rejects(demo, page):
    expect(demo.locator('[data-slot="file-input-dropzone"] span')).to_have_text(
        "Drag files here, or paste them"
    )
    with page.expect_file_chooser() as chooser:
        demo.get_by_role("button", name="Browse files").click()
    assert chooser.value.is_multiple()
    chooser.value.set_files([
        {"name": "photo.png", "mimeType": "image/png", "buffer": b"\x89PNG"},
        {"name": "report.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4"},
        {"name": "notes.txt", "mimeType": "text/plain", "buffer": b"hello"},
    ])
    expect(demo.locator(":scope > div > p")).to_have_text([
        "photo.png (4 bytes)",
        "report.pdf (8 bytes)",
        "notes.txt: file-type",
    ])
    items = demo.get_by_role("listitem")
    expect(items).to_have_count(2)
    remove = demo.get_by_role("button", name="Remove report.pdf")
    expect(remove).to_have_attribute("tabindex", "-1")
    remove.click()
    expect(items).to_have_count(1)
    expect(demo.locator(":scope > div > p")).to_have_text([
        "photo.png (4 bytes)",
        "notes.txt: file-type",
    ])
```

The list has one tab stop: the arrow keys, Home and End move between files, and Delete or Backspace removes the focused one. Each remove button is named for its file, such as "Remove report.pdf", and stays out of the tab order. Every change is announced to screen readers.

## Uploading

Give the file input an `upload_id` and it hands its files to Reflex, as `rx.upload` does: `rx.upload_files(upload_id=...)` uploads them to an event handler, and `rx.selected_files(...)` lists their names. An app with a file input that has an `upload_id` serves the endpoint of uploads, so this example is not run on this page.

```python
class UIFileUploadState(rx.State):
    uploaded: list[str] = []

    @rx.event
    async def upload(self, files: list[rx.UploadFile]):
        self.uploaded = [
            f"{file.name}: {len(await file.read())} bytes" for file in files
        ]


def ui_file_upload_example():
    return rx.ui.flex(
        rx.ui.file_input(multiple=True, upload_id="ui_file_input"),
        rx.ui.button(
            "Upload",
            on_click=UIFileUploadState.upload(
                rx.upload_files(upload_id="ui_file_input")
            ),
        ),
        rx.foreach(UIFileUploadState.uploaded, rx.ui.text),
        direction="column",
        spacing="3",
        style={"width": "100%"},
    )
```

`rx.clear_selected_files` empties what Reflex uploads, not the file input: to empty both, give the input a `key` that changes, which renders a new one.

## Composing the Parts

The parts of `rx.ui.file_input` are every one UI SDK has, and every part is optional:

- `rx.ui.file_input.root` holds the files and the rules, and renders the hidden input a form submits.
- `rx.ui.file_input.dropzone` takes files dropped on it, or pasted while the focus is inside it. Keep a trigger in or beside it for keyboard users. `target="document"` takes drops anywhere on the page; `paste_target` takes pastes from elsewhere too, `"document"` or a CSS selector such as the one of a text area.
- `rx.ui.file_input.trigger` opens the system's file picker. It is a button of Radix Themes, `"soft"` unless it is given a `variant`, with the `size` of its file input unless it is given one.
- `rx.ui.file_input.list` renders its children once for each file.
- `rx.ui.file_input.item` is one file. Its children read the file through `rx.ui.file_input.file_name()`, `rx.ui.file_input.file_size()`, the size for people such as "1.5 kB", and `rx.ui.file_input.file_type()`. Without children, it shows a file icon, the name, the size and a remove button.
- `rx.ui.file_input.item_remove` removes the file of its item: a ghost icon button with a cross unless it is given children.

```python demo
rx.ui.file_input.root(
    rx.ui.file_input.dropzone(
        rx.ui.text("Drop your résumé here", size="2"),
        rx.ui.file_input.trigger("Choose a file", variant="surface"),
    ),
    rx.ui.file_input.list(
        rx.ui.file_input.item(
            rx.ui.text(rx.ui.file_input.file_name(), weight="medium", size="2"),
            rx.ui.text(rx.ui.file_input.file_type(), color_scheme="gray", size="1"),
            rx.ui.spacer(),
            rx.ui.file_input.item_remove(),
        )
    ),
    accept=".pdf",
    name="resume",
    color_scheme="violet",
    style={"width": "100%"},
)
```

```python test
def test_ui_file_input_composed_parts(demo, page):
    expect(demo.get_by_text("Drop your résumé here", exact=True)).to_be_visible()
    input_ = demo.locator('input[type="file"]')
    expect(input_).to_have_attribute("name", "resume")
    expect(input_).to_have_attribute("accept", ".pdf")
    with page.expect_file_chooser() as chooser:
        demo.get_by_role("button", name="Choose a file").click()
    assert not chooser.value.is_multiple()
    chooser.value.set_files({
        "name": "resume.pdf",
        "mimeType": "application/pdf",
        "buffer": b"%PDF-1.4",
    })
    item = demo.get_by_role("listitem")
    expect(item.locator("p")).to_have_text(["resume.pdf", "application/pdf"])
    item.get_by_role("button").click()
    expect(item).to_have_count(0)
```

## Sizes, Colors and Radius

`size` (`"1"` to `"3"`) sets the text, the drop zone and the rows, `color_scheme` the accent of the drop zone while files it accepts are over it and of the trigger, and `radius` the corners. The one-call form takes `label` and `trigger_label` for what the drop zone and its trigger say.

```python demo
rx.ui.flex(
    rx.ui.file_input(size="1", label="Small", trigger_label="Browse"),
    rx.ui.file_input(size="3", color_scheme="green", radius="large", label="Large"),
    direction="column",
    spacing="3",
    style={"width": "100%"},
)
```

```python test
def test_ui_file_input_sizes(demo):
    zones = demo.locator('[data-slot="file-input-dropzone"]')
    expect(zones.locator("span")).to_have_text(["Small", "Large"])
    expect(demo.get_by_role("button")).to_have_text(["Browse", "Browse files"])
    small, large = (zone.bounding_box()["height"] for zone in zones.all())
    assert small < large
```

## Rules and Forms

`accept` takes MIME types, wildcards and extensions, in a comma-separated string or a list. `max_files`, `max_size` and `min_size` (in bytes) limit what is accepted, `multiple` holds more than one file, `directory` picks a whole folder, and `capture` opens the camera on phones (`"user"`, `"environment"` or `True`). With a `name`, a form submits the files; `required` blocks the form while there are none, `form` joins a form elsewhere on the page, and `disabled` turns everything off.

## Styling

Each part keeps UI SDK's `data-slot`, such as `file-input-dropzone`, and its state attributes: `data-dragging`, `data-drag-accept` and `data-drag-reject` on the drop zone, `data-disabled` and `data-required` on every part.

## What Is Not Exposed

UI SDK's `controller`, `validate` and `announcement` take JavaScript objects or functions, which Python does not write: the input announces its own messages, and a check of your own runs in `on_value_change` and `on_reject`.
