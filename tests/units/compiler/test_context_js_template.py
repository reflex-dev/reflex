"""Regression tests for the generated context.js frontend template."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from reflex_base.compiler.templates import InternalNames, context_template
from reflex_base.constants import Templates

requires_node = pytest.mark.skipif(shutil.which("node") is None, reason="node missing")

# Stand-ins for the modules context.js imports, keyed by the specifier they
# replace. Server tests fail if a client-only hook runs without a dispatcher.
_STUB_MODULES = {
    "react": """
const hook = (name) => () => {
  throw new Error(`${name} called while rendering on the server`);
};
export const useContext = hook("useContext");
export const useCallback = hook("useCallback");
export const useSyncExternalStore = hook("useSyncExternalStore");
export const useMemo = hook("useMemo");
export const useReducer = hook("useReducer");
export const useRef = hook("useRef");
export const useState = hook("useState");
export const useEffect = hook("useEffect");
export const useLayoutEffect = hook("useLayoutEffect");
export const createElement = (type, props, ...children) => ({
  type,
  props: {
    ...props,
    children: children.length
      ? children.length === 1 ? children[0] : children
      : props?.children,
  },
});
export const createContext = (value) => {
  const context = { defaultValue: value };
  context.Provider = context;
  return context;
};
""",
    "$/utils/state": """
export const applyDelta = () => {};
export const ReflexEvent = () => ({});
export const hydrateClientStorage = () => ({});
export const useEventLoop = () => [];
export const refs = {};
""",
    "$/utils/context-registry": """
