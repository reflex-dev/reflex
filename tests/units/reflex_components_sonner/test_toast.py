"""Sonner toast component tests."""

import json
from unittest.mock import call

import pytest
from pytest_mock import MockerFixture
from reflex_base.components.component import Component
from reflex_base.event import EventSpec
from reflex_base.style import Style
from reflex_base.vars import VarData
from reflex_base.vars.base import LiteralVar, Var
from reflex_components_sonner.toast import Toaster, ToastProps, toast_ref

import reflex as rx

_DEPRECATION_CALLS = [
    call(
        feature_name="The `action_button_styles` toast prop",
        reason="Use `action_button_style` instead, which matches Sonner's option name",
        deprecation_version="0.12.1",
        removal_version="1.0",
    ),
    call(
        feature_name="The `cancel_button_styles` toast prop",
        reason="Use `cancel_button_style` instead, which matches Sonner's option name",
        deprecation_version="0.12.1",
        removal_version="1.0",
    ),
]


def test_toaster_hotkey_accepts_key_list():
    """Sonner reads `hotkey` as an array of KeyboardEvent keys and codes."""
    toaster = Toaster.create(hotkey=["altKey", "KeyT"])
    assert 'hotkey:["altKey", "KeyT"]' in str(toaster)


def test_toast_button_styles_use_sonner_prop_names(mocker: MockerFixture):
    """The button style props serialize to Sonner's option names as they are."""
    deprecate = mocker.patch("reflex_base.utils.console.deprecate")
    props = ToastProps(
        action_button_style=Style({"background_color": "red"}),
        cancel_button_style=Style({"color": "white"}),
    )  # pyright: ignore[reportCallIssue]

    deprecate.assert_not_called()
    assert json.loads(props.json()) == {
        "actionButtonStyle": {"backgroundColor": "red"},
        "cancelButtonStyle": {"color": "white"},
    }


def test_toast_deprecated_button_styles(mocker: MockerFixture):
    """The plural names still work, warn, and serialize like the singular ones."""
    deprecate = mocker.patch("reflex_base.utils.console.deprecate")
    action_style = Style({"background_color": "red"})
    cancel_style = Style({"color": "white"})
    props = ToastProps(
        action_button_styles=action_style,
        cancel_button_styles=cancel_style,
    )  # pyright: ignore[reportCallIssue]

    assert deprecate.call_args_list == _DEPRECATION_CALLS
    assert props.action_button_style is action_style
    assert props.cancel_button_style is cancel_style
    assert props.action_button_styles is None
    assert props.cancel_button_styles is None
    assert json.loads(props.json()) == {
        "actionButtonStyle": {"backgroundColor": "red"},
        "cancelButtonStyle": {"color": "white"},
    }


def test_toast_button_style_wins_over_deprecated_name(mocker: MockerFixture):
    """With both names passed, the singular one is used and the plural one only warns."""
    deprecate = mocker.patch("reflex_base.utils.console.deprecate")
    action_style = Style({"color": "red"})
    cancel_style = Style({"color": "white"})
    props = ToastProps(
        action_button_style=action_style,
        action_button_styles=Style({"color": "blue"}),
        cancel_button_style=cancel_style,
        cancel_button_styles=Style({"color": "black"}),
    )  # pyright: ignore[reportCallIssue]

    assert deprecate.call_args_list == _DEPRECATION_CALLS
    assert props.action_button_style is action_style
    assert props.cancel_button_style is cancel_style
    assert props.action_button_styles is None
    assert props.cancel_button_styles is None
    assert json.loads(props.json()) == {
        "actionButtonStyle": {"color": "red"},
        "cancelButtonStyle": {"color": "white"},
    }


def test_toaster_toast_options_button_styles():
    """Default toast options passed to the provider carry Sonner's option names."""
    toaster = Toaster.create(
        toast_options=ToastProps(
            action_button_style=Style({"background_color": "red"}),
            cancel_button_style=Style({"color": "white"}),
        )  # pyright: ignore[reportCallIssue]
    )

    assert str(toaster.toast_options) == (  # pyright: ignore[reportAttributeAccessIssue]
        '({ ["actionButtonStyle"] : ({ ["backgroundColor"] : "red" }), '
        '["cancelButtonStyle"] : ({ ["color"] : "white" }) })'
    )


