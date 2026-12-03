"""Options a combobox, an autocomplete or a command list loads as the user types.

``rx.ui.async_options`` gives a list its options from one of two sources:

- a URL that answers with JSON, such as an API route of the app: UI SDK's
  ``useAsyncOptions`` loads it in the browser, waits for typing to pause,
  cancels the request a newer one replaces, keeps the previous results while
  loading, and asks for the next page at the end of the list;
- Reflex state: an event handler loads the results for the text into a state
  var, which the list shows.

Either way it is passed as ``options=`` to the root of the list, or in place
of the items of its one-call form, which sets the list's ``items``,
``status``, ``filter=False`` and the events that load more.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from typing import Any

from reflex_base.constants import Dirs
from reflex_base.event import EventHandler, EventSpec, EventType
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData, get_unique_variable_name
from reflex_base.vars.function import FunctionStringVar, FunctionVar

from reflex_components_ui.components._sdk import entry

_HOOK = entry("async-options")

# What loads a URL for the text and the page: the URL resolves against the
# backend, so an API route of the app is reached by its path. A request to
# the app's own backend is authorized as the app's uploads are, by the
# session cookie and the client token, once the session is set up; a URL of
# another origin gets neither.
_FETCH = (
    "((query, {{ signal, page }}) => {{ const backend = getBackendURL(); "
    "const url = new URL({url}, backend); "
    'url.searchParams.set("query", query); url.searchParams.set("page", String(page)); '
    "const own = url.origin === backend.origin; "
    "return (own ? waitForSession() : Promise.resolve()).then(() => fetch(url, own "
    '? {{ signal, credentials: "include", headers: {{ "Reflex-Client-Token": getToken() }} }} '
    ": {{ signal }})).then((response) => {{ "
    "if (!response.ok) throw new Error(response.statusText); "
    "return response.json(); }}); }})"
)


@dataclasses.dataclass(frozen=True)
class AsyncOptions:
    """Options loaded as the user types, which the root of a list takes as ``options=``.

    Attributes:
        items: The options loaded so far: strings, or dicts of a ``value``
            and a ``label``.
        status: ``"idle"``, ``"loading"`` while a request is pending, or
            ``"error"`` after one failed.
        set_query: Loads the options for a text: what the list calls as the
            text changes.
        load_more: Loads the next page: what the list calls at its end.
    """

    items: Var
    status: Var | None
    set_query: Any
    load_more: Any = None

    # Whether the options live in a hook in the browser, whose Vars no
    # element but the root may read: the list then renders the options from
    # its own state.
    in_browser: bool = False

    def props(self, query_trigger: str) -> dict[str, Any]:
        """Get the props a root takes from the options.

        Args:
            query_trigger: The event of the root that fires as the text
                changes, such as ``on_query_change``.

        Returns:
            The items, the status, no filtering of its own, and the events
            that load the options.
        """
        props: dict[str, Any] = {
            "items": self.items,
            "filter": False,
            query_trigger: self.set_query,
        }
        if self.status is not None:
            props["status"] = self.status
        if self.load_more is not None:
            props["on_load_more"] = self.load_more
        return props


def async_options(
    url: str | Var[str] | None = None,
    *,
    load: Var | None = None,
    items: Var[Sequence[Any]] | Sequence[Any] | None = None,
    status: Var[str] | str | None = None,
    on_query: EventType[str] | None = None,
    on_load_more: EventType[()] | None = None,
    debounce: int | None = None,
    query: str | None = None,
    immediate: bool | None = None,
    min_length: int | None = None,
) -> AsyncOptions:
    """Load the options of a list as the user types, from a URL or from state.

    From a URL: ``rx.ui.async_options("/api/movies", debounce=300)`` loads
    ``/api/movies?query=...&page=0`` from the backend, with the browser's
    session when the URL is the app's own backend, which answers with a
    list of options, or ``{"items": [...], "hasMore": true}`` for one page of
    several. An option is a string, or a dict of a ``value`` and a ``label``.

    From state: ``rx.ui.async_options(items=State.results,
    status=State.status, on_query=State.search)`` calls ``State.search``
    with the text, which sets ``State.results``.

    Args:
        url: The URL that answers with the options, resolved against the
            backend: the path of an API route of the app, or a whole URL.
        load: In place of a URL, a JavaScript function of the text and of
            ``{signal, page}`` that returns a Promise of the options.
        items: From state, the Var of the options.
        status: From state, the Var of the status: ``"idle"``,
            ``"loading"`` or ``"error"``.
        on_query: From state, the event handler that loads the options for
            the text.
        on_load_more: From state, the event handler that loads the next page.
        debounce: How long typing must pause before the options load, in
            milliseconds. From a URL, 200 by default.
        query: From a URL, the text loaded first. Give the root the same
            ``default_query``.
        immediate: From a URL, whether the options load as soon as the page
            does. On a first visit that load can run before the browser's
            session is set up, so a route that checks it refuses that load.
        min_length: From a URL, how many characters the text needs before
            anything loads. Shorter text clears the options.

    Returns:
        The options, which the root of a combobox, an autocomplete or a
        command list takes as ``options=``.

    Raises:
        ValueError: If neither a URL, a loader nor items are given, or
            several of them are.
        TypeError: If options from state are debounced and their handler
            is not an event handler.
    """
    sources = sum(source is not None for source in (url, load, items))
    if sources != 1:
        msg = (
            "rx.ui.async_options: give it one source of options: a url, a "
            "load function, or the items of state with on_query."
        )
        raise ValueError(msg)
    if items is not None:
        if on_query is None:
            msg = "rx.ui.async_options: options from state need on_query, the event handler that loads them."
            raise ValueError(msg)
        if debounce is not None:
            if not isinstance(on_query, (EventHandler, EventSpec)):
                msg = (
                    "rx.ui.async_options: debounce needs on_query to be an event "
                    "handler, such as State.search, which it debounces; debounce a "
                    "lambda or a list of events yourself with "
                    "rx.event(...).debounce()."
                )
                raise TypeError(msg)
            on_query = on_query.debounce(debounce)
        return AsyncOptions(
            items=Var.create(items),
            status=None if status is None else Var.create(status),
            set_query=on_query,
            load_more=on_load_more,
        )
    loader = (
        load
        if load is not None
        else Var(
            _FETCH.format(url=LiteralVar.create(url)),
            _var_data=LiteralVar.create(url)._get_all_var_data(),
        )
    )
    options = {
        key: value
        for key, value in (
            ("debounce", debounce),
            ("query", query),
            ("immediate", immediate),
            ("minLength", min_length),
        )
        if value is not None
    }
    name = get_unique_variable_name()
    hook = VarData(
        hooks={
            f"const {name} = useAsyncOptions({loader!s}, {LiteralVar.create(options)!s});": None
        },
        imports={
            _HOOK: [ImportVar(tag="useAsyncOptions")],
            f"$/{Dirs.STATE_PATH}": [
                ImportVar(tag="getBackendURL"),
                ImportVar(tag="getToken"),
                ImportVar(tag="waitForSession"),
            ],
        },
    )
    hook = VarData.merge(hook, loader._get_all_var_data()) or hook

    def member(attribute: str) -> Var:
        """Read a value the hook returns.

        Args:
            attribute: The key of the value, such as ``"items"``.

        Returns:
            The value, which brings the hook with it.
        """
        return Var(f"{name}.{attribute}", _var_data=hook)

    def function(attribute: str) -> FunctionVar:
        """Read a function the hook returns.

        Args:
            attribute: The key of the function, such as ``"setQuery"``.

        Returns:
            The function, which brings the hook with it.
        """
        return FunctionStringVar(f"{name}.{attribute}", _var_data=hook)

    return AsyncOptions(
        items=member("items"),
        status=member("status"),
        set_query=function("setQuery"),
        load_more=function("loadMore"),
        in_browser=True,
    )
