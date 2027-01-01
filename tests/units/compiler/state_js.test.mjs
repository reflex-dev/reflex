import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const source = await readFile(
  new URL(
    "../../../packages/reflex-frontend/src/utils/state.js",
    import.meta.url,
  ),
  "utf8",
);
const websocketSource = await readFile(
  new URL(
    "../../../packages/reflex-frontend/src/utils/helpers/websocket.js",
    import.meta.url,
  ),
  "utf8",
);
// Dependency-free, so evaluated for real rather than stubbed.
const readSource = (relative) =>
  readFile(
    new URL(
      `../../../packages/reflex-frontend/src/${relative}`,
      import.meta.url,
    ),
    "utf8",
  );
const realModules = {
  "$/utils/event_results": await readSource("utils/event_results.js"),
  "$/utils/helpers/message_size": await readSource(
    "utils/helpers/message_size.js",
  ),
  "$/utils/helpers/show_error": await readSource("utils/helpers/show_error.js"),
};
const tokenKey = "reflex:ws://localhost:8000/_event:token";

/** Evaluate the actual frontend module with controlled transport and browser APIs. */
async function setup({
  browser = true,
  stateful = true,
  disabled = false,
  hidden = false,
  storedToken = "original-token",
  transport = "websocket",
  socketio = false,
  importFails = false,
  deferNamespaceConnect = false,
  deferConnectAck = false,
  stateName = "root",
  clientStorage = {},
  initialState = { root: {}, child: {} },
  dropConnects = 0,
  dropReason = "transport close",
  maxPayload = 1_000_000,
  eventUrl = "ws://localhost:8000/_event",
  firstPayload = {},
  reconnectPayload,
  react = { useCallback() {}, useEffect() {}, useRef() {}, useState() {} },
} = {}) {
  const sockets = [];
  const microtasks = [];
  const timers = new Map();
  const sessionTimers = new Map();
  const firstHydrates = [];
  const onLoadInternalEvent = `${stateName}.test_on_load_internal`;
  const updates = [];
  const consoleErrors = [];
  let connectErrors = [];
  const errorUpdates = [];
  const window = new EventTarget();
  window.location = new URL("http://localhost:3000/page?query=value");
  const storage = new Map(storedToken ? [[tokenKey, storedToken]] : []);
  window.sessionStorage = {
    getItem: (key) => storage.get(key),
    setItem: (key, value) => storage.set(key, value),
  };
  const localStorage = {
    // A tab with a saved token has a session cookie that is not yet due.
    items: new Map(
      storedToken
        ? [[tokenKey.replace(/token$/, "expires_at"), Date.now() + 3600000]]
        : [],
    ),
    getItem(key) {
      return this.items.get(key) ?? null;
    },
    setItem(key, value) {
      this.items.set(key, String(value));
    },
  };
  window.localStorage = localStorage;
  const document = new EventTarget();
  document.cookie = disabled ? "backend-enabled=false" : "";
  document.visibilityState = hidden ? "hidden" : "visible";
  let dispose;
  const context = vm.createContext({
    console: { ...console, error: (...args) => consoleErrors.push(args) },
    URL,
    TextEncoder,
    TextDecoder,
    URLSearchParams,
    performance,
    crypto,
    localStorage,
    ...(browser ? { window, document } : {}),
    queueMicrotask: (fn) => microtasks.push(fn),
    setTimeout: (fn, ms) => {
      // The session refresh waits about an hour here; these tests count the
      // timers of the connection lifecycle, which are far shorter.
      (ms > 60000 ? sessionTimers : timers).set(fn, ms);
      return fn;
    },
    clearTimeout: (fn) => timers.delete(fn) || sessionTimers.delete(fn),
  });
  window.setTimeout = context.setTimeout;
  window.clearTimeout = context.clearTimeout;

  /** A transport double shared by the plain WebSocket and socket.io clients. */
  function fakeSocket(kind, url, opts) {
    // The token rides in the connect's auth payload, never in the socket URL.
    assert.equal(opts.query, undefined);
    const handlers = new Map();
    const socket = {
      kind,
      handlers,
      connected: false,
      opens: 0,
      namespaceConnects: 0,
      disconnects: 0,
      offs: 0,
      events: [],
      // Like socket.io-client: the URL path names the namespace.
      nsp: new URL(url).pathname,
      // Engine.IO frames of the CONNECT packets sent to the server.
      frames: [],
      io: {
        opts,
        // The handshake announces the server's limit.
        engine: {
          _maxPayload: maxPayload,
          transport: { name: opts.transports?.[0] },
        },
        // Like socket.io-parser's Encoder.encodeAsString.
        encoder: {
          encodes: 0,
          encode({ type, nsp, data }) {
            this.encodes++;
            const prefix = nsp && nsp !== "/" ? `${nsp},` : "";
            return [`${type}${prefix}${JSON.stringify(data, this.replacer)}`];
          },
        },
        decoder: {},
      },
      open() {
        this.opens++;
      },
      on(name, handler) {
        handlers.set(name, handler);
      },
      off() {
        this.offs++;
      },
      emit() {},
      connect() {
        // A ready transport can deliver these synchronously on namespace connect.
        for (const name of [
          "connect",
          "connect_error",
          "event",
          "new_token",
          "disconnect",
        ]) {
          assert.ok(handlers.has(name), `missing handler: ${name}`);
        }
        this.finishNamespaceConnect = () => {
          // Both clients call an auth function as they send the connect.
          if (typeof this.auth === "function") {
            this.auth((auth) => {
              this.auth = auth;
            });
          }
          if (kind === "socketio") {
            // Like Manager._packet: encode the auth callback's resolved payload.
            const frames = this.io.encoder.encode({
              type: 0,
              nsp: this.nsp,
              data: this.auth,
            });
            if (frames.length === 0) {
              return;
            }
            this.frames.push(...frames.map((frame) => `4${frame}`));
          } else if (
            JSON.stringify(["_connect", this.auth]).length > maxPayload
          ) {
            // Like ReflexWebSocket when the backend refuses its connect frame
            // for its size.
            const error = new Error(
              "Hydration payload exceeds the server limit. Reduce browser storage data and reload.",
            );
            error.code = "hydration_payload_too_large";
            handlers.get("connect_error")(error);
            return;
          }
          this.namespaceConnects++;
          if (this.namespaceConnects <= dropConnects) {
            // The transport closes before the CONNECT is acknowledged.
            if (kind === "websocket") {
              // The plain WebSocket reports a close before its handshake as a
              // failed attempt only.
              handlers.get("connect_error")(
                new Error("websocket connection failed"),
              );
              return;
            }
            // A socket.io transport error reports connect_error before the
            // disconnect.
            if (dropReason === "transport error") {
              handlers.get("connect_error")(new Error("xhr post error"));
            }
            handlers.get("disconnect")(dropReason);
            return;
          }
          this.finishConnectAck = () => {
            this.connected = true;
            const connected = handlers.get("connect")();
            handlers.get("new_token")("assigned-token");
            handlers.get("event")({ delta: { child: { count: 7 } } });
            return connected;
          };
          if (!deferConnectAck) this.finishConnectAck();
        };
        if (!deferNamespaceConnect) this.finishNamespaceConnect();
      },
      emit(name, event) {
        this.events.push({ name, event });
      },
      disconnect() {
        this.disconnects++;
        this.connected = false;
      },
    };
    sockets.push(socket);
    return socket;
  }
  // Called with `new`: a constructor returning an object yields that object.
  function ReflexWebSocket(url, opts) {
    return fakeSocket("websocket", url, opts);
  }
  const io = (url, opts) => fakeSocket("socketio", url, opts);
  const imports = {
    "socket.io-client": { default: io },
    "$/utils/helpers/websocket": {
      ReflexWebSocket,
      disableChannels() {},
      getChannel() {},
    },
    mergician: { mergician() {} },
    "$/env.json": {
      default: {
        EVENT: eventUrl,
        TRANSPORT: transport,
        SOCKETIO: socketio,
      },
    },
    "$/reflex.json": { default: { version: "test" } },
    "universal-cookie": { default: class {} },
    react,
    "react-router": {
      useLocation: () => ({ pathname: "/", search: "", hash: "" }),
      useNavigate: () => () => {},
      useSearchParams: () => [new URLSearchParams()],
      useParams: () => ({}),
    },
    "$/utils/context-registry": {
      app: {
        initialEvents(first) {
          firstHydrates.push(first);
          // Like ReflexEvent, a later hydrate without stored values has no payload.
          return [
            first
              ? {
                  name: "root.hydrate_and_load",
                  payload: { hashes: ["defaults"], ...firstPayload },
                }
              : reconnectPayload
                ? { name: "root.hydrate_and_load", payload: reconnectPayload }
                : { name: "root.hydrate_and_load" },
          ];
        },
        initialState: stateful ? initialState : {},
        onLoadInternalEvent() {},
        on_load_internal_event: onLoadInternalEvent,
        state_name: stateName,
        stateSchema: { version: "test" },
        clientStorage,
        exception_state_name: "exception",
      },
      eventLoop: { addEvents() {}, connectErrors: [] },
    },
    "$/utils/client_state": {
      CLIENT_STATE_REF: "__client_state",
      getClientState: () => undefined,
      // Published on `refs` when the module loads, so it has to answer.
      getClientStore: () => ({}),
      setClientState: () => {},
    },
    "$/utils/helpers/json": {
      parseJsonLenient() {},
      undefinedToNull: (_k, v) => (v === undefined ? null : v),
    },
    "$/utils/helpers/debounce": { default() {} },
    "$/utils/helpers/throttle": { default() {} },
    "$/utils/helpers/upload": { uploadFiles() {} },
  };
  // Node before 22.21 and 24.6 lets go of a linked module once linking is done
  // and segfaults evaluating one the GC freed since (nodejs/node#59117), so
  // keep every one alive.
  const linked = [];
  const link = (name) => {
    // state.js imports itself to hand its exports to server-provided scripts.
    if (name === "$/utils/state") return module;
    let dependency;
    if (realModules[name] !== undefined) {
      dependency = new vm.SourceTextModule(realModules[name], { context });
    } else {
      assert.ok(imports[name], `unexpected import: ${name}`);
      dependency = new vm.SyntheticModule(
        Object.keys(imports[name]),
        function () {
          for (const [key, value] of Object.entries(imports[name]))
            this.setExport(key, value);
        },
        { context },
      );
    }
    linked.push(dependency);
    return dependency;
  };
  // The hydrate size error state.js reports comes from the real transport module.
  const transportModule = new vm.SourceTextModule(websocketSource, { context });
  await transportModule.link(link);
  await transportModule.evaluate();
  const { HYDRATION_PAYLOAD_TOO_LARGE, hydrationTooLargeError } =
    transportModule.namespace;
  Object.assign(imports["$/utils/helpers/websocket"], {
    HYDRATION_PAYLOAD_TOO_LARGE,
    hydrationTooLargeError,
  });
  const module = new vm.SourceTextModule(source, {
    context,
    initializeImportMeta(meta) {
      meta.hot = {
        dispose(fn) {
          dispose = fn;
        },
      };
    },
    // The socket.io client is imported on demand.
    async importModuleDynamically(name) {
      if (importFails) {
        // A chunk missing after a redeploy; browsers cache the failure.
        throw new TypeError("Failed to fetch dynamically imported module");
      }
      const imported = link(name);
      await imported.link(() => {});
      await imported.evaluate();
      return imported;
    },
  });
  await module.link(link);
  await module.evaluate();
  const socket = { current: null };
  return {
    sockets,
    timers,
    firstHydrates,
    onLoadInternalEvent,
    window,
    localStorage,
    socket,
    updates,
    consoleErrors,
    get connectErrors() {
      // Like React with pending work, apply queued updaters only on render.
      for (const update of errorUpdates.splice(0)) {
        connectErrors =
          typeof update === "function" ? update(connectErrors) : update;
      }
      return connectErrors;
    },
    module,
    dispose,
    flush: () => microtasks.splice(0).forEach((fn) => fn()),
    connect: (transports = ["websocket"]) =>
      module.namespace.connect(
        socket,
        { child: (delta) => updates.push(delta.count) },
        transports,
        (update) => errorUpdates.push(update),
        clientStorage,
        () => {},
        { current: {} },
      ),
  };
}

