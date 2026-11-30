"""Sonner toast component tests."""

import json
import subprocess
import sys

import pytest
from reflex_base.event import EventSpec
from reflex_base.style import Style
from reflex_base.vars import VarData
from reflex_base.vars.base import LiteralVar, Var
from reflex_components_sonner.toast import (
    Toaster,
    ToasterRequest,
    ToastProps,
    toast,
    toast_ref,
)

import reflex as rx


def test_toaster_hotkey_accepts_key_list():
    """Sonner reads `hotkey` as an array of KeyboardEvent keys and codes."""
    toaster = Toaster.create(hotkey=["altKey", "KeyT"])
    assert 'hotkey:["altKey", "KeyT"]' in str(toaster)


def test_toast_button_styles_use_sonner_prop_names():
    """Serialize toast button styles with Sonner's singular option names."""
    props = ToastProps(
        action_button_styles=Style({"background_color": "red"}),
        cancel_button_styles=Style({"color": "white"}),
    )  # pyright: ignore[reportCallIssue]

    serialized = json.loads(props.json())

    assert serialized["actionButtonStyle"]["backgroundColor"] == "red"
    assert serialized["cancelButtonStyle"]["color"] == "white"
    assert "actionButtonStyles" not in serialized
    assert "cancelButtonStyles" not in serialized


def test_toast_call_asks_the_app_for_its_toaster():
    """Every toast event carries the marker wrap the compiler looks for."""
    for event in (
        toast("Hello"),
        toast.error("Failed", description="Try again"),
        toast.dismiss("some-id"),
        toast.dismiss(),
    ):
        requests = [
            (priority, type(wrapper), wrapper.render())
            for _, arg in event.args
            if (var_data := arg._get_all_var_data()) is not None
            for priority, wrapper in var_data.app_wraps
        ]
        assert requests == [(44, ToasterRequest, ToasterRequest.create().render())]

    # Left in place, the marker renders nothing of its own.
    assert str(ToasterRequest.create()) == "jsx(Fragment,{},)"


def test_toast_module_imports_without_components_core():
    """Importing the toast module must not need reflex-components-core.

    reflex-components-core depends on this package, so neither an install of
    this package alone nor its stub-generating build has the core components.
    """
    script = (
        "import sys\n"
        "sys.modules['reflex_components_core'] = None\n"
        "from reflex_components_sonner.toast import ToasterRequest, toast_ref\n"
        "[(priority, wrapper)] = toast_ref._get_all_var_data().app_wraps\n"
        "print(priority, type(wrapper) is ToasterRequest, wrapper.render())\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=False
    )
    assert (result.returncode, result.stdout, result.stderr) == (
        0,
        f"44 True {ToasterRequest.create().render()}\n",
        "",
    )


class ToastIdState(rx.State):
    """State whose field builds a toast id."""

    tid: str = "a"


def _function(event: EventSpec) -> Var:
    """Get the script function that an event runs.

    Args:
        event: The event that `run_script` built.

    Returns:
        The function the event runs.
    """
    return next(value for key, value in event.args if str(key) == "function")


@pytest.mark.parametrize(
    ("toast_id", "expected_arg"),
    [
        (None, ""),
        ("toast's-id", '"toast\'s-id"'),
        ('toast"-id', r'"toast\"-id"'),
        ("toast\nid", r'"toast\nid"'),
        (
            "`${alert(1)}`\u2028</script>",
            r'"`${alert(1)}`\u2028</script>"',
        ),
        (ToastIdState.tid, str(ToastIdState.tid)),
        (f"toast-{ToastIdState.tid}", f'("toast-"+{ToastIdState.tid!s})'),
    ],
)
def test_toast_dismiss_serializes_id(
    toast_id: Var[str] | str | None, expected_arg: str
) -> None:
    """Serialize the id as a JavaScript value and keep its state dependencies.

    Args:
        toast_id: The id to pass to the dismissal handler.
        expected_arg: The JavaScript expression expected for the id.
    """
    function = _function(Toaster.toast_dismiss(toast_id))

    assert str(function) == (
        f"""(() => (refs['__toast']?.["dismiss"]({expected_arg})))"""
    )
    assert function._get_all_var_data() == VarData.merge(
        toast_ref._get_all_var_data(),
        None if toast_id is None else LiteralVar.create(toast_id)._get_all_var_data(),
    )


def test_toast_dismiss_id_matches_toast_id() -> None:
    """Dismiss a toast with the same id expression that created it."""
    toast_id = f"toast-{ToastIdState.tid}"
    id_expr = f'("toast-"+{ToastIdState.tid!s})'

    assert str(_function(Toaster.send_toast("hi", id=toast_id))) == (
        f"""(() => (refs['__toast']("hi", ({{ ["id"] : {id_expr} }}))))"""
    )
    assert str(_function(Toaster.toast_dismiss(toast_id))) == (
        f"""(() => (refs['__toast']?.["dismiss"]({id_expr})))"""
    )
