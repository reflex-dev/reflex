"""Tests for the Vars and actions that stand for the browser's recorder."""

import re
from pathlib import Path
from typing import get_args

import pytest
from pytest_mock import MockerFixture
from reflex_base.components.component import Component
from reflex_base.config import Config, get_config
from reflex_base.event import EventChain
from reflex_base.registry import RegistrationContext
from reflex_base.utils.exceptions import ConfigError
from reflex_base.vars.base import Var
from reflex_base.vars.object import ObjectVar
from reflex_feedback import FeedbackPlugin, recorder
from reflex_feedback import plugin as feedback

import reflex as rx

MODULE = Path(recorder.__file__).with_name("feedback.js").read_text()
STATE = {
    "status": "status",
    "problem": "problem",
    "error": "error",
    "refusal": "refusal",
    "time_left": "timeLeft",
    "microphone": "microphone",
    "microphone_problem": "microphoneProblem",
    "drawing": "drawing",
    "paused": "paused",
    "comments": "comments",
    "can_resume": "canResume",
    "can_send": "canSend",
    "incomplete": "incomplete",
}
ACTIONS = {
    "start": "startFeedback",
    "send": "sendFeedback",
    "discard": "discardFeedback",
    "save_videos": "saveFeedbackVideos",
    "dismiss": "dismissFeedback",
    "toggle_microphone": "toggleFeedbackMicrophone",
    "toggle_drawing": "toggleFeedbackDrawing",
    "toggle_pause": "toggleFeedbackPause",
}


def _state_type() -> dict[str, str]:
    """Read the browser module's ``FeedbackState``.

    Returns:
        The type of each field, as written.
    """
    (typedef,) = re.findall(
        r"@typedef \{object\} FeedbackState\n(.*?)\*/", MODULE, re.DOTALL
    )
    return {
        name: type_ for type_, name in re.findall(r"@property \{(.*)\} (\w+)", typedef)
    }


def test_vars_match_the_browser_module():
    """Every field of the recorder's state, and every function, has its Var."""
    assert list(STATE.values()) == list(_state_type())
    for name, field in STATE.items():
        var = getattr(recorder, name)
        data = var._get_all_var_data()
        assert data.hooks == (f'const {var!s} = useFeedback("{field}")',)
        assert data.old_school_imports() == {
            "$/utils/feedback": [rx.ImportVar(tag="useFeedback")]
        }
    for name, function in ACTIONS.items():
        var = getattr(recorder, name)
        assert (str(var), var._var_type) == (function, EventChain)
        assert var._get_all_var_data().old_school_imports() == {
            "$/utils/feedback": [rx.ImportVar(tag=function)]
        }
    assert set(
        re.findall(r"^export (?:async )?function (\w+)", MODULE, re.MULTILINE)
    ) == {
        "useFeedback",
        *ACTIONS.values(),
        "editFeedbackComment",
        "removeFeedbackComment",
        "moveFeedbackComment",
        "confirmFeedbackDiscard",
        "keepFeedbackRecording",
        "useFeedbackMeter",
        "FeedbackRoot",
        "FeedbackCommentBox",
        "FeedbackDrawingSurface",
    }


@pytest.mark.parametrize(
    ("field", "values"),
    [
        ("status", get_args(recorder.Status)),
        ("problem", get_args(recorder.Problem)),
        ("refusal", ("", *get_args(recorder.Refusal))),
        ("microphone", get_args(recorder.Microphone)),
        ("microphoneProblem", get_args(recorder.MicrophoneProblem)),
    ],
)
def test_values_match_the_browser_module(field: str, values: tuple[str, ...]):
    """The documented values of a field are the ones the browser module gives it."""
    assert tuple(re.findall(r'"(\w*)"', _state_type()[field])) == values


def test_refusals_match_the_endpoint():
    """The browser takes each refusal the endpoint answers, and only those."""
    (names,) = re.findall(r"const REFUSALS = new Set\(\[(.*?)\]\);", MODULE, re.DOTALL)
    refusals = set(get_args(recorder.Refusal))
    assert set(re.findall(r'"(\w+)"', names)) == refusals
    assert set(feedback._REFUSALS) == refusals


def test_actions_run_in_the_event_trigger():
    """An action is called during the click, alone or along with an event handler.

    The browser only asks for a tab or a microphone during one.
    """
    button = rx.el.button(on_click=[recorder.start, rx.console_log("started")])
    assert str(rx.el.button(on_click=recorder.start)) == (
        'jsx("button",{onClick:((_e) => (startFeedback(_e)))},)'
    )
    assert str(button) == (
        'jsx("button",{onClick:((_e) => {(startFeedback(_e));(addEvents([(ReflexEvent('
        '"_call_function", ({ ["function"] : (() => (console?.["log"]("started"))), '
        '["callback"] : null }), ({  })))], [_e], ({  })));})},)'
    )


