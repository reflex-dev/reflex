"""Tests for reflex_components_ui.event."""

from typing import Any

import pytest
from reflex_base.utils.exceptions import EventHandlerArgTypeMismatchError
from reflex_components_ui.event import ChangeDetails
from reflex_components_ui.plugin import UIPlugin

import reflex as rx


class DetailsState(rx.State):
    """What a select hands its value and the details of a change to."""

    plan: str = ""
    source: str = ""

    @rx.event
    def set_plan(self, value: str):
        """Take the value alone.

        Args:
            value: The value of the chosen item.
        """
        self.plan = value

    @rx.event
    def set_plan_from(self, value: str, details: ChangeDetails):
        """Take the value and what it came from.

        Args:
            value: The value of the chosen item.
            details: What UI SDK says of the change.
        """
        self.plan = value
        self.source = details["source"]

    @rx.event
    def set_plan_stripped(self, value: str, strip: bool = True):
        """Take the value, with a parameter of its own after it.

        Args:
            value: The value of the chosen item.
            strip: Whether to strip it, which the event leaves to its default.
        """
        self.plan = value.strip() if strip else value

    @rx.event
    def set_plan_maybe_from(self, value: str, details: ChangeDetails | None = None):
        """Take the value, and the details when there are some.

        Args:
            value: The value of the chosen item.
            details: What UI SDK says of the change.
        """
        self.plan = value

    @rx.event
    def set_count(self, value: int, details: ChangeDetails):
        """Take a number, which a select does not hand over.

        Args:
            value: A number.
            details: What UI SDK says of the change.
        """


def _on_change(handler: Any) -> str:
    """Render the handler of a change of a select.

    Args:
        handler: The handler.

    Returns:
        The javascript UI SDK calls with the value and the details.
    """
    select = rx.ui.select.root(rx.ui.select.trigger(), on_change=handler)
    return next(
        prop.removeprefix("onValueChange:")
        for prop in select.render()["props"]
        if prop.startswith("onValueChange:")
    )


def test_a_handler_of_a_change_takes_the_value_and_maybe_the_details(
    ui_plugin: UIPlugin,
):
    """The details sent are the reason and the source alone: the event and the function UI SDK passes beside them cannot be sent."""
    name = DetailsState.get_full_name()
    assert _on_change(DetailsState.set_plan) == (
        '((_ev_0, _ev_1) => (addEvents([(ReflexEvent("'
        f'{name}.set_plan", ({{ ["value"] : _ev_0 }}), ({{  }})))], '
        "[_ev_0, _ev_1], ({  }))))"
    )
    assert _on_change(DetailsState.set_plan_from) == (
        '((_ev_0, _ev_1) => (addEvents([(ReflexEvent("'
        f'{name}.set_plan_from", ({{ ["value"] : _ev_0, ["details"] : '
        "({ reason: _ev_1?.reason, source: _ev_1?.source }) }), ({  })))], "
        "[_ev_0, _ev_1], ({  }))))"
    )


def test_a_parameter_of_the_handlers_own_after_the_value_keeps_its_default(
    ui_plugin: UIPlugin,
):
    """The details go to the parameter after the value unless it has a default and is not annotated ChangeDetails."""
    name = DetailsState.get_full_name()
    assert [
        _on_change(DetailsState.set_plan_stripped),
        _on_change([DetailsState.set_plan_stripped, DetailsState.set_plan_from]),
    ] == [
        (
            '((_ev_0, _ev_1) => (addEvents([(ReflexEvent("'
            f'{name}.set_plan_stripped", ({{ ["value"] : _ev_0 }}), ({{  }})))], '
            "[_ev_0, _ev_1], ({  }))))"
        ),
        # The handler without the details is a function of its own.
        (
            '((_ev_0, _ev_1) => {(addEvents([(ReflexEvent("'
            f'{name}.set_plan_stripped", ({{ ["value"] : _ev_0 }}), ({{  }})))], '
            "[_ev_0, _ev_1], ({  })));(addEvents([(ReflexEvent("
            f'"{name}.set_plan_from", ({{ ["value"] : _ev_0, ["details"] : '
            "({ reason: _ev_1?.reason, source: _ev_1?.source }) }), ({  })))], "
            "[_ev_0, _ev_1], ({  })));})"
        ),
    ]
    # A parameter after the value that is annotated ChangeDetails is given
    # them, default or not.
    assert _on_change(DetailsState.set_plan_maybe_from) == (
        '((_ev_0, _ev_1) => (addEvents([(ReflexEvent("'
        f'{name}.set_plan_maybe_from", ({{ ["value"] : _ev_0, ["details"] : '
        "({ reason: _ev_1?.reason, source: _ev_1?.source }) }), ({  })))], "
        "[_ev_0, _ev_1], ({  }))))"
    )


def test_a_handler_of_a_change_is_checked_against_the_value(ui_plugin: UIPlugin):
    """A handler whose value has another type than the one the event hands over is refused."""
    with pytest.raises(EventHandlerArgTypeMismatchError) as error:
        _on_change(DetailsState.set_count)
    assert str(error.value) == (
        "Event handler on_change expects <class 'str'> for argument value but "
        "got <class 'int'> as annotated in DetailsState.set_count instead."
    )


class NativeState(rx.State):
    """What a native control hands its value and the details of a change to."""

    view: str = ""

    @rx.event
    def set_view(self, value: str, details: ChangeDetails):
        """Take the value and what it came from.

        Args:
            value: The value of the checked radio button.
            details: What the change came from.
        """
        self.view = value


def test_a_handler_of_a_native_control_is_told_what_the_change_came_from(
    ui_plugin: UIPlugin,
):
    """A click an agent's step dispatches says so; another is from the pointer it names, or from the keyboard."""
    control = rx.ui.segmented_control.root(
        rx.ui.segmented_control.item("A", value="a"),
        name="view",
        on_change=NativeState.set_view,
    )
    native = "_e?.nativeEvent"
    assert control.render()["props"][1] == (
        'onChange:((_e) => (addEvents([(ReflexEvent("'
        f'{NativeState.get_full_name()}.set_view", ({{ ["value"] : _e?.["target"]?.["value"], '
        f'["details"] : ({{ reason: "change", source: {native}?.reflexUISource ?? '
        f'({native}?.detail === 0 ? "keyboard" : {native}?.pointerType || "mouse") }}) }}), '
        "({  })))], [_e], ({  }))))"
    )
