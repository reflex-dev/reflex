"""Keyboard shortcuts bound to event handlers, through ``@ui-sdk/react/shortcuts``.

UI SDK registers a shortcut in the one set a page shares: it matches the keys,
``mod`` being Command on Apple platforms and Control elsewhere, leaves plain
keys to a text field, pauses page shortcuts under a modal and lets the
topmost popup win. An element here only calls its hooks.
"""

from __future__ import annotations

from typing import Any, ClassVar

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, key_event
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData, get_unique_variable_name
from reflex_components_core.base.bare import Bare

from reflex_components_ui.base import UIComponent
from reflex_components_ui.components._sdk import entry
from reflex_components_ui.constants import UI_SDK_CORE

_LIBRARY = entry("shortcuts")


def _hook(name: str, call: str, *values: Any) -> Var:
    """Write a hook of UI SDK's shortcuts, with what its values need.

    Args:
        name: The export of the entry the hook calls.
        call: The statement.
        *values: The Vars the statement reads.

    Returns:
        The hook.
    """
    return Var(
        call,
        _var_data=VarData.merge(
            VarData(imports={_LIBRARY: [ImportVar(tag=name)]}),
            *(Var.create(value)._get_all_var_data() for value in values),
        ),
    )


class NoElement(UIComponent):
    """What renders no element of its own: a fragment of its children."""

    library = "react"

    tag = "Fragment"

    _is_tag_in_global_scope: ClassVar[bool] = False

    lib_dependencies: list[str] = [UI_SDK_CORE]


class Shortcut(NoElement):
    """Runs an event handler when its keys are pressed, while it is in the page."""

    keys: Var[str] = field(
        doc='The keys, joined with "+", like "mod+k", "shift+?" or "escape". mod is Command on Apple platforms and Control elsewhere.'
    )

    description: Var[str] = field(
        doc="What the shortcut does, for a help screen that lists the shortcuts."
    )

    scope: Var[str] = field(
        doc='A named scope, like "editor": the shortcut runs only while rx.ui.shortcuts.scope turns it on.'
    )

    allow_in_input: Var[bool] = field(
        doc="Whether it runs while focus is in a text field. Shortcuts with Command, Control or Option always do."
    )

    repeat: Var[bool] = field(
        doc="Whether it runs again while the keys are held down, like j moving through a list."
    )

    disabled: Var[bool] = field(
        doc="Whether the shortcut is off: UI SDK checks it each time the keys are pressed."
    )

    layer_id: Var[str] = field(
        doc="The id of an element inside a popup, such as a dialog's content: the shortcut belongs to that popup, and runs only while it is open, over a modal too."
    )

    on_press: EventHandler[key_event] = field(
        doc="Fired when the keys are pressed, with the key and the modifiers held."
    )

    def _exclude_props(self) -> list[str]:
        """Keep the options of the shortcut off the fragment.

        Returns:
            The props read as styles, and those UI SDK's hook takes.
        """
        return [
            *super()._exclude_props(),
            "keys",
            "description",
            "scope",
            "allow_in_input",
            "repeat",
            "disabled",
            "layer_id",
            "on_press",
        ]

    def add_hooks(self) -> list[str | Var]:
        """Register the shortcut with UI SDK while the element is in the page.

        Returns:
            The call of ``useShortcut``.
        """
        handler = self.event_triggers.get("on_press")
        options: dict[str, Any] = {}
        for prop, name in (
            ("description", "description"),
            ("scope", "scope"),
            ("allow_in_input", "allowInInput"),
            ("repeat", "repeat"),
        ):
            value = getattr(self, prop, None)
            if value is not None:
                options[name] = value
        parts = [
            f"{name}: {LiteralVar.create(value)!s}" for name, value in options.items()
        ]
        if self.disabled is not None:
            parts.append(f"when: () => !{self.disabled!s}")
        if self.layer_id is not None:
            parts.append(f"layer: () => document.getElementById({self.layer_id!s})")
        callback = "(() => {})" if handler is None else str(LiteralVar.create(handler))
        return [
            _hook(
                "useShortcut",
                f"useShortcut({self.keys!s}, {callback}, {{{', '.join(parts)}}});",
                *options.values(),
                *(
                    value
                    for value in (handler, self.keys, self.disabled, self.layer_id)
                    if value is not None
                ),
            )
        ]


