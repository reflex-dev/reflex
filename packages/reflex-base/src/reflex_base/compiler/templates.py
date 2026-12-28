"""Templates to use in the reflex compiler."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Literal

from reflex_base import constants
from reflex_base.utils import memo_paths
from reflex_base.utils.format import json_dumps
from reflex_base.vars.base import VarData

if TYPE_CHECKING:
    from reflex.compiler.utils import _ImportDict
    from reflex_base.components.component import Component
    from reflex_base.plugins.base import VitePluginEntry


_STATE_HOOK = re.compile(
    r'const (\w+) = useStateContext\(("[^"]*")(?:, (\[[^\]]*\]))?\)'
)


def _merge_state_hooks(
    hooks: dict[str, VarData | None],
) -> dict[str, VarData | None]:
    """Merge the field subscriptions to one state into a single hook.

    A hook without a field list reads the whole substate, so it wins over the
    field lists for the same state.

    Args:
        hooks: The hooks of one component.

    Returns:
        The hooks with one ``useStateContext`` call per state.
    """
    merged: dict[str, VarData | None] = {}
    # Per state variable: its first hook, the quoted state name, and the union
    # of the field lists (None once a hook reads the whole substate).
    states: dict[str, tuple[str, str, dict[str, None] | None]] = {}
    for hook, data in hooks.items():
        match = _STATE_HOOK.fullmatch(hook) if "useStateContext(" in hook else None
        if match is None:
            merged[hook] = data
            continue
        var_name, state_name, field_list = match.groups()
        fields = None if field_list is None else dict.fromkeys(json.loads(field_list))
        if (first := states.get(var_name)) is None:
            states[var_name] = (hook, state_name, fields)
            merged[hook] = data
        elif first[2] is not None:
            states[var_name] = (
                first[0],
                state_name,
                None if fields is None else first[2] | fields,
            )
    if len(merged) == len(hooks):
        return hooks
    first_hooks = {}
    for var_name, (first, state_name, fields) in states.items():
        args = (
            state_name if fields is None else f"{state_name}, {json.dumps([*fields])}"
        )
        first_hooks[first] = f"const {var_name} = useStateContext({args})"
    return {first_hooks.get(hook, hook): data for hook, data in merged.items()}


# A ``css`` key of an object, as a prop is written and as code written by
# hand may spell it.
_CSS_KEY = re.compile(r"""(?<![\w$-])css["']?\]?\s*:""")

# React's element factory, under the name generated code calls.
_REACT_JSX = "createElement as jsx"


def resolve_jsx(imports: Iterable[_ImportDict], *code: str) -> list[_ImportDict]:
    """Settle which element factory a module calls ``jsx``.

    The imports of a module name Emotion's, the only one that applies a
    ``css`` prop. A module whose code has no ``css`` key has no such prop to
    apply, so it gets React's ``createElement`` under that name instead, and
    stops depending on Emotion. The code is what decides, since it exists by
    now: no component is asked, and whatever reached the module is seen.

    Args:
        imports: The imports of the module.
        *code: The rest of the module.

    Returns:
        The imports the module should have.
    """
    if any(map(_CSS_KEY.search, code)):
        return list(imports)
    resolved: list[_ImportDict] = []
    react: int | None = None
    swap = False
    for module in imports:
        if module["lib"] == "@emotion/react" and "jsx" in module["rest"]:
            swap = True
            rest = [name for name in module["rest"] if name != "jsx"]
            if not rest and not module["default"]:
                continue
            module: _ImportDict = {
                "lib": "@emotion/react",
                "default": module["default"],
                "rest": rest,
            }
        elif module["lib"] == "react":
            react = len(resolved)
        resolved.append(module)
    if not swap:
        return resolved
    if react is None:
        resolved.append({"lib": "react", "default": "", "rest": [_REACT_JSX]})
    else:
        module = resolved[react]
        resolved[react] = {
            "lib": "react",
            "default": module["default"],
            "rest": sorted([*module["rest"], _REACT_JSX]),
        }
    return resolved


class _RenderUtils:
    @staticmethod
    def render(component: Mapping[str, Any] | str) -> str:
        if isinstance(component, str):
            return component or "null"
        if "iterable" in component:
            return _RenderUtils.render_iterable_tag(component)
        if "match_cases" in component:
            return _RenderUtils.render_match_tag(component)
        if "cond_state" in component:
            return _RenderUtils.render_condition_tag(component)
        if (contents := component.get("contents")) is not None:
            return contents or "null"
        return _RenderUtils.render_tag(component)

    @staticmethod
    def render_tag(component: Mapping[str, Any]) -> str:
        name = component.get("name") or "Fragment"
        props = f"{{{','.join(component['props'])}}}"
        rendered_children = [
            _RenderUtils.render(child)
            for child in component.get("children", [])
            if child
        ]

        return f"jsx({name},{props},{','.join(rendered_children)})"

    @staticmethod
    def render_condition_tag(component: Any) -> str:
        return f"({component['cond_state']}?({_RenderUtils.render(component['true_value'])}):({_RenderUtils.render(component['false_value'])}))"

    @staticmethod
    def render_iterable_tag(component: Any) -> str:
        children_rendered = "".join([
            _RenderUtils.render(child) for child in component.get("children", [])
        ])
        return f"Array.prototype.map.call({component['iterable_state']} ?? [],(({component['arg_name']},{component['arg_index']})=>({children_rendered})))"

    @staticmethod
    def render_match_tag(component: Any) -> str:
        cases_code = ""
        for conditions, return_value in component["match_cases"]:
            for condition in conditions:
                cases_code += f"    case JSON.stringify({condition}):\n"
            cases_code += f"""      return {_RenderUtils.render(return_value)};
      break;
"""

        return f"""(() => {{
  switch (JSON.stringify({component["cond"]})) {{
{cases_code}    default:
      return {_RenderUtils.render(component["default"])};
      break;
  }}
}})()"""

    @staticmethod
    def get_import(module: _ImportDict) -> str:
        default_import = module["default"]
        rest_imports = module["rest"]

        if default_import and rest_imports:
            rest_imports_str = ",".join(sorted(rest_imports))
            return f'import {default_import}, {{{rest_imports_str}}} from "{module["lib"]}"'
        if default_import:
            return f'import {default_import} from "{module["lib"]}"'
        if rest_imports:
            rest_imports_str = ",".join(sorted(rest_imports))
            return f'import {{{rest_imports_str}}} from "{module["lib"]}"'
        return f'import "{module["lib"]}"'

    @staticmethod
    def get_imports(imports: Iterable[_ImportDict], *code: str) -> str:
        """Render the imports of a module, settling what it calls ``jsx``.

        Args:
            imports: The imports of the module.
            *code: The rest of the module.

        Returns:
            The import statements, one per line.
        """
        return "\n".join([
            _RenderUtils.get_import(module) for module in resolve_jsx(imports, *code)
        ])


