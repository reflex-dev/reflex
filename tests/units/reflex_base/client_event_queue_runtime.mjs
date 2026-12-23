import fs from "node:fs";
import { SourceTextModule, SyntheticModule } from "node:vm";

// Dependency-free frontend modules state.js imports, evaluated for real.
const REAL_MODULES = {
  "$/utils/event_results": new URL(
    "../../../packages/reflex-frontend/src/utils/event_results.js",
    import.meta.url,
  ),
};

/** Evaluate the complete frontend module with isolated dependency stubs. */
export async function createQueueRuntime(
  source,
  {
    uploadFiles,
    throttle,
    dispatch,
    dependencies: dependencyOverrides,
    io,
    env,
    browser,
    initialState = {},
    isDevMode = false,
  } = {},
) {
  const unused = () => {
    throw new Error("Unexpected frontend dependency in queue test");
  };
  const app = {
    initialEvents: (first) => [
      {
        name: "reflex___state.test.hydrate_and_load",
        payload: first ? { hashes: { test_state: "compiled-defaults" } } : {},
      },
    ],
    initialState,
    isDevMode,
    onLoadInternalEvent: unused,
    state_name: "test_state",
    exception_state_name: "test_exception_state",
  };
  const dependencies = {
    "test:browser": {
      window: {
        location: { host: "localhost", pathname: "/", search: "", hash: "" },
      },
      document: {},
      localStorage: { clear() {}, removeItem() {} },
      sessionStorage: { clear() {}, removeItem() {} },
      ...browser,
    },
    "socket.io-client": { default: io ?? unused },
    mergician: { mergician: unused },
    "$/env.json": { default: env ?? {} },
    "universal-cookie": {
      default: class {
        remove() {}
      },
    },
    react: {
      useCallback: (callback) => callback,
      useEffect: () => {},
      useRef: (value) => ({ current: value }),
      useState: (value) => [value, () => {}],
    },
    "react-router": {
      useLocation: () => ({ pathname: "/", search: "", hash: "" }),
      useNavigate: () => unused,
      useSearchParams: () => [new URLSearchParams()],
      useParams: () => ({}),
    },
    "$/utils/context": app,
    "$/utils/client_state": {
      CLIENT_STATE_REF: "__client_state",
      getClientState: unused,
      // Published on `refs` when the module loads, so it has to answer.
      getClientStore: () => ({}),
      setClientState: unused,
    },
    "$/utils/context-registry": {
      app,
      eventLoop: { addEvents: unused, dispatch },
    },
    "$/utils/helpers/debounce": { default: unused },
    "$/utils/helpers/json": { parseJson: unused },
    "$/utils/helpers/message_size": {
      EVENT_TOO_LARGE: Symbol("event_too_large"),
      frameSize: unused,
      limitEventSize: () => {},
      messageSize: unused,
    },
    "$/utils/helpers/show_error": { default: unused },
    "$/utils/helpers/throttle": { default: throttle ?? unused },
    "$/utils/helpers/upload": {
      uploadFiles: uploadFiles ?? unused,
    },
    "$/utils/reflex": { reflex: {} },
    "$/utils/scripts": { default: null },
    "$/utils/helpers/script_modules": {
      createScriptModules: () => {
        throw new Error("No module loaders expected");
      },
    },
    ...dependencyOverrides,
  };
  // Let Node parse the unchanged module; only expose private state to tests.
  const module = new SourceTextModule(
    `import { window, document, localStorage, sessionStorage } from "test:browser";
${source}
export { event_queue };
`,
  );
  const linked = new Map();
  await module.link((specifier) => {
    // state.js imports itself to hand its exports to server-provided scripts.
    if (specifier === "$/utils/state") return module;
    if (!linked.has(specifier) && specifier in REAL_MODULES) {
      linked.set(
        specifier,
        new SourceTextModule(fs.readFileSync(REAL_MODULES[specifier], "utf8")),
      );
    }
    if (!linked.has(specifier)) {
      const exports = dependencies[specifier];
      if (!exports)
        throw new Error(`Unexpected import in queue test: ${specifier}`);
      linked.set(
        specifier,
        new SyntheticModule(Object.keys(exports), function () {
          for (const [name, value] of Object.entries(exports)) {
            this.setExport(name, value);
          }
        }),
      );
    }
    return linked.get(specifier);
  });
  await module.evaluate();
  return module.namespace;
}
