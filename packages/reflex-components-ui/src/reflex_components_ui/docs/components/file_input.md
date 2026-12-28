# rx.ui.file_input

Holds the files someone chooses, drops or pastes, and the rules they are checked by.

Human docs, with live demos: https://reflex.dev/docs/library/forms/file_input/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.file_input` | UI SDK's `FileInput` `[data-slot="file-input"]` |   |
| `rx.ui.file_input.root` | UI SDK's `FileInput` `[data-slot="file-input"]` |   |
| `rx.ui.file_input.trigger` | UI SDK's `FileInputTrigger` `[data-slot="file-input-trigger"]` |   |
| `rx.ui.file_input.dropzone` | UI SDK's `FileInputDropzone` `[data-slot="file-input-dropzone"]` |   |
| `rx.ui.file_input.list` | UI SDK's `FileInputList` `[data-slot="file-input-list"]` |   |
| `rx.ui.file_input.item` | UI SDK's `FileInputItem` `[data-slot="file-input-item"]` | `rx.ui.file_input.list` |
| `rx.ui.file_input.item_remove` | UI SDK's `FileInputItemRemove` `[data-slot="file-input-item-remove"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.file_input`, `rx.ui.file_input.root` | `list[dict[str, Any]]`, `ChangeDetails` | Fired when files are added or removed, with the files it holds: each a dict of `name`, `size`, `type` and `last_modified`. |
| `on_reject` | `rx.ui.file_input`, `rx.ui.file_input.root` | `list[dict[str, Any]]` | Fired when files fail the checks, with a dict for each: the `file`, described as `on_value_change` describes it, and its `reasons`. |

## API Reference

### rx.ui.file_input

A file input with a drop zone, a trigger in it and the list of its files.

- Renders: UI SDK's `FileInput` `[data-slot="file-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `FileInput` `[data-slot="file-input"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the text, the drop zone and the rows of files: "1" \| "2" \| "3". The trigger takes it too, unless it is given one. |
| `color_scheme` | `AccentColor` | The accent color of the drop zone while files it accepts are over it, and of the trigger. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the drop zone, the rows and the trigger: "none" \| "small" \| "medium" \| "large" \| "full". |
| `accept` | `Sequence[str] \| str` | The files to accept, as the `accept` attribute says them: MIME types ("image/png"), wildcards ("image/*") and extensions (".pdf"), in a comma-separated string or a list. Without it, any file. |
| `max_files` | `int` | The most files it holds at a time. The first that pass the other checks are accepted, and the rest rejected. |
| `max_size` | `int` | The largest size accepted, in bytes. |
| `min_size` | `int` | The smallest size accepted, in bytes. |
| `multiple` | `bool` | Whether it holds more than one file. New files join the ones it has, up to `max_files`; without it, a new file replaces the one it has. |
| `directory` | `bool` | Whether the picker chooses a whole folder, with every file inside it. Turns on `multiple`. |
| `capture` | `"environment" \| "user" \| bool` | Whether phones open the camera instead of the files: "user" for the front camera, "environment" for the back one, or True for the default one. |
| `name` | `str` | The name the files submit under with a form. Without one, nothing is submitted. |
| `form` | `str` | The id of the form it belongs to, when it is not inside that form. |
| `required` | `bool` | Whether a form will not submit until it holds a file, with the browser's own message. |
| `disabled` | `bool` | Whether it is disabled: the trigger cannot be used, drops and pastes are ignored, and nothing is submitted. |
| `upload_id` | `str` | The id of a Reflex upload to hand the files to, as `rx.upload` does: `rx.upload_files(upload_id=...)` then uploads them, and `rx.selected_files(...)` lists their names. |
| `label` | `str` | What the drop zone says. |
| `trigger_label` | `str` | What the trigger says. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `list[dict[str, Any]]`, `ChangeDetails` | Fired when files are added or removed, with the files it holds: each a dict of `name`, `size`, `type` and `last_modified`. |
| `on_reject` | `list[dict[str, Any]]` | Fired when files fail the checks, with a dict for each: the `file`, described as `on_value_change` describes it, and its `reasons`. |

Styling hooks:

- Selector: `[data-slot="file-input"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-required`: Present when a file is required.
- `data-dragging`: Present while files are dragged over one of its drop zones.

### rx.ui.file_input.root

Holds the files someone chooses, drops or pastes, and the rules they are checked by.