test("warm the transport without opening a session, then reuse it with every handler attached", async () => {
  const app = await setup();
  app.flush();
  assert.equal(app.sockets.length, 1);
  assert.equal(app.sockets[0].kind, "websocket");
  assert.equal(app.sockets[0].opens, 1);
  assert.equal(app.sockets[0].namespaceConnects, 0);
  assert.deepEqual(app.firstHydrates, []);
  await app.connect();
  assert.equal(app.sockets.length, 1);
  assert.equal(app.socket.current.namespaceConnects, 1);
  assert.deepEqual(app.updates, [7]);
  assert.deepEqual(app.firstHydrates, [true]);
  assert.equal(app.timers.size, 0);
  assert.equal(app.window.sessionStorage.getItem(tokenKey), "assigned-token");
  assert.equal(app.socket.current.auth.event.router_data.pathname, "/page");
  assert.deepEqual(app.socket.current.auth.state_schema, { version: "test" });
});

test("connection auth uses the route current when the namespace connects", async () => {
  const app = await setup({ deferNamespaceConnect: true });
  app.flush();
  await app.connect();
  assert.equal(app.socket.current.namespaceConnects, 0);
  app.window.location = new URL("http://localhost:3000/other?query=value");
  app.socket.current.finishNamespaceConnect();
  assert.equal(app.socket.current.namespaceConnects, 1);
  assert.equal(app.socket.current.auth.event.router_data.pathname, "/other");
  assert.equal(
    app.socket.current.auth.event.router_data.asPath,
    "/other?query=value",
  );
});

