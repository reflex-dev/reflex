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


def test_a_handler_of_a_change_is_checked_against_the_value(ui_plugin: UIPlugin):
    """A handler whose value has another type than the one the event hands over is refused."""
    with pytest.raises(EventHandlerArgTypeMismatchError) as error:
        _on_change(DetailsState.set_count)
    assert str(error.value) == (
        "Event handler on_change expects <class 'str'> for argument value but "
        "got <class 'int'> as annotated in DetailsState.set_count instead."
    )
