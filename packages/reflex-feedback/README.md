# reflex-feedback

Feedback for Reflex apps. Every page gets a **Feedback** button that records
the current tab, with the user's microphone if they allow it, while the user
draws boxes over the page and writes a note for each. When they stop, the
recording goes to the app's backend, which dispatches it to a background event
handler in the state of the tab that sent it.

```bash
pip install reflex-feedback
```

```python
# rxconfig.py
import reflex as rx
from reflex_feedback import FeedbackPlugin

config = rx.Config(
    app_name="my_app",
    plugins=[FeedbackPlugin(on_feedback_received="my_app.state.FeedbackState.receive")],
)
```

```python
# my_app/state.py
from collections.abc import Sequence

import reflex as rx
from reflex_feedback import FeedbackArtifact, FeedbackMetadata


class FeedbackState(rx.State):
    @rx.event(background=True)
    async def receive(
        self,
        metadata: FeedbackMetadata,
        artifacts: Sequence[FeedbackArtifact],
    ): ...
```

See [FeedbackPlugin](https://reflex.dev/docs/api-reference/plugins/#feedbackplugin)
for the metadata, the artifacts and the options.