export const ColorModeContext = {};
export const UploadFilesContext = {};
export const DispatchContext = {};
export const EventLoopContext = {};
export const StateStoreContext = { name: "StateStoreContext" };
StateStoreContext.Provider = StateStoreContext;
export const useStateContext = () => ({});
export const registerApp = () => {};
export const eventLoop = {};
""",
    "@emotion/react": "export const jsx = () => null;\n",
}

# Renders ``StateProvider`` around a leaf and resolves its fixed-depth wrapper.
_SERVER_RENDER_DRIVER = """
import { pathToFileURL } from "node:url";
const mod = await import(pathToFileURL(process.argv[2]).href);
const leaf = { leaf: true };
const levels = [];
let node = mod.StateProvider({ children: leaf });
while (node !== leaf) {
  if (typeof node.type === "function") {
    levels.push({ component: node.type.name });
    node = node.type(node.props);
  } else if (node.type === mod.DispatchContext) {
    levels.push({ context: "DispatchContext" });
    node = node.props.children;
  } else if (node.type === mod.StateStoreContext) {
    const store = node.props.value;
    levels.push({
      context: "StateStoreContext",
      first: store.getSnapshot(process.argv[3]),
      last: store.getSnapshot(process.argv[4]),
    });
    node = node.props.children;
  } else {
    throw new Error("unexpected provider in state tree");
  }
}
process.stdout.write(JSON.stringify(levels));
"""

# Reports the string exports of the context module, what it registers (a
# function by its name), and the events it builds on load and on connect.
_INTERNAL_EVENTS_DRIVER = """
const mod = await import("./context.mjs");
const { app } = await import("./_utils_context-registry.mjs");
const named = (value) => (typeof value === "function" ? value.name : value);
process.stdout.write(JSON.stringify({
  strings: Object.fromEntries(
    Object.entries(mod).filter(([, value]) => typeof value === "string"),
  ),
  registered: Object.fromEntries(
    Object.entries(app).map(([key, value]) => [key, named(value)]),
  ),
  onLoad: mod.onLoadInternalEvent(),
  initial: mod.initialEvents(true),
}));
"""


def _write_stubbed_module(tmp_path: Path, rendered: str, stubs: dict[str, str]) -> Path:
    """Write the context module as context.mjs, importing stubs for its dependencies.

    Args:
        tmp_path: The directory to write the modules to.
        rendered: The rendered context module.
        stubs: Stand-in module sources, keyed by the specifier they replace.

    Returns:
        The path of the context module.
    """
    for specifier, source in stubs.items():
        stub = tmp_path / (specifier.replace("/", "_").replace("$", "") + ".mjs")
        stub.write_text(source)
        rendered = rendered.replace(f'from "{specifier}"', f'from "./{stub.name}"')
    module = tmp_path / "context.mjs"
    module.write_text(rendered)
    return module


def _event_loop_provider_body() -> str:
    """Render context.js and return the ``EventLoopProvider`` function body.

    Returns:
        The source of the generated ``EventLoopProvider`` component.
    """
    rendered = context_template(
        is_dev_mode=False,
        default_color_mode="light",
        initial_state={"state": {}},
    )
    start = rendered.index("export function EventLoopProvider")
    end = rendered.index("function createStateStore", start)
    return rendered[start:end]


def test_event_loop_provider_memoizes_its_element() -> None:
    """``EventLoopProvider`` must return a memoized provider element.

    ``useEventLoop`` subscribes to router state (``useLocation``,
    ``useNavigate``), so the provider re-renders on every navigation even
    though ``addEvents`` and ``connectErrors`` are stable. Returning the same
    element object keeps the context value stable, so unrelated router updates
    do not invalidate its consumers.
    """
    body = _event_loop_provider_body()

    assert re.search(r"return useMemo\(\s*\(\) =>\s*createElement\(", body), (
        "EventLoopProvider should return a useMemo'd createElement call."
    )
    assert "[addEventsLocal, connectErrors, children]" in body, (
        "EventLoopProvider's useMemo must depend on the dispatchers and children."
    )


def test_event_loop_provider_still_publishes_module_dispatchers() -> None:
    """The module-level dispatchers must be assigned outside the memo.

    JSX literals built outside the React-tree path reach ``addEvents`` through
    the module-level dispatchers, so those assignments have to run on every
    render, not only when the memoized element is recomputed.
    """
    body = _event_loop_provider_body()

    assign_index = body.index("eventLoop.addEvents = addEventsLocal;")
    memo_index = body.index("return useMemo(")
    assert assign_index < memo_index, (
        "module-level dispatchers must be published before the memoized return."
    )
    assert "eventLoop.connectErrors = connectErrors;" in body[:memo_index]


@requires_node
def test_server_state_provider_depth_is_constant_for_many_substates(tmp_path: Path):
    """The server provider tree stays shallow as the state tree grows."""
    names = ["reflex___state____state"] + [
        f"reflex___state____state__sub_{i}" for i in range(4999)
    ]
    rendered = context_template(
        is_dev_mode=True,
        default_color_mode='"light"',
        initial_state={name: {"n": i} for i, name in enumerate(names)},
    )
    module = _write_stubbed_module(tmp_path, rendered, _STUB_MODULES)
    driver = tmp_path / "driver.mjs"
    driver.write_text(_SERVER_RENDER_DRIVER)

    result = subprocess.run(
        ["node", str(driver), str(module), names[0], names[-1]],
        capture_output=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    levels = json.loads(result.stdout)

    assert levels == [
        {"component": "StateStoreProviders"},
        {
            "context": "StateStoreContext",
            "first": {"n": 0},
            "last": {"n": len(names) - 1},
        },
        {"context": "DispatchContext"},
    ]


@requires_node
def test_context_module_sends_and_registers_its_internal_names(tmp_path: Path):
    """The module sends, exports and registers the framework names it was given."""
    root = "reflex___state____state"
    rendered = context_template(
        is_dev_mode=True,
        default_color_mode='"light"',
        initial_state={root: {}},
        internal_names=InternalNames(
            main_state_name=root,
            is_hydrated_key="h",
            hydrate_and_load=f"{root}.g",
            on_load_internal=f"{root}.a.b",
            update_vars_internal=f"{root}.c.d",
            handle_frontend_exception=f"{root}.e.f",
        ),
        scheme_digest="abc123",
    )
    registry = Templates.Dirs.WEB_TEMPLATE / "utils" / "context-registry.js"
    _write_stubbed_module(
        tmp_path,
        rendered,
        {
            **_STUB_MODULES,
            "$/utils/state": f"""
export const ReflexEvent = (name, payload) => ({{ name, payload }});
export const hydrateClientStorage = () => ({{ "{root}.token": "t" }});
export const applyDelta = () => {{}};
export const useEventLoop = () => [];
export const refs = {{}};
""",
            # The static runtime reads the names from the real registry.
            "$/utils/context-registry": registry.read_text().replace(
                'from "react"', 'from "./react.mjs"'
            ),
        },
    )
    driver = tmp_path / "driver.mjs"
    driver.write_text(_INTERNAL_EVENTS_DRIVER)

    result = subprocess.run(
        ["node", str(driver)], capture_output=True, encoding="utf-8"
    )
    assert result.returncode == 0, result.stderr

    names = {
        "main_state_name": root,
        "on_load_internal_event": f"{root}.a.b",
        "is_hydrated_key": "h",
        "hydrate_and_load": f"{root}.g",
        "update_vars_internal": f"{root}.c.d",
        "handle_frontend_exception": f"{root}.e.f",
    }
    storage = {"vars": {f"{root}.token": "t"}}
    assert json.loads(result.stdout) == {
        # One name for the framework root: a second one would drift from it.
        "strings": {**names, "defaultColorMode": "light", "schemeDigest": "abc123"},
        "registered": {
            "initialState": {root: {}},
            "clientStorage": {},
            **names,
            "stateSchema": None,
            "onLoadInternalEvent": "onLoadInternalEvent",
            "initialEvents": "initialEvents",
            "isDevMode": True,
            "defaultColorMode": "light",
            "schemeDigest": "abc123",
        },
        "onLoad": [
            {"name": f"{root}.c.d", "payload": storage},
            {"name": f"{root}.a.b"},
        ],
        "initial": [{"name": f"{root}.g", "payload": {**storage, "hashes": []}}],
    }


@requires_node
def test_client_state_store_notifies_only_substate_subscribers(tmp_path: Path):
    """A client delta updates and notifies only the changed substate."""
    rendered = context_template(
        is_dev_mode=True,
        default_color_mode='"light"',
        initial_state={
            "reflex___state____state": {"value": 1},
            "reflex___state____state__sub": {"value": 2},
            "reflex___state____state__list": {"items": ["a"]},
        },
        internal_names=InternalNames(
            main_state_name="reflex___state____state",
            is_hydrated_key="is_hydrated_rx_state_",
            hydrate_and_load="reflex___state____state.hydrate_and_load",
            on_load_internal="reflex___state____state.on_load.on_load_internal",
            update_vars_internal="reflex___state____state.update.update_vars_internal",
            handle_frontend_exception="reflex___state____state.exc.handle_frontend_exception",
        ),
    ).replace("function ClientStateProvider", "export function ClientStateProvider")
    react_stub = """
