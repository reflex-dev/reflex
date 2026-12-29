# Feedback

An app that uses `FeedbackPlugin`, from the `reflex-feedback` add-on, to
collect feedback. The plugin adds a **Feedback** button to the corner of every
page. The button records the current tab, with the user's microphone if they
allow it.

Drag **Feedback** to move it. Choose **Add comment** and drag over an area to
write a note. After **Save** or **Cancel**, drag again to mark another area.
Press **Esc** or choose **Add comment** again to interact with the page.
Outside drawing mode, press **Esc** to minimize the toolbar. Choose **×**
and confirm **Discard** to delete the recording and notes without sending
them. **Keep** returns to
the previous recording or paused state.

**Pause recording** keeps tab sharing connected until you resume.
**Stop & send** submits the recording.
The recording continues across pages and sends automatically at the time
limit (10 minutes by default). The toolbar shows a countdown for the final
30 seconds.

Reloading the page ends the browser's recording of the tab, so the browser asks
before the page reloads. If the user reloads anyway, the recording is kept: the
reloaded page offers to continue it, which records another video for the same
submission, to send it as it is, or to discard it. The recording belongs to its
tab: a copy of the tab does not offer it while the original is open.

The toolbar's microphone button shows whether the user can be heard. When the
microphone is blocked or unavailable, the button shows a muted microphone,
explains why on hover, and requests access again when clicked. Once the
microphone is on, the button mutes and unmutes it. If the browser cannot
record the tab's sound, the toolbar offers to record without it. If the
browser cannot record at all, the toolbar says why.

When the user finishes adding or editing a comment, the plugin captures a frame
of the recording that shows the box and the note. The frame is sent with the
videos, so a timeline of the comments can be built without extracting frames
from the video. When a navigation, a reload or a pause follows too soon for
that, the note is painted on a picture of the page from when its box was drawn
or last moved.

```bash
uv run --directory examples/feedback --project ../.. reflex run
```

Open the app, press **Feedback** and pick this tab. Submissions appear on the
`/submissions` page. The count on the **Submissions** link goes up as soon as
the tab's feedback is stored.

`reflex-feedback` is not released yet, so the command runs the example with
this repository's checkout, where the workspace installs it.

## How the example uses the plugin

`rxconfig.py` enables the plugin and names the background event handler that
receives each submission:

```python
import reflex as rx
from reflex_feedback import FeedbackPlugin

config = rx.Config(
    app_name="feedback",
    plugins=[
        FeedbackPlugin(
            on_feedback_received="feedback.feedback.ReviewState.receive_feedback"
        ),
    ],
)
```

`ReviewState.receive_feedback` in `feedback/feedback.py` saves the metadata,
the videos and the frames in a folder under the upload directory
(`feedback/store.py`). It runs in the state of the tab that sent the feedback,
so it then adds the submission to that tab's list, which updates right away.

The plugin's documentation covers the metadata, the artifacts, the options and
how the backend checks the sender's session: see
[FeedbackPlugin](../../docs/api-reference/plugins.md#feedbackplugin).
