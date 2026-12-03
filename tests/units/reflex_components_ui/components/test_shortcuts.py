"""Tests for reflex_components_ui.components.shortcuts."""

from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin

import reflex as rx

SHORTCUTS = "@ui-sdk/react@0.1.0-beta.17/shortcuts"

STATE = (
    "reflex___state____state__tests___units___reflex_components_ui___"
    "components___test_shortcuts____shortcut_state"
)


class ShortcutState(rx.State):
    """What the shortcuts run."""

    editing: bool = True
    locked: bool = False

    @rx.event
    def save(self):
        """Save what is edited."""

    @rx.event
    def pressed(self, key: str):
        """Hear which key ran a shortcut.

        Args:
            key: The key.
        """


def _handler(name: str, payload: str = "({  })") -> str:
    """The callback a shortcut hands UI SDK for a handler of the state.

    Args:
        name: The name of the handler.
        payload: Its arguments, as Reflex writes them.

    Returns:
        The callback.
    """
    return (
        '((_e) => (addEvents([(ReflexEvent("reflex___state____state.tests___units___'
        "reflex_components_ui___components___test_shortcuts____shortcut_state."
        f'{name}", {payload}, ({{  }})))], [_e], ({{  }}))))'
    )


def test_shortcut_registers_with_ui_sdk(ui_plugin: UIPlugin):
    """A shortcut renders nothing and calls ``useShortcut`` with its keys and options.

    Whether it is off is UI SDK's ``when``, checked each time the keys are
    pressed, and the popup it belongs to is found by its id.
    """
    component = rx.ui.shortcuts.shortcut(
        keys="mod+s",
        on_press=ShortcutState.save,
        description="Save",
        scope="editor",
        allow_in_input=True,
        repeat=False,
        disabled=ShortcutState.locked,
        layer_id="dialog",
    )
    assert component.render() == {"name": "Fragment", "props": [], "children": []}
    assert [str(hook) for hook in component._get_all_hooks()] == [
        (
            f"const {STATE} = useStateContext("
            '"reflex___state____state.tests___units___reflex_components_ui___'
            'components___test_shortcuts____shortcut_state", ["locked_rx_state_"])'
        ),
        (
            f'useShortcut("mod+s", {_handler("save")}, {{description: "Save", '
            'scope: "editor", allowInInput: true, repeat: false, when: () => '
            f'!{STATE}.locked_rx_state_, layer: () => document.getElementById("dialog")}});'
        ),
    ]


def test_shortcut_hands_the_key_to_its_handler(ui_plugin: UIPlugin):
    """A handler that takes the key gets the one of UI SDK's keyboard event."""
    component = rx.ui.shortcuts.shortcut(keys="?", on_press=ShortcutState.pressed)
    handler = _handler("pressed", '({ ["key"] : _e?.["key"] })')
    assert [str(hook) for hook in component._get_all_hooks()] == [
        f'useShortcut("?", {handler}, {{}});'
    ]


def test_shortcuts_bind_several_handlers(ui_plugin: UIPlugin):
    """The one-call form binds each keys to its handler, with the options they share."""
    component = rx.ui.shortcuts(
        {"n": ShortcutState.save, "mod+k": ShortcutState.save}, allow_in_input=True
    )
    assert component.render() == {
        "name": "Fragment",
        "props": [],
        "children": [
            {"name": "Fragment", "props": [], "children": []},
            {"name": "Fragment", "props": [], "children": []},
        ],
    }
    assert [str(hook) for hook in component._get_all_hooks()] == [
        f'useShortcut("n", {_handler("save")}, {{allowInInput: true}});',
        f'useShortcut("mod+k", {_handler("save")}, {{allowInInput: true}});',
    ]


def test_shortcut_hint_shows_the_keys_of_the_platform(ui_plugin: UIPlugin):
    """A hint is a ``kbd`` of the text UI SDK formats, named by its ``aria-keyshortcuts``."""
    component = rx.ui.shortcuts.hint(keys="mod+s", id="hint")
    hint = component._hint  # pyright: ignore[reportAttributeAccessIssue]
    assert component.render() == {
        "name": '"kbd"',
        "props": [
            f'"aria-keyshortcuts":{hint}.ariaKeyshortcuts',
            'id:"hint"',
            "ref:ref_hint",
        ],
        "children": [{"contents": f"{hint}.text"}],
    }
    assert [str(hook) for hook in component._get_all_hooks()] == [
        'const ref_hint = useRegisteredRef("ref_hint");',
        f'const {hint} = useShortcutHint("mod+s");',
    ]


def test_shortcut_scope_follows_state(ui_plugin: UIPlugin):
    """A scope is on while state says so, and off once it leaves the page."""
    component = rx.ui.shortcuts.scope(name="editor", active=ShortcutState.editing)
    assert component.render() == {"name": "Fragment", "props": [], "children": []}
    assert [str(hook) for hook in component._get_all_hooks()][1:] == [
        (
            f'useEffect(() => {{ shortcuts.setScope("editor", {STATE}.editing_rx_state_); '
            'return () => shortcuts.setScope("editor", false); }, '
            f'["editor", {STATE}.editing_rx_state_]);'
        )
    ]


def test_shortcuts_import_ui_sdk(ui_plugin: UIPlugin):
    """A page with shortcuts imports UI SDK's hooks from their own entry."""
    component = rx.box(
        rx.ui.shortcuts.shortcut(keys="n", on_press=ShortcutState.save),
        rx.ui.shortcuts.hint(keys="n"),
        rx.ui.shortcuts.scope(name="editor"),
    )
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        SHORTCUTS: [
            ImportVar(tag="useShortcut"),
            ImportVar(tag="useShortcutHint"),
            ImportVar(tag="shortcuts"),
        ],
    }