let hookIndex = 0;
let hookStates = [];
const contextValues = new Map();
export const useContext = (context) => contextValues.get(context);
export const useCallback = (fn) => fn;
export let lastSubscribe;
export const useSyncExternalStore = (subscribe, getSnapshot) => {
  lastSubscribe = subscribe;
  return getSnapshot();
};
export const useMemo = (fn) => fn();
export const useState = (initial) => {
  const index = hookIndex++;
  hookStates[index] ??= typeof initial === "function" ? initial() : initial;
  return [hookStates[index], () => {}];
};
export const useEffect = () => {};
export const createContext = (defaultValue) => {
  const context = { defaultValue };
  context.Provider = context;
  return context;
};
export const createElement = (type, props, ...children) => ({
  type,
  props: {
    ...props,
    children: children.length
      ? children.length === 1 ? children[0] : children
      : props?.children,
  },
});
export const setContextValue = (context, value) => contextValues.set(context, value);
"""
    state_stub = """
// Shares structure like the real applyDelta: equal values keep the old object.
export const applyDelta = (state, delta) => {
  let out;
  for (const key in delta) {
    if (JSON.stringify(state[key]) !== JSON.stringify(delta[key])) {
      out ??= { ...state };
      out[key] = delta[key];
    }
  }
  return out ?? state;
};
export const ReflexEvent = () => ({});
export const hydrateClientStorage = () => ({});
export const useEventLoop = () => [];
export const refs = {};
"""
    registry_path = Templates.Dirs.WEB_TEMPLATE / "utils" / "context-registry.js"
    registry_source = registry_path.read_text().replace(
        'from "react"', 'from "./react.mjs"'
    )
    for specifier, source in (
        ("react", react_stub),
        ("$/utils/state", state_stub),
        ("$/utils/context-registry", registry_source),
        ("@emotion/react", "export const jsx = () => null;\n"),
    ):
        stub = tmp_path / (
            "registry.mjs"
            if specifier == "$/utils/context-registry"
            else specifier.replace("/", "_").replace("$", "") + ".mjs"
        )
        stub.write_text(source)
        rendered = rendered.replace(f'from "{specifier}"', f'from "./{stub.name}"')
    module = tmp_path / "context.mjs"
    module.write_text(rendered)
    driver = tmp_path / "driver.mjs"
    driver.write_text(
        """
import * as react from "./react.mjs";
import * as registry from "./registry.mjs";
globalThis.document = {};
const mod = await import("./context.mjs");
const leaf = { leaf: true };
let node = mod.ClientStateProvider({ children: leaf });
node = node.type(node.props);
const storeElement = node;
const store = storeElement.props.value;
react.setContextValue(registry.StateStoreContext, store);
const first = registry.useStateContext("reflex___state____state");
const second = registry.useStateContext("reflex___state____state__sub");
let firstNotifications = 0;
let secondNotifications = 0;
let listNotifications = 0;
// Subscribe through the hook so the test covers the substate it subscribes to.
const subscribeVia = (name, listener) => {
  registry.useStateContext(name);
  return react.lastSubscribe(listener);
};
subscribeVia("reflex___state____state", () => firstNotifications++);
subscribeVia("reflex___state____state__sub", () => secondNotifications++);
subscribeVia("reflex___state____state__list", () => listNotifications++);
store.dispatchers["reflex___state____state__sub"]({ value: 2 });
store.dispatchers["reflex___state____state__sub"]({});
store.dispatchers["reflex___state____state__list"]({ items: ["a"] });
const noOpIdentityPreserved =
  store.getSnapshot("reflex___state____state__sub") === second;
