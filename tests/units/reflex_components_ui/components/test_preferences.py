"""Tests for reflex_components_ui.components.preferences."""

import hashlib

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

PREFERENCES = "@ui-sdk/react@0.1.0-beta.17/preferences"
CORE = "@ui-sdk/core@0.1.0-beta.17"


class PreferenceState(rx.State):
    """What a preference is bound to."""

    kind: str = "local"
    views: list[str] = ["list", "grid"]
    fallback: str = "list"
    attribute: str = "data-view"

    @rx.event
    def set_view(self, view: str):
        """Follow the preference.

        Args:
            view: Its value.
        """


def test_preferences(ui_plugin: UIPlugin):
    """The root creates UI SDK's preference, registers it, and hands its changes to state.

    Its options reach ``createPreference``, not the element, which renders
    ``Preferences`` with it, its nonce and its other attributes.
    """
    component = rx.ui.preferences.root(
        rx.el.ul("files"),
        attribute="data-view",
        values=["list", "grid"],
        default_value="list",
        global_=True,
        storage="cookie",
        storage_key="view",
        nonce="abc",
        on_value_change=PreferenceState.set_view,
        id="view",
    )
    name = component._preference  # pyright: ignore[reportAttributeAccessIssue]
    assert component.render() == {
        "name": "UISDKPreferences",
        "props": ['id:"view"', 'nonce:"abc"', f"preferences:[{name}]", "ref:ref_view"],
        "children": [
            {"name": '"ul"', "props": [], "children": [{"contents": '"files"'}]}
        ],
    }
    handler = (
        '((_ev_0) => (addEvents([(ReflexEvent("reflex___state____state.tests___'
        "units___reflex_components_ui___components___test_preferences____"
        'preference_state.set_view", ({ ["view"] : _ev_0 }), ({  })))], [_ev_0], '
        "({  }))))"
    )
    # Reflex names the memoized callback after the hash of its code.
    callback = f"on_value_change_{hashlib.md5(handler.encode()).hexdigest()}"
    assert [str(hook) for hook in component._get_all_hooks()] == [
        'const ref_view = useRegisteredRef("ref_view");',
        (
            # Every option is known while compiling: it is created once.
            f"const {name} = useMemo(() => createPreference({{values: "
            '["list", "grid"], defaultValue: "list", attribute: "data-view", '
            'global: true, storage: createCookieStorage("view")}), []);'
        ),
        f'refs["__ui_sdk_preference:" + "data-view"] = {name};',
        f"const {callback} = useCallback({handler}, [])",
        (
            f"useEffect(() => {{ const changed = {callback}; return {name}.subscribe("
            f"() => changed({name}.get().value)); }}, [{name}, {callback}]);"
        ),
    ]


def test_preferences_storage_bound_to_state(ui_plugin: UIPlugin):
    """A kind of storage bound to state chooses among UI SDK's, each imported.

    The preference is created again when the kind changes.
    """
    component = rx.ui.preferences.root(
        attribute="data-view",
        values=["list", "grid"],
        default_value="list",
        storage=PreferenceState.kind,  # pyright: ignore[reportArgumentType]
    )
    name = component._preference  # pyright: ignore[reportAttributeAccessIssue]
    assert [str(hook) for hook in component._get_all_hooks()][1:] == [
        (
            f"const {name} = useMemo(() => createPreference({{values: "
            '["list", "grid"], defaultValue: "list", attribute: "data-view", storage: '
            "({local: createLocalStorage, session: createSessionStorage, cookie: "
            "createCookieStorage})[reflex___state____state__tests___units___"
            "reflex_components_ui___components___test_preferences____preference_state"
            '.kind_rx_state_]("data-view")}), [JSON.stringify('
            "reflex___state____state__tests___units___"
            "reflex_components_ui___components___test_preferences____preference_state"
            ".kind_rx_state_)]);"
        ),
        f'refs["__ui_sdk_preference:" + "data-view"] = {name};',
    ]
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        CORE: [
            ImportVar(tag=None, render=False),
            ImportVar(tag="createPreference"),
            ImportVar(tag="createLocalStorage"),
            ImportVar(tag="createSessionStorage"),
            ImportVar(tag="createCookieStorage"),
        ],
        PREFERENCES: [ImportVar(tag="Preferences", alias="UISDKPreferences")],
    }


def test_preferences_set(ui_plugin: UIPlugin):
    """Setting a preference calls UI SDK's ``set`` of the one a root registered."""
    event = rx.ui.preferences.set("data-view", "grid")
    assert str(event.args[0][1]) == (
        '(() => refs["__ui_sdk_preference:" + "data-view"]?.set("grid"))'
    )


def test_preferences_refuse_the_class_of_the_color_mode(ui_plugin: UIPlugin):
    """``class`` is where Reflex's color mode puts its own class: no preference keeps it."""
    with pytest.raises(StyleError) as error:
        rx.ui.preferences.root(
            attribute="class", values=["light", "dark"], default_value="light"
        )
    assert str(error.value) == (
        'rx.ui.preferences.root: attribute "class" holds the class of Reflex\'s '
        'color mode. For the color scheme, use attribute="data-color-scheme".'
    )


