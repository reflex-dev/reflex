"""Tests for reflex_components_ui.components.async_options."""

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import Var
from reflex_components_ui.plugin import UIPlugin

import reflex as rx
from tests.units.reflex_components_ui.render import tree

STATE = "tests___units___reflex_components_ui___components___test_async_options____options_state"


class OptionsState(rx.State):
    """Options loaded into state."""

    results: list[str] = []
    status: str = "idle"
    source: str = "/api/cities"

    @rx.event
    def search(self, query: str):
        """Load the options for a text.

        Args:
            query: The text.
        """

    @rx.event
    def more(self):
        """Load the next page."""

    @rx.event
    def track(self, text: str):
        """Follow the text, as an app does beside loading the options.

        Args:
            text: The text.
        """


def test_options_from_a_url_load_through_ui_sdk(ui_plugin: UIPlugin):
    """Options from a URL are UI SDK's hook, which loads the URL against the backend with the text and the page."""
    options = rx.ui.async_options(
        "/api/movies", debounce=300, query="a", immediate=True, min_length=1
    )
    name = str(options.items).removesuffix(".items")
    assert str(options.status) == f"{name}.status"
    assert [str(function) for function in (options.set_query, options.load_more)] == [
        f"{name}.setQuery",
        f"{name}.loadMore",
    ]
    var_data = options.items._get_all_var_data()
    assert var_data is not None
    assert list(var_data.hooks) == [
        (
            f"const {name} = useAsyncOptions(((query, {{ signal, page }}) => {{ "
            'const backend = getBackendURL(); const url = new URL("/api/movies", backend); '
            'url.searchParams.set("query", query); url.searchParams.set("page", String(page)); '
            "const own = url.origin === backend.origin; "
            "return (own ? waitForSession() : Promise.resolve()).then(() => fetch(url, own "
            '? { signal, credentials: "include", headers: { "Reflex-Client-Token": getToken() } } '
            ": { signal })).then((response) => { "
            "if (!response.ok) throw new Error(response.statusText); "
            "return response.json(); }); }), "
            '({ ["debounce"] : 300, ["query"] : "a", ["immediate"] : true, ["minLength"] : 1 }));'
        )
    ]
    assert dict(var_data.imports) == {
        "@ui-sdk/react@0.1.0-beta.17/async-options": (
            ImportVar(tag="useAsyncOptions"),
        ),
        "$/utils/state": (
            ImportVar(tag="getBackendURL"),
            ImportVar(tag="getToken"),
            ImportVar(tag="waitForSession"),
        ),
    }


def test_options_from_a_url_in_state(ui_plugin: UIPlugin):
    """The URL of the options can be bound to state, which the hook reads."""
    options = rx.ui.async_options(OptionsState.source)
    source_data = Var.create(OptionsState.source)._get_all_var_data()
    assert source_data is not None
    name = str(options.items).removesuffix(".items")
    var_data = options.items._get_all_var_data()
    assert var_data is not None
    assert list(var_data.hooks) == [
        (
            f"const {name} = useAsyncOptions(((query, {{ signal, page }}) => {{ "
            "const backend = getBackendURL(); "
            f"const url = new URL(reflex___state____state__{STATE}.source_rx_state_, backend); "
            'url.searchParams.set("query", query); url.searchParams.set("page", String(page)); '
            "const own = url.origin === backend.origin; "
            "return (own ? waitForSession() : Promise.resolve()).then(() => fetch(url, own "
            '? { signal, credentials: "include", headers: { "Reflex-Client-Token": getToken() } } '
            ": { signal })).then((response) => { "
            "if (!response.ok) throw new Error(response.statusText); "
            "return response.json(); }); }), ({  }));"
        ),
        *source_data.hooks,
    ]


def test_a_root_takes_options_from_a_url(ui_plugin: UIPlugin):
    """A root given options from a URL takes the hook's items and status, filters nothing, and loads as the text changes."""
    options = rx.ui.async_options(load=rx.vars.FunctionStringVar("loadCities"))
    name = str(options.items).removesuffix(".items")
    component = rx.ui.combobox.root(options=options)
    assert tree(component.render()) == (
        "UISDKCombobox",
        [
            "filter:false",
            f"items:{name}.items",
            f"onLoadMore:((...args) => ({name}.loadMore(...args)))",
            (
                f"onQueryChange:((_ev_0, _ev_1) => (((...args) => ({name}.setQuery(_ev_0, "
                "({ reason: _ev_1?.reason, source: _ev_1?.source }), ...args)))(_ev_0, _ev_1)))"
            ),
            f"status:{name}.status",
        ],
        [],
    )
    assert list(component._get_all_hooks()) == [
        f"const {name} = useAsyncOptions(loadCities, ({{  }}));"
    ]


