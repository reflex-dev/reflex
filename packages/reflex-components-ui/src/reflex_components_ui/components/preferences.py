"""A preference shown on a ``data-*`` attribute, through ``@ui-sdk/react/preferences``.

UI SDK keeps a value people choose from a list, saves it in local storage,
session storage or a cookie, and puts it on an attribute from the first paint:
on the server it renders a script that applies the saved value before
hydration. CSS styles the page by the attribute.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import ComponentNamespace, field
from reflex_base.components.memoize_helpers import get_memoized_event_triggers
from reflex_base.components.tags import CommonTag
from reflex_base.constants.base import Dirs
from reflex_base.event import (
    EventHandler,
    EventSpec,
    passthrough_event_spec,
    run_script,
)
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData, get_unique_variable_name

from reflex_components_ui.color_scheme import COLOR_SCHEME
from reflex_components_ui.components._group import literal
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.constants import UI_SDK_CORE
from reflex_components_ui.style import StyleError

LiteralPreferenceStorage = Literal["local", "session", "cookie"]

# What a root registers its preference under in `refs`, before its attribute.
_REGISTRY = "__ui_sdk_preference:"

# The function of `@ui-sdk/core` that makes each kind of storage.
_STORAGE = {
    "local": "createLocalStorage",
    "session": "createSessionStorage",
    "cookie": "createCookieStorage",
}


# The attribute of UI SDK's color scheme, which Reflex's color mode keeps.
_COLOR_SCHEME_ATTRIBUTE = "data-color-scheme"

# The options of a preference the color scheme has from the color mode.
_SCHEME_OPTIONS = ("values", "default_value", "global_", "storage", "storage_key")


class PreferencesRoot(SDKPart):
    """Shows one preference on a ``data-*`` attribute, for the page inside it or the whole page.

    It renders an element with ``display: contents``, so it adds no box of
    its own. Nest roots for several preferences.
    """

    library = entry("preferences")

    tag = "Preferences"

    attribute: Var[str] = field(
        doc='The attribute that shows the value, which has to start with "data-", like "data-view".'
    )

    values: Var[Sequence[str]] = field(
        doc="Every value people can choose. A saved value that is not one of them is ignored."
    )

    default_value: Var[str] = field(
        doc="The value before anything is saved, and after a saved value is removed."
    )

    global_: Var[bool] = field(
        doc="Whether the attribute goes on <html>, for a preference the whole page styles by. Otherwise it goes on this element."
    )

    storage: Var[LiteralPreferenceStorage] = field(
        doc='Where the value is kept between visits: "local", "session" or "cookie". Left out, it is not kept.'
    )

    storage_key: Var[str] = field(
        doc="The key the value is kept under: the storage key, or the name of the cookie. The attribute by default."
    )

    nonce: Var[str] = field(
        doc="The nonce your Content Security Policy gives inline scripts, for the script that applies the saved value."
    )

    on_value_change: EventHandler[passthrough_event_spec(str)] = field(
        doc="Fired with the value whenever it changes: restored from storage after hydration, set, or changed in another tab."
    )

    # The props of the preference, which UI SDK takes when it is created.
    _options: ClassVar[tuple[str, ...]] = (
        "attribute",
        "values",
        "default_value",
        "global_",
        "storage",
        "storage_key",
        "on_value_change",
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the root, with the name of the preference it creates.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.

        Raises:
            StyleError: If the attribute is bound to state, or is the color
                scheme, which Reflex's color mode keeps: a second one would
                drift from it.
        """
        attribute = literal(kwargs.get("attribute"))
        if isinstance(attribute, Var):
            msg = (
                f"{self._display_name()}: attribute cannot be bound to state: "  # pyright: ignore[reportAttributeAccessIssue]
                "it names the preference, and events find it by it. Give a "
                'string, like "data-view".'
            )
            raise StyleError(msg)
        if attribute == "class":
            msg = (
                f'{self._display_name()}: attribute "class" holds the class of '  # pyright: ignore[reportAttributeAccessIssue]
                "Reflex's color mode. For the color scheme, use "
                f'attribute="{_COLOR_SCHEME_ATTRIBUTE}".'
            )
            raise StyleError(msg)
        # The color scheme is rx.ui's, kept by the color mode, not a new one.
        self._scheme = attribute == _COLOR_SCHEME_ATTRIBUTE
        if self._scheme:
            given = [
                option.removesuffix("_").replace("_", " ")
                for option in _SCHEME_OPTIONS
                if kwargs.get(option) is not None
            ]
            if given:
                msg = (
                    f"{self._display_name()}: the color scheme takes no "  # pyright: ignore[reportAttributeAccessIssue]
                    f'{" or ".join(given)}: its values are "system", "light" '
                    'and "dark", on <html>, and Reflex\'s color mode keeps it.'
                )
                raise StyleError(msg)
        super()._post_init(*args, **kwargs)
        self._preference = (
            str(COLOR_SCHEME) if self._scheme else get_unique_variable_name()
        )

    def _exclude_props(self) -> list[str]:
        """Keep the options of the preference off the element.

        Returns:
            The props read as styles, and those the preference is created with.
        """
        return [*super()._exclude_props(), *self._options]

    def add_hooks(self) -> list[str | Var]:
        """Create the preference, again when an option bound to state changes, and hand its changes to state.

        Returns:
            The hooks, which call only UI SDK's preference.
        """
        name = self._preference
        attribute = LiteralVar.create(self.attribute)
        if self._scheme:
            return [self._register(attribute), *self._subscribe()]
        key = (
            LiteralVar.create(self.storage_key)
            if self.storage_key is not None
            else attribute
        )
        imports: dict[str, list[ImportVar]] = {
            UI_SDK_CORE: [ImportVar(tag="createPreference")],
            "react": [ImportVar(tag="useMemo"), ImportVar(tag="useEffect")],
        }
        options = [
            f"values: {LiteralVar.create(self.values)!s}",
            f"defaultValue: {LiteralVar.create(self.default_value)!s}",
            f"attribute: {attribute!s}",
        ]
        if self.global_ is not None:
            options.append(f"global: {LiteralVar.create(self.global_)!s}")
        storage = self.storage
        if storage is not None:
            kind = storage._var_value if isinstance(storage, LiteralVar) else None
            if kind is None:
                # A kind bound to state: each function is there to choose from.
                functions = ", ".join(f"{k}: {f}" for k, f in _STORAGE.items())
                imports[UI_SDK_CORE].extend(ImportVar(tag=f) for f in _STORAGE.values())
                options.append(f"storage: ({{{functions}}})[{storage!s}]({key!s})")
            else:
                imports[UI_SDK_CORE].append(ImportVar(tag=_STORAGE[kind]))
                options.append(f"storage: {_STORAGE[kind]}({key!s})")
        values = [
            self.values,
            self.default_value,
            self.global_,
            storage,
            key,
        ]
        bound = [
            Var.create(value)
            for value in values
            if value is not None and Var.create(value)._get_all_var_data() is not None
        ]
        # A new preference for new options: the effects that subscribe to the
        # old one stop hearing it, and the element shows the new one. An
        # option is compared by what it holds: a list around a field of the
        # state is a new array on every render.
        dependencies = ", ".join(f"JSON.stringify({value!s})" for value in bound)
        hooks: list[str | Var] = [
            Var(
                f"const {name} = useMemo(() => createPreference("
                f"{{{', '.join(options)}}}), [{dependencies}]);",
                _var_data=VarData.merge(
                    VarData(imports=imports),
                    *(value._get_all_var_data() for value in bound),
                ),
            )
        ]
        return [*hooks, self._register(attribute), *self._subscribe()]

    def _register(self, attribute: Var) -> Var:
        """Leave the preference where an event finds it to set it, by its attribute.

        Args:
            attribute: The attribute of the preference.

        Returns:
            The hook.
        """
        return Var(
            f"refs[{json.dumps(_REGISTRY)} + {attribute!s}] = {self._preference};",
            _var_data=VarData.merge(
                VarData(imports={f"$/{Dirs.REFS_PATH}": [ImportVar(tag="refs")]}),
                # The scheme's imports, and its hook that hands it the color mode.
                COLOR_SCHEME._get_all_var_data() if self._scheme else None,
            ),
        )

    def _subscribe(self) -> list[Var]:
        """Hand each change of the preference to the root's handler.

        Returns:
            The hook, when the root has a handler.
        """
        if self.event_triggers.get("on_value_change") is None:
            return []
        name = self._preference
        callback = get_memoized_event_triggers(self)["on_value_change"]
        return [
            Var(
                f"useEffect(() => {{ const changed = {callback!s}; "
                f"return {name}.subscribe(() => changed({name}.get().value)); }}, "
                f"[{name}, {callback!s}]);",
                _var_data=callback._get_all_var_data(),
            )
        ]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the root, given the preference it shows.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, without what the hooks create the preference with: the
            change event, and whether it is global.
        """
        tag = super()._render(props)
        tag = tag.set(
            props={
                k: v
                for k, v in tag.props.items()
                if k not in ("onValueChange", "global")
            }
        )
        return tag.add_props(preferences=Var(f"[{self._preference}]"))


def set_preference(attribute: str | Var[str], value: str | Var[str]) -> EventSpec:
    """Set the value of a preference a root on the page shows, and save it.

    Args:
        attribute: The attribute of the preference, like ``"data-view"``.
        value: One of its values.

    Returns:
        The event, which calls UI SDK's ``set`` of the preference.
    """
    preference = Var(
        f"refs[{json.dumps(_REGISTRY)} + {LiteralVar.create(attribute)!s}]",
        _var_data=VarData(imports={f"$/{Dirs.REFS_PATH}": [ImportVar(tag="refs")]}),
    )
    return run_script(
        Var(
            f"{preference!s}?.set({LiteralVar.create(value)!s})",
            _var_data=VarData.merge(
                preference._get_all_var_data(),
                LiteralVar.create(value)._get_all_var_data(),
            ),
        )
    )


class Preferences(ComponentNamespace):
    """A preference shown on a data attribute."""

    root = __call__ = staticmethod(PreferencesRoot.create)
    set = staticmethod(set_preference)


preferences = Preferences()
