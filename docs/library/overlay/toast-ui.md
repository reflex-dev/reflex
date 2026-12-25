---
components:
  - rx.ui.toast.region
  - rx.ui.toast.item
  - rx.ui.toast.title
  - rx.ui.toast.description
  - rx.ui.toast.action
  - rx.ui.toast.close
---
```python exec
import reflex as rx
```

# Toast

`rx.ui.toast` shows short messages at an edge of the viewport. It renders the parts of a UI SDK toast, whose styles are compiled at build time: UI SDK keeps the queue, announces each toast to screen readers once, times it out, pauses the timers under the pointer, the focus or a hidden page, stacks the toasts and expands them on hover, dismisses one on a swipe or Escape, and moves the focus to the newest one on F6. [rx.ui](/rx-ui/overview/) covers installing the package.

Show a toast from any event handler with `rx.ui.toast("Saved")`. A page that shows a toast gives the app a region for its toasts, which wraps every page, so a toast shows wherever the browser is; `rx.ui.toast.region(...)` configures that region. An app whose toasts all come from backend handlers places `rx.ui.toast.region()` on a page, as [One Region for the App](#one-region-for-the-app) says.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.toast.region` (`root`) | a `section` in the top layer, around every page | Configures the app's region, which shows the toasts and renders its children for each one. It renders nothing where it is placed. |
| `rx.ui.toast.item` | an `li` | One toast. |
| `rx.ui.toast.title` | a `div` | The toast's title, unless it is given children. |
| `rx.ui.toast.description` | a `div` | The toast's description, unless it is given children. |
| `rx.ui.toast.action` | a `button`, or a link | The toast's action, like Undo, drawn as an `rx.ui.button`. |
| `rx.ui.toast.close` | a `button` | Closes the toast; a cross named Close when it is given no children. |

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.button(
        "Create event",
        on_click=rx.ui.toast("Event created", description="Friday at 10:00 AM"),
    ),
)
```

```python test
def test_ui_toast_shows_title_and_description(demo, page):
    demo.get_by_role("button", name="Create event").click()
    toast = page.locator('[data-slot="toast"]')
    expect(toast.locator('[data-slot="toast-title"]')).to_have_text("Event created")
    expect(toast.locator('[data-slot="toast-description"]')).to_have_text(
        "Friday at 10:00 AM"
    )
    toast.get_by_role("button", name="Close").click()
    expect(toast).to_have_count(0)
```

## Types

`rx.ui.toast.success`, `.info`, `.warning`, `.error` and `.loading` set the toast's type, which it shows with the icon and the accent of a callout of that type, and on `data-type`. An error is announced right away, the others wait for a pause; `priority` changes that.

```python demo
rx.ui.flex(
    rx.ui.button("Success", on_click=rx.ui.toast.success("Changes saved")),
    rx.ui.button("Info", on_click=rx.ui.toast.info("A new version is available")),
    rx.ui.button("Warning", on_click=rx.ui.toast.warning("Storage is almost full")),
    rx.ui.button("Error", on_click=rx.ui.toast.error("Couldn't save changes")),
    rx.ui.button("Loading", on_click=rx.ui.toast.loading("Uploading…", id="upload")),
    rx.ui.button(
        "Finish upload",
        on_click=rx.ui.toast.update(
            "upload", "Uploaded", type="success", duration=3000
        ),
    ),
    wrap="wrap",
    spacing="2",
)
```

```python test
def test_ui_toast_types(demo, page):
    toasts = page.locator('[data-slot="toast"]')
    for button, title, kind in [
        ("Success", "Changes saved", "success"),
        ("Info", "A new version is available", "info"),
        ("Warning", "Storage is almost full", "warning"),
        ("Error", "Couldn't save changes", "error"),
    ]:
        demo.get_by_role("button", name=button).click()
        toast = toasts.filter(has=page.get_by_text(title, exact=True))
        expect(toast).to_have_attribute("data-type", kind)
        expect(toast.locator('[data-slot="toast-title"]')).to_have_text(title)