def _draft() -> ObjectVar[recorder.DraftComment]:
    """Get a Var for a comment, as ``rx.foreach`` passes one.

    Returns:
        The Var.
    """
    return Var("draft").to(ObjectVar, recorder.DraftComment)


def _props(component: Component) -> str:
    """Render a component's props, with its default style.

    Args:
        component: The component.

    Returns:
        The compiled component.
    """
    return str(component._add_style_recursive({}))


def test_comment_box():
    """A comment's box is keyed by the comment, and what it holds takes clicks."""
    draft = _draft()
    box = recorder.comment_box(
        draft,
        rx.el.textarea(default_value=draft.text, on_change=recorder.edit(draft)),
        rx.el.button(on_click=recorder.remove(draft)),
        note_height=200,
        color="red",
    )
    assert _props(box) == (
        'jsx(FeedbackCommentBox,{commentId:draft?.["id"],'
        'css:({ ["& > *"] : ({ ["pointerEvents"] : "auto" }), ["color"] : "red" }),'
        'key:draft?.["id"],noteHeight:200},'
        'jsx("textarea",{defaultValue:draft?.["text"],'
        'onChange:((_e) => (((event) => editFeedbackComment(draft?.["id"], '
        "event.target.value))(_e)))},),"
        'jsx("button",{onClick:((_e) => ((() => '
        'removeFeedbackComment(draft?.["id"]))(_e)))},))'
    )


def test_drawing_surface():
    """The surface holds what fills the box as it is drawn."""
    assert _props(recorder.drawing_surface(rx.el.div(), cursor="crosshair")) == (
        'jsx(FeedbackDrawingSurface,{css:({ ["cursor"] : "crosshair" })},'
        'jsx("div",{},))'
    )
    assert _props(recorder.drawing_surface(persistent=True)) == (
        "jsx(FeedbackDrawingSurface,{persistent:true},)"
    )


@pytest.mark.parametrize("name", [*STATE, *ACTIONS])
def test_vars_require_the_plugin(recorder_config: Config, name: str):
    """Using a Var without the plugin says to enable it, unlike the failing build."""
    recorder_config.plugins = []
    with pytest.raises(ConfigError) as error:
        getattr(recorder, name)
    assert str(error.value) == (
        f"reflex_feedback.recorder.{name} needs the FeedbackPlugin, which is not "
        "enabled. Add reflex_feedback.FeedbackPlugin() to the plugins in "
        f"rxconfig.py, or remove the use of {name}."
    )


def test_drawing_surface_requires_the_plugin(recorder_config: Config):
    """The surface reads no Var that would check for the plugin."""
    recorder_config.plugins = []
    with pytest.raises(ConfigError) as error:
        recorder.drawing_surface()
    assert str(error.value) == (
        "reflex_feedback.recorder.drawing_surface needs the FeedbackPlugin, which "
        "is not enabled. Add reflex_feedback.FeedbackPlugin() to the plugins in "
        "rxconfig.py, or remove the use of drawing_surface."
    )


def test_unknown_attribute():
    """A name the module lacks is an ordinary missing attribute."""
    with pytest.raises(AttributeError) as error:
        recorder.no_such_var  # pyright: ignore[reportAttributeAccessIssue]
    assert str(error.value) == (
        "module 'reflex_feedback.recorder' has no attribute 'no_such_var'"
    )


def test_ui_module_imported_by_rxconfig(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
):
    """The config may import a UI that reads a Var as its module is imported."""
    mocker.stopall()
    (tmp_path / "my_feedback_ui.py").write_text(
        "import reflex as rx\n"
        "from reflex_feedback.recorder import start\n"
        "BUTTON = rx.el.button(on_click=start)\n"
        "def feedback_ui(): return BUTTON\n"
    )
    (tmp_path / "rxconfig.py").write_text(
        "import reflex as rx\n"
        "from my_feedback_ui import feedback_ui\n"
        "from reflex_feedback import FeedbackPlugin\n"
        "config = rx.Config(app_name='app', plugins=[FeedbackPlugin(ui=feedback_ui)])\n"
    )
    monkeypatch.chdir(tmp_path)
    with RegistrationContext():
        plugin = get_config().plugins[0]
    assert isinstance(plugin, FeedbackPlugin)
    assert str(plugin._root) == (
        'jsx(FeedbackRoot,{},jsx("button",{onClick:((_e) => (startFeedback(_e)))},))'
    )


@pytest.mark.parametrize("name", ["edit", "remove", "comment_box"])
def test_comment_helpers_require_the_plugin(recorder_config: Config, name: str):
    """Comment helpers need the browser module even when given a standalone draft."""
    recorder_config.plugins = []
    with pytest.raises(ConfigError) as error:
        getattr(recorder, name)(_draft())
    assert str(error.value) == (
        f"reflex_feedback.recorder.{name} needs the FeedbackPlugin, which is not "
        "enabled. Add reflex_feedback.FeedbackPlugin() to the plugins in "
        f"rxconfig.py, or remove the use of {name}."
    )
