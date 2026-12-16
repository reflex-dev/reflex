"""The default feedback controls, independent of the application's theme."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from reflex_base.components.component import Component
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import Var, VarData

import reflex as rx

from . import recorder, ui

if TYPE_CHECKING:
    from reflex_base.vars.object import ObjectVar


class _FeedbackControls(Component):
    """Owns the toolbar's browser gestures for the lifetime of the UI."""

    library = "$/utils/feedback_controls"
    tag = "FeedbackControls"


class _Icon(Component):
    """A single icon imported from the free Hugeicons set."""

    library = "@hugeicons/react@1.1.10"
    tag = "HugeiconsIcon"
    icon: Var[str]
    size: Var[int]
    stroke_width: Var[float]


def _icon(name: str, size: int = 16, **props: Any) -> Component:
    """Import only the icon used by this control.

    Args:
        name: Icon export name.
        size: Icon size in pixels.
        **props: SVG properties.

    Returns:
        The icon.
    """
    data = VarData(
        imports={
            "@hugeicons/core-free-icons@4.3.5": ImportVar(
                tag=name, is_default=True, package_path=f"/{name}"
            )
        }
    )
    return _Icon.create(
        icon=Var(name, _var_data=data),
        size=size,
        stroke_width=2,
        aria_hidden=True,
        **props,
    )


COLORS = {
    "Indigo": "#6155f5",
    "Blue": "#0088ff",
    "Cyan": "#00c3d0",
    "Green": "#34c759",
    "Yellow": "#ffcc00",
    "Orange": "#ff8d28",
    "Red": "#ff383c",
}


def pause_button() -> rx.Component:
    """Render recording controls.

    Returns:
        The pause button and microphone activity indicator.
    """
    return rx.el.div(
        rx.el.span(
            *(rx.el.i() for _ in range(5)), class_name="rxfb-meter", aria_hidden=True
        ),
        rx.el.button(
            _icon("PauseIcon", size=16),
            _icon("PlayIcon", size=16),
            type="button",
            aria_label=rx.cond(recorder.paused, "Resume recording", "Pause recording"),
            class_name="tool-pause",
            on_click=recorder.toggle_pause,
        ),
        class_name="rxfb-transport",
    )


def action(
    icon: str, label: str, name: str, *, tip: rx.Var[str] | None = None, **props: Any
) -> rx.Component:
    """Create an icon button for the launcher.

    Args:
        icon: Hugeicons export name.
        label: Accessible name and hover label.
        name: Action identifier.
        tip: Optional state-dependent tooltip.
        **props: Additional button properties.

    Returns:
        The labelled button.
    """
    return rx.el.button(
        _icon(icon, size=17),
        type="button",
        aria_label=label,
        class_name=f"tool-{name}",
        custom_attrs={"data-tool": name, "data-tip": label if tip is None else tip},
        **props,
    )


def _color_button() -> rx.Component:
    """Create the swatch that opens the annotation palette.

    Returns:
        The palette button.
    """
    return rx.el.button(
        rx.el.span(),
        aria_label="Annotation color",
        type="button",
        custom_attrs={
            "data-tool": "palette",
            "data-tip": "Annotation color",
        },
        class_name="tool-palette",
        aria_expanded=False,
    )


def palette() -> rx.Component:
    """Create the seven annotation color choices.

    Returns:
        The color popover.
    """
    return rx.el.div(
        rx.el.div(
            rx.el.strong("Annotation color"),
            rx.cond(
                recorder.comments.length() > 0,
                rx.el.button(
                    "Clear all",
                    type="button",
                    class_name="tool-clear",
                    custom_attrs={"data-tool": "clear"},
                    on_click=recorder.clear_comments,
                ),
            ),
            class_name="palette-header",
        ),
        rx.el.div(
            *(
                rx.el.button(
                    rx.el.span(_icon("Tick02Icon", size=13), background=color),
                    type="button",
                    aria_label=name,
                    custom_attrs={"data-color": color},
                )
                for name, color in COLORS.items()
            ),
            class_name="swatches",
        ),
        role="group",
        aria_label="Annotation color",
        class_name="rxfb-palette",
        hidden=True,
    )


