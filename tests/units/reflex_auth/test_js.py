"""Tests for the frontend expressions in ``reflex_auth._js``."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from reflex_auth._js import PromiseVar, fetch, get_backend_url
from reflex_base.constants import Templates
from reflex_base.utils.imports import ImportVar

from reflex.vars.base import Var, VarData

NODE = shutil.which("node")

# Runs the compiled fetch the way Reflex runs an ``rx.call_script`` event: with
# only the ``$/utils/state`` names it imports in scope. The session exchange is
# in flight at first, and replaces the client token when it settles.
FETCH_SCRIPT = """
const {expression, names, outcome} = JSON.parse(process.argv[1]);
let token = "old-token";
let settle;
const exchange = new Promise((resolve, reject) => {
  settle = {
    resolve: () => { token = "new-token"; resolve(); },
    reject: () => reject(new Error("Session connection closed")),
  };
});
const state = {getToken: () => token, waitForSession: () => exchange};
const requests = [];
globalThis.fetch = async (url, options) => { requests.push({url, options}); return "ok"; };
const run = new Function(...names, "code", '"use strict"; return eval(code);');
const result = run(...names.map((name) => state[name]), expression);
setImmediate(async () => {
  const before = requests.length;
  settle[outcome]();
  console.log(JSON.stringify({before, result: await result, requests}));
});
"""

STATE_IMPORTS = (ImportVar(tag="getToken"), ImportVar(tag="waitForSession"))

BACKEND_URL_EXPR = (
    '(((path, backendUrl) => new URL(path[0] === "/" ? path.slice(1) : path, '
    'new URL("./", backendUrl)).href)("/api/ping", getBackendURL()))'
)

FETCH_EXPR = (
    "(((url, options) => waitForSession().catch(() => {}).then(() => "
    "fetch(url, {credentials: 'include', ...options, "
    "headers: {...options.headers, 'X-Reflex-Client-Token': getToken()}})))"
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
    assert _imports(promise) == {"$/utils/state": STATE_IMPORTS}


def test_fetch_passes_caller_options_through():
    """Caller options are spread after the defaults so they can override them."""
    promise = fetch("/x", {"method": "POST"})

    assert str(promise) == FETCH_EXPR + '("/x", ({ ["method"] : "POST" })))'


def test_fetch_of_a_backend_url_needs_both_imports():
    """Fetching a backend URL imports the token and the URL helpers."""
    promise = fetch(get_backend_url("/api/ping"))

    assert str(promise) == FETCH_EXPR + f"({BACKEND_URL_EXPR}, ({{  }})))"
    assert _imports(promise) == {
        "$/utils/state": (*STATE_IMPORTS, ImportVar(tag="getBackendURL"))
    }


def test_promise_callbacks_chain_and_keep_their_imports():
    """``then`` / ``catch`` append to the expression and merge var data."""
    on_done = Var("onDone", _var_data=VarData(imports={"$/utils/hooks": ["onDone"]}))
    promise = fetch("/x").then(on_done).catch(Var("onError"))

    assert isinstance(promise, PromiseVar)
    assert str(promise) == FETCH_EXPR + '("/x", ({  }))).then(onDone).catch(onError)'
    assert _imports(promise) == {
        "$/utils/state": STATE_IMPORTS,
        "$/utils/hooks": (ImportVar(tag="onDone"),),
    }


@pytest.mark.skipif(NODE is None, reason="node runs the generated fetch")
@pytest.mark.parametrize(
    ("outcome", "token"),
    [("resolve", "new-token"), ("reject", "old-token")],
    ids=["exchanged", "exchange-failed"],
)
def test_fetch_waits_for_session_exchange(outcome: str, token: str):
    """A request made during the session exchange is sent once it has settled.

    A browser's first visit hydrates before the exchange has set its session
    cookie. A cookie sync sent by then was answered 403, so the browser never
    got the cookie.
    """
    assert NODE is not None
    request = fetch("/data", {"method": "POST", "headers": {"X-Extra": "1"}})
    argument = json.dumps({
        "expression": str(request),
        "names": [field.tag for field in _imports(request)["$/utils/state"]],
        "outcome": outcome,
    })

    completed = subprocess.run(
        [NODE, "-e", FETCH_SCRIPT, argument],
        capture_output=True,
        text=True,
        check=True,
    )

    assert json.loads(completed.stdout) == {
        "before": 0,
        "result": "ok",
        "requests": [
            {
                "url": "/data",
                "options": {
                    "credentials": "include",
                    "method": "POST",
                    "headers": {"X-Extra": "1", "X-Reflex-Client-Token": token},
                },
            }
        ],
    }


def test_fetch_imports_only_names_reflex_exports():
    """Reflex exports every name ``fetch`` imports.

    A missing one fails the production build.
    """
    state_js = Path(Templates.Dirs.WEB_TEMPLATE) / "utils" / "state.js"
    exported = re.findall(
        r"^export (?:async )?(?:const|function) (\w+)",
        state_js.read_text(encoding="utf-8"),
        re.MULTILINE,
    )

    imported = {field.tag for field in _imports(fetch("/data"))["$/utils/state"]}
    assert imported <= set(exported)