def rxconfig_template(app_name: str):
    """Template for the Reflex config file.

    Args:
        app_name: The name of the application.

    Returns:
        Rendered Reflex config file content as string.
    """
    return f"""import reflex as rx

config = rx.Config(
    app_name="{app_name}",
    plugins=[
        rx.plugins.SitemapPlugin(),
        rx.plugins.TailwindV4Plugin(),
        rx.plugins.RadixThemesPlugin(),
    ]
)"""


def document_root_template(*, imports: list[_ImportDict], document: dict[str, Any]):
    """Template for the document root.

    Args:
        imports: List of import statements.
        document: Document root component.

    Returns:
        Rendered document root code as string.
    """
    rendered = _RenderUtils.render(document)
    return f"""{_RenderUtils.get_imports(imports, rendered)}

export function Layout({{children}}) {{
  return (
    {rendered}
  )
}}"""


def app_root_template(
    *,
    imports: list[_ImportDict],
    custom_codes: Iterable[str],
    hooks: dict[str, VarData | None],
    window_libraries: list[tuple[str, str]],
    render: dict[str, Any],
    dynamic_imports: Iterable[str],
    hydrate_fallback_export: str | None = None,
    lazy_window_libraries: list[tuple[str, str]] | None = None,
):
    """Template for the App root.

    Args:
        imports: The list of import statements.
        custom_codes: The set of custom code snippets.
        hooks: The dictionary of hooks.
        window_libraries: The list of window libraries.
        render: The dictionary of render functions.
        dynamic_imports: The dynamic import statements.
        hydrate_fallback_export: The exported name of the hydrate-fallback memo module to re-export as ``HydrateFallback``, or None for no fallback.
        lazy_window_libraries: Optional libraries loaded before evaluating a dynamic component, each from the module `dynamic_library_template` renders for it.

    Returns:
        Rendered App root component as string.
    """
    dynamic_imports_str = "\n".join(dynamic_imports)

    hydrate_fallback_str = ""
    if hydrate_fallback_export is not None:
        hydrate_fallback_str = (
            f"export {{ {hydrate_fallback_export} as HydrateFallback }} "
            f'from "{memo_paths.unmirrored_library_specifier(hydrate_fallback_export)}";'
        )

    custom_code_str = "\n".join(custom_codes)

    import_window_libraries = "\n".join([
        f'import * as {lib_alias} from "{lib_path}";'
        for lib_alias, lib_path in window_libraries
    ])

    window_imports_str = "\n".join([
        f'    "{lib_path}": {lib_alias},' for lib_alias, lib_path in window_libraries
    ])

    window_imports_effect = f"""useEffect(() => {{
    // Make contexts and state objects available globally for dynamic eval'd components
    window.__reflex = {{
      {window_imports_str}
    }};
  }}, []);"""
    lazy_imports_setup = ""
    if lazy_window_libraries:
        loaders = "\n".join(
            f"    {json.dumps(lib_path)}: () => "
            f'import("$/{constants.Dirs.DYNAMIC_LIBRARIES_PATH}/{lib_alias}")'
            ".then((module) => module.default),"
            for lib_alias, lib_path in lazy_window_libraries
        )
        # Register before child effects run, including an initially mounted
        # dynamic component. Each namespace is imported through a module of its
        # own: importing the library here would pull every export into the
        # chunks pages load, a separate module becomes a chunk fetched on demand.
        window_imports_effect = ""
        lazy_imports_setup = f"""
if (typeof window !== "undefined") {{
  window.__reflex = {{ ...window.__reflex,
    {window_imports_str}
  }};
  const loaders = {{
{loaders}
  }};
  const pending = Object.create(null);
  window.__reflex_load = (libraries = Object.keys(loaders)) => {{
    return Promise.all(libraries.filter((name) => Object.hasOwn(loaders, name) && !Object.hasOwn(window.__reflex, name)).map((name) => {{
      if (!pending[name]) {{
        pending[name] = loaders[name]().then((module) => {{
          window.__reflex[name] = module;
        }}).catch((error) => {{
          delete pending[name];
          throw error;
        }});
      }}
      return pending[name];
    }}));
  }};
}}
"""

    hooks_str = _render_hooks(hooks)
    rendered = _RenderUtils.render(render)
    imports_str = _RenderUtils.get_imports(
        imports, custom_code_str, hooks_str, rendered
    )

    return f"""
{imports_str}
{dynamic_imports_str}
import {{ defaultColorMode }} from "$/utils/context";
import {{ ThemeProvider }} from '$/utils/react-theme';
import {{ Layout as AppLayout }} from './_document';
import {{ Outlet }} from 'react-router';
{import_window_libraries}
{lazy_imports_setup}

{custom_code_str}

function ReflexProviders({{children}}) {{
  {window_imports_effect}

  return jsx(ThemeProvider, {{defaultTheme: defaultColorMode, attribute: "class"}},
    jsx(AppWrap, {{}}, children)
  );
}}


function AppWrap({{children}}) {{
{hooks_str}
return ({rendered})
}}

export function Layout({{children}}) {{
  return jsx(AppLayout, {{}}, jsx(ReflexProviders, {{}}, children));
}}

// Used by entry.client.js when mount_target is configured: skips the document
// shell (which renders react-router's <Meta>/<Scripts>/<Links> and requires a
// framework router context) but keeps the runtime providers.
export function EmbedLayout({{children}}) {{
  return jsx(ReflexProviders, {{}}, children);
}}

export default function App() {{
  return jsx(Outlet, {{}});
}}
{hydrate_fallback_str}
"""


