import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";
import { createQueueRuntime } from "./client_event_queue_runtime.mjs";

const source = fs.readFileSync(process.argv[2], "utf8");

// sessionStorage key shared with the auto reload on frontend errors.
const LAST_RELOADED_KEY = "reflex_last_reloaded_on_error";
const BANNER_ID = "reflex-new-version-banner";
const MISMATCH_EVENT = "reflex:state-mismatch";
const FRONTEND_SCHEMA = "frontend-schema";

/** A DOM element stub: enough for the banner the runtime builds. */
const element = (tag) => ({
  tag,
  children: [],
  style: {},
  attributes: {},
  append(...nodes) {
    this.children.push(...nodes);
  },
  setAttribute(name, value) {
    this.attributes[name] = value;
  },
});

/** Connect the real event handler to an isolated socket and browser storage. */
async function createConnection(
  t,
  dispatch = {},
  { isDevMode = false, lastReload, socketio = false, denyStorage = false } = {},
) {
  const warn = t.mock.method(console, "warn", () => {});
  const handlers = new Map();
  const sent = [];
  // The kind of each transport the runtime created.
  const created = [];
  const saved = new Map();
  const reloads = [];
  const session = new Map([["token", "test-token"]]);
  const windowEvents = new EventTarget();
  if (lastReload !== undefined) {
    session.set(LAST_RELOADED_KEY, String(lastReload));
  }
  const sessionStorage = {
    getItem: (key) => session.get(key) ?? null,
    setItem: (key, value) => session.set(key, String(value)),
  };
  const localStorage = {
    getItem: (key) => saved.get(key) ?? null,
    setItem: (key, value) => saved.set(key, value),
  };
  const window = {
    clearTimeout,
    location: {
      pathname: "/",
      search: "",
      hash: "",
      reload: () => reloads.push(true),
    },
    sessionStorage,
    localStorage,
    clearTimeout() {},
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent: (event) => windowEvents.dispatchEvent(event),
  };
  if (denyStorage) {
    // What a browser that blocks site storage does: reading either throws.
    for (const name of ["sessionStorage", "localStorage"]) {
      Object.defineProperty(window, name, {
        get() {
          throw new Error("SecurityError: Access is denied for this document.");
        },
      });
    }
  }
  const body = element("body");
  let authPayload;
  const socket = {
    connected: false,
    io: {
      opts: {},
      encoder: { encode: (packet) => [JSON.stringify(packet)] },
      decoder: {},
    },
    on: (name, handler) => handlers.set(name, handler),
    emit: (name, value) => sent.push({ name, value }),
    connect: () => {
      if (typeof socket.auth === "function") {
        socket.auth((auth) => {
          authPayload = auth;
        });
      } else {
        authPayload = socket.auth;
      }
      socket.connected = true;
      handlers.get("connect")();
    },
  };
  const app = {
    initialEvents: (first) => [
      { name: "test.hydrate", payload: first ? { hashes: [] } : {} },
    ],
    stateSchema: FRONTEND_SCHEMA,
    isDevMode,
  };
  // Every ref the event loop creates, so its socket ref can share this socket.
  const refs = [];
  const runtime = await createQueueRuntime(source, {
    dependencies: {
      react: {
        useCallback: (callback) => callback,
        useEffect: () => {},
        useRef: (value) => {
          const ref = { current: value };
          refs.push(ref);
          return ref;
        },
        useState: (value) => [value, () => {}],
      },
      "test:browser": {
        window,
        document: {
          body,
          addEventListener() {},
          createElement: element,
          getElementById: (id) =>
            body.children.find((node) => node.id === id) ?? null,
        },
        localStorage,
        sessionStorage,
      },
      "$/utils/helpers/websocket": {
        HYDRATION_PAYLOAD_TOO_LARGE: "hydration_payload_too_large",
        // Called with `new`: a constructor returning an object yields that object.
        ReflexWebSocket: function () {
          created.push("websocket");
          return socket;
        },
        disableChannels() {},
        getChannel() {},
        hydrationTooLargeError() {},
      },
      "socket.io-client": {
        default: () => {
          created.push("socketio");
          return socket;
        },
      },
      "$/env.json": {
        default: { EVENT: "http://backend/_event", SOCKETIO: socketio },
      },
      "$/utils/context-registry": { app, eventLoop: {} },
    },
  });
  const socketRef = { current: null };
  const navigate = () => {};
  const params = { current: {} };
  await runtime.connect(
    socketRef,
    dispatch,
    ["websocket"],
    () => {},
    { local_storage: { "known.value": {}, "unknown.value": {} } },
    navigate,
    params,
  );
  assert.deepEqual(created, [socketio ? "socketio" : "websocket"]);
  // The real addEvents, sending on this connection: its first ref is the socket.
  const firstRef = refs.length;
  const [addEvents] = runtime.useEventLoop(dispatch);
  refs[firstRef].current = socketRef.current;
  return {
    addEvents,
    disconnect: (reason) => handlers.get("disconnect")(reason),
    sent,
    saved,
    warn,
    reloads,
    session,
    socket,
    authPayload: () => authPayload,
    readAuth: () => socket.auth((auth) => (authPayload = auth)),
    reports: () => sent.filter((event) => event.name === "client_error"),
    receive: (update) => handlers.get("event")(update),
    reconnect: () => handlers.get("connect")(),
    // The runtime's own reconnect, as the disconnect handler calls it.
    reconnectSocket: () => {
      socket.connected = false;
      socketRef.current.reconnect();
    },
    windowEvents,
    banner: () => body.children.find((node) => node.id === BANNER_ID),
    mismatch: (cooldown = 10000) =>
      handlers.get("state_mismatch")({
        backend: "backend-schema",
        reload_cooldown_ms: cooldown,
      }),
    enqueue: (events) =>
      runtime.queueEvents(events, socketRef, false, navigate, params),
  };
}

