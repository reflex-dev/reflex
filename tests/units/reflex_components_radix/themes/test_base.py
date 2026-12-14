"""Tests for the radix themes base components."""

import pytest
from reflex_base.components.component import Component
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.el.elements.forms import Button
from reflex_components_radix.themes.base import (
    SUBMIT_BEFORE_CLOSE_JS,
    RadixThemesCloseComponent,
    RadixThemesColorModeProvider,
)
from reflex_components_radix.themes.components.alert_dialog import (
    AlertDialogAction,
    AlertDialogCancel,
)
from reflex_components_radix.themes.components.button import Button as RadixButton
from reflex_components_radix.themes.components.dialog import DialogClose
from reflex_components_radix.themes.typography.text import Text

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
    [DialogClose, AlertDialogAction],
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


KEY = (45, "RadixThemesColorModeProvider")


def test_color_mode_provider_is_shared_in_fresh_mappings():
    """Radix components share one provider but not the mapping that holds it."""
    first = RadixButton.create()._get_app_wrap_components()
    second = Text.create()._get_app_wrap_components()

    assert list(first) == list(second) == [KEY]
    assert type(first[KEY]) is RadixThemesColorModeProvider
    assert first[KEY] is second[KEY]
    assert first is not second


def test_shared_color_mode_provider_is_not_mutated_by_app_root():
    """Nesting wraps and styling the app root must only touch copies."""
    provider = RadixButton.create()._get_app_wrap_components()[KEY]
    expected_render = RadixThemesColorModeProvider.create().render()

    app = rx.App()
    for _ in range(2):
        root = app._app_root({KEY: provider, (1, "Fragment"): Fragment.create()})
        root._add_style_recursive({RadixThemesColorModeProvider: {"color": "red"}})

        assert root is not provider
        assert len(root.children) == 1
        assert provider.children == []
        assert provider.style == {}
        assert provider.render() == expected_render


def test_cancel_control_does_not_submit():
    """Cancel closes the dialog without calling requestSubmit on a submit button."""
    component = AlertDialogCancel.create(Button.create("Cancel", type="submit"))
    assert str(component) == (
        'jsx(RadixThemesAlertDialog.Cancel,{},jsx("button",{type:"submit"},"Cancel"))'
    )
