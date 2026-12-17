In an app Reflex Build deploys or previews (`REFLEX_APP_ID` and `REFLEX_ACCESS_TOKEN` are set), `FeedbackPlugin` with no `on_feedback_received` or `REFLEX_FEEDBACK_HANDLER` now sends feedback to the app's owner on Reflex Build, so enabling the plugin is all such an app needs:

```bash
REFLEX_EXTRA_PLUGINS=reflex_feedback.FeedbackPlugin
```
