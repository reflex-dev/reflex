"""The feedback recorder in the browser, for writing a UI for it in Python.

The recorder has no look of its own. Its state is a set of Vars, such as
``recorder.status``, and what it can do a set of event triggers' values, such as
``on_click=recorder.start``. Both work in the UI given to the ``FeedbackPlugin``
and in any page of an app that enables the plugin::

    rx.button("Report a problem", on_click=recorder.start)

An action the recorder's status does not allow does nothing. The actions run in
the browser, as it only lets a click start a recording, so an event handler
cannot return them.

``comment_box`` and ``drawing_surface`` place what they hold over the page. They
only work in the plugin's UI.
"""

from __future__ import annotations

import dataclasses
import functools
from typing import TYPE_CHECKING, Any, Literal

from reflex_base.components.component import Component, field
from reflex_base.config import Config, _config_load, get_config
from reflex_base.event import EventChain
from reflex_base.utils.exceptions import ConfigError
from reflex_base.vars.base import Var, VarData

if TYPE_CHECKING:
    from reflex_base.vars.number import BooleanVar, NumberVar
    from reflex_base.vars.object import ObjectVar
    from reflex_base.vars.sequence import ArrayVar, StringVar

# The browser module, as the app's modules import it.
_LIBRARY = "$/utils/feedback"

Status = Literal[
    # This browser cannot record a tab, or the page is still loading.
    "unavailable",
    # Nothing is being recorded.
    "idle",
    # The browser is asking the user which tab to record.
    "starting",
    "recording",
    # The page reloaded, which ended the capture. It may be continued.
    "paused",
    # The browser is asking the user which tab to continue recording.
    "resuming",
    # Recording stopped before submission. The user can send or discard it.
    "unsent",
    # The last frames and the end of the video are being saved.
    "finishing",
    "uploading",
    # The upload failed, or the app refused it: see ``refusal``. The recording
    # is kept until it is sent or discarded.
    "failed",
    # The recording stopped with nothing recorded.
    "empty",
    # The backend has the recording. The recorder is idle again after a moment.
    "sent",
]
Problem = Literal[
    "",
    # The browser cannot record the tab's sound. Starting again leaves it out.
    "no_sound",
    # The browser found nothing it may record, as without the system's permission.
    "no_source",
    # Any other failure: see ``error``.
    "failed",
]
Refusal = Literal[
    # The app is not taking feedback for now, as its owner turned it off.
    "not_accepting",
    # The app takes feedback only from its signed-in users.
    "sign_in_required",
    # The recording is larger than the app takes.
    "too_large",
    # The app refused it for another reason.
    "refused",
]
Microphone = Literal[
    # The plugin's ``microphone`` option is False.
    "disabled",
    # Not shared, or not yet: see ``microphone_problem``.
    "off",
    "muted",
    "on",
]
MicrophoneProblem = Literal[
    "",
    # The user or the system refused it.
    "blocked",
    # There is none.
    "unavailable",
    # It was on, until the device went away or the user revoked the permission.
    "ended",
]


@dataclasses.dataclass(frozen=True, kw_only=True)
class DraftComment:
    """A comment of the recording in progress."""

    # Unique in the recording, and counting from 1.
    id: int
    # The note.
    text: str


def _state(name: str, type_: Any, js_field: str | None = None) -> Any:
    """Get a Var for a field of the recorder's state.

    Args:
        name: The Var's name in this module.
        type_: The field's type.
        js_field: The field's name in the browser module's ``FeedbackState``, when
            it is not the Var's.

    Returns:
        The Var, which keeps the component that reads it up to date.
    """
    js_name = f"feedback_{name}"
    return Var(
        _js_expr=js_name,
        _var_type=type_,
        _var_data=VarData(
            imports={_LIBRARY: "useFeedback"},
            hooks={f'const {js_name} = useFeedback("{js_field or name}")': None},
        ),
    ).guess_type()


def _action(js_expr: str, function: str, *args: Var) -> Var[EventChain]:
    """Get an event trigger's value that calls a function of the browser module.

    It is called by the trigger itself rather than through the app's event
    queue: the browser asks for a tab or a microphone only during a click.

    Args:
        js_expr: The javascript function the trigger calls.
        function: The browser module's function it uses.
        args: The Vars it uses.

    Returns:
        The trigger's value, to use on its own or in a list.
    """
    return Var(
        _js_expr=js_expr,
        _var_type=EventChain,
        _var_data=VarData.merge(
            VarData(imports={_LIBRARY: function}),
            *(arg._get_all_var_data() for arg in args),
        ),
    ).guess_type()