def dynamic_library_template(lib_path: str) -> str:
    """Template for the module that exposes a library to dynamic components.

    Args:
        lib_path: The module path of the library.

    Returns:
        Rendered module code as string.
    """
    return f"""import * as library from {json.dumps(lib_path)};
export default library;
"""


def theme_template(theme: str):
    """Template for the theme file.

    Args:
        theme: The theme to render.

    Returns:
        Rendered theme file content as string.
    """
    return f"""export default {theme}"""


# The state store of the compiled context module of an app with state.
_STATEFUL_STORE = """// Dispatch updates happen outside render; useSyncExternalStore keeps reads
// consistent while notifying only consumers of the changed substate.
function createStateStore(initialState) {
  const state = {};
  const listeners = new Map();
  const dispatchers = {};
  const notify = (substateName) =>
    listeners.get(substateName)?.forEach((listener) => listener());
  // Hot reload passes the recompiled initial state: new substates are added,
  // and existing substates gain new fields at their defaults while keeping
  // their live values.
  const mergeInitialState = (nextInitialState) => {
    for (const [substateName, value] of Object.entries(nextInitialState)) {
      const liveState = state[substateName];
      if (liveState !== undefined) {
        if (Object.keys(value).some((key) => !Object.hasOwn(liveState, key))) {
          state[substateName] = { ...value, ...liveState };
          notify(substateName);
        }
        continue;
      }
      state[substateName] = value;
      dispatchers[substateName] = (delta) => {
        const currentState = state[substateName];
        const nextState = applyDelta(currentState, delta);
        if (nextState === currentState) return;
        state[substateName] = nextState;
        notify(substateName);
      };
      notify(substateName);
    }
  };
  mergeInitialState(initialState);

  return {
    dispatchers,
    mergeInitialState,
    getSnapshot: (substateName) => state[substateName],
    subscribe: (substateName, listener) => {
      let substateListeners = listeners.get(substateName);
      if (!substateListeners) {
        substateListeners = new Set();
        listeners.set(substateName, substateListeners);
      }
      substateListeners.add(listener);
      return () => substateListeners.delete(listener);
    },
  };
}

function StateStoreProviders({ children, store }) {
  return createElement(
    StateStoreContext,
    { value: store },
    createElement(DispatchContext, { value: store.dispatchers }, children),
  );
}

function ClientStateProvider({ children }) {
  const [store] = useState(() => createStateStore(initialState));
  useEffect(() => store.mergeInitialState(initialState), [store, initialState]);
  return createElement(StateStoreProviders, { children, store });
}

// The server renders once and never applies a delta, so it only reads the
// initial state.
const serverStateStore = {
  dispatchers: {},
  getSnapshot: (substateName) => initialState[substateName],
  subscribe: () => () => {},
};

function ServerStateProvider({ children }) {
  return createElement(StateStoreProviders, { children, store: serverStateStore });
}

export const StateProvider =
  typeof document === "undefined" ? ServerStateProvider : ClientStateProvider;"""

# The state store of the compiled context module of an app without state.
_STATELESS_STORE = """// An app without state applies no delta: its pages read the initial state,
// in the browser as on the server.
const stateStore = {
  dispatchers: {},
  getSnapshot: (substateName) => initialState[substateName],
  subscribe: () => () => {},
};

function StateStoreProviders({ children, store }) {
  return createElement(
    StateStoreContext,
    { value: store },
    createElement(DispatchContext, { value: store.dispatchers }, children),
  );
}

export function StateProvider({ children }) {
  return createElement(StateStoreProviders, { children, store: stateStore });
}"""