class ToastIdState(rx.State):
    """State whose fields build toast ids, messages and titles."""

    tid: str = "a"
    count: int = 0


TITLE_COMPONENT = rx.text(ToastIdState.tid)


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


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        (
            Toaster.send_toast(
                level="error",
                title="Test Title",
                description="Test Description",
                id="test",
            ),
            """(() => (refs['__toast']?.["error"]("Test Title", ({ ["description"] : "Test Description", ["id"] : "test" }))))""",
        ),
        (
            rx.toast.success(title='a "b"\nc', id="t"),
            r"""(() => (refs['__toast']?.["success"]("a \"b\"\nc", ({ ["id"] : "t" }))))""",
        ),
        (
            Toaster.send_toast(title="T"),
            """(() => (refs['__toast']("T")))""",
        ),
        (
            Toaster.send_toast("M", title="T", id="t"),
            """(() => (refs['__toast']("T", ({ ["id"] : "t" }))))""",
        ),
        (
            Toaster.send_toast(ToastIdState.tid, id="t"),
            f"""(() => (refs['__toast']({ToastIdState.tid!s}, ({{ ["id"] : "t" }}))))""",
        ),
        (
            Toaster.send_toast(ToastIdState.tid, title="T"),
            """(() => (refs['__toast']("T")))""",
        ),
        (
            Toaster.send_toast(title=ToastIdState.tid, description="D"),
            f"""(() => (refs['__toast']({ToastIdState.tid!s}, ({{ ["description"] : "D" }}))))""",
        ),
        (
            Toaster.send_toast(description="D", id="t"),
            """(() => (refs['__toast']("", ({ ["description"] : "D", ["id"] : "t" }))))""",
        ),
        (
            Toaster.send_toast(title=None, description="D"),
            """(() => (refs['__toast']("", ({ ["description"] : "D" }))))""",
        ),
        (
            Toaster.send_toast("hello", id="t"),
            """(() => (refs['__toast']("hello", ({ ["id"] : "t" }))))""",
        ),
        (
            Toaster.send_toast("M", title="", id="t"),
            """(() => (refs['__toast']("", ({ ["id"] : "t" }))))""",
        ),
        (
            Toaster.send_toast(title="", description="D"),
            """(() => (refs['__toast']("", ({ ["description"] : "D" }))))""",
        ),
        (
            Toaster.send_toast(ToastIdState.tid, title=None, id="t"),
            f"""(() => (refs['__toast']({ToastIdState.tid!s}, ({{ ["id"] : "t" }}))))""",
        ),
        (
            Toaster.send_toast(ToastIdState.tid, title="", id="t"),
            """(() => (refs['__toast']("", ({ ["id"] : "t" }))))""",
        ),
        (
            Toaster.send_toast(title=rx.text("T"), id="t"),
            """(() => (refs['__toast']((jsx(RadixThemesText, ({as:"p"}), "T")), ({ ["id"] : "t" }))))""",
        ),
    ],
    ids=[
        "title-description-id",
        "level-helper-escaped-title",
        "title-only",
        "message-and-title",
        "var-message",
        "var-message-and-title",
        "var-title",
        "description-only",
        "title-none-description",
        "message-only",
        "message-and-empty-title",
        "empty-title-description",
        "var-message-title-none",
        "var-message-empty-title",
        "component-title",
    ],
)
def test_send_toast_call(event: EventSpec, expected: str) -> None:
    """Pass a title as Sonner's message, which an update of the same id keeps.

    Calls without a title or a Var message compile as before.

    Args:
        event: The toast event.
        expected: The JavaScript expected for the event's function.
    """
    assert str(_function(event)) == expected