/**
 * Register a test once per transport.
 * @param name The test name.
 * @param fn The test body, given a `connect` that opens a connection over the
 *   transport, and the test context.
 */
const transportTest = (name, fn) => {
  for (const socketio of [false, true]) {
    test(`${name} (${socketio ? "socket.io" : "websocket"})`, (t) =>
      fn(
        (dispatch, options) =>
          createConnection(t, dispatch, { ...options, socketio }),
        t,
      ));
  }
};

transportTest(
  "an unknown substate does not block known state or events",
  async (connect) => {
    const applied = [];
    const c = await connect({
      known: (value) => applied.push(value),
    });
    const callback = { name: "test.callback", payload: {} };
    c.receive({
      delta: Object.freeze({ unknown: { value: "u" }, known: { value: "k" } }),
      events: [callback],
    });
    assert.deepEqual(applied, [{ value: "k" }]);
    assert.deepEqual([...c.saved], [["known.value", "k"]]);
    assert.ok(c.sent.some((event) => event.value === callback));
    assert.deepEqual(
      c.reports().map((event) => event.value.substate),
      ["unknown"],
    );
  },
);

transportTest(
  "an unknown substate is reported once per connection",
  async (connect) => {
    const c = await connect();
    const update = { delta: { unknown: {} } };
    c.receive(update);
    c.receive(update);
    assert.equal(c.reports().length, 1);
    await c.reconnect();
    c.receive(update);
    assert.equal(c.reports().length, 2);
  },
);

transportTest(
  "the state schema rides in the connect auth on connect and reconnect",
  async (connect) => {
    const c = await connect();
    c.readAuth();
    assert.equal(c.authPayload().state_schema, FRONTEND_SCHEMA);
    assert.equal(c.authPayload().event.name, "test.hydrate");
    assert.deepEqual(c.authPayload().event.payload.hashes, []);

    c.reconnectSocket();
    assert.equal(c.socket.connected, true);
    assert.equal(c.authPayload().state_schema, FRONTEND_SCHEMA);
    assert.equal(c.authPayload().event.payload.hashes, undefined);
  },
);

transportTest(
  "a mismatch in prod reloads once per cooldown, then shows a banner",
  async (connect) => {
    const c = await connect();
    c.mismatch();
    assert.equal(c.reloads.length, 1);
    assert.ok(Date.now() - Number(c.session.get(LAST_RELOADED_KEY)) < 1000);
    assert.equal(c.banner(), undefined);

    // The reload landed on the same skew (a cached bundle, or several backend
    // versions behind one load balancer): no loop, a banner instead.
    c.mismatch();
    c.mismatch();
    assert.equal(c.reloads.length, 1);
    const banner = c.banner();
    assert.ok(banner);
    assert.equal(banner.attributes.role, "alert");
    assert.match(banner.children[0], /new version/i);
    // Every mismatch warns once, the one that reloaded included.
    assert.equal(c.warn.mock.callCount(), 3);
    const button = banner.children.find((node) => node.tag === "button");
    assert.equal(button.textContent, "Reload");

    // The button reloads and restarts the cooldown.
    c.session.set(LAST_RELOADED_KEY, "1");
    button.onclick();
    assert.equal(c.reloads.length, 2);
    assert.ok(Date.now() - Number(c.session.get(LAST_RELOADED_KEY)) < 1000);

    // Detection alone does not stop events: the page keeps working as it can.
    await c.enqueue([{ name: "test.event", payload: { id: 1 } }]);
    assert.deepEqual(c.sent.at(-1).value.payload, { id: 1 });
  },
);