def _show_progress() -> rx.Var[bool]:
    """Check whether the pill should display the upload status.

    Returns:
        The visibility condition.
    """
    status = recorder.status
    return (status == "finishing") | (status == "uploading") | (status == "sent")


def _progress() -> rx.Component:
    """Show upload progress and confirmation in the launcher.

    Returns:
        A live status region.
    """
    return rx.el.span(
        rx.cond(
            _show_progress(),
            rx.cond(
                recorder.status == "sent",
                rx.el.span(
                    _icon("CheckmarkCircle02Icon", size=18),
                    "Thanks, feedback sent!",
                    class_name="tool-confirmation",
                ),
                rx.fragment(
                    _icon(
                        "LoaderCircleIcon",
                        size=17,
                        class_name="rxfb-loading",
                    ),
                    "Sending…",
                ),
            ),
        ),
        class_name="tool-progress",
        role="status",
        aria_atomic=True,
    )


def recovery() -> rx.Component:
    """Keep the package recovery actions available after an interrupted capture.

    Returns:
        The recovery controls.
    """
    return rx.cond(
        recorder.status == "failed",
        rx.el.div(
            _icon("AlertCircleIcon", size=17),
            rx.el.span("Upload failed. Your recording is saved here.", role="alert"),
            rx.el.button("Download", type="button", on_click=recorder.save_videos),
            rx.el.button("Discard", type="button", on_click=recorder.discard),
            rx.el.button("Retry", type="button", on_click=recorder.send),
            class_name="rxfb-recovery",
        ),
        rx.cond(~_show_progress(), ui.toolbar()),
    )


def panel() -> rx.Component:
    """Render a stable shell so reversing a transition never remounts the toggle.

    Returns:
        The toolbar.
    """
    recording = recorder.status == "recording"
    empty = recorder.comments.length() == 0
    return rx.el.div(
        rx.el.div(
            rx.el.div(
                _icon("DragDropVerticalIcon", size=16),
                class_name="tool-grip",
                aria_hidden=True,
            ),
            rx.cond(
                recording,
                rx.fragment(
                    rx.el.button(
                        ui.clock(),
                        type="button",
                        aria_label="Minimize recording toolbar",
                        aria_description="Sends automatically when time runs out",
                        class_name="tool-clock",
                        custom_attrs={"data-tool": "minimize"},
                    ),
                    ui._microphone_button(
                        _icon("Mic01Icon"), _icon("MicOff01Icon"), {"title": None}
                    ),
                    pause_button(),
                ),
                rx.match(
                    recorder.status,
                    (
                        "unavailable",
                        rx.el.span(
                            "Tab sharing requires a supported desktop browser.",
                            role="status",
                            class_name="tool-unavailable",
                        ),
                    ),
                    (
                        "starting",
                        rx.el.span(
                            "Choose this tab to share",
                            role="status",
                            class_name="tool-starting",
                        ),
                    ),
                    rx.fragment(),
                ),
            ),
            rx.cond(
                recording,
                rx.fragment(
                    action(
                        "CursorRectangleSelection01Icon",
                        "Add comment",
                        "annotate",
                        tip=rx.cond(
                            recorder.drawing, "Cancel selection", "Add comment"
                        ),
                        disabled=recorder.paused,
                        on_click=recorder.toggle_drawing,
                        aria_pressed=recorder.drawing,
                    ),
                    _color_button(),
                    action(
                        "ArrowUp02Icon",
                        "Stop & send",
                        "submit",
                        on_click=recorder.send,
                    ),
                ),
            ),
            rx.el.span(class_name="tool-separator"),
            role="toolbar",
            aria_label=rx.cond(recording, "Feedback recording", "Record feedback"),
            class_name="tool-row",
        ),
        rx.el.button(
            rx.el.span(
                _icon("Video01Icon", size=17, class_name="launch-icon"),
                _icon("Cancel01Icon", size=19, class_name="close-icon"),
                class_name="toggle-glyph",
                aria_hidden=True,
            ),
            rx.el.span("Feedback", class_name="toggle-label"),
            rx.cond(
                ~empty,
                rx.el.span(recorder.comments.length(), class_name="toggle-count"),
            ),
            type="button",
            aria_label="Feedback",
            aria_expanded=False,
            class_name="tool-toggle",
            on_click=recorder.start,
        ),
        rx.cond(
            recorder.drawing,
            rx.el.div(
                "Drag to mark an area",
                rx.el.kbd("Esc", aria_label="Escape to cancel"),
                role="status",
                class_name="tool-draw-hint",
            ),
        ),
        rx.el.div(
            rx.el.strong("Discard recording?"),
            rx.el.button(
                "Discard",
                type="button",
                class_name="discard-confirm",
                on_click=recorder.discard,
            ),
            rx.el.button("Keep", type="button", class_name="discard-keep"),
            role="alertdialog",
            aria_label="Discard recording?",
            class_name="tool-discard",
            hidden=True,
        ),
        _progress(),
        palette(),
        rx.el.span(
            role="tooltip", class_name="tool-tip", id="rxfb-tooltip", hidden=True
        ),
        rx.el.div(
            rx.el.span(),
            rx.el.button(
                "Undo",
                type="button",
                hidden=True,
                on_click=recorder.undo_clear,
            ),
            role="status",
            class_name="tool-notice",
            hidden=True,
        ),
        class_name="rxfb-tools",
        custom_attrs={
            "data-status": recorder.status,
            "data-paused": recorder.paused,
            "data-progress": _show_progress(),
            "data-problem": recorder.problem,
            "data-drawing": recorder.drawing,
            "data-count": recorder.comments.length(),
        },
    )