```

```python test
def test_ui_toast_loading_updates_in_place(demo, page):
    demo.get_by_role("button", name="Loading").click()
    toasts = page.locator('[data-slot="toast"]')
    expect(toasts).to_have_count(1)
    expect(toasts.locator('[data-slot="toast-title"]')).to_have_text("Uploading…")
    expect(toasts).to_have_attribute("data-type", "loading")
    demo.get_by_role("button", name="Finish upload").click()
    expect(toasts).to_have_count(1)
    expect(toasts.locator('[data-slot="toast-title"]')).to_have_text("Uploaded")
    expect(toasts).to_have_attribute("data-type", "success")
```

## From the Backend, with an Action

A handler returns the event, like any other. An `action` runs its handler and dismisses the toast; a `cancel` button dismisses it; `on_dismiss` hears why it closed: `"timeout"`, `"close-press"`, `"swipe"`, `"escape-key"`, `"action"` or `"imperative"`.

```python demo exec
class UIToastState(rx.State):
    log: list[str] = []

    @rx.event
    def archive(self):
        return rx.ui.toast(
            "Message archived",
            action={"label": "Undo", "on_action": UIToastState.restore},
            cancel={"label": "Dismiss"},
            on_dismiss=UIToastState.closed,
        )

    @rx.event
    def restore(self):
        self.log.append("restored")

    @rx.event
    def closed(self, reason: str):
        self.log.append(f"closed ({reason})")


def ui_toast_actions():
    return rx.ui.flex(
        rx.ui.button("Archive", on_click=UIToastState.archive),
        rx.ui.text(UIToastState.log.join(", ")),
        direction="column",
        spacing="2",
    )
```

```python test
def test_ui_toast_action_and_cancel_from_backend(demo, page):
    log = demo.get_by_role("paragraph")
    demo.get_by_role("button", name="Archive").click()
    toast = page.locator('[data-slot="toast"]')
    expect(toast.locator('[data-slot="toast-title"]')).to_have_text("Message archived")
    toast.get_by_role("button", name="Undo").click()
    expect(toast).to_have_count(0)
    expect(log).to_have_text("restored, closed (action)")
    demo.get_by_role("button", name="Archive").click()
    toast.get_by_role("button", name="Dismiss").click()
    expect(toast).to_have_count(0)
    expect(log).to_have_text("restored, closed (action), closed (close-press)")
```

## One Region for the App

UI SDK keeps one queue of toasts, so an app has one region. `rx.ui.toast.region(...)` placed on a page, such as in a layout every page shares, gives that region its props and children for the whole app: it renders nothing where it is placed. Place it once, or the same everywhere: the app refuses to compile where it is placed with other props or children than elsewhere, on the same page (both branches of an `rx.cond`, say) or on another one. An app that shows a toast from a page and places no region gets one with the default props. Only a toast an event of a page shows asks for it: an app whose toasts all come from backend handlers places `rx.ui.toast.region()` on a page.

## Beside rx.toast

`rx.toast` shows its toasts with sonner, at the bottom right of the viewport by default, where Reflex's connection toaster also says the backend is unreachable; Reflex shows a backend error at the top center. The rx.ui region sits at the top end unless it is given a `side` or an `align`, apart from both. Next to `rx.toast`:

- There is no `rx.ui.toast.provider`: `rx.ui.toast.region(...)` configures the region, which the app gets on its own.
- `position="bottom-right"` is `side="bottom", align="end"`, where `align` follows the writing direction.
- The options are UI SDK's (`type`, `duration`, `priority`, `dismissible`, `action`, `cancel`, `data`, `on_dismiss`), not sonner's: a toast's look comes from the region's children, not from per-toast `style` or `class_name`.

## Position and Stacking

The region's `side` is `"top"` (the default) or `"bottom"` and its `align` `"start"`, `"center"` or `"end"` (the default), which follow the writing direction. `max_visible` toasts show at once, three by default; `expanded` keeps the stack open. `shortcut` is the key that moves the focus into the region, `"F6"` by default, and `None` turns it off.

```python
rx.ui.toast.region(side="top", align="center", max_visible=4, shortcut="alt+t")
```

## Your Own Toast

The region renders its children for each toast: the title and description show the toast's own text unless given children. A function child gets the toast's data, such as `toast.type`, or what the toast was shown with in `data`. UI SDK renders them inside a function, where no hook runs: an element there can handle an event of the toast, such as `on_click`, with the toast's data, but an `on_mount` handler that reads the toast is refused.

```python
rx.ui.toast.region(
    lambda toast: rx.ui.toast.item(
        rx.ui.avatar(fallback=toast.data.to(dict).initials.to(str), size="2"),
        rx.ui.flex(rx.ui.toast.title(), rx.ui.toast.description(), direction="column"),
        rx.ui.toast.action(variant="soft"),
        rx.ui.toast.close(),
    ),
)

