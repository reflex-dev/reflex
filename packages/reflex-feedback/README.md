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

Drag **Feedback** to reposition it. Select **Add comment**
and drag to mark an area in blue and write a note. The drawing hint appears only
when the recording has no comments. After **Save** or **Cancel**, drag again to
mark another area. Press **Esc** or choose **Add comment** again to stop drawing.
Drag pins to move them. Hover over a pin to preview its note, then click to
expand the editor. Choose **Save** to keep an edit or the trash icon to delete
the note. **Cancel** or **Esc** restores the saved text immediately.
Outside drawing mode, press **Esc** to minimize the toolbar. Choose **×**
and confirm **Discard** to delete the recording and notes without sending
them. **Keep** returns to the previous recording or paused state. If tab
sharing ends while you decide, choose **Send** or **Discard**. The browser
keeps the recording locally until you choose. A muted microphone stays muted
when you continue after a reload.

Use **Pause recording** on the left to pause the video and timer while the
browser keeps sharing the tab. Click the microphone or its level meter to
mute. The blue arrow on the right submits the recording, notes and available
screenshots. With 30 seconds left, the toolbar warns you and shows a countdown,
even when minimized. At zero, recording stops and the browser sends your
feedback automatically.

The button, the toolbar and the notes are Reflex components. Pass the plugin
your own with `ui`, built from the parts in `reflex_feedback.ui` and the state
and actions in `reflex_feedback.recorder`:

```python
# my_app/feedback.py
import reflex as rx
from reflex_feedback import ui


def feedback_ui() -> rx.Component:
    return rx.fragment(
        ui.comments(),
        ui.drawing_surface(),
        ui.toolbar(top="16px", bottom="auto"),
        ui.launcher("Report a problem", background="crimson"),
    )
```

```python
FeedbackPlugin(
    on_feedback_received="my_app.state.FeedbackState.receive",
    ui="my_app.feedback.feedback_ui",
)
```

See [FeedbackPlugin](https://reflex.dev/docs/api-reference/plugins/#feedbackplugin)
for the metadata, the artifacts, the options and customizing the UI.
