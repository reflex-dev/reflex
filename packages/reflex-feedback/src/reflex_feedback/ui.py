"""The feedback UI an app gets by default, and its parts, for apps to build their own.

``feedback_ui`` is what ``FeedbackPlugin`` shows unless its ``ui`` is set. A part
that is one element takes its props, which override the default ones, and
``comments`` takes what renders each comment. So an app can keep some parts,
restyle others and replace the rest::

    def my_feedback_ui() -> rx.Component:
        return rx.fragment(
            ui.comments(),
            ui.drawing_surface(),
            ui.toolbar(top="16px", bottom="auto"),
            ui.launcher("Report a problem", background="crimson"),
        )

The default pill keeps its position across pages. The individual helpers also
remain available to apps that supply their own layout.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import reflex as rx

from . import recorder

if TYPE_CHECKING:
    from reflex_base.vars.object import ObjectVar

# The clock turns red when this little time is left.
_WARN_REMAINING_SECONDS = 60

_FONT = {"font": "13px/1.4 system-ui, sans-serif", "box_sizing": "border-box"}
_PANEL = {
    **_FONT,
    "position": "fixed",
    "display": "flex",
    "align_items": "center",
    "background": "#0f172a",
    "color": "#f8fafc",
    "box_shadow": "0 8px 30px rgba(15, 23, 42, 0.35)",
}
_BUTTON = {
    "border": "0",
    "border_radius": "999px",
    "padding": "6px 12px",
    "cursor": "pointer",
    "font": "inherit",
    "color": "#f8fafc",
    "background": "#334155",
    "&:hover": {"background": "#475569"},
}
_DANGER = {"background": "#dc2626", "&:hover": {"background": "#b91c1c"}}
_BOX = {
    "box_sizing": "border-box",
    "border": "2px solid #f97316",
    "border_radius": "4px",
    "background": "rgba(249, 115, 22, 0.08)",
}


def _with_defaults(props: dict[str, Any], /, **defaults: Any) -> dict[str, Any]:
    """Add a part's default props to the ones it was given.

    Args:
        props: The props the part was given.
        defaults: The default props, whose style the given style adds to.

    Returns:
        The props to create the part with.
    """
    given = props.get("style") or {}
    styles = given if isinstance(given, (list, tuple)) else [given]
    return {**defaults, **props, "style": [defaults.get("style", {}), *styles]}


def button(*children: Any, danger: bool = False, **props: Any) -> rx.Component:
    """Create a button of the toolbar.

    Args:
        *children: The button's content.
        danger: Whether it stands out, as the one that ends the recording.
        **props: The props of the button.

    Returns:
        The button.
    """
    return rx.el.button(
        *children,
        **_with_defaults(
            props, type="button", style={**_BUTTON, **(_DANGER if danger else {})}
        ),
    )


def launcher(*children: Any, **props: Any) -> rx.Component:
    """Create the button in the corner of the page that starts a recording.

    It is shown while nothing is being recorded, in browsers that can record.

    Args:
        *children: The button's content, an icon and "Feedback" by default.
        **props: The props of the button.

    Returns:
        The button.
    """
    return rx.cond(
        recorder.status == "idle",
        rx.el.button(
            *(children or (rx.icon("video", size=16), "Feedback")),
            **_with_defaults(
                props,
                type="button",
                title="Record this tab and comment on it",
                class_name="rxfb-launcher",
                on_click=recorder.start,
                style={
                    **_PANEL,
                    "right": "16px",
                    "bottom": "16px",
                    "gap": "6px",
                    "border": "0",
                    "border_radius": "999px",
                    "padding": "8px 14px",
                    "cursor": "pointer",
                    "&:hover": {"background": "#1e293b"},
                },
            ),
        ),
    )


def clock(**props: Any) -> rx.Component:
    """Create the clock that counts down to the end of the recording.

    Args:
        **props: The props of the clock.

    Returns:
        The clock.
    """
    seconds = recorder.time_left % 60
    return rx.el.span(
        f"{recorder.time_left // 60}:{rx.cond(seconds < 10, '0', '')}{seconds}",
        **_with_defaults(
            props,
            title="Time left",
            style={
                "font_variant_numeric": "tabular-nums",
                "color": rx.cond(
                    recorder.time_left <= _WARN_REMAINING_SECONDS, "#fca5a5", "inherit"
                ),
            },
        ),
    )


def microphone_button(**props: Any) -> rx.Component:
    """Create the button that shows whether the user is heard, and mutes them.

    It says why the microphone is off, and asks for it again when clicked. It is
    not shown when the plugin does not record the microphone.

    Args:
        **props: The props of the button.

    Returns:
        The button.
    """
    return _microphone_button(
        rx.icon("mic", size=16), rx.icon("mic-off", size=16), props
    )


def _microphone_button(
    on: rx.Component, off: rx.Component, props: dict[str, Any]
) -> rx.Component:
    """Share microphone states and labels across both layouts.

    Args:
        on: Icon when recording audio.
        off: Icon when muted.
        props: Overrides for the button.

    Returns:
        The microphone control.
    """
    heard = recorder.microphone == "on"
    label = rx.match(
        recorder.microphone,
        ("on", "Mute microphone"),
        ("muted", "Unmute microphone"),
        rx.match(
            recorder.microphone_problem,
            (
                "blocked",
                (
                    "Microphone blocked. Allow it in the browser (and on macOS, "
                    "System Settings → Privacy & Security → Microphone), then "
                    "click to retry."
                ),
            ),
            ("unavailable", "No microphone available. Click to retry."),
            ("ended", "The microphone stopped. Click to turn it on again."),
            "Turn on the microphone",
        ),
    )
    return rx.cond(
        recorder.microphone != "disabled",
        button(
            rx.cond(
                heard,
                on,
                rx.fragment(off, rx.el.span("Muted")),
            ),
            **_with_defaults(
                props,
                title=label,
                aria_label=label,
                aria_pressed=~heard,
                class_name="rxfb-mic",
                on_click=recorder.toggle_microphone,
                style={
                    "display": "flex",
                    "gap": "4px",
                    "align_items": "center",
                    '&[aria-pressed="true"]': {
                        "background": "#7f1d1d",
                        "color": "#fecaca",
                    },
                    '&[aria-pressed="true"]:hover': {"background": "#991b1b"},
                },
            ),
        ),
    )


def _failure(failed: str) -> rx.Var[str]:
    """Get what to tell the user once the upload failed, or the app refused it.

    Args:
        failed: What to tell them when it failed, and sending it again may work.

    Returns:
        The message for ``recorder.refusal``.
    """
    return rx.match(
        recorder.refusal,
        (
            "not_accepting",
            (
                "This app isn't accepting feedback right now. Your recording "
                "is saved here, so you can send it later."
            ),
        ),
        (
            "sign_in_required",
            "Sign in to send feedback. Your recording is saved here.",
        ),
        ("too_large", "This recording is too large to send. Download it to keep it."),
        ("refused", "This app refused the recording. Your recording is saved here."),
        failed,
    ).to(str)


def _send_again_label() -> rx.Var[str]:
    """Get the label of the button that sends a recording again after it failed.

    The button is left out for a recording too large to send.

    Returns:
        "Retry" when sending it again may work, else "Send".
    """
    return rx.cond(recorder.refusal == "", "Retry", "Send").to(str)


def message() -> rx.Var[str]:
    """Get what the toolbar tells the user while it does not show the clock.

    Returns:
        The message. Empty while there is nothing to tell.
    """
    lost = rx.cond(
        recorder.incomplete, " The browser could not keep all of it.", ""
    ).to(str)
    return rx.match(
        recorder.problem,
        (
            "no_sound",
            f"Recording the tab with its sound failed ({recorder.error}).",
        ),
        (
            "no_source",
            (
                "Your browser found nothing it may record. On macOS, allow it "
                "under System Settings → Privacy & Security → Screen & System "
                "Audio Recording, then restart the browser."
            ),
        ),
        (
            "failed",
            rx.cond(
                recorder.status == "paused",
                f"Recording could not continue: {recorder.error}",
                f"Recording could not start: {recorder.error}",
            ),
        ),
        rx.match(
            recorder.status,
            ("paused", f"Reloading the page paused the recording.{lost}"),
            ("resuming", "Pick this tab to continue…"),
            (
                "unsent",
                f"Recording stopped. Your feedback has not been sent.{lost}",
            ),
            ("finishing", "Finishing…"),
            ("uploading", "Uploading…"),
            ("failed", _failure("Upload failed.")),
            ("empty", "Nothing was recorded."),
            ("sent", "Thanks! Your feedback was sent."),
            "",
        ),
    )


def _controls() -> rx.Component:
    """Create the toolbar's buttons for what the recorder is doing.

    Returns:
        The buttons.
    """
    discard = button("Discard", danger=True, on_click=recorder.discard)
    return rx.match(
        recorder.status,
        (
            "recording",
            rx.fragment(
                microphone_button(),
                button(
                    "Add comment",
                    aria_pressed=recorder.drawing,
                    on_click=recorder.toggle_drawing,
                    style={'&[aria-pressed="true"]': {"background": "#f97316"}},
                ),
                button("Stop", danger=True, on_click=recorder.send),
            ),
        ),
        (
            "idle",
            rx.fragment(
                rx.cond(
                    recorder.problem == "no_sound",
                    button("Record without sound", on_click=recorder.start),
                ),
                button("Dismiss", on_click=recorder.dismiss),
            ),
        ),
        (
            "paused",
            "unsent",
            rx.fragment(
                rx.cond(
                    recorder.can_resume,
                    button(
                        rx.cond(
                            recorder.problem == "no_sound",
                            "Record without sound",
                            "Continue recording",
                        ),
                        on_click=recorder.start,
                    ),
                ),
                rx.cond(recorder.can_send, button("Send", on_click=recorder.send)),
                discard,
            ),
        ),
        (
            "failed",
            rx.fragment(
                rx.cond(
                    recorder.refusal != "too_large",
                    button(_send_again_label(), on_click=recorder.send),
                ),
                button("Save video", on_click=recorder.save_videos),
                discard,
            ),
        ),
        ("empty", button("Close", on_click=recorder.discard)),
        rx.fragment(),
    )


def toolbar(**props: Any) -> rx.Component:
    """Create the toolbar, at the bottom of the page.

    It is shown from when the recording starts until it is sent, and to say why
    one could not start.

    Args:
        **props: The props of the toolbar.

    Returns:
        The toolbar.
    """
    group = {"display": "flex", "gap": "6px", "align_items": "center"}
    return rx.cond(
        rx.match(
            recorder.status,
            ("unavailable", "idle", "starting", recorder.problem != ""),
            True,
        ),
        rx.el.div(
            rx.el.div(
                rx.cond(
                    recorder.status == "recording",
                    rx.fragment(
                        rx.el.span(
                            width="10px",
                            height="10px",
                            border_radius="50%",
                            background="#ef4444",
                        ),
                        clock(),
                    ),
                    message(),
                ),
                class_name="rxfb-status",
                padding="0 6px",
                style=group,
            ),
            rx.el.div(_controls(), style=group),
            **_with_defaults(
                props,
                role="toolbar",
                aria_label="Feedback recording",
                class_name="rxfb-toolbar",
                style={
                    **_PANEL,
                    "left": "50%",
                    "bottom": "16px",
                    "transform": "translateX(-50%)",
                    "gap": "8px",
                    "width": "max-content",
                    "max_width": "calc(100vw - 32px)",
                    "padding": "8px 10px",
                    "border_radius": "22px",
                },
            ),
        ),
    )


def note_input(draft: ObjectVar[recorder.DraftComment], **props: Any) -> rx.Component:
    """Create the text field a comment's note is written in.

    Args:
        draft: The comment, from ``recorder.comments``.
        **props: The props of the field.

    Returns:
        The text field.
    """
    return rx.el.textarea(
        **_with_defaults(
            props,
            default_value=draft.text,
            read_only=(recorder.status != "recording") | recorder.paused,
            placeholder="What should we know about this?",
            aria_label=f"Comment {draft.id}",
            on_change=recorder.edit(draft),
            style={
                "flex": "1",
                "min_height": "64px",
                "resize": "vertical",
                "padding": "6px",
                "border": "1px solid #cbd5e1",
                "border_radius": "6px",
                "box_sizing": "border-box",
                "font": "inherit",
                "color": "inherit",
                "background": "#fff",
            },
        )
    )


def comment(draft: ObjectVar[recorder.DraftComment], **props: Any) -> rx.Component:
    """Create a comment's box, with its number and its note.

    Args:
        draft: The comment, from ``recorder.comments``.
        **props: The props of the box.

    Returns:
        The box.
    """
    return recorder.comment_box(
        draft,
        rx.el.span(
            draft.id,
            class_name="rxfb-badge",
            style={
                "position": "absolute",
                "left": "-11px",
                "top": "-11px",
                "width": "22px",
                "height": "22px",
                "display": "flex",
                "align_items": "center",
                "justify_content": "center",
                "border_radius": "50%",
                "background": "#f97316",
                "color": "#fff",
                "font_weight": "600",
            },
        ),
        rx.el.div(
            note_input(draft),
            rx.el.button(
                "\N{MULTIPLICATION SIGN}",
                type="button",
                title="Remove comment",
                aria_label=f"Remove comment {draft.id}",
                on_click=recorder.remove(draft),
                style={
                    "border": "0",
                    "padding": "2px",
                    "background": "none",
                    "color": "#64748b",
                    "cursor": "pointer",
                    "font": "16px/1 system-ui, sans-serif",
                },
            ),
            class_name="rxfb-note",
            style={
                "position": "absolute",
                "left": "-2px",
                "top": "calc(100% + 6px)",
                '[data-placement="above"] > &': {
                    "top": "auto",
                    "bottom": "calc(100% + 6px)",
                },
                "width": "260px",
                "padding": "8px",
                "display": "flex",
                "gap": "6px",
                "align_items": "flex-start",
                "box_sizing": "border-box",
                "border_radius": "8px",
                "background": "#fff",
                "color": "#0f172a",
                "box_shadow": "0 6px 24px rgba(15, 23, 42, 0.25)",
            },
        ),
        **_with_defaults(props, class_name="rxfb-comment", style={**_FONT, **_BOX}),
    )


def comments(
    render: Callable[[Any], rx.Component] = comment,
) -> rx.Component:
    """Create the box of every comment of the recording.

    Args:
        render: Creates a comment's box, from ``recorder.comment_box``.

    Returns:
        The boxes.
    """
    return rx.foreach(recorder.comments, render)


def drawing_surface(**props: Any) -> rx.Component:
    """Create the surface that covers the page while the user draws a box.

    Args:
        **props: The props of the surface.

    Returns:
        The surface.
    """
    return recorder.drawing_surface(
        rx.el.div(style={**_BOX, "width": "100%", "height": "100%"}),
        **_with_defaults(
            props,
            style={"cursor": "crosshair", "background": "rgba(15, 23, 42, 0.08)"},
        ),
    )


def feedback_ui() -> rx.Component:
    """Create the default feedback UI. Later parts are shown over earlier ones.

    Returns:
        The UI.
    """
    from ._controls import controls

    return controls()