# What the recorder is doing: one of the values of ``Status``.
status: StringVar
# Why the tab could not be recorded when it was last asked for: one of the
# values of ``Problem``. Empty when it could, or after ``dismiss``.
problem: StringVar
# The browser's description of the problem, for the user to pass on.
error: StringVar
# Why the app refused the last upload: one of the values of ``Refusal``. Empty
# when it was not refused, which while ``status`` is ``"failed"`` means the
# backend or the network failed, and sending it again may work.
refusal: StringVar
# The seconds left until the recording stops and is sent on its own.
time_left: NumberVar[int]
# Whether the user is heard: one of the values of ``Microphone``.
microphone: StringVar
# Why the microphone is off: one of the values of ``MicrophoneProblem``.
microphone_problem: StringVar
# Whether the user is drawing a comment's box.
drawing: BooleanVar
# Whether the live capture is paused without ending tab sharing.
paused: BooleanVar
comments: ArrayVar[list[DraftComment]]
# Whether ``start`` can continue a paused recording: enough time is left.
can_resume: BooleanVar
# Whether a stopped or interrupted recording has anything to send.
can_send: BooleanVar
# Whether the browser lost some of a recording it kept across a reload.
incomplete: BooleanVar

# Record the tab, once the user allows it in the browser's prompt: a new
# recording while idle, or the next video of a paused one.
start: Var[EventChain]
# Stop recording and send it, or send one that a reload or a failure kept.
send: Var[EventChain]
# Throw the recording away, unless it is being sent.
discard: Var[EventChain]
# Download the videos after the upload failed.
save_videos: Var[EventChain]
# Clear ``problem`` and ``error``.
dismiss: Var[EventChain]
# Mute or unmute the microphone, or ask for it when it is off.
toggle_microphone: Var[EventChain]
# Let the user draw a comment's box on the ``drawing_surface``, or stop.
toggle_drawing: Var[EventChain]
# Pause or resume a live capture without stopping tab sharing.
toggle_pause: Var[EventChain]

# The Vars above, which ``__getattr__`` gives out.
_VARS: dict[str, Var] = {
    "status": _state("status", str),
    "problem": _state("problem", str),
    "error": _state("error", str),
    "refusal": _state("refusal", str),
    "time_left": _state("time_left", int, "timeLeft"),
    "microphone": _state("microphone", str),
    "microphone_problem": _state("microphone_problem", str, "microphoneProblem"),
    "drawing": _state("drawing", bool),
    "paused": _state("paused", bool),
    "comments": _state("comments", list[DraftComment]),
    "can_resume": _state("can_resume", bool, "canResume"),
    "can_send": _state("can_send", bool, "canSend"),
    "incomplete": _state("incomplete", bool),
    "start": _action("startFeedback", "startFeedback"),
    "send": _action("sendFeedback", "sendFeedback"),
    "discard": _action("discardFeedback", "discardFeedback"),
    "save_videos": _action("saveFeedbackVideos", "saveFeedbackVideos"),
    "dismiss": _action("dismissFeedback", "dismissFeedback"),
    "toggle_microphone": _action(
        "toggleFeedbackMicrophone", "toggleFeedbackMicrophone"
    ),
    "toggle_drawing": _action("toggleFeedbackDrawing", "toggleFeedbackDrawing"),
    "toggle_pause": _action("toggleFeedbackPause", "toggleFeedbackPause"),
}


def _check_plugin(name: str, config: Config) -> None:
    """Check that ``config`` enables the feedback plugin.

    Args:
        name: What the app uses of this module.
        config: The app config to check.

    Raises:
        ConfigError: When the ``FeedbackPlugin`` is not enabled.
    """
    # Inline: the plugin imports this module.
    from .plugin import FeedbackPlugin

    if not any(isinstance(plugin, FeedbackPlugin) for plugin in config.plugins):
        msg = (
            f"reflex_feedback.recorder.{name} needs the FeedbackPlugin, which is "
            "not enabled. Add reflex_feedback.FeedbackPlugin() to the plugins in "
            f"rxconfig.py, or remove the use of {name}."
        )
        raise ConfigError(msg)