def outline() -> rx.Component:
    """Draw the review selector at the size of its parent.

    Returns:
        The selection outline.
    """
    return rx.el.svg(
        rx.el.svg.rect(
            x="0",
            y="0",
            width="100%",
            height="100%",
            rx="6",
            stroke_width="1.25",
        ),
        aria_hidden=True,
        class_name="rxfb-outline",
    )


def pin(draft: ObjectVar[recorder.DraftComment]) -> rx.Component:
    """Anchor a numbered marker and its editor to the user's selection.

    Args:
        draft: A comment in the current recording.

    Returns:
        The interactive pin.
    """
    return recorder.comment_box(
        draft,
        outline(),
        rx.el.button(
            rx.el.span(draft.id, class_name="rxfb-number"),
            _icon("Add01Icon", class_name="rxfb-plus"),
            _icon("Tick02Icon", size=14, class_name="rxfb-check"),
            _icon("Edit03Icon", size=13, class_name="rxfb-pencil"),
            type="button",
            aria_label=f"Edit comment {draft.id}",
            aria_expanded=False,
            class_name="rxfb-pin",
        ),
        rx.el.div(draft.text, class_name="rxfb-preview"),
        rx.el.div(
            ui.note_input(
                draft,
                placeholder="What should change here?",
                tab_index=-1,
            ),
            rx.el.div(
                rx.el.button(
                    _icon("Delete02Icon"),
                    type="button",
                    aria_label=f"Remove comment {draft.id}",
                    on_click=recorder.remove(draft),
                    class_name="rxfb-remove",
                ),
                rx.el.button(
                    "Cancel",
                    type="button",
                    class_name="rxfb-cancel",
                ),
                rx.el.button(
                    "Save",
                    type="button",
                    class_name="rxfb-save",
                    disabled=draft.text.strip() == "",
                ),
                class_name="rxfb-actions",
            ),
            class_name="rxfb-editor",
        ),
        custom_attrs={"data-note-id": draft.id},
        class_name="rxfb-comment",
        note_height=230,
    )


def controls() -> rx.Component:
    """Create the drawing surface and recorder.

    Returns:
        The feedback overlay.
    """
    return _FeedbackControls.create(
        rx.el.div(
            ui.comments(pin),
            recorder.drawing_surface(
                outline(), class_name="rxfb-draw", persistent=True
            ),
            rx.cond(recorder.status != "recording", recovery()),
            class_name="rxfb-review",
        ),
        panel(),
    )