const notificationsAfterNoOps = secondNotifications;
store.dispatchers["reflex___state____state__sub"]({ value: 3 });
const updated = registry.useStateContext("reflex___state____state__sub");
registry.registerApp({
  initialState: {
    ...mod.initialState,
    reflex___state____state__sub: { value: 2, added: 9 },
    reflex___state____state__new: { value: 4 },
  },
});
const hmrBeforeSync = registry.useStateContext("reflex___state____state__new");
let hmrNotifications = 0;
subscribeVia("reflex___state____state__new", () => hmrNotifications++);
let existingStateNotifications = 0;
subscribeVia("reflex___state____state__sub", () => existingStateNotifications++);
store.mergeInitialState(registry.app.initialState);
const hmrAfterSync = registry.useStateContext("reflex___state____state__new");
const existingStateAfterSync = registry.useStateContext("reflex___state____state__sub");
// A second sync with the same initial state, as on mount, changes nothing.
const subBeforeRepeat = store.getSnapshot("reflex___state____state__sub");
store.mergeInitialState(registry.app.initialState);
const repeatIdentityPreserved =
  store.getSnapshot("reflex___state____state__sub") === subBeforeRepeat;
store.dispatchers["reflex___state____state__new"]({ value: 5 });
const hmrUpdated = registry.useStateContext("reflex___state____state__new");
process.stdout.write(JSON.stringify({
  first,
  second,
  updated,
  hmrBeforeSync,
  hmrAfterSync,
  hmrUpdated,
  existingStateAfterSync,
  hmrNotifications,
  existingStateNotifications,
  repeatIdentityPreserved,
  noOpIdentityPreserved,
  notificationsAfterNoOps,
  listNotifications,
  firstIdentityPreserved: store.getSnapshot("reflex___state____state") === first,
  firstNotifications,
  secondNotifications,
}));
"""
    )

    result = subprocess.run(
        ["node", str(driver)],
        capture_output=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "first": {"value": 1},
        "second": {"value": 2},
        "updated": {"value": 3},
        "hmrBeforeSync": {"value": 4},
        "hmrAfterSync": {"value": 4},
        "hmrUpdated": {"value": 5},
        "existingStateAfterSync": {"value": 3, "added": 9},
        "hmrNotifications": 2,
        "existingStateNotifications": 1,
        "repeatIdentityPreserved": True,
        "noOpIdentityPreserved": True,
        "listNotifications": 0,
        "notificationsAfterNoOps": 0,
        "firstIdentityPreserved": True,
        "firstNotifications": 0,
        "secondNotifications": 2,
    }


@requires_node
def test_use_state_context_skips_changes_to_unread_fields(tmp_path: Path) -> None:
    """A field subscription keeps its snapshot until a listed field changes.

    Args:
        tmp_path: Directory for the generated modules.
    """
    registry_path = Templates.Dirs.WEB_TEMPLATE / "utils" / "context-registry.js"
    (tmp_path / "registry.mjs").write_text(
        registry_path.read_text().replace('from "react"', 'from "./react.mjs"')
    )
    # One component: useMemo keeps its value while the deps are unchanged.
    (tmp_path / "react.mjs").write_text(
        """
export let store;
export const setStore = (value) => (store = value);
let memo;
export const useMemo = (fn, deps) => {
  if (!memo || deps.some((dep, i) => !Object.is(dep, memo.deps[i]))) {
    memo = { deps, value: fn() };
  }
  return memo.value;
};
export const useContext = () => store;
export const useSyncExternalStore = (subscribe, getSnapshot) => getSnapshot();
export const createContext = (defaultValue) => ({ defaultValue });
"""
    )
    driver = tmp_path / "driver.mjs"
    driver.write_text(
        """
import * as react from "./react.mjs";
import { useStateContext } from "./registry.mjs";
const state = { s: { a: 1, b: 1 } };
react.setStore({
  getSnapshot: (name) => state[name],
  subscribe: () => () => {},
});
const first = useStateContext("s", ["a"]);
state.s = { ...state.s, b: 2 };
const afterUnread = useStateContext("s", ["a"]);
state.s = { ...state.s, a: 2 };
const afterRead = useStateContext("s", ["a"]);
process.stdout.write(JSON.stringify({
  unreadKeepsSnapshot: afterUnread === first,
  readTakesSnapshot: afterRead === state.s,
}));
"""
    )
    result = subprocess.run(
        ["node", str(driver)], capture_output=True, encoding="utf-8"
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "unreadKeepsSnapshot": True,
        "readTakesSnapshot": True,
    }
