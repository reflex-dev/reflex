A button without a `type` that submits a form from inside `rx.dialog.close` or `rx.alert_dialog.action` is deprecated: it still submits, and logs a warning to the browser console in development mode. In 0.13 only a button with `type="submit"` will submit the form there. Set the type on each such button:

```python
rx.dialog.close(
    rx.button("Save", type="submit", on_click=State.saved)
)  # submits, then closes
rx.dialog.close(
    rx.button("Cancel", type="button", on_click=State.cancelled)
)  # only closes
```

A button that is the direct child of the close control and has no `on_click` already only closes the dialog.
