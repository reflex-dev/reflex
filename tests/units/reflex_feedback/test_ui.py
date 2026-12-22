"""Tests for the default feedback UI and the parts apps build their own with."""

import pytest
from reflex_feedback import recorder, ui

import reflex as rx

STATUS = '(feedback_status?.valueOf?.() === "idle"?.valueOf?.())'


def _launcher(props: str, content: str) -> str:
    """Compile the launcher around its button.

    Args:
        props: The button's props.
        content: The button's content.

    Returns:
        The expected javascript.
    """
    return (
        f'jsx(Fragment,{{}},({STATUS}?(jsx(Fragment,{{}},jsx("button",{{{props}}},'
        f"{content}))):(jsx(Fragment,{{}},))))"
    )


_LAUNCHER_STYLE = (
    '["font"] : "13px/1.4 system-ui, sans-serif", ["boxSizing"] : "border-box", '
    '["position"] : "fixed", ["display"] : "flex", ["alignItems"] : "center", '
    '["background"] : "%s", ["color"] : "#f8fafc", '
    '["boxShadow"] : "0 8px 30px rgba(15, 23, 42, 0.35)", ["right"] : "%s", '
    '["bottom"] : "16px", ["gap"] : "6px", ["border"] : "0", '
    '["borderRadius"] : "999px", ["padding"] : "8px 14px", ["cursor"] : "pointer", '
    '["&:hover"] : ({ ["background"] : "#1e293b" })'
)


def test_launcher_defaults():
    """The launcher starts a recording, and is there while there is none."""
    assert str(ui.launcher()) == _launcher(
        'className:"rxfb-launcher",'
        f"css:({{ {_LAUNCHER_STYLE % ('#0f172a', '16px')} }}),"
        "onClick:((_e) => (startFeedback(_e))),"
        'title:"Record this tab and comment on it",type:"button"',
        'jsx(LucideVideo,{size:16},),"Feedback"',
    )


@pytest.mark.parametrize("style", [{"right": "1px"}, [{"right": "1px"}]])
def test_part_props_override_defaults(style: dict | list):
    """A part's props, style and style props win over its own, which fill in the rest."""
    launcher = ui.launcher(
        "Report",
        style=style,
        background="red",
        title="Tell us",
        on_click=recorder.toggle_drawing,
    )
    assert str(launcher) == _launcher(
        'className:"rxfb-launcher",'
        f"css:({{ {_LAUNCHER_STYLE % ('red', '1px')} }}),"
        "onClick:((_e) => (toggleFeedbackDrawing(_e))),"
        'title:"Tell us",type:"button"',
        '"Report"',
    )


def test_clock():
    """The clock shows minutes and padded seconds, and turns red near the end."""
    assert str(ui.clock(title="Left")) == (
        'jsx("span",{css:({ ["fontVariantNumeric"] : "tabular-nums", '
        '["color"] : ((feedback_time_left <= 60) ? "#fca5a5" : "inherit") }),'
        'title:"Left"},(Math.floor(feedback_time_left / 60)+":"+'
        '((pyMod(feedback_time_left, 60) < 10) ? "0" : "")+'
        "pyMod(feedback_time_left, 60)))"
    )


def test_toolbar_hidden_without_recording():
    """Without a recording, the toolbar is only there to tell of a problem.

    That includes a browser that cannot record, where it has nothing to tell.
    """
    assert ui.toolbar().render()["children"][0]["cond_state"] == (
        "isTrue((() => { switch (JSON.stringify(feedback_status)) {"
        'case JSON.stringify("unavailable"): case JSON.stringify("idle"): '
        'case JSON.stringify("starting"):  '
        'return (!((feedback_problem?.valueOf?.() === ""?.valueOf?.())));  break;'
        "default:  return (true);  break;};})())"
    )


def test_comments_rendered_by_the_app():
    """An app may render each comment its own way."""

    def note(draft):
        return recorder.comment_box(draft, rx.el.b(draft.text))

    rendered = ui.comments(note).render()
    assert rendered["iterable_state"] == "feedback_comments"
    (box,) = rendered["children"]
    assert box["name"] == "FeedbackCommentBox"
    assert [child["name"] for child in box["children"]] == ['"b"']


def test_feedback_ui_parts():
    """The recording pill and its annotations share a single mounted wrapper."""
    root = ui.feedback_ui()
    assert root.tag == "FeedbackControls"
    review, toolbar = root.children
    assert isinstance(review, rx.Component)
    assert isinstance(toolbar, rx.Component)
    assert [review.class_name, toolbar.class_name] == [
        "rxfb-review",
        "rxfb-tools",
    ]
