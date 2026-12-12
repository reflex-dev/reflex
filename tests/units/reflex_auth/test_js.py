"""Tests for the frontend expressions in ``reflex_auth._js``."""

from reflex_auth._js import PromiseVar, fetch, get_backend_url
from reflex_base.utils.imports import ImportVar

from reflex.vars.base import Var, VarData

BACKEND_URL_EXPR = (
    '(((path, backendUrl) => new URL(path[0] === "/" ? path.slice(1) : path, '
    'new URL("./", backendUrl)).href)("/api/ping", getBackendURL()))'
)

FETCH_EXPR = (
    "(((url, options) => fetch(url, {credentials: 'include', ...options, "
    "headers: {...options.headers, 'X-Reflex-Client-Token': getToken()}}))"
)


def _imports(var: Var) -> dict[str, tuple[ImportVar, ...]]:
    """The imports a var needs, by library."""
    var_data = var._get_all_var_data()
    assert var_data is not None
    return dict(var_data.imports)


def test_get_backend_url_resolves_against_the_backend_directory():
    """The path is resolved by the browser, importing ``getBackendURL``."""
    url = get_backend_url("/api/ping")

    assert str(url) == BACKEND_URL_EXPR
    assert url._var_type is str
    assert _imports(url) == {"$/utils/state": (ImportVar(tag="getBackendURL"),)}


def test_fetch_sends_the_client_token_and_cookies():
    """``fetch`` includes credentials and the client-token header by default."""
    promise = fetch("/x")

    assert isinstance(promise, PromiseVar)
    assert str(promise) == FETCH_EXPR + '("/x", ({  })))'
    assert _imports(promise) == {"$/utils/state": (ImportVar(tag="getToken"),)}


def test_fetch_passes_caller_options_through():
    """Caller options are spread after the defaults so they can override them."""
    promise = fetch("/x", {"method": "POST"})

    assert str(promise) == FETCH_EXPR + '("/x", ({ ["method"] : "POST" })))'


def test_fetch_of_a_backend_url_needs_both_imports():
    """Fetching a backend URL imports the token and the URL helpers."""
    promise = fetch(get_backend_url("/api/ping"))

    assert str(promise) == FETCH_EXPR + f"({BACKEND_URL_EXPR}, ({{  }})))"
    assert _imports(promise) == {
        "$/utils/state": (ImportVar(tag="getToken"), ImportVar(tag="getBackendURL"))
    }


def test_promise_callbacks_chain_and_keep_their_imports():
    """``then`` / ``catch`` append to the expression and merge var data."""
    on_done = Var("onDone", _var_data=VarData(imports={"$/utils/hooks": ["onDone"]}))
    promise = fetch("/x").then(on_done).catch(Var("onError"))

    assert isinstance(promise, PromiseVar)
    assert str(promise) == FETCH_EXPR + '("/x", ({  }))).then(onDone).catch(onError)'
    assert _imports(promise) == {
        "$/utils/state": (ImportVar(tag="getToken"),),
        "$/utils/hooks": (ImportVar(tag="onDone"),),
    }
