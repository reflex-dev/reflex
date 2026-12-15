## v0.0.1a1 (2026-12-14)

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
