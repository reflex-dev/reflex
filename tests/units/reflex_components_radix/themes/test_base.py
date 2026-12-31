"""Tests for the radix themes base components."""

import pytest
from reflex_base.components.component import Component
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import Var
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.el.elements.forms import Button
from reflex_components_radix.themes.base import (
    SUBMIT_BEFORE_CLOSE_JS,
    RadixThemesCloseComponent,
    RadixThemesColorModeProvider,
    ThemePanel,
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
    ("close", "namespace"),
    [(DialogClose, "Dialog"), (AlertDialogAction, "AlertDialog")],
)
def test_close_controls_submit_before_close(close: type[Component], namespace: str):
    """Each overlay close control submits a form before it closes.

    Args:
        close: The close control.
        namespace: The Radix Themes export the control belongs to.
    """
    assert issubclass(close, RadixThemesCloseComponent)
    component = close.create(Button.create("Submit", type="submit"))
    assert str(component) == (
        f"jsx(RadixThemes{close.tag},{{onClick:(submitFormBeforeClose())}},"
        'jsx("button",{type:"submit"},"Submit"))'
    )
    assert list(component._get_all_custom_code()) == [SUBMIT_BEFORE_CLOSE_JS]
    assert component._get_all_imports() == {
        "@radix-ui/themes@3.3.0": [
            ImportVar(tag=namespace, alias=f"RadixThemes{namespace}")
        ],
        "$/utils/context": [ImportVar(tag="isDevMode")],
    }


def test_submit_before_close_js():
    """The handler submits typed and untyped submit buttons, warning for the latter."""
    assert (
        SUBMIT_BEFORE_CLOSE_JS
        == """
const submitFormBeforeClose = (onClick) => (event) => {
    onClick?.(event);
    // A child may call its onClick without the click event, e.g. a memo
    // calling its event handler prop: nothing to submit, let Radix close.
    if (!event?.nativeEvent) {
        return;
    }
    const submitter = event.target.closest("button, input");
    if (event.nativeEvent.defaultPrevented || submitter?.type !== "submit" || !submitter.form) {
        return;
    }
    let submitted = false;
    const onSubmit = () => {
        submitted = true;
    };
    // A named form control can shadow any of these methods.
    const form = submitter.form;
    EventTarget.prototype.addEventListener.call(form, "submit", onSubmit);
    try {
        HTMLFormElement.prototype.requestSubmit.call(form, submitter);
    } finally {
        EventTarget.prototype.removeEventListener.call(form, "submit", onSubmit);
    }
    if (submitted) {
        // Warn only for a submission that went through, once per page.
        if (isDevMode && !globalThis.__reflexWarnedUntypedSubmit && submitter.getAttribute("type")?.toLowerCase() !== "submit") {
            globalThis.__reflexWarnedUntypedSubmit = true;
            console.warn('DeprecationWarning: A button without a type inside rx.dialog.close or rx.alert_dialog.action submitted its form. This has been deprecated in version 0.12.1: in 0.13.0 the button must have type="submit" to submit its form. Set type="button" on a button that should only close the dialog.');
        }
        // Cancel only the browser's own submission, which would find the form
        // already unmounted. React's event keeps defaultPrevented false, so
        // Radix still closes the overlay.
        event.nativeEvent.preventDefault();
    } else if (submitter.getAttribute("type")?.toLowerCase() !== "submit") {
        // An untyped button may be a Cancel: close without submitting, as in 0.12.0.
        event.nativeEvent.preventDefault();
    } else {
        // Keep an invalid form open with its validation message.
        event.preventDefault();
    }
}
"""
    )


def test_close_control_keeps_untyped_child_with_on_click_a_submit_button():
    """A child with on_click is wrapped, so Radix's type="button" misses the button."""
    component = DialogClose.create(Button.create("Save", on_click=CloseState.closed))
    assert str(component) == (
        "jsx(RadixThemesDialog.Close,{onClick:(submitFormBeforeClose())},"
        'jsx(RadixThemesFlex,{},jsx("button",'
        f"{{onClick:{CLOSED_CHAIN}}},"
        '"Save")))'
    )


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


def test_theme_panel_sets_color_mode():
    """The panel's appearance choice sets the app's color mode."""
    panel = ThemePanel.create(default_open=True)
    assert str(panel) == (
        "jsx(RadixThemesThemePanel,{defaultOpen:true,onAppearanceChange:setColorMode},)"
    )
    assert list(panel._get_all_hooks()) == [
        "const { setColorMode } = useContext(ColorModeContext)"
    ]
    assert panel._get_all_imports()["$/utils/context"] == [
        ImportVar(tag="ColorModeContext")
    ]


@pytest.mark.parametrize("prop", ["on_appearance_change", "custom_attrs"])
def test_theme_panel_ignores_none(prop: str):
    """A prop passed as None counts as not passed.

    Args:
        prop: The prop to pass as None.
    """
    assert ThemePanel.create(**{prop: None}).render()["props"] == [
        "onAppearanceChange:setColorMode"
    ]


def test_theme_panel_keeps_custom_appearance_change():
    """A caller's own appearance callback replaces the default one."""
    custom_attrs = {"onAppearanceChange": Var("onPick"), "data-test": "panel"}
    panel = ThemePanel.create(custom_attrs=custom_attrs)
    assert panel.render()["props"] == [
        '"data-test":"panel"',
        "onAppearanceChange:onPick",
    ]
    assert list(panel._get_all_hooks()) == []

    # The caller's dict is not written to.
    custom_attrs = {"data-test": "panel"}
    ThemePanel.create(custom_attrs=custom_attrs)
    assert custom_attrs == {"data-test": "panel"}


def test_theme_panel_subclass_with_appearance_trigger():
    """An event trigger that a subclass declares replaces the default callback."""

    class Panel(ThemePanel):
        on_appearance_change: EventHandler[passthrough_event_spec(str)]

    panel = Panel.create(on_appearance_change=rx.console_log("hi"))
    (prop,) = panel.render()["props"]
    assert prop == (
        "onAppearanceChange:((_ev_0) => (addEvents([("
        'ReflexEvent("_call_function", ({ ["function"] : (() => '
        '(console?.["log"]("hi"))), ["callback"] : null }), ({  })))], '
        "[_ev_0], ({  }))))"
    )