def _require_plugin(name: str) -> None:
    """Check that the app has the browser module, which the plugin writes.

    While ``rxconfig.py`` is loading, as when it imports the UI it gives the
    plugin, there is no config to check yet, so the check is deferred until
    the config has finished loading.

    Args:
        name: What the app uses of this module.
    """
    if (load := _config_load.get()) is not None:
        load.add_validator(functools.partial(_check_plugin, name))
        return
    _check_plugin(name, get_config())


def __getattr__(name: str) -> Var:
    """Get one of the recorder's Vars, when the app can use it.

    Without the plugin, the frontend would fail to build, as the module the Vars
    import is missing. Checked here, the error names the page instead.

    Args:
        name: The Var's name.

    Returns:
        The Var.

    Raises:
        AttributeError: When there is no such Var.
    """
    var = _VARS.get(name)
    if var is None:
        msg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)
    _require_plugin(name)
    return var


def edit(comment: ObjectVar[DraftComment]) -> Var[EventChain]:
    """Get the ``on_change`` of the text field a comment's note is written in.

    Give the field ``default_value=comment.text``, which brings the note back
    when the page reloads, rather than ``value``.

    Args:
        comment: The comment, from ``comments``.

    Returns:
        The event trigger's value.
    """
    _require_plugin("edit")
    return _action(
        f"((event) => editFeedbackComment({comment.id!s}, event.target.value))",
        "editFeedbackComment",
        comment,
    )


def remove(comment: ObjectVar[DraftComment]) -> Var[EventChain]:
    """Get the event trigger's value that removes a comment.

    Args:
        comment: The comment, from ``comments``.

    Returns:
        The event trigger's value.
    """
    _require_plugin("remove")
    return _action(
        f"(() => removeFeedbackComment({comment.id!s}))",
        "removeFeedbackComment",
        comment,
    )


class _FeedbackRoot(Component):
    """Holds the feedback UI, above everything on the page."""

    library = _LIBRARY
    tag = "FeedbackRoot"


class _CommentBox(Component):
    """A comment's box, which stays over the part of the page it was drawn on."""

    library = _LIBRARY
    tag = "FeedbackCommentBox"

    comment_id: NumberVar[int] = field(doc="The id of the comment.")

    note_height: NumberVar[int] = field(
        doc="The room the note needs below the box, in pixels: with less, the box's data-placement is above. 120 by default."
    )

    def add_style(self) -> dict[str, Any]:
        """Let what the box holds take the clicks that the box lets through.

        Returns:
            The default style of the box.
        """
        return {"& > *": {"pointer_events": "auto"}}


class _DrawingSurface(Component):
    """Covers the page while the user draws a comment's box over it."""

    library = _LIBRARY
    tag = "FeedbackDrawingSurface"

    persistent: BooleanVar = field(doc="Keep drawing enabled after each selection.")


def comment_box(
    comment: ObjectVar[DraftComment], *children: Any, **props: Any
) -> Component:
    """Create a comment's box, at the size the user drew it.

    It stays over the part of the page it was drawn on as the page scrolls and
    changes, and is hidden while that is not shown. It holds the note: position
    that from the box's edges, below the box, or above it while the box's
    ``data-placement`` attribute is ``"above"``.

    A new comment's first text field takes the focus. Once the focus leaves the
    box, the comment is done, and a frame of the tab is taken for it.

    Args:
        comment: The comment, from ``comments``.
        *children: What the box holds.
        **props: The props of the box, such as ``note_height``.

    Returns:
        The box.
    """
    _require_plugin("comment_box")
    return _CommentBox.create(
        *children, **{"key": comment.id, "comment_id": comment.id, **props}
    )


def drawing_surface(*children: Any, **props: Any) -> Component:
    """Create the surface that covers the page while ``drawing``, to draw a box on.

    Letting go adds the comment to ``comments``. Pass ``persistent=True`` to keep
    drawing until the user presses Escape or toggles drawing off.

    Args:
        *children: What fills the box as it is drawn.
        **props: The props of the surface.

    Returns:
        The surface.
    """
    _require_plugin("drawing_surface")
    return _DrawingSurface.create(*children, **props)
