## v0.1.3 (2026-12-17)

### Bug Fixes

- When Reflex Build refuses a recording because the app isn't collecting feedback or the sender must sign in, the browser now says so and keeps the recording to send later. Before, the backend answered 500 and the browser offered a retry that would fail again. Other refusals answer a 4xx with a short message instead of a retry. A custom UI can read why from the new `recorder.refusal` Var. ([#8348](https://github.com/reflex-dev/reflex/issues/8348))


## v0.1.2 (2026-12-17)

### Bug Fixes

- `FeedbackPlugin` now imports its feedback handler when the app compiles, not only when the backend starts. A deployed app with the plugin no longer shows "A new version of this app is available" on its first load, or reports its handler's state as unknown. That includes an app on Reflex Build that names no handler. ([#8346](https://github.com/reflex-dev/reflex/issues/8346))


## v0.1.1 (2026-12-16)

### Features

- In an app Reflex Build deploys or previews (`REFLEX_APP_ID` and `REFLEX_ACCESS_TOKEN` are set), `FeedbackPlugin` with no `on_feedback_received` or `REFLEX_FEEDBACK_HANDLER` now sends feedback to the app's owner on Reflex Build, so enabling the plugin is all such an app needs: ([#8324](https://github.com/reflex-dev/reflex/issues/8324))

  ```bash
  REFLEX_EXTRA_PLUGINS=reflex_feedback.FeedbackPlugin
  ```


## v0.1.0 (2026-12-16)

### Features

- First release. `reflex-feedback` adds a button to every page of a Reflex app that records the tab, lets the user pin comments to parts of the page, and passes the recording to a background event handler in the state of the tab that sent it. Its UI is made of Reflex components, which an app can restyle or replace with the plugin's `ui` option. See [FeedbackPlugin](https://reflex.dev/docs/api-reference/plugins/#feedbackplugin). ([#8215](https://github.com/reflex-dev/reflex/issues/8215))

  ```python
  import reflex as rx
  from reflex_feedback import FeedbackPlugin

  config = rx.Config(
      app_name="my_app",
      plugins=[FeedbackPlugin(on_feedback_received="my_app.state.FeedbackState.receive")],
  )
  ```
- Move and minimize the feedback toolbar, pause or discard a recording, and add, move or delete individual colored annotations. Apps that supply a custom feedback UI can keep using the existing components. ([#8320](https://github.com/reflex-dev/reflex/issues/8320))