rx.ui.toast(
    "Hollis Grant", description="Can you review the draft?", data={"initials": "HG"}
)
```

## Options

`rx.ui.toast(title, **options)` and its typed forms take:

| Option | Type | Does |
| --- | --- | --- |
| `description` | `str` | More detail, under the title. |
| `type` | `"default"`, `"success"`, `"error"`, `"info"`, `"warning"`, `"loading"` | What it is about. |
| `duration` | milliseconds | How long it shows, five seconds by default; `math.inf` keeps it until dismissed. |
| `id` | `str` | Updates a toast with this id that is still showing, instead of adding one. |
| `priority` | `"polite"`, `"assertive"` | How screen readers announce it. |
| `dismissible` | `bool` | Whether a swipe, Escape and the close button dismiss it. |
| `action` | `{"label", "on_action", "href", "dismiss"}` | A button that does something, or a link. |
| `cancel` | `{"label", "on_cancel"}` | A button that dismisses it. |
| `data` | anything | What a region's own rendering reads. |
| `on_dismiss` | event handler | Runs when it closes, with the reason. |

`rx.ui.toast.update(id, title, **options)` changes a toast that is still showing, and `rx.ui.toast.dismiss(id)` closes one, or every one without an id.

## Props and Events

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `side` | region | `"top"`, `"bottom"` | The edge it sits on. |
| `align` | region | `"start"`, `"center"`, `"end"` | Where along that edge. |
| `max_visible` | region | `int` | How many toasts show at once. |
| `expanded` | region | `bool` | Keep the stack expanded. |
| `shortcut` | region | `str` or `None` | The key that moves the focus into the region and back. |
| `pending_announcement` | region | `str` | What screen readers hear while a button's handler is pending. |
| `color_scheme` | item | an accent color | The accent of the toast. |
| `dismiss` | action | `bool` | Whether pressing it dismisses the toast. |
| `size`, `variant`, `color_scheme`, `high_contrast`, `radius` | action, close | as `rx.ui.button` | The look of the button. |

| Event | On | Receives |
| --- | --- | --- |
| `on_action` | action | nothing; runs instead of the toast's own action |
| `on_action` | close | nothing; runs before the toast closes |

## Styling

Each part keeps UI SDK's `data-slot` (`toast-region`, `toast`, `toast-title`, `toast-description`, `toast-action`, `toast-close`) and its state attributes: on the region `data-side`, `data-align` and `data-expanded`, on a toast `data-type`, `data-front`, `data-expanded`, `data-swiping`, `data-starting-style` and `data-ending-style`, and on a button `data-pending`. UI SDK measures the stack into `--toast-index`, `--toast-offset`, `--toast-height`, `--toast-front-height` and `--toast-stack-height`, which the default look lays the toasts out with.
