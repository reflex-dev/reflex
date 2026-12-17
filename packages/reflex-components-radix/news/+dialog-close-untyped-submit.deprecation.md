A button without a `type` that submits a form from inside `rx.dialog.close` or `rx.alert_dialog.action` is deprecated: it still submits, and logs a warning to the browser console in development mode. In 0.13 only a button with `type="submit"` will submit the form there. Set the type on each such button:

```python
rx.dialog.close(
    rx.button("Save", type="submit", on_click=State.saved)
)  # submits, then closes
rx.dialog.close(
    rx.button("Cancel", type="button", on_click=State.cancelled)
)  # only closes
```

An untyped button that is the direct child of the close control and has no `on_click` already only closes the dialog. A button with `type="submit"` now keeps the dialog open when the form fails validation, while an untyped button closes it without submitting, as in 0.12.0. The submission runs before click handlers on the close control's ancestors, so an ancestor's `rx.prevent_default` no longer cancels it.