def context_template(
    *,
    is_dev_mode: bool,
    default_color_mode: str,
    initial_state: dict[str, Any] | None = None,
    initial_state_json: str | None = None,
    initial_state_hashes: list[str] | None = None,
    state_name: str | None = None,
    state_schema: str | None = None,
    client_storage: dict[str, dict[str, dict[str, Any]]] | None = None,
    disable_react_owner_stacks: bool = False,
):
    """Template for the context file.

    Args:
        initial_state: The initial state for the context.
        initial_state_json: Initial state JSON already serialized by the compiler.
        initial_state_hashes: Per-state hashes of ``initial_state`` in sorted
            state name order, sent with the first hydrate so the backend can
            skip vars still at their default.
        state_name: The name of the state.
        state_schema: Hash of the state tree (names, frontend vars, event
            handlers) this frontend is compiled for, sent on every socket
            connect so the backend can detect a frontend built for another
            version of the app.
        client_storage: The client storage for the context.
        is_dev_mode: Whether the app is in development mode.
        default_color_mode: The default color mode for the context.
        disable_react_owner_stacks: Whether to emit the snippet that disables
            React's dev-build owner-stack capture (an Error() constructed per
            created element, whose cost grows with render depth).

    Returns:
        Rendered context file content as string.
    """
    initial_state = initial_state or {}
    if initial_state_json is None:
        initial_state_json = json_dumps(initial_state)
    state_str = (
        rf"""
export const state_name = "{state_name}"
export const on_load_internal_event = '{state_name}.{constants.CompileVars.ON_LOAD_INTERNAL}'

export const exception_state_name = "{constants.CompileVars.FRONTEND_EXCEPTION_STATE_FULL}"

// Tracked cookie and local storage vars set in the browser, or undefined if none.
const clientStorageVars = () => {{
    const client_storage_vars = hydrateClientStorage(clientStorage);
    if (client_storage_vars && Object.keys(client_storage_vars).length !== 0) {{
        return client_storage_vars;
    }}
    return undefined;
}}

// These events are triggered on each client-side page navigation.
export const onLoadInternalEvent = () => {{
    const internal_events = [];

    // Only send the client storage vars if any are actually set in the browser.
    const client_storage_vars = clientStorageVars();
    if (client_storage_vars !== undefined) {{
        internal_events.push(
            ReflexEvent(
                '{state_name}.{constants.CompileVars.UPDATE_VARS_INTERNAL}',
                {{{constants.CompileVars.PAYLOAD_VARS}: client_storage_vars}},
            ),
        );
    }}

    // `on_load_internal` triggers the correct on_load event(s) for the current page.
    // If the page does not define any on_load event, this will just set `is_hydrated = true`.
    internal_events.push(ReflexEvent('{state_name}.{constants.CompileVars.ON_LOAD_INTERNAL}'));

    return internal_events;
}}

// The single event sent when the websocket connects or reconnects: it resets and
// applies client storage, sends the state, and queues the page's on_load events.
// On the first connect the frontend still holds the compiled defaults, so it
// sends their hashes and the backend only returns the vars that differ; any
// later (re)hydrate gets the full state.
export const initialEvents = (first = false) => {{
    const client_storage_vars = clientStorageVars();
    const payload = {{}};
    if (client_storage_vars !== undefined) {{
        payload["{constants.CompileVars.PAYLOAD_VARS}"] = client_storage_vars;
    }}
    if (first) {{
        payload["{constants.CompileVars.PAYLOAD_HASHES}"] = initialStateHashes;
    }}
    return [ReflexEvent('{state_name}.{constants.CompileVars.HYDRATE_AND_LOAD}', payload)];
}}
    """
        if state_name
        else """
export const state_name = undefined
export const on_load_internal_event = undefined

export const exception_state_name = undefined

export const onLoadInternalEvent = () => []

export const initialEvents = () => []
"""
    )

    # Only an app with state imports the connection to the backend, so an app
    # without state bundles neither it nor socket.io and the cookie library.
    # Nor the event runtime: its event loop is the one of utils/event_loop.js,
    # which loads utils/state.js with the first page that has an event handler.
    state_imports_str = (
        'import { applyDelta, ReflexEvent } from "$/utils/state"\n'
        'import { refs } from "$/utils/refs"\n'
        'import { hydrateClientStorage, useEventLoop } from "$/utils/socket"'
        if state_name
        else 'import { refs } from "$/utils/refs"\n'
        'import { useLocalEventLoop as useEventLoop } from "$/utils/event_loop"'
    )

    # The store of the state of the app: one that applies the deltas of the
    # backend, or, without state, one that never changes.
    state_store_str = _STATEFUL_STORE if state_name else _STATELESS_STORE

    disable_owner_stacks_str = (
        r"""
// Disable React dev-build owner-stack capture: the per-element Error()
// dominates dev-mode render CPU on large pages. Costs owner frames in
// `React.captureOwnerStack()`; set REFLEX_REACT_OWNER_STACKS=1 to restore.
// Full context: https://github.com/reflex-dev/reflex/pull/6905
if (typeof window !== "undefined") {
  try {
    const reactInternals =
      React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
    const ownerStackCounterKey = "recentlyCreatedOwnerStacks";
    if (
      reactInternals &&
      typeof reactInternals[ownerStackCounterKey] === "number"
    ) {
      Object.defineProperty(reactInternals, ownerStackCounterKey, {
        get: () => 1e9,
        set: () => {},
        configurable: true,
      });
    }
  } catch {}
}
"""
        if disable_react_owner_stacks
        else ""
    )

    return rf"""import {"React, " if disable_react_owner_stacks else ""}{{ useContext, useMemo, useState, createElement, useEffect }} from "react"
{state_imports_str}
import {{ ColorModeContext, UploadFilesContext, DispatchContext, EventLoopContext, StateStoreContext, registerApp, eventLoop }} from "$/utils/context-registry"
{disable_owner_stacks_str}
export {{ ColorModeContext, UploadFilesContext, DispatchContext, EventLoopContext, StateStoreContext }};
export const initialState = {initial_state_json}
export const initialStateHashes = {"[]" if not initial_state_hashes else json_dumps(initial_state_hashes)}
export const stateSchema = {json.dumps(state_schema)}

export const defaultColorMode = {default_color_mode}
export const clientStorage = {"{}" if client_storage is None else json.dumps(client_storage)}

{state_str}

export const isDevMode = {json.dumps(is_dev_mode)};

// The static runtime reads these through the registry, so this module is the
// only one Vite re-executes when they change.
registerApp({{
  initialState,
  clientStorage,
  state_name,
  on_load_internal_event,
  stateSchema,
  exception_state_name,
  onLoadInternalEvent,
  initialEvents,
  isDevMode,
  defaultColorMode,
}});

export function addEvents(events, args, event_actions) {{
  return eventLoop.addEvents(events, args, event_actions);
}}

export function getConnectErrors() {{
  return eventLoop.connectErrors;
}}

export function UploadFilesProvider({{ children }}) {{
  const [filesById, setFilesById] = useState({{}})
  // Serialized callbacks run outside components and read the current selection.
  refs["__upload_files"] = filesById;
  refs["__clear_selected_files"] = (id) => setFilesById(filesById => {{
    const newFilesById = {{...filesById}}
    delete newFilesById[id]
    return newFilesById
  }})
  return createElement(
    UploadFilesContext.Provider,
    {{ value: [filesById, setFilesById] }},
    children
  );
}}

// ``displayName`` is what React DevTools shows for the wrapper; without it
// every client-only component in the tree renders as ``Anonymous``.
export function ClientSide(component, name) {{
  function ClientSideComponent({{ children, ...props }}) {{
    const [Component, setComponent] = useState(null);
    useEffect(() => {{
      async function load() {{
        const comp = await component();
        setComponent(() => comp);
      }}
      load();
    }}, []);
    return Component ? createElement(Component, props, children) : null;
  }}
  ClientSideComponent.displayName = name ? `ClientSide(${{name}})` : "ClientSide";
  return ClientSideComponent;
}}

export function EventLoopProvider({{ children }}) {{
  const dispatch = useContext(DispatchContext)
  const [addEventsLocal, connectErrors] = useEventLoop(
    dispatch,
    initialEvents,
    clientStorage,
  )
  // Publish the dispatchers so JSX literals constructed outside the
  // React-tree path (e.g. ``ErrorBoundary.onError``) can call ``addEvents``.
  eventLoop.addEvents = addEventsLocal;
  eventLoop.connectErrors = connectErrors;
  eventLoop.dispatch = dispatch;
  return useMemo(
    () =>
      createElement(
        EventLoopContext.Provider,
        {{ value: [addEventsLocal, connectErrors] }},
        children
      ),
    [addEventsLocal, connectErrors, children],
  );
}}

{state_store_str}"""


