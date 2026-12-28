Add the form inputs of UI SDK to `rx.ui`, each with its parts (`rx.ui.<name>.root` and one member per part) and a one-call form: `label`, `number_input`, `password_input`, `otp_input`, `file_input` (whose `upload_id` hands its files to `rx.upload_files`), `token_input`, `rating`, `toggle`, `toggle_group`, `meter` and `color_picker`, with `rx.ui.color` to format, convert, mix and compare colors in the browser. `rx.ui.button` and `rx.ui.text_area` render UI SDK's button and textarea, and keep their props.

```python
rx.ui.number_input(default_value=1, min=0, aria_label="Quantity")
rx.ui.rating(value=State.score, on_value_change=State.set_score)
rx.ui.color_picker(default_value="#0ea5e9", presets=["#ef4444", "#22c55e"])
```