transportTest(
  "a reload inside the cooldown window is skipped, outside it is taken",
  async (connect) => {
    const recent = await connect(
      {},
      {
        lastReload: Date.now() - 1000,
      },
    );
    recent.mismatch(10000);
    assert.equal(recent.reloads.length, 0);
    assert.ok(recent.banner());

    const stale = await connect(
      {},
      {
        lastReload: Date.now() - 20000,
      },
    );
    stale.mismatch(10000);
    assert.equal(stale.reloads.length, 1);
    assert.equal(stale.banner(), undefined);
  },
);

transportTest(
  "a mismatch where the browser denies sessionStorage shows the banner instead of reloading",
  async (connect) => {
    // The page cannot remember a reload, so the cooldown cannot stop a loop.
    const c = await connect({}, { denyStorage: true });
    c.mismatch();
    c.mismatch();
    assert.equal(c.reloads.length, 0);
    assert.ok(c.banner());

    // The person can still reload.
    c.banner()
      .children.find((node) => node.tag === "button")
      .onclick();
    assert.equal(c.reloads.length, 1);
  },
);

transportTest(
  "a mismatch in prod dispatches a cancelable window event first",
  async (connect) => {
    const c = await connect();
    const seen = [];
    c.windowEvents.addEventListener(MISMATCH_EVENT, (event) =>
      seen.push({
        cancelable: event.cancelable,
        detail: event.detail,
        reloads: c.reloads.length,
      }),
    );
    c.mismatch();
    assert.deepEqual(seen, [
      {
        cancelable: true,
        detail: { frontend: FRONTEND_SCHEMA, backend: "backend-schema" },
        reloads: 0,
      },
    ]);
    // A listener that does not cancel it leaves the default action in place.
    assert.equal(c.reloads.length, 1);
  },
);

transportTest(
  "canceling the window event skips the reload and the banner",
  async (connect) => {
    // Without a recent reload the default would reload, with one show the banner.
    for (const lastReload of [undefined, Date.now() - 1000]) {
      const c = await connect({}, { lastReload });
      c.windowEvents.addEventListener(MISMATCH_EVENT, (event) =>
        event.preventDefault(),
      );
      c.mismatch();
      c.mismatch();
      assert.equal(c.reloads.length, 0);
      assert.equal(c.banner(), undefined);
      assert.equal(c.session.get(LAST_RELOADED_KEY), lastReload?.toString());
      // The console still names both hashes when the app handles the mismatch.
      assert.equal(c.warn.mock.callCount(), 2);
      assert.match(
        c.warn.mock.calls[0].arguments[0],
        /frontend-schema.*backend-schema/,
      );

      await c.enqueue([{ name: "test.event", payload: { id: 1 } }]);
      assert.deepEqual(c.sent.at(-1).value.payload, { id: 1 });
    }
  },
);

transportTest("a mismatch in dev only warns", async (connect, t) => {
  const c = await connect({}, { isDevMode: true });
  const listener = t.mock.fn();
  c.windowEvents.addEventListener(MISMATCH_EVENT, listener);
  c.mismatch();
  c.mismatch();
  assert.equal(c.warn.mock.callCount(), 2);
  assert.match(c.warn.mock.calls[0].arguments[0], /backend-schema/);
  assert.equal(listener.mock.callCount(), 0);
  assert.equal(c.reloads.length, 0);
  assert.equal(c.banner(), undefined);
  assert.equal(c.session.has(LAST_RELOADED_KEY), false);
});

/** The events sent to the backend, by name. */
const sentEvent = (connection, name) =>
  connection.sent.find(
    (message) => message.name === "event" && message.value.name === name,
  ).value;