def component_template(component: Component):
    """Template to render a component tag.

    Args:
        component: The component to render.

    Returns:
        Rendered component as string.
    """
    return _RenderUtils.render(component.render())


def page_template(
    imports: Iterable[_ImportDict],
    dynamic_imports: Iterable[str],
    custom_codes: Iterable[str],
    hooks: dict[str, VarData | None],
    render: dict[str, Any],
    route: str = "",
    client_state_owns: Sequence[str] = (),
):
    """Template for a single react page.

    Every page compiles to a component named ``Component``, so the route is
    carried in its ``displayName`` — otherwise React DevTools shows the same
    ``Component`` label for whichever page is mounted.

    The function is declared, named, and only then exported. React Router's
    ``decorateComponentExportsWithProps`` rewrites an exported function
    *declaration* into a function *expression* wrapped in
    ``UNSAFE_withComponentProps``, leaving no module-scope binding behind: a
    trailing ``Component.displayName = ...`` would then throw
    ``ReferenceError: Component is not defined`` when the route module loads.
    Exporting the identifier instead keeps the declaration in module scope, and
    the wrapper renders ``Component`` as a child, so the name still shows.

    Args:
        imports: List of import statements.
        dynamic_imports: List of dynamic import statements.
        custom_codes: List of custom code snippets.
        hooks: Dictionary of hooks.
        render: Render function for the component.
        route: The route this page is compiled for, used as its display name.
            Defaults to empty, which omits the ``displayName`` assignment
            entirely — ``page_template`` ships in ``reflex-base``, so an
            out-of-tree caller predating the parameter keeps working and gets
            the pre-existing unnamed ``Component``.
        client_state_owns: The local client state names the page owns. When
            given, the exported component is ``Component`` wrapped in a client
            state scope claiming them, so hooks in the page body resolve inside
            it.

    Returns:
        Rendered React page component as string.
    """
    custom_code_str = "\n".join(custom_codes)
    dynamic_imports_str = "\n".join(dynamic_imports)

    hooks_str = _render_hooks(hooks)
    rendered = _RenderUtils.render(render)
    imports_str = _RenderUtils.get_imports(
        imports, custom_code_str, hooks_str, rendered
    )
    display_name_str = (
        f"Component.displayName = {json.dumps(f'Component({route})')};\n"
        if route
        else ""
    )
    export_str = (
        f"withClientStateScope(Component, {json.dumps(list(client_state_owns))})"
        if client_state_owns
        else "Component"
    )
    return f"""{imports_str}

{dynamic_imports_str}

{custom_code_str}

function Component() {{
{hooks_str}

  return (
    {rendered}
  )
}}
{display_name_str}
export default {export_str};
"""