def test_a_root_takes_options_from_state(ui_plugin: UIPlugin):
    """A root given options from state takes the state's items and status, and calls its handlers, debounced."""
    options = rx.ui.async_options(
        items=OptionsState.results,
        status=OptionsState.status,
        on_query=OptionsState.search,
        on_load_more=OptionsState.more,
        debounce=300,
    )
    component = rx.ui.autocomplete.root(options=options)
    assert tree(component.render()) == (
        "UISDKAutocomplete",
        [
            "filter:false",
            f"items:reflex___state____state__{STATE}.results_rx_state_",
            (
                'onLoadMore:((...args) => (addEvents([(ReflexEvent("reflex___state____state.'
                f'{STATE}.more", ({{  }}), ({{  }})))], args, ({{  }}))))'
            ),
            (
                'onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("reflex___state____state.'
                f'{STATE}.search", ({{ ["query"] : _ev_0 }}), ({{ ["debounce"] : 300 }})))], '
                "[_ev_0, _ev_1], ({  }))))"
            ),
            f"status:reflex___state____state__{STATE}.status_rx_state_",
        ],
        [],
    )


def test_options_need_one_source():
    """Options are loaded from one source: a URL, a loader or the items of state with their handler."""
    message = (
        "rx.ui.async_options: give it one source of options: a url, a load "
        "function, or the items of state with on_query."
    )
    with pytest.raises(ValueError) as error:
        rx.ui.async_options()
    assert str(error.value) == message
    with pytest.raises(ValueError) as error:
        rx.ui.async_options("/api", items=OptionsState.results)
    assert str(error.value) == message
    with pytest.raises(ValueError) as error:
        rx.ui.async_options(items=OptionsState.results)
    assert (
        str(error.value)
        == "rx.ui.async_options: options from state need on_query, the event handler that loads them."
    )


def test_a_handler_of_the_app_runs_beside_the_loader_of_a_url(ui_plugin: UIPlugin):
    """An app's handler of the event that loads the options runs after the loader, which still runs."""
    options = rx.ui.async_options(load=rx.vars.FunctionStringVar("loadMovies"))
    name = str(options.items).removesuffix(".items")
    component = rx.ui.autocomplete(options, on_value_change=OptionsState.track)
    (change,) = [
        prop
        for prop in tree(component.render())[1]
        if prop.startswith("onValueChange:")
    ]
    assert change == (
        f"onValueChange:((_ev_0, _ev_1) => {{(((...args) => ({name}.setQuery(_ev_0, "
        "({ reason: _ev_1?.reason, source: _ev_1?.source }), ...args)))(_ev_0, _ev_1));"
        '(addEvents([(ReflexEvent("reflex___state____state.'
        f'{STATE}.track", ({{ ["text"] : _ev_0 }}), ({{  }})))], [_ev_0, _ev_1], ({{  }})));}})'
    )


def test_a_handler_of_the_app_runs_beside_the_loader_of_state(ui_plugin: UIPlugin):
    """An app's handler of the text of a combobox runs beside the handler that loads its options."""
    options = rx.ui.async_options(
        items=OptionsState.results, on_query=OptionsState.search
    )
    component = rx.ui.combobox.root(options=options, on_query_change=OptionsState.track)
    (change,) = [
        prop
        for prop in tree(component.render())[1]
        if prop.startswith("onQueryChange:")
    ]
    assert change == (
        "onQueryChange:((_ev_0, _ev_1) => {(addEvents([(ReflexEvent("
        f'"reflex___state____state.{STATE}.search", ({{ ["query"] : _ev_0 }}), ({{  }})))], '
        "[_ev_0, _ev_1], ({  })));(addEvents([(ReflexEvent("
        f'"reflex___state____state.{STATE}.track", ({{ ["text"] : _ev_0 }}), ({{  }})))], '
        "[_ev_0, _ev_1], ({  })));})"
    )


def test_options_from_state_debounce_only_an_event_handler():
    """Options from state wait for typing to pause only with an event handler, which has a debounce."""
    with pytest.raises(TypeError) as error:
        rx.ui.async_options(
            items=OptionsState.results,
            on_query=lambda query: OptionsState.search(query),  # pyright: ignore[reportArgumentType]
            debounce=300,
        )
    assert str(error.value) == (
        "rx.ui.async_options: debounce needs on_query to be an event handler, "
        "such as State.search, which it debounces; debounce a lambda or a list "
        "of events yourself with rx.event(...).debounce()."
    )