test("queued on_load is kept when navigation follows auth capture", async () => {
  const stateName = "reflex___state____root";
  const app = await setup({ deferConnectAck: true, stateName });
  app.flush();
  await app.connect();
  const socket = app.socket.current;
  assert.equal(socket.namespaceConnects, 1);
  assert.equal(socket.auth.event.router_data.asPath, "/page?query=value");

  app.window.location = new URL("http://localhost:3000/other?query=value");
  const onLoadEvent = { name: app.onLoadInternalEvent, payload: {} };
  await app.module.namespace.queueEvents(
    [onLoadEvent],
    app.socket,
    false,
    () => {},
    { current: {} },
  );
  assert.equal(app.module.namespace.isStateful(), true);

  await socket.finishConnectAck();

  assert.deepEqual(JSON.parse(JSON.stringify(socket.events)), [
    {
      name: "event",
      event: {
        ...onLoadEvent,
        router_data: {
          pathname: "/other",
          asPath: "/other?query=value",
          query: { query: "value" },
        },
      },
    },
  ]);
});

test("queued on_loads for a newer route are sent once, after the last storage update", async () => {
  const stateName = "reflex___state____root";
  const app = await setup({ deferConnectAck: true, stateName });
  app.flush();
  await app.connect();
  const socket = app.socket.current;

  // Each navigation queues the browser storage it read, then its on_load.
  app.window.location = new URL("http://localhost:3000/other?query=value");
  const onLoadEvent = { name: app.onLoadInternalEvent, payload: {} };
  const storageEvent = (value) => ({
    name: `${stateName}.update_vars_internal_state.update_vars_internal`,
    payload: { vars: { "root.token": value } },
  });
  await app.module.namespace.queueEvents(
    [storageEvent("first"), { ...onLoadEvent }],
    app.socket,
    false,
    () => {},
    { current: {} },
  );
  await app.module.namespace.queueEvents(
    [storageEvent("second"), { ...onLoadEvent }],
    app.socket,
    false,
    () => {},
    { current: {} },
  );
  await socket.finishConnectAck();

  const router_data = {
    pathname: "/other",
    asPath: "/other?query=value",
    query: { query: "value" },
  };
  assert.deepEqual(JSON.parse(JSON.stringify(socket.events)), [
    { name: "event", event: { ...storageEvent("first"), router_data } },
    { name: "event", event: { ...storageEvent("second"), router_data } },
    { name: "event", event: { ...onLoadEvent, router_data } },
  ]);
});

