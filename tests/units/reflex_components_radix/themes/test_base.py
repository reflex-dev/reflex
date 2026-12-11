"""Tests for the radix themes base components."""

import pytest
from reflex_base.components.component import Component
from reflex_components_core.el.elements.forms import Button
from reflex_components_radix.themes.base import (
    SUBMIT_BEFORE_CLOSE_JS,
    RadixThemesCloseComponent,
)
from reflex_components_radix.themes.components.alert_dialog import (
    AlertDialogAction,
    AlertDialogCancel,
)
from reflex_components_radix.themes.components.dialog import DialogClose

import reflex as rx
from reflex.state import State


class CloseState(State):
    """State with a handler for a close control."""

    @rx.event
    def closed(self):
        """Handle the close control's click."""


CLOSED_CHAIN = (
    '((_e) => (addEvents([(ReflexEvent("'
    f"{CloseState.get_full_name()}.closed"
    '", ({  }), ({  })))], [_e], ({  }))))'
)


@pytest.mark.parametrize(
    "close",
    [DialogClose, AlertDialogAction, AlertDialogCancel],
)
def test_close_controls_submit_before_close(close: type[Component]):
    """Each overlay close control submits a form before it closes.

    Args:
        close: The close control.
    """
    assert issubclass(close, RadixThemesCloseComponent)
    component = close.create(Button.create("Submit", type="submit"))
    assert str(component) == (
        f"jsx(RadixThemes{close.tag},{{onClick:(submitFormBeforeClose())}},"
        'jsx("button",{type:"submit"},"Submit"))'
    )
    assert list(component._get_all_custom_code()) == [SUBMIT_BEFORE_CLOSE_JS]


def test_close_control_wraps_its_own_on_click():
    """A close control's own click handler runs inside the submitting handler."""
    component = DialogClose.create(Button.create("Close"), on_click=CloseState.closed)
    assert str(component) == (
        "jsx(RadixThemesDialog.Close,"
        f"{{onClick:(submitFormBeforeClose({CLOSED_CHAIN}))}},"
        'jsx("button",{},"Close"))'
    )