def package_json_template(
    scripts: dict[str, str],
    dependencies: dict[str, str],
    dev_dependencies: dict[str, str],
    overrides: dict[str, str],
    **additional_keys: Any,
):
    """Template for package.json.

    Args:
        scripts: The scripts to include in the package.json file.
        dependencies: The dependencies to include in the package.json file.
        dev_dependencies: The devDependencies to include in the package.json file.
        overrides: The overrides to include in the package.json file.
        additional_keys: Additional keys to include in the package.json file.

    Returns:
        Rendered package.json content as string, laid out the way bun rewrites
        it so a later ``bun add`` does not reformat the file.
    """
    # Ensure "type" is not duplicated since it's always set to "module"
    additional_keys.pop("type", None)
    return (
        json.dumps(
            {
                "name": additional_keys.pop("name", "reflex"),
                "type": "module",
                "scripts": scripts,
                "dependencies": dependencies,
                "devDependencies": dev_dependencies,
                "overrides": overrides,
                **additional_keys,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )


def vite_config_template(
    base: str,
    hmr: bool,
    force_full_reload: bool,
    experimental_hmr: bool,
    sourcemap: bool | Literal["inline", "hidden"],
    minify: bool = True,
    allowed_hosts: bool | list[str] = False,
    prod_react: bool = False,
    warmup_routes: bool = False,
    react_compiler: bool = False,
    vite_plugins: Sequence[VitePluginEntry] = (),
    css_minifier: Literal["lightningcss", "esbuild"] = "lightningcss",
    react_vendor_chunk: bool = False,
):
    """Template for vite.config.js.

    Args:
        base: The base path for the Vite config (for handling frontend_path config).
        hmr: Whether to enable hot module replacement.
        force_full_reload: Whether to force a full reload on changes.
        experimental_hmr: Whether to enable experimental HMR features.
        sourcemap: The sourcemap configuration.
        minify: Whether to minify the build output.
        allowed_hosts: Allow all hosts (True), specific hosts (list of strings), or only localhost (False).
        prod_react: Prebundle the browser's React from its production build
            (dev server only; see REFLEX_DEV_PROD_REACT).
        warmup_routes: Pre-transform every route module when the dev server
            starts, so the first visit to a page does not wait on Vite.
        react_compiler: Enable React Compiler for generated components.
        vite_plugins: Vite plugins contributed by Reflex plugins, placed ahead
            of ``reactRouter()`` in the order given. An import statement that
            several entries share is written once.
        css_minifier: The minifier for the build's CSS when minifying.
        react_vendor_chunk: Bundle the React runtime into one chunk, whose
            boundaries the compile cache's shared memo modules cannot move.

    Returns:
        Rendered vite.config.js content as string.
    """
    css_minify = (
        "false" if not minify else '"esbuild"' if css_minifier == "esbuild" else "true"
    )
    # Every route needs this runtime. Keep it together as shared memo modules
    # change the chunk boundaries between routes.
    react_vendor_group = (
        """
            {
              test: /(?:^|[\\\\/])node_modules[\\\\/](?:react|react-dom|react-router|scheduler)[\\\\/]/,
              name: "react-vendor",
            },"""
        if react_vendor_chunk
        else ""
    )
    if allowed_hosts is True:
        allowed_hosts_line = "\n    allowedHosts: true,"
    elif isinstance(allowed_hosts, list) and allowed_hosts:
        allowed_hosts_line = f"\n    allowedHosts: {json.dumps(allowed_hosts)},"
    else:
        allowed_hosts_line = ""
    # Dev-only: prebundle the browser's React from React's production files
    # so the dev server renders with production React (no per-element dev
    # validation, no StrictMode double-render). This is scoped to the
    # dependency optimizer (`optimizeDeps` is a client-environment option),
    # so SSR keeps resolving React from Node and every other dependency
    # (react-refresh, the router, radix, emotion) keeps its development
    # build. A `resolve.alias` would not do: Vite refuses to externalize any
    # SSR import matching an alias, which breaks the server renderer. JSX is
    # compiled with the non-dev runtime so nothing imports `jsxDEV`, which the
    # production jsx-dev-runtime does not export. Fast Refresh cannot patch a
    # production renderer, so this mode pairs with fullReload(). Absolute
    # paths: React's package `exports` map does not expose ./cjs/*.
    prod_react_str = (
        """
  oxc: {
    jsx: { development: false },
  },
  optimizeDeps: {
    rolldownOptions: {
      // Not part of the optimizer's cache key (plugins are excluded), so the
      // define below is what invalidates prebundled deps when this toggles.
      transform: { define: { "process.env.REFLEX_DEV_PROD_REACT": '"1"' } },
      plugins: [prodReactPrebundle()],
    },
  },"""
        if prod_react
        else ""
    )
    prod_react_plugin_str = (
        """
import path from "path";
import { createRequire } from "module";

function prodReactPrebundle() {
  // Resolve each package the way Node does from where it is actually used,
  // so a nested install (e.g. react-dom/node_modules/scheduler) still works.
  const packageRoot = (name, from) =>
    path.dirname(createRequire(from).resolve(name + "/package.json"));
  const reactRoot = packageRoot("react", import.meta.url);
  const reactDomRoot = packageRoot("react-dom", import.meta.url);
  const schedulerRoot = packageRoot("scheduler", path.join(reactDomRoot, "package.json"));
  const production = {
    react: path.join(reactRoot, "cjs/react.production.js"),
    "react/jsx-runtime": path.join(reactRoot, "cjs/react-jsx-runtime.production.js"),
    "react/jsx-dev-runtime": path.join(reactRoot, "cjs/react-jsx-dev-runtime.production.js"),
    "react-dom": path.join(reactDomRoot, "cjs/react-dom.production.js"),
    "react-dom/client": path.join(reactDomRoot, "cjs/react-dom-client.production.js"),
    scheduler: path.join(schedulerRoot, "cjs/scheduler.production.js"),
  };
  // Optimizer entries arrive as the packages' resolved entry files (with the
  // platform's separators, hence the normalization).
  const key = (file) => {
    const normalized = path.normalize(file);
    return process.platform === "win32" ? normalized.toLowerCase() : normalized;
  };
  const entryFiles = Object.fromEntries(
    Object.entries({
      react: path.join(reactRoot, "index.js"),
      "react/jsx-runtime": path.join(reactRoot, "jsx-runtime.js"),
      "react/jsx-dev-runtime": path.join(reactRoot, "jsx-dev-runtime.js"),
      "react-dom": path.join(reactDomRoot, "index.js"),
      "react-dom/client": path.join(reactDomRoot, "client.js"),
      scheduler: path.join(schedulerRoot, "index.js"),
    }).map(([bare, file]) => [key(file), bare]),
  );
  return {
    name: "reflex-prod-react-prebundle",
    resolveId(id) {
      if (id in production) return production[id];
      const bare = entryFiles[key(id)];
      return bare ? production[bare] : null;
    },
  };
}
"""
        if prod_react
        else ""
    )
    warmup_str = (
        """
    warmup: {
      clientFiles: ["./app/routes/**/*.jsx"],
    },"""
        if warmup_routes
        else ""
    )
    react_compiler_import = (
        'import reactCompiler from "./vite-plugin-react-compiler.js";\n'
        if react_compiler
        else ""
    )
    react_compiler_plugin = "    reactCompiler(),\n" if react_compiler else ""
    vite_plugin_imports = "".join(
        f"{statement};\n"
        for statement in dict.fromkeys(
            statement.strip().rstrip(";").rstrip()
            for entry in vite_plugins
            for statement in entry.imports
        )
    )
    vite_plugin_calls = "".join(
        f"    {entry.call.strip()},\n" for entry in vite_plugins
    )
    return rf"""import {{ fileURLToPath, URL }} from "url";
import {{ reactRouter }} from "@react-router/dev/vite";
import {{ defineConfig }} from "vite";
import safariCacheBustPlugin from "./vite-plugin-safari-cachebust.js";
{react_compiler_import}{vite_plugin_imports}
// Ensure that bun always uses the react-dom/server.node functions.
function alwaysUseReactDomServerNode() {{
  return {{
    name: "vite-plugin-always-use-react-dom-server-node",
    enforce: "pre",

    resolveId: {{
      filter: {{ id: /react-dom\/server/ }},
      handler(source, importer) {{
        if (
          typeof importer === "string" &&
          importer.endsWith("/entry.server.node.tsx")
        ) {{
          return this.resolve("react-dom/server.node", importer, {{
            skipSelf: true,
          }});
        }}
        return null;
      }},
    }},
  }};
}}

{prod_react_plugin_str}
function fullReload() {{
  return {{
    name: "full-reload",
    enforce: "pre",
    handleHotUpdate({{ server }}) {{
      server.ws.send({{
        type: "full-reload",
      }});
      return [];
    }}
  }};
}}

// React Router queues manifest updates for lazy routes even when their modules
// are not loaded. Its HMR runtime throws on those entries before clearing the
// queue, which blocks every later update until the browser is reloaded.
function patchReactRouterHmrRuntime() {{
  const unloadedRouteThrow = /if\s*\(!imported\)\s*\{{\s*throw\s+Error\(\s*`\[react-router:hmr\] No module update found for route [^`]+`,\s*\);\s*\}}/;
  return {{
    name: "reflex-patch-react-router-hmr-runtime",
    apply: "serve",
    enforce: "post",
    transform(code, id) {{
      if (id !== "\0virtual:react-router/hmr-runtime") return;
      if (!unloadedRouteThrow.test(code)) {{
        this.warn(
          "react-router hmr runtime changed; unloaded-route HMR patch skipped",
        );
        return;
      }}
      return {{
        code: code.replace(unloadedRouteThrow, "if (!imported) continue;"),
        map: null,
      }};
    }},
  }};
}}

export default defineConfig((config) => ({{
  base: "{base}",
  plugins: [
    alwaysUseReactDomServerNode(),
{react_compiler_plugin}{vite_plugin_calls}    reactRouter(),
    patchReactRouterHmrRuntime(),
    safariCacheBustPlugin(),
  ].concat({"[fullReload()]" if force_full_reload else "[]"}),
  build: {{
    minify: {"true" if minify else "false"},
    cssMinify: {css_minify},
    sourcemap: {"true" if sourcemap is True else "false" if sourcemap is False else repr(sourcemap)},
    rollupOptions: {{
      onwarn(warning, warn) {{
        if (warning.code === "EVAL" && warning.id && warning.id.endsWith("state.js")) return;
        warn(warning);
      }},
      output: {{
        codeSplitting: {{
          groups: [{react_vendor_group}
            {{
              test: /env.json/,
              name: "reflex-env",
            }},
          ],
        }},
      }},
    }},
  }},
  experimental: {{
    enableNativePlugin: false,
    hmr: {"true" if experimental_hmr else "false"},
  }},{prod_react_str}
  server: {{
    port: process.env.PORT,{allowed_hosts_line}
    hmr: {"true" if hmr else "false"},{warmup_str}
    watch: {{
      ignored: [
        "**/.web/backend/**",
        "**/.web/reflex.install_frontend_packages.cached",
      ],
    }},
  }},
  // react-router prerenders by fetching pages from a `vite preview` server
  // started with this config. Pin an IPv4 loopback address so the bound
  // socket and the fetched URL cannot resolve `localhost` to different
  // address families (which refuses the connection, e.g. in docker).
  preview: {{
    host: "127.0.0.1",
  }},
  resolve: {{
    mainFields: ["browser", "module", "jsnext"],
    alias: [
      {{
        find: "$",
        replacement: fileURLToPath(new URL("./", import.meta.url)),
      }},
      {{
        find: "@",
        replacement: fileURLToPath(new URL("./public", import.meta.url)),
      }},
    ],
  }},
}}));"""


def dynamic_component_template(
    tag_name: str, component: Component, export: bool
) -> str:
    """Template for a dynamic SSR component function declaration.

    Args:
        tag_name: The tag name for the component.
        component: The component to render.
        export: Whether to export the component.

    Returns:
        Rendered dynamic component code as string.
    """
    all_hooks = component._get_all_hooks()
    return f"""
{"export " if export else ""}function {tag_name} () {{
  {_render_hooks(all_hooks)}
  return (
    {_RenderUtils.render(component.render())}
  )
}}
"""


def dynamic_components_module_template(
    imports: list[_ImportDict], memoized_code: str
) -> str:
    """Template for a dynamic-SSR components module.

    Args:
        imports: List of import statements.
        memoized_code: Code for the module body.

    Returns:
        Rendered module code as string.
    """
    imports_str = "\n".join([_RenderUtils.get_import(imp) for imp in imports])
    return f"{imports_str}\n{memoized_code}"


# Wrapper expressions that are unambiguous JS callees — identifier or member
# chains like ``memo`` / ``React.memo``. Anything else (an inline arrow
# function, a call expression, bracket access) is parenthesized before the
# component function is appended, so the parens bind as the wrapper's call
# rather than being swallowed by the wrapper expression's own grammar (e.g.
# ``(c) => track(c)`` followed by ``(...)`` would otherwise parse the call as
# part of the arrow body).
_MEMO_WRAPPER_CALLEE_RE = re.compile(r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*")


def memo_wrapper_callee(wrapper: str) -> str:
    """Make a memo wrapper expression safe to call by appending ``(...)``.

    Args:
        wrapper: The wrapper's JS expression.

    Returns:
        The expression, parenthesized unless it is a plain identifier or
        member chain.
    """
    if _MEMO_WRAPPER_CALLEE_RE.fullmatch(wrapper):
        return wrapper
    return f"({wrapper})"


def _render_memo_component(component: dict[str, Any]) -> str:
    """Render the ``export const`` statement for one memoized component.

    The exported symbol carries a ``displayName`` so React DevTools labels the
    memo with the name of the Python component it came from. Without it, the
    wrapped arrow function is anonymous and every memo in the tree shows up as
    ``Anonymous``; ``memo()`` also drops the inferred name of the function it
    wraps, so the assignment is needed even for readable symbols.

    Args:
        component: The component render dict (name, display_name, signature,
            render, hooks, and the optional ``wrapper`` JS expression the
            function component is wrapped in).

    Returns:
        Rendered component export as string.
    """
    function_expr = f"""(({component["signature"]}) => {{
    {_render_hooks(component.get("hooks", {}))}
    return(
        {_RenderUtils.render(component["render"])}
    )
}})"""
    wrapper = component.get("wrapper")
    if wrapper:
        wrapper = memo_wrapper_callee(wrapper)
    export_expr = f"{wrapper}{function_expr}" if wrapper else function_expr
    name = component["name"]
    # ``display_name`` is resolved by the caller (``compile_experimental_component_memo``),
    # which is the layer that knows the memo's clean export name — the JS symbol
    # here carries a module hash and would make a poor label.
    display_name = json.dumps(component["display_name"])
    if component.get("pure_wrapper"):
        # Keep the label assignment inside the pure initializer, so bundlers
        # can remove the entire unused export from a shared component module.
        return (
            f"\nexport const {name} = /*#__PURE__*/ (() => {{\n"
            f"const {name} = {export_expr};\n"
            f"{name}.displayName = {display_name};\n"
            f"return {name};\n"
            "})();\n"
        )
    return (
        f"\nexport const {name} = {export_expr};\n"
        f"{name}.displayName = {display_name};\n"
    )


def memo_components_template(
    imports: list[_ImportDict],
    components: list[dict[str, Any]],
    functions: list[dict[str, Any]],
    dynamic_imports: Iterable[str],
    custom_codes: Iterable[str],
) -> str:
    """Template for custom component.

    Args:
        imports: List of import statements.
        components: List of component definitions.
        functions: List of function definitions.
        dynamic_imports: List of dynamic import statements.
        custom_codes: List of custom code snippets.

    Returns:
        Rendered custom component code as string.
    """
    dynamic_imports_str = "\n".join(dynamic_imports)
    custom_code_str = "\n".join(custom_codes)

    components_code = "".join(map(_render_memo_component, components))

    functions_code = ""
    for function in functions:
        functions_code += (
            f"\nexport const {function['name']} = {function['function']};\n"
        )

    imports_str = _RenderUtils.get_imports(
        imports, custom_code_str, functions_code, components_code
    )

    return f"""
{imports_str}

{dynamic_imports_str}

{custom_code_str}

{functions_code}

{components_code}"""


def memo_single_component_template(
    imports: list[_ImportDict],
    component: dict[str, Any],
    dynamic_imports: Iterable[str],
    custom_codes: Iterable[str],
) -> str:
    """Template for a single memoized component in its own module.

    Args:
        imports: List of import statements for this memo only.
        component: The single component definition to render.
        dynamic_imports: Dynamic import statements scoped to this memo.
        custom_codes: Custom code snippets scoped to this memo.

    Returns:
        The rendered standalone memo module code.
    """
    dynamic_imports_str = "\n".join(dynamic_imports)
    custom_code_str = "\n".join(custom_codes)

    component_code = _render_memo_component(component)
    imports_str = _RenderUtils.get_imports(imports, custom_code_str, component_code)

    return f"""
{imports_str}

{dynamic_imports_str}

{custom_code_str}

{component_code}"""


def memo_single_function_template(
    imports: list[_ImportDict],
    function: dict[str, Any],
) -> str:
    """Template for a single function memo in its own module.

    Args:
        imports: List of import statements for this memo only.
        function: The single function memo definition.

    Returns:
        The rendered standalone function memo module code.
    """
    function_code = f"export const {function['name']} = {function['function']};"
    return f"""
{_RenderUtils.get_imports(imports, function_code)}

{function_code}
"""


def styles_template(stylesheets: list[str]) -> str:
    """Template for styles.css.

    Args:
        stylesheets: List of stylesheets to include.

    Returns:
        Rendered styles.css content as string.
    """
    return "@layer __reflex_base;\n" + "\n".join([
        f"@import url('{sheet_name}');" for sheet_name in stylesheets
    ])


def _render_hooks(hooks: dict[str, VarData | None]) -> str:
    """Render hooks in the order they were declared and merged.

    Every hook's dependencies are declared before it, so declaration order is
    the dependency order. The field subscriptions to one state merge into the
    first of them, which comes before every hook that reads that state.

    Args:
        hooks: Dictionary of hooks to render.

    Returns:
        Rendered hooks code as string.
    """
    # Imported here: reflex_base.client_state imports this module.
    from reflex_base.client_state import _check_declarations

    _check_declarations(hooks)
    return "\n".join(_merge_state_hooks(hooks))