def test_send_toast_without_content_raises() -> None:
    """A toast without a message, title or description raises."""
    with pytest.raises(ValueError) as error:
        Toaster.send_toast(id="t")

    assert str(error.value) == "Toast message or title or description must be provided."


@pytest.mark.parametrize(
    ("event", "shown"),
    [
        (Toaster.send_toast(title=ToastIdState.tid, id="t"), ToastIdState.tid),
        (Toaster.send_toast(ToastIdState.tid, title=None, id="t"), ToastIdState.tid),
        (Toaster.send_toast(title=TITLE_COMPONENT, id="t"), TITLE_COMPONENT),
    ],
    ids=["var-title", "var-message-title-none", "component-title"],
)
def test_send_toast_keeps_var_data(event: EventSpec, shown: Var | Component) -> None:
    """The toast still brings the state hooks and imports of what it shows.

    Args:
        event: The toast event.
        shown: The Var or component the toast shows as its title.
    """
    assert _function(event)._get_all_var_data() == VarData.merge(
        toast_ref._get_all_var_data(),
        LiteralVar.create(shown)._get_all_var_data(),
    )


@pytest.mark.parametrize(
    ("kwargs", "toast_call", "alert_arg"),
    [
        ({"title": "T"}, """refs['__toast']("T")""", '"T"'),
        ({"message": "M", "title": "T"}, """refs['__toast']("T")""", '"M"'),
        (
            {"message": ToastIdState.tid},
            f"""refs['__toast']({ToastIdState.tid!s})""",
            str(ToastIdState.tid),
        ),
        (
            {"description": "D"},
            """refs['__toast']("", ({ ["description"] : "D" }))""",
            '"D"',
        ),
        (
            {"title": None, "description": "D"},
            """refs['__toast']("", ({ ["description"] : "D" }))""",
            '"D"',
        ),
        ({"message": "M", "title": ""}, """refs['__toast']("")""", '"M"'),
        ({"title": None}, """refs['__toast']("")""", '""'),
        (
            {"message": ToastIdState.tid, "title": None},
            f"""refs['__toast']({ToastIdState.tid!s})""",
            str(ToastIdState.tid),
        ),
        (
            {"message": "M", "title": rx.text("T")},
            """refs['__toast']((jsx(RadixThemesText, ({as:"p"}), "T")))""",
            '"M"',
        ),
        (
            {"message": "M", "title": ToastIdState.count},
            f"""refs['__toast']({ToastIdState.count!s})""",
            '"M"',
        ),
    ],
    ids=[
        "title",
        "message-and-title",
        "var-message",
        "description",
        "title-none-description",
        "message-and-empty-title",
        "title-none",
        "var-message-title-none",
        "message-and-component-title",
        "message-and-int-var-title",
    ],
)
def test_send_toast_fallback_alert_text(
    kwargs: dict, toast_call: str, alert_arg: str
) -> None:
    """The alert shows a non-empty str message, else a title, else a Var message, else the description.

    Args:
        kwargs: The arguments for the toast.
        toast_call: The JavaScript expected for the toast call.
        alert_arg: The JavaScript expected for the alert text.
    """
    function = _function(Toaster.send_toast(fallback_to_alert=True, **kwargs))

    assert str(function) == (
        f"""(() => (isTrue(refs['__toast']) ? ({toast_call}) : """
        f"""(window.alert({alert_arg}.replaceAll("<br/>", ((value) => () => value)("\\n"))))))"""
    )


@pytest.mark.parametrize("alias", [None, "AppToaster"])
def test_toaster_portal_uses_imported_component(alias: str | None):
    """Compile the portal with the same identifier used by the Sonner import.

    Args:
        alias: Optional name for the imported provider.
    """
    provider = rx.toast.provider(alias=alias) if alias else rx.toast.provider()
    assert str(provider) == (
        f"jsx(ReflexBodyPortal,{{closeButton:false,component:{alias or 'Toaster'},"
        'expand:true,position:"bottom-right",richColors:true,theme:resolvedColorMode},)'
    )