test("queued on_load is discarded when only the hash changes after auth capture", async () => {
  const stateName = "reflex___state____root";
  const app = await setup({ deferConnectAck: true, stateName });
  app.window.location = new URL("http://localhost:3000/other?query=value#top");
  app.flush();
  await app.connect();
  const socket = app.socket.current;

  app.window.location = new URL("http://localhost:3000/other?query=value");
  const onLoadEvent = { name: app.onLoadInternalEvent, payload: {} };
  await app.module.namespace.queueEvents(
    [onLoadEvent],
    app.socket,
    false,
    () => {},
    { current: {} },
  );
  await socket.finishConnectAck();

  assert.deepEqual(JSON.parse(JSON.stringify(socket.events)), []);
});

test("the size check encodes a CONNECT packet once and leaves other packets alone", async () => {
  const app = await connectWith("websocket", {}, 1_000_000);
  const { encoder } = app.socket.current.io;
  assert.equal(app.socket.current.namespaceConnects, 1);
  assert.equal(encoder.encodes, 1);
  assert.match(app.socket.current.frames[0], /"name":"root.hydrate_and_load"/);

  // A script result over the limit is no hydrate, and no event either: it is
  // encoded as before (sendScriptResult measures it itself).
  const event = {
    type: 2,
    nsp: "/_event",
    data: ["result", "x".repeat(1_000_001)],
  };
  assert.equal(encoder.encode(event).length, 1);
  assert.equal(encoder.encodes, 2);
  assert.equal(app.connectErrors.length, 0);
});

/** Measure a frame like the Engine.IO server: code points per websocket text frame, bytes per polling body. */
const frameSize = (frame, transport) =>
  transport === "websocket"
    ? [...frame].length
    : new TextEncoder().encode(frame).byteLength;

/** Replace the random page id each loaded app sends, so frames of two apps compare. */
const withPlaceholderPage = (frame) =>
  frame.replace(/"page":"[^"]+"/, '"page":"<page>"');

/** Connect a socket.io app whose first hydrate carries the payload, with the given server limit. */
async function connectWith(transport, firstPayload, maxPayload, options = {}) {
  const app = await setup({
    socketio: true,
    firstPayload,
    maxPayload,
    ...options,
  });
  app.flush();
  await app.connect([transport]);
  return app;
}

