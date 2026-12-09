Add `rx.plugins.FeedbackPlugin`, which adds a button to every page that records the tab, lets the user pin comments to parts of the page, and passes the recording to an `on_feedback_received` function on the app's backend. See [FeedbackPlugin](https://reflex.dev/docs/api-reference/plugins/#feedbackplugin).

```python
config = rx.Config(
    app_name="my_app",
    plugins=[
        rx.plugins.FeedbackPlugin(on_feedback_received="my_app.feedback.store_feedback")
    ],
)
```