test("a dispatched event receives its results by request id, after the delta", async (t) => {
  const log = [];
  const connection = await createConnection(t, {
    known: (delta) => log.push(["delta", delta]),
  });
  const stream = connection.addEvents([{ name: "known.load" }]);
  stream.pipe({
    push: (value) => log.push(["value", value]),
    close: () => log.push(["done"]),
    fail: () => log.push(["failed"]),
  });
  const { id } = sentEvent(connection, "known.load");
  assert.match(id, /^[a-z0-9]+:[a-z0-9]+$/);
  connection.addEvents([{ name: "known.other" }]);
  assert.notEqual(sentEvent(connection, "known.other").id, id);

  connection.receive({ results: [{ id: "stale:0", value: "ignored" }] });
  connection.receive({ results: [{ id, value: 1 }] });
  connection.receive({
    delta: { known: { n: 2 } },
    results: [{ id, value: 2, done: true }],
  });
  assert.deepEqual(log, [
    ["value", 1],
    ["delta", { n: 2 }],
    ["value", 2],
    ["done"],
  ]);
  assert.equal(await stream, 2);
});

test("a frontend-only event completes at once without values", async (t) => {
  const connection = await createConnection(t);
  const stream = connection.addEvents([
    { name: "_call_function", payload: { function: () => 1 } },
  ]);
  assert.equal(await stream, undefined);
  assert.deepEqual(stream.values, []);
});

test("a disconnect fails the requests still waiting for results", async (t) => {
  const connection = await createConnection(t);
  const stream = connection.addEvents([{ name: "known.load" }]);
  const { id } = sentEvent(connection, "known.load");
  connection.receive({ results: [{ id, value: "partial" }] });
  connection.disconnect("io server disconnect");
  await assert.rejects(stream, {
    message:
      "Disconnected from the backend (io server disconnect) before the event finished.",
  });
  assert.deepEqual(stream.values, ["partial"]);
});

test("an event object dispatched twice gets a request and a result for each", async (t) => {
  const connection = await createConnection(t);
  const event = { name: "known.load" };
  const stream = connection.addEvents([event, event]);
  // The queue sends the second event once the first one's dispatch resolves.
  await new Promise((resolve) => setTimeout(resolve, 0));
  const ids = connection.sent
    .filter(
      (message) =>
        message.name === "event" && message.value.name === "known.load",
    )
    .map((message) => message.value.id);
  assert.equal(ids.length, 2);
  assert.notEqual(ids[0], ids[1]);
  // The caller's object is left as it was given.
  assert.deepEqual(event, { name: "known.load" });

  connection.receive({ results: [{ id: ids[0], value: 1, done: true }] });
  assert.equal(stream.settled, false);
  connection.receive({ results: [{ id: ids[1], value: 2, done: true }] });
  assert.equal(await stream, 2);
});

test("a send that throws fails the event's stream instead of leaving it open", async (t) => {
  const connection = await createConnection(t);
  const logged = t.mock.method(console, "error", () => {});
  const emit = connection.socket.emit;
  connection.socket.emit = () => {
    throw new Error("encode failed");
  };
  const stream = connection.addEvents([{ name: "known.load" }]);
  connection.socket.emit = emit;
  await assert.rejects(stream, { message: "encode failed" });
  // The failure is logged as well, for a stream nobody awaits.
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(
    logged.mock.calls.map((call) => call.arguments[1].message),
    ["encode failed"],
  );
});

test("a report the transport refuses neither drops the update nor throws", async (t) => {
  const applied = [];
  const connection = await createConnection(t, {
    known: (value) => applied.push(value),
    broken: () => {
      throw new Error("broken");
    },
  });
  const logged = t.mock.method(console, "error", () => {});
  // What ReflexWebSocket.emit throws for a frame over the backend's limit.
  const refused = new Error('Message "client_error" is too large');
  const emit = connection.socket.emit;
  connection.socket.emit = (name, value) => {
    if (name === "client_error") {
      throw refused;
    }
    emit(name, value);
  };
  const before = connection.sent.length;
  const callback = { name: "test.callback", payload: {} };
  connection.receive({
    delta: { unknown: {}, known: { value: "k" } },
    events: [callback],
  });
  connection.receive({ delta: { broken: {} } });
  assert.deepEqual(applied, [{ value: "k" }]);
  assert.deepEqual(connection.sent.slice(before), [
    { name: "event", value: callback },
  ]);
  assert.deepEqual(
    logged.mock.calls.map((call) => call.arguments),
    [
      [refused],
      ["Error processing state update:", new Error("broken")],
      [refused],
    ],
  );
});