class ShortcutHint(UIComponent):
    """The keys of a shortcut as this platform writes them, like ⌘S or Ctrl+S."""

    tag = "kbd"

    keys: Var[str] = field(doc='The keys, as a shortcut takes them, like "mod+s".')

    def _post_init(self, *args, **kwargs):
        """Initialize the hint, with the name of the hook's result.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        self._hint = get_unique_variable_name()

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the hint, which shows the keys UI SDK formats.

        Args:
            *children: Nothing: the hint shows the keys.
            **props: The properties of the hint.

        Returns:
            The hint.
        """
        hint = super().create(**props)
        hint.children = [Bare.create(Var(f"{hint._hint}.text", _var_type=str))]  # pyright: ignore[reportAttributeAccessIssue]
        return hint

    def _exclude_props(self) -> list[str]:
        """Keep the keys off the element.

        Returns:
            The props read as styles, and the keys.
        """
        return [*super()._exclude_props(), "keys"]

    def add_hooks(self) -> list[str | Var]:
        """Format the keys for this platform, the same on the server and on hydration.

        Returns:
            The call of ``useShortcutHint``.
        """
        return [
            _hook(
                "useShortcutHint",
                f"const {self._hint} = useShortcutHint({self.keys!s});",
                self.keys,
            )
        ]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the hint, which names the shortcut to assistive technology.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with UI SDK's ``aria-keyshortcuts`` for the keys.
        """
        return (
            super()
            ._render(props)
            .add_props(**{"aria-keyshortcuts": Var(f"{self._hint}.ariaKeyshortcuts")})
        )


class ShortcutScope(NoElement):
    """Turns a named scope of shortcuts on while it is active and in the page."""

    name: Var[str] = field(doc="The scope, as the shortcuts that run in it name it.")

    active: Var[bool] = field(
        default=LiteralVar.create(True),
        doc="Whether the scope is on. It turns off when the element leaves the page.",
    )

    def _exclude_props(self) -> list[str]:
        """Keep the scope off the fragment.

        Returns:
            The props read as styles, the name and whether it is on.
        """
        return [*super()._exclude_props(), "name", "active"]

    def add_hooks(self) -> list[str | Var]:
        """Turn the scope on and off with UI SDK's shared shortcuts.

        Returns:
            The effect that sets the scope.
        """
        name, active = self.name, self.active
        return [
            _hook(
                "shortcuts",
                f"useEffect(() => {{ shortcuts.setScope({name!s}, {active!s}); "
                f"return () => shortcuts.setScope({name!s}, false); }}, "
                f"[{name!s}, {active!s}]);",
                name,
                active,
                Var(
                    "",
                    _var_data=VarData(imports={"react": [ImportVar(tag="useEffect")]}),
                ),
            )
        ]


def bind_shortcuts(bindings: dict[str, Any], **props: Any) -> Component:
    """Bind several shortcuts to event handlers at once.

    Args:
        bindings: Each shortcut's keys, like ``"mod+k"``, and the event
            handler it runs.
        **props: The options every shortcut takes, such as ``scope``.

    Returns:
        A fragment of the shortcuts.
    """
    return NoElement.create(
        *(
            Shortcut.create(keys=keys, on_press=handler, **props)
            for keys, handler in bindings.items()
        )
    )


class Shortcuts(ComponentNamespace):
    """Keyboard shortcuts bound to event handlers."""

    __call__ = staticmethod(bind_shortcuts)
    shortcut = staticmethod(Shortcut.create)
    hint = staticmethod(ShortcutHint.create)
    scope = staticmethod(ShortcutScope.create)


shortcuts = Shortcuts()
