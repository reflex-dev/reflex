"""Sonner toast component tests."""

import json

import pytest
from reflex_base.event import EventSpec
from reflex_base.style import Style
from reflex_base.utils.imports import ImportVar
from reflex_base.vars import VarData
from reflex_base.vars.base import LiteralVar, Var
from reflex_components_lucide.icon import LUCIDE_LIBRARY, Icon
from reflex_components_sonner import toast
from reflex_components_sonner.toast import Toaster, ToastProps, toast_ref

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


def test_toast_accepts_component_icon() -> None:
    """A compiled toast carries the icon expression and its import."""
    function = _function(toast.success("Saved", icon=Icon.create(tag="check")))
    var_data = function._get_all_var_data()

    assert str(function) == (
        """(() => (refs['__toast']?.["success"]("Saved", """
        """({ ["icon"] : (jsx(LucideCheck, ({}))) }))))"""
    )
    assert var_data is not None
    assert dict(var_data.imports)[LUCIDE_LIBRARY] == (
        ImportVar(
            tag="Check",
            alias="LucideCheck",
            is_default=True,
            package_path="/dist/esm/icons/check.mjs",
        ),
    )