- Renders: UI SDK's `FileInput` `[data-slot="file-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `FileInput` `[data-slot="file-input"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the text, the drop zone and the rows of files: "1" \| "2" \| "3". The trigger takes it too, unless it is given one. |
| `color_scheme` | `AccentColor` | The accent color of the drop zone while files it accepts are over it, and of the trigger. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the drop zone, the rows and the trigger: "none" \| "small" \| "medium" \| "large" \| "full". |
| `accept` | `Sequence[str] \| str` | The files to accept, as the `accept` attribute says them: MIME types ("image/png"), wildcards ("image/*") and extensions (".pdf"), in a comma-separated string or a list. Without it, any file. |
| `max_files` | `int` | The most files it holds at a time. The first that pass the other checks are accepted, and the rest rejected. |
| `max_size` | `int` | The largest size accepted, in bytes. |
| `min_size` | `int` | The smallest size accepted, in bytes. |
| `multiple` | `bool` | Whether it holds more than one file. New files join the ones it has, up to `max_files`; without it, a new file replaces the one it has. |
| `directory` | `bool` | Whether the picker chooses a whole folder, with every file inside it. Turns on `multiple`. |
| `capture` | `"environment" \| "user" \| bool` | Whether phones open the camera instead of the files: "user" for the front camera, "environment" for the back one, or True for the default one. |
| `name` | `str` | The name the files submit under with a form. Without one, nothing is submitted. |
| `form` | `str` | The id of the form it belongs to, when it is not inside that form. |
| `required` | `bool` | Whether a form will not submit until it holds a file, with the browser's own message. |
| `disabled` | `bool` | Whether it is disabled: the trigger cannot be used, drops and pastes are ignored, and nothing is submitted. |
| `upload_id` | `str` | The id of a Reflex upload to hand the files to, as `rx.upload` does: `rx.upload_files(upload_id=...)` then uploads them, and `rx.selected_files(...)` lists their names. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `list[dict[str, Any]]`, `ChangeDetails` | Fired when files are added or removed, with the files it holds: each a dict of `name`, `size`, `type` and `last_modified`. |
| `on_reject` | `list[dict[str, Any]]` | Fired when files fail the checks, with a dict for each: the `file`, described as `on_value_change` describes it, and its `reasons`. |

Styling hooks:

- Selector: `[data-slot="file-input"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-required`: Present when a file is required.
- `data-dragging`: Present while files are dragged over one of its drop zones.

### rx.ui.file_input.trigger

The button that opens the system's file picker: a button of Radix Themes.

- Renders: UI SDK's `FileInputTrigger` `[data-slot="file-input-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `FileInputTrigger` `[data-slot="file-input-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | The size of the button: "1" - "4". Defaults to the size of its file input. |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | The variant of the button: "classic" \| "solid" \| "soft" \| "surface" \| "outline" \| "ghost". Defaults to "soft". |
| `color_scheme` | `AccentColor` | The accent color of the button. |
| `high_contrast` | `bool` | Whether the button has a higher contrast against its background. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the button: "none" \| "small" \| "medium" \| "large" \| "full". |

Styling hooks:

- Selector: `[data-slot="file-input-trigger"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-required`: Present when a file is required.
- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.

### rx.ui.file_input.dropzone

Takes the files dropped on it, or pasted while the focus is inside it.

- Renders: UI SDK's `FileInputDropzone` `[data-slot="file-input-dropzone"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `FileInputDropzone` `[data-slot="file-input-dropzone"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `target` | `"document" \| "element"` | Where it takes drops: "element", itself, or "document", anywhere on the page, so it can be an overlay of the whole page while files are over the window. |
| `paste_target` | `str` | Where else it takes pasted files from, beside itself while it has the focus: "document", or a CSS selector, such as the one of a text area. Pasted text is left alone. |

Styling hooks:

- Selector: `[data-slot="file-input-dropzone"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-dragging`: Present while files are dragged over the zone, or the window with `target="document"`.
- `data-drag-accept`: Present while dragged files look acceptable, from their types and count.
- `data-drag-reject`: Present while a dragged file has a type `accept` rules out, or there are too many.
- rx.ui's own styles select it by `[data-dragging]`, `[data-drag-accept]`, `[data-drag-reject]`, `[data-disabled]`, `:focus-within`.

### rx.ui.file_input.list

The files, as a list: its children render once for each file.

- Renders: UI SDK's `FileInputList` `[data-slot="file-input-list"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `FileInputList` `[data-slot="file-input-list"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="file-input-list"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-required`: Present when a file is required.

### rx.ui.file_input.item

One file of the list. Its children read the file through ``file_name``, ``file_size`` and ``file_type``.

- Renders: UI SDK's `FileInputItem` `[data-slot="file-input-item"]`.
- Goes inside: `rx.ui.file_input.list`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `FileInputItem` `[data-slot="file-input-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="file-input-item"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- rx.ui's own styles select it by `[data-disabled]`, `:focus-visible`.

### rx.ui.file_input.item_remove

Removes the file of its item: a ghost icon button of Radix Themes, named for the file.

- Renders: UI SDK's `FileInputItemRemove` `[data-slot="file-input-item-remove"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `FileInputItemRemove` `[data-slot="file-input-item-remove"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | The size of the button: "1" - "4". Defaults to "1". |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | The variant of the button: "classic" \| "solid" \| "soft" \| "surface" \| "outline" \| "ghost". Defaults to "ghost". |
| `color_scheme` | `AccentColor` | The accent color of the button. Defaults to gray. |
| `high_contrast` | `bool` | Whether the button has a higher contrast against its background. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the button: "none" \| "small" \| "medium" \| "large" \| "full". |

Styling hooks:

- Selector: `[data-slot="file-input-item-remove"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.