def test_preferences_show_the_color_scheme_of_the_color_mode(ui_plugin: UIPlugin):
    """``data-color-scheme`` is the scheme Reflex's color mode keeps, not a preference of its own.

    The root shows rx.ui's color scheme, registers it for ``set``, and hands
    its changes to state: setting it sets the color mode, and a change of the
    color mode reaches the handler.
    """
    component = rx.ui.preferences.root(
        attribute="data-color-scheme",
        on_value_change=PreferenceState.set_view,
        id="scheme",
    )
    assert component.render() == {
        "name": "UISDKPreferences",
        "props": ['id:"scheme"', "preferences:[reflexUIColorScheme]", "ref:ref_scheme"],
        "children": [],
    }
    handler = (
        '((_ev_0) => (addEvents([(ReflexEvent("reflex___state____state.tests___'
        "units___reflex_components_ui___components___test_preferences____"
        'preference_state.set_view", ({ ["view"] : _ev_0 }), ({  })))], [_ev_0], '
        "({  }))))"
    )
    callback = f"on_value_change_{hashlib.md5(handler.encode()).hexdigest()}"
    assert [str(hook) for hook in component._get_all_hooks()] == [
        'const ref_scheme = useRegisteredRef("ref_scheme");',
        "useReflexColorMode(useContext(ColorModeContext));",
        'refs["__ui_sdk_preference:" + "data-color-scheme"] = reflexUIColorScheme;',
        f"const {callback} = useCallback({handler}, [])",
        (
            f"useEffect(() => {{ const changed = {callback}; return "
            "reflexUIColorScheme.subscribe(() => changed(reflexUIColorScheme.get()"
            f".value)); }}, [reflexUIColorScheme, {callback}]);"
        ),
    ]
    imports = component._get_all_imports()
    assert imports["$/reflex-ui/color-scheme.js"] == [
        ImportVar(tag="colorScheme", alias="reflexUIColorScheme"),
        ImportVar(tag="useReflexColorMode"),
    ]
    assert CORE not in [
        module
        for module, names in imports.items()
        if ImportVar(tag="createPreference") in names
    ]
    assert str(rx.ui.preferences.set("data-color-scheme", "dark").args[0][1]) == (
        '(() => refs["__ui_sdk_preference:" + "data-color-scheme"]?.set("dark"))'
    )


def test_preferences_color_scheme_takes_no_options(ui_plugin: UIPlugin):
    """The scheme's values, place and storage are the color mode's: none is given."""
    with pytest.raises(StyleError) as error:
        rx.ui.preferences.root(
            attribute="data-color-scheme",
            values=["light", "dark"],
            storage="local",
        )
    assert str(error.value) == (
        "rx.ui.preferences.root: the color scheme takes no values or storage: its "
        'values are "system", "light" and "dark", on <html>, and Reflex\'s color '
        "mode keeps it."
    )


def test_preferences_options_bound_to_state_create_it_again(ui_plugin: UIPlugin):
    """The values and the default bound to state create the preference again when they change."""
    component = rx.ui.preferences.root(
        attribute="data-view",
        values=PreferenceState.views,
        default_value=PreferenceState.fallback,
    )
    name = component._preference  # pyright: ignore[reportAttributeAccessIssue]
    state = (
        "reflex___state____state__tests___units___reflex_components_ui___"
        "components___test_preferences____preference_state"
    )
    # Each bound field reads the state, in lines the compiler merges.
    assert [str(hook) for hook in component._get_all_hooks()][2:] == [
        (
            f"const {name} = useMemo(() => createPreference({{values: "
            f"{state}.views_rx_state_, defaultValue: {state}.fallback_rx_state_, "
            f'attribute: "data-view"}}), [JSON.stringify({state}.views_rx_state_), '
            f"JSON.stringify({state}.fallback_rx_state_)]);"
        ),
        f'refs["__ui_sdk_preference:" + "data-view"] = {name};',
    ]


def test_preferences_depend_on_what_their_options_hold(ui_plugin: UIPlugin):
    """A list built around a state field is a new array each render: the preference depends on its contents.

    Otherwise it would be created again on every render.
    """
    component = rx.ui.preferences.root(
        attribute="data-view",
        values=["list", PreferenceState.fallback],
        default_value="list",
    )
    name = component._preference  # pyright: ignore[reportAttributeAccessIssue]
    state = (
        "reflex___state____state__tests___units___reflex_components_ui___"
        "components___test_preferences____preference_state"
    )
    assert [str(hook) for hook in component._get_all_hooks()][1:] == [
        (
            f"const {name} = useMemo(() => createPreference({{values: "
            f'["list", {state}.fallback_rx_state_], defaultValue: "list", '
            f'attribute: "data-view"}}), [JSON.stringify(["list", '
            f"{state}.fallback_rx_state_])]);"
        ),
        f'refs["__ui_sdk_preference:" + "data-view"] = {name};',
    ]


def test_preferences_refuse_an_attribute_bound_to_state(ui_plugin: UIPlugin):
    """The attribute names the preference, so it is known while compiling."""
    with pytest.raises(StyleError) as error:
        rx.ui.preferences.root(
            attribute=PreferenceState.attribute,
            values=["list", "grid"],
            default_value="list",
        )
    assert str(error.value) == (
        "rx.ui.preferences.root: attribute cannot be bound to state: it names "
        'the preference, and events find it by it. Give a string, like "data-view".'
    )