for (const transport of ["websocket", "polling"]) {
  test(`the ${transport} size check measures the namespaced frame the server receives`, async () => {
    const payload = {
      vars: { large: "é".repeat(400_001), undefinedValue: undefined },
    };
    const options = { eventUrl: "ws://localhost:8000/api/v1/_event" };
    const probe = await connectWith(
      transport,
      payload,
      Number.MAX_SAFE_INTEGER,
      options,
    );
    const frame = probe.socket.current.frames[0];
    assert.match(frame, /^40\/api\/v1\/_event,\{/);
    assert.match(frame, /"undefinedValue":null/);
    const size = frameSize(frame, transport);

    const fits = await connectWith(transport, payload, size, options);
    assert.equal(fits.socket.current.namespaceConnects, 1);
    assert.deepEqual(fits.socket.current.frames.map(withPlaceholderPage), [
      withPlaceholderPage(frame),
    ]);
    assert.equal(fits.connectErrors.length, 0);

    const app = await connectWith(transport, payload, size - 1, options);
    const socket = app.socket.current;
    assert.equal(socket.namespaceConnects, 0);
    assert.deepEqual(socket.frames, []);
    assert.equal(socket.disconnects, 1);
    assert.equal(app.timers.size, 0);
    assert.equal(app.connectErrors.length, 1);
    const [error] = app.connectErrors;
    assert.equal(error.code, "hydration_payload_too_large");
    const unit = transport === "websocket" ? "characters" : "bytes";
    assert.equal(
      error.message,
      `Hydration payload (${size} ${unit}) exceeds the server limit ` +
        `(${size - 1} ${unit}). Reduce browser storage data and reload.`,
    );
    assert.deepEqual(app.consoleErrors, [[error.message]]);
  });
}

test("the size limit comes from the server handshake, not the frontend build", async () => {
  const payload = { vars: { large: "x".repeat(1_200_000) } };
  const raised = await connectWith("websocket", payload, 2_000_000);
  assert.equal(raised.socket.current.namespaceConnects, 1);
  assert.equal(raised.connectErrors.length, 0);

  const lowered = await connectWith("websocket", payload, 1_000_000);
  assert.equal(lowered.socket.current.namespaceConnects, 0);
  assert.equal(lowered.connectErrors.length, 1);
});

test("websocket limits count code points, polling limits count UTF-8 bytes", async () => {
  // 600,000 code points: 1.2M UTF-16 units and 2.4M UTF-8 bytes.
  const payload = {
    vars: { large: String.fromCodePoint(0x1f600).repeat(600_000) },
  };
  const websocket = await connectWith("websocket", payload, 1_000_000);
  assert.equal(websocket.socket.current.namespaceConnects, 1);
  assert.equal(websocket.connectErrors.length, 0);

  const polling = await connectWith("polling", payload, 1_000_000);
  assert.equal(polling.socket.current.namespaceConnects, 0);
  assert.match(polling.connectErrors[0].message, /bytes/);
});

for (const socketio of [false, true]) {
  const over = socketio ? " over socket.io" : "";

  test(`an oversized first hydrate${over} is reported once and not rebuilt per event`, async () => {
    const app = await setup({
      socketio,
      firstPayload: { vars: { large: "x".repeat(1_000_001) } },
    });
    app.flush();
    await app.connect();
    const socket = app.socket.current;
    // Later events reconnect through connect(), and a visible tab directly.
    await app.connect();
    socket.reconnect();

    assert.deepEqual(app.firstHydrates, [true]);
    assert.equal(socket.namespaceConnects, 0);
    assert.equal(app.timers.size, 0);
    assert.equal(app.connectErrors.length, 1);
    assert.equal(app.connectErrors[0].code, "hydration_payload_too_large");
    assert.deepEqual(app.consoleErrors, [[app.connectErrors[0].message]]);
  });

  test(`an oversized full hydrate on reconnect${over} is reported, not retried`, async () => {
    const app = await setup({
      socketio,
      reconnectPayload: { vars: { large: "x".repeat(1_000_001) } },
    });
    app.flush();
    await app.connect();
    const socket = app.socket.current;
    socket.connected = false;
    socket.handlers.get("disconnect")("transport close");
    socket.reconnect();

    assert.equal(socket.namespaceConnects, 1);
    assert.deepEqual(app.firstHydrates, [true, false]);
    assert.equal(app.timers.size, 0);
    assert.equal(app.connectErrors.length, 1);
    assert.match(app.connectErrors[0].message, /exceeds/);
  });
}

test("a cold session stores only the token assigned by the server", async () => {
  const app = await setup({ storedToken: null });
  app.flush();
  assert.equal(app.sockets.length, 0);
  assert.equal(app.window.sessionStorage.getItem(tokenKey), undefined);
  const saved = [];
  const setItem = app.window.sessionStorage.setItem;
  app.window.sessionStorage.setItem = (key, value) => {
    saved.push(value);
    setItem(key, value);
  };
  await app.connect();
  assert.equal(app.socket.current.auth.token, "");
  assert.deepEqual(saved, ["assigned-token"]);
});

test("a warm transport is kept when the tab's token changes", async () => {
  const app = await setup();
  app.flush();
  const warm = app.sockets[0];
  app.window.sessionStorage.setItem(tokenKey, "replaced-token");
  await app.connect();
  assert.equal(warm.disconnects, 0);
  assert.equal(app.sockets.length, 1);
  assert.equal(app.socket.current, warm);
  assert.equal(app.socket.current.auth.token, "replaced-token");
});

for (const socketio of [false, true]) {
  test(`reconnect ${socketio ? "over socket.io " : ""}uses the assigned token and requests a full hydrate`, async () => {
    const app = await setup({ socketio });
    app.flush();
    await app.connect();
    assert.equal(app.socket.current.kind, socketio ? "socketio" : "websocket");
    app.socket.current.connected = false;
    app.socket.current.reconnect();
    assert.equal(app.sockets.length, 1);
    assert.equal(app.socket.current.auth.token, "assigned-token");
    assert.deepEqual(app.firstHydrates, [true, false]);
    assert.equal(app.socket.current.auth.event.name, "root.hydrate_and_load");
    assert.equal(app.socket.current.namespaceConnects, 2);
  });
}

test("the socket.io client sends the session cookie to a cross-origin backend", async () => {
  const app = await setup({ socketio: true });
  app.flush();
  await app.connect();
  assert.equal(app.socket.current.kind, "socketio");
  // Its polling requests leave cookies out unless credentials are asked for.
  assert.equal(app.socket.current.io.opts.withCredentials, true);
});

for (const socketio of [false, true]) {
  const over = socketio ? " over socket.io" : "";

  test(`a transport closed before the namespace connects${over} backs off with an error`, async () => {
    const app = await setup({ socketio, dropConnects: Infinity });
    app.flush();
    await app.connect();
    const socket = app.socket.current;
    assert.equal(socket.kind, socketio ? "socketio" : "websocket");
    assert.equal(socket.namespaceConnects, 1);
    assert.equal(app.connectErrors.length, 1);
    assert.deepEqual([...app.timers.values()], [200]);

    const [retry] = app.timers.keys();
    app.timers.clear();
    retry();
    assert.equal(socket.namespaceConnects, 2);
    assert.equal(app.connectErrors.length, 2);
    assert.deepEqual([...app.timers.values()], [400]);
  });

  test(`a connect${over} cancels the pending retry`, async () => {
    const app = await setup({ socketio, dropConnects: 1 });
    app.flush();
    await app.connect();
    const socket = app.socket.current;
    assert.equal(app.timers.size, 1);

    // Another path, such as the page becoming visible, reconnects first.
    socket.reconnect();
    assert.equal(socket.connected, true);
    assert.equal(app.timers.size, 0);

    socket.connected = false;
    socket.handlers.get("disconnect")("io server disconnect");
    assert.equal(socket.namespaceConnects, 2);
    assert.equal(app.timers.size, 0);
  });

  test(`a dropped connection${over} reconnects at once`, async () => {
    const app = await setup({ socketio });
    app.flush();
    await app.connect();
    const socket = app.socket.current;
    socket.connected = false;
    socket.handlers.get("disconnect")("transport close");
    assert.equal(socket.namespaceConnects, 2);
    assert.equal(app.connectErrors.length, 0);
    assert.equal(app.timers.size, 0);
  });
}

test("a socket.io transport error before the namespace connects retries once with backoff", async () => {
  const app = await setup({
    socketio: true,
    dropConnects: 2,
    dropReason: "transport error",
  });
  await app.connect();
  const socket = app.socket.current;
  assert.equal(socket.namespaceConnects, 1);
  assert.equal(app.connectErrors.length, 1);
  assert.deepEqual([...app.timers.values()], [200]);

  const [retry] = app.timers.keys();
  app.timers.clear();
  retry();
  assert.equal(socket.namespaceConnects, 2);
  assert.deepEqual([...app.timers.values()], [400]);
});

for (const reason of ["timeout", "pagehide", "hot reload"]) {
  test(`discard an unclaimed warm transport on ${reason}`, async () => {
    const app = await setup();
    app.flush();
    const warm = app.sockets[0];
    if (reason === "timeout") [...app.timers.keys()][0]();
    if (reason === "pagehide") app.window.dispatchEvent(new Event("pagehide"));
    if (reason === "hot reload") app.dispose();
    assert.equal(warm.disconnects, 1);
    // The transport's offline listener goes with it.
    assert.equal(warm.offs, 1);
    assert.equal(app.timers.size, 0);
    await app.connect();
    assert.equal(app.sockets.length, 2);
    assert.equal(app.socket.current.namespaceConnects, 1);
  });
}

test("a synchronous mount does not leave a second speculative connection", async () => {
  const app = await setup();
  await app.connect();
  app.flush();
  assert.equal(app.sockets.length, 1);
});

test("hot reload before the microtask runs prevents speculative setup", async () => {
  const app = await setup();
  app.dispose();
  app.flush();
  assert.equal(app.sockets.length, 0);
});

test("blocked session storage fails the connect, not speculative setup", async () => {
  const app = await setup();
  app.window.sessionStorage.getItem = () => {
    throw new Error("storage blocked");
  };
  // The warmed transport carries no token, so it never reads session storage.
  app.flush();
  assert.equal(app.sockets.length, 1);
  // Reported, not rejected: the unhandled rejection handler adds an event,
  // which reconnects, which would fail again without end.
  await app.connect();
  assert.equal(app.sockets[0].namespaceConnects, 0);
  assert.match(String(app.connectErrors[0]), /storage blocked/);
  // A later attempt is not locked out by the failed one.
  app.window.sessionStorage.getItem = () => "original-token";
  await app.connect();
  assert.equal(app.sockets.length, 1);
});

test("a socket.io client that fails to load is a connection error", async () => {
  const app = await setup({ socketio: true, importFails: true });
  await app.connect();
  assert.equal(app.socket.current, null);
  assert.equal(app.connectErrors.length, 1);
  assert.match(String(app.connectErrors[0]), /dynamically imported module/);
});

for (const transport of ["websocket", "polling"]) {
  test(`socket.io over ${transport} gets the engine.io transport and the boot event`, async () => {
    // TRANSPORT is an engine.io name, handed to socket.io-client as is.
    const app = await setup({ socketio: true, transport });
    app.flush();
    await app.connect([transport]);
    assert.equal(app.sockets.length, 1);
    assert.equal(app.socket.current.kind, "socketio");
    assert.equal(app.socket.current.io.opts.autoConnect, false);
    assert.deepEqual([...app.socket.current.io.opts.transports], [transport]);
    assert.equal(app.socket.current.namespaceConnects, 1);
    assert.deepEqual(app.firstHydrates, [true]);
    assert.equal(app.socket.current.auth.event.router_data.pathname, "/page");
  });
}

for (const config of [
  { browser: false },
  { stateful: false },
  { disabled: true },
  { hidden: true },
  // The socket.io client is only loaded on connect.
  { socketio: true },
]) {
  test(`skip speculative connections for ${JSON.stringify(config)}`, async () => {
    const app = await setup(config);
    app.flush();
    assert.equal(app.sockets.length, 0);
    assert.equal(app.timers.size, 0);
  });
}

/** Run `useEventLoop` once with minimal hooks, keeping the effects it registers. */
async function mountEventLoop(clientStorage = {}, initialState) {
  const effects = [];
  const sent = [];
  const emitted = {
    connected: true,
    emit: (name, payload) => sent.push(payload),
  };
  let refs = 0;
  const harness = await setup({
    clientStorage,
    initialState,
    react: {
      useCallback: (fn) => fn,
      useEffect: (fn) => effects.push(fn),
      // The first ref is the socket; hand it a connected stand-in.
      useRef: (initial) => ({ current: refs++ === 0 ? emitted : initial }),
      useState: (initial) => [initial, () => {}],
    },
  });
  harness.module.namespace.useEventLoop(
    () => {},
    () => [],
    clientStorage,
  );
  return { harness, effects, sent };
}

test("window.onerror reports an error event that carries no Error object", async () => {
  const { harness, effects, sent } = await mountEventLoop();
  // Only the frontend-error effect touches `window.onerror`.
  for (const effect of effects) effect();
  assert.equal(typeof harness.window.onerror, "function");

  // The benign ResizeObserver notification: a message, but `error` is null.
  const message =
    "ResizeObserver loop completed with undelivered notifications.";
  assert.doesNotThrow(() =>
    harness.window.onerror(
      message,
      "http://localhost:3000/app.js",
      12,
      34,
      null,
    ),
  );
  await new Promise((resolve) => setImmediate(resolve));

  const event = sent.find(
    (e) => e.name === "exception.handle_frontend_exception",
  );
  assert.ok(
    event,
    `expected a frontend exception event, got ${JSON.stringify(sent)}`,
  );
  assert.equal(
    event.payload.info,
    message + "\n    at http://localhost:3000/app.js:12:34",
  );
  assert.equal(event.payload.component_stack, "");
});

test("window.onerror preserves the original Error message", async () => {
  const { harness, effects, sent } = await mountEventLoop();
  for (const effect of effects) effect();
  const error = new TypeError("same old message");
  error.stack = "TypeError: same old message\n    at app.js:1:2";
  assert.equal(
    harness.window.onerror("ignored", "ignored.js", 9, 8, error),
    false,
  );
  await new Promise((resolve) => setImmediate(resolve));
  const event = sent.find(
    (e) => e.name === "exception.handle_frontend_exception",
  );
  assert.ok(event);
  assert.equal(
    event.payload.info,
    error.name + ": " + error.message + "\n" + error.stack,
  );
  assert.equal(event.payload.component_stack, "");
});

test("window.onerror does not report an error report the transport dropped", async () => {
  const { harness, effects, sent } = await mountEventLoop();
  for (const effect of effects) effect();
  // What the transport reports for an event over the backend's limit.
  const droppedError = (event) =>
    Object.assign(new Error(`Message "${event}" is too big`), { event });
  assert.equal(
    harness.window.onerror(
      "ignored",
      null,
      null,
      null,
      droppedError("exception.handle_frontend_exception"),
    ),
    false,
  );
  harness.window.onerror(
    "ignored",
    null,
    null,
    null,
    droppedError("state.big"),
  );
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(
    sent
      .filter((e) => e.name === "exception.handle_frontend_exception")
      .map((e) => e.payload.info.split("\n")[0]),
    ['Error: Message "state.big" is too big'],
  );
});

test("window.onerror reports a thrown value that is not an object", async () => {
  const { harness, effects, sent } = await mountEventLoop();
  for (const effect of effects) effect();
  // What the client script catches pass on for `throw "failed"`.
  assert.equal(
    harness.window.onerror(undefined, null, null, null, "failed"),
    false,
  );
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(
    sent.filter((e) => e.name === "exception.handle_frontend_exception").length,
    1,
  );
});

test("a storage event syncs every synced var that shares the storage name", async () => {
  const clientStorage = {
    local_storage: {
      first: { name: "shared", sync: true },
      second: { name: "shared", sync: true },
      other: { name: "other", sync: true },
      unsynced: { name: "shared" },
    },
  };
  const { harness, effects, sent } = await mountEventLoop(clientStorage);
  for (const effect of effects) effect();
  harness.localStorage.items.set("shared", "stored");

  const event = new Event("storage");
  event.key = "shared";
  event.storageArea = harness.localStorage;
  harness.window.dispatchEvent(event);
  await new Promise((resolve) => setImmediate(resolve));

  const updates = sent.filter((e) => e.name.endsWith("update_vars_internal"));
  assert.equal(updates.length, 1, JSON.stringify(sent));
  // The vars come from the vm's realm, so compare their serialised form.
  assert.equal(
    JSON.stringify(updates[0].payload.vars),
    JSON.stringify({ first: "stored", second: "stored" }),
  );
});

test("storage names that are Object.prototype properties sync like any other", async () => {
  const clientStorage = {
    local_storage: {
      "root.first": { name: "constructor", sync: true },
      "root.second": { name: "constructor", sync: true },
      "root.third": { name: "__proto__", sync: true },
    },
  };
  const { harness, effects, sent } = await mountEventLoop(clientStorage, {
    root: { first: "", second: "", third: "third default" },
  });
  assert.doesNotThrow(() => {
    for (const effect of effects) effect();
  });
  harness.localStorage.items.set("constructor", "stored");

  for (const key of ["constructor", "toString", "__proto__"]) {
    const event = new Event("storage");
    event.key = key;
    event.storageArea = harness.localStorage;
    harness.window.dispatchEvent(event);
  }
  await new Promise((resolve) => setImmediate(resolve));

  // Only the names a var declared are synced, and a name's vars all are.
  const updates = sent.filter((e) => e.name.endsWith("update_vars_internal"));
  assert.equal(updates.length, 2, JSON.stringify(sent));
  assert.equal(
    JSON.stringify(updates[0].payload.vars),
    JSON.stringify({ "root.first": "stored", "root.second": "stored" }),
  );
  // A name with no stored value syncs its var's default.
  assert.equal(
    JSON.stringify(updates[1].payload.vars),
    JSON.stringify({ "root.third": "third default" }),
  );
});

test("clearing localStorage syncs every synced var's own default", async () => {
  const { harness, effects, sent } = await mountEventLoop(
    {
      local_storage: {
        "root.first": { name: "shared", sync: true },
        "root.second": { name: "shared", sync: true },
        "root.other": { sync: true },
        "root.unsynced": { name: "shared" },
      },
    },
    {
      root: {
        first: "first default",
        second: "second default",
        other: "other default",
        unsynced: "unsynced default",
      },
    },
  );
  effects.forEach((effect) => effect());
  const event = new Event("storage");
  event.key = null;
  event.storageArea = harness.localStorage;
  harness.window.dispatchEvent(event);
  await new Promise((resolve) => setImmediate(resolve));
  const updates = sent.filter((event) =>
    event.name.endsWith("update_vars_internal"),
  );
  assert.equal(updates.length, 2, JSON.stringify(sent));
  // Vars that share a name each get their own default, as a page load gives.
  assert.equal(
    JSON.stringify(updates[0].payload.vars),
    JSON.stringify({
      "root.first": "first default",
      "root.second": "second default",
    }),
  );
  assert.equal(
    JSON.stringify(updates[1].payload.vars),
    JSON.stringify({ "root.other": "other default" }),
  );
});

test("a sessionStorage clear does not sync localStorage vars", async () => {
  const { harness, effects, sent } = await mountEventLoop({
    local_storage: { first: { sync: true } },
  });
  effects.forEach((effect) => effect());
  const event = new Event("storage");
  event.key = null;
  event.storageArea = harness.window.sessionStorage;
  harness.window.dispatchEvent(event);
  assert.equal(sent.length, 0);
});

test("clearing localStorage without synced vars queues no updates", async () => {
  const { harness, effects, sent } = await mountEventLoop({
    local_storage: { unsynced: { name: "unused" } },
  });
  for (const effect of effects) effect();
  const event = new Event("storage");
  event.key = null;
  event.storageArea = harness.localStorage;
  harness.window.dispatchEvent(event);
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(sent.length, 0);
});

/** Send the sync event of a synced storage name, as another tab's change queues it. */
async function sendStorageSync(app, key, state_keys) {
  const sent = [];
  app.socket.current.emit = (name, payload) => sent.push(payload);
  const { applyEvent, ReflexEvent } = app.module.namespace;
  await applyEvent(
    ReflexEvent("_sync_local_storage", { key, state_keys }),
    app.socket.current,
    () => {},
    {},
  );
  return sent;
}

/** Set up a connected app with one synced var stored under "shared". */
async function connectSyncedStorage(defaultValue, socketio = false) {
  const app = await setup({
    socketio,
    clientStorage: {
      local_storage: { "child.value": { name: "shared", sync: true } },
    },
    initialState: { root: {}, child: { value: defaultValue } },
  });
  app.flush();
  await app.connect();
  return app;
}

for (const defaultValue of ["", "light"]) {
  test(`a removed synced key sends its default ${JSON.stringify(defaultValue)} and the echo leaves storage empty`, async () => {
    const app = await connectSyncedStorage(defaultValue);
    const sent = await sendStorageSync(app, "shared", ["child.value"]);
    assert.equal(
      JSON.stringify(sent.map((event) => event.payload.vars)),
      JSON.stringify([{ "child.value": defaultValue }]),
    );
    // The backend stores the default and echoes it back.
    app.socket.current.handlers.get("event")({
      delta: { child: { value: defaultValue } },
    });
    assert.equal(app.localStorage.getItem("shared"), null);
  });
}

test("a synced value too large to send over socket.io is not taken for the echo of a send", async () => {
  const app = await connectSyncedStorage("light", true);
  const socket = app.socket.current;
  // Like Manager._packet: the encoder, which drops an event over the limit,
  // runs inside emit.
  const frames = [];
  socket.emit = (name, payload) => {
    frames.push(
      ...socket.io.encoder.encode({
        type: 2,
        nsp: socket.nsp,
        data: [name, payload],
      }),
    );
  };
  socket.io.engine._maxPayload = 10;
  app.window.alert = () => {};
  const { applyEvent, ReflexEvent } = app.module.namespace;
  await applyEvent(
    ReflexEvent("_sync_local_storage", {
      key: "shared",
      state_keys: ["child.value"],
    }),
    socket,
    () => {},
    {},
  );
  assert.deepEqual(frames, []);
  socket.io.engine._maxPayload = 1_000_000;
  // The value was never sent, so the backend's equal value is no echo.
  app.socket.current.handlers.get("event")({
    delta: { child: { value: "light" } },
  });
  assert.equal(app.localStorage.getItem("shared"), "light");
});

test("a backend value that differs from the sent default is still written", async () => {
  const app = await connectSyncedStorage("light");
  await sendStorageSync(app, "shared", ["child.value"]);
  // A get_delta override can replace the value; the browser stores its result.
  app.socket.current.handlers.get("event")({
    delta: { child: { value: "server" } },
  });
  assert.equal(app.localStorage.getItem("shared"), "server");
});
