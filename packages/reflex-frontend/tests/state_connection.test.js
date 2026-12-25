/**
 * The connection lifecycle of `utils/state.js`, with the socket replaced by a
 * fake the test drives: what happens to queued events when the connection
 * drops at an awkward moment, and what a torn-down event loop leaves behind.
 *
 * `state.js` keeps its event queue, token and socket bookkeeping in module
 * scope, so every test loads a fresh copy of the module.
 */
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

const io = vi.hoisted(() => vi.fn());
vi.mock("socket.io-client", () => ({ default: io }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

// How often a drain may ask whether the socket is connected before the fake
// declares it stuck. A real drain asks a handful of times.
const SPIN_LIMIT = 2000;

/**
 * Stand in for a socket.io socket.
 *
 * A drain that polls a disconnected socket without yielding never returns to
 * the event loop, so it would hang the test run rather than fail a test. The
 * fake breaks such a loop by reconnecting, and records that it had to.
 */
const fakeSocket = (_url, opts) => {
  const handlers = new Map();
  let connected = false;
  let reads = 0;
  const socket = {
    spun: false,
    get connected() {
      if (++reads > SPIN_LIMIT) {
        socket.spun = true;
        connected = true;
      }
      return connected;
    },
    set connected(value) {
      connected = value;
      reads = 0;
    },
    io: {
      opts,
      encoder: { encode: () => [""] },
      decoder: {},
      open: vi.fn(),
    },
    on: (name, handler) => handlers.set(name, handler),
    off: () => handlers.clear(),
    emit: vi.fn(),
    connect: vi.fn(),
    disconnect: vi.fn(),
    trigger: (name, ...args) => handlers.get(name)(...args),
  };
  return socket;
};

const deferred = () => {
  let resolve;
  const promise = new Promise((done) => {
    resolve = done;
  });
  return { promise, resolve };
};

// A frontend event that waits on a promise before the queue moves on, as an
// awaited `rx.call_script` or `rx.call_function` does.
const waiting = (gate) => ({
  name: "_call_function",
  payload: { function: () => gate.promise, callback: () => {} },
});
const stateful = { name: "reflex___state____state.handler" };

const sent = (socket) =>
  socket.emit.mock.calls
    .filter(([name]) => name === "event")
    .map(([, event]) => event.name);

const navigate = () => {};
const params = { current: {} };

const appConfig = {
  initialState: { reflex___state____state: {}, other: {} },
  initialEvents: () => [],
  onLoadInternalEvent: () => [],
  on_load_internal_event: "on_load_internal",
  state_name: "reflex___state____state",
  exception_state_name: "reflex___state____frontend_event_exception_state",
  stateSchema: "schema",
  clientStorage: {},
};

let state;
let registry;
// Sockets connected without an event loop around them, which nothing unmounts.
let looseSockets;

const loadApp = async (config = appConfig) => {
  vi.resetModules();
  state = await import("$/utils/state");
  registry = await import("$/utils/context-registry");
  // Let the import's speculative transport warmup see an app without state,
  // then give it one: an app with a single substate never connects.
  await Promise.resolve();
  registry.registerApp(config);
};

beforeEach(async () => {
  io.mockReset().mockImplementation(fakeSocket);
  looseSockets = [];
  sessionStorage.clear();
  await loadApp();
});

afterEach(() => {
  // Release what a mounted loop's cleanup would, so no listener of this test
  // answers an event dispatched by the next.
  for (const socketRef of looseSockets) {
    socketRef.current?.stopWatchingVisibility();
    socketRef.current = null;
  }
  vi.doUnmock("$/env.json");
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

/** Connect a socket the way the mounted event loop does. */
const connectSocket = async () => {
  const socketRef = { current: null };
  await state.connect(
    socketRef,
    {},
    ["websocket"],
    () => {},
    {},
    navigate,
    params,
  );
  looseSockets.push(socketRef);
  return socketRef;
};

/** Mount a component running the event loop, as the app's root layout does. */
const mountEventLoop = async () => {
  const mounted = {};
  // One object for the life of the loop, as the app's dispatch context is: the
  // loop reloads the route when it changes.
  const dispatch = {};
  const Probe = () => {
    [mounted.addEvents, mounted.connectErrors] = state.useEventLoop(dispatch);
    return null;
  };
  const container = document.body.appendChild(document.createElement("div"));
  const root = createRoot(container);
  const render = () =>
    act(async () => {
      root.render(createElement(MemoryRouter, null, createElement(Probe)));
    });
  await render();
  return {
    addEvents: (...args) => mounted.addEvents(...args),
    connectErrors: () => mounted.connectErrors,
    socket: io.mock.results[0]?.value,
    render,
    unmount: () => act(async () => root.unmount()),
  };
};

test("a connection lost while the connect handler drains leaves the rest queued", async () => {
  const socketRef = await connectSocket();
  const socket = socketRef.current;
  const gate = deferred();
  // Queued offline: a stateful event holds the whole queue until the connect.
  await state.queueEvents(
    [waiting(gate), stateful],
    socketRef,
    false,
    navigate,
    params,
  );

  socket.connected = true;
  const drained = socket.trigger("connect");
  socket.connected = false;
  gate.resolve();
  await drained;

  expect(socket.spun).toBe(false);
  expect(sent(socket)).toEqual([]);
  expect(state.isStateful()).toBe(true);
});

test("the stateful event left queued is sent on the next connect", async () => {
  const socketRef = await connectSocket();
  const socket = socketRef.current;
  const gate = deferred();
  await state.queueEvents(
    [waiting(gate), stateful],
    socketRef,
    false,
    navigate,
    params,
  );
  socket.connected = true;
  const drained = socket.trigger("connect");
  socket.connected = false;
  gate.resolve();
  await drained;

  socket.connected = true;
  await socket.trigger("connect");

  expect(sent(socket)).toEqual([stateful.name]);
  expect(state.isStateful()).toBe(false);
});

test("a connection lost while the mounted loop drains leaves the rest queued", async () => {
  const loop = await mountEventLoop();
  const { socket } = loop;
  socket.connected = true;
  await act(async () => socket.trigger("connect"));

  // The drain addEvents starts waits on the first event. Each render while it
  // waits starts a drain of the loop's own, which takes the next one. There
  // are more waiting events than renders, so the stateful event stays queued.
  const gates = Array.from({ length: 8 }, deferred);
  await act(async () => {
    loop.addEvents([...gates.map(waiting), stateful]);
  });
  await loop.render();
  expect(sent(socket)).toEqual([]);

  socket.connected = false;
  await act(async () => {
    for (const gate of gates) gate.resolve();
  });
  // A macrotask only runs once every drain has let go of the event loop.
  await act(() => new Promise((done) => setTimeout(done, 0)));

  expect(socket.spun).toBe(false);
  expect(sent(socket)).toEqual([]);
  expect(state.isStateful()).toBe(true);
  await loop.unmount();
});

test("an unmounted event loop is not reconnected when the page becomes visible", async () => {
  const loop = await mountEventLoop();
  expect(io).toHaveBeenCalledTimes(1);
  await loop.unmount();

  document.dispatchEvent(new Event("visibilitychange"));
  await Promise.resolve();

  expect(document.visibilityState).toBe("visible");
  expect(io).toHaveBeenCalledTimes(1);
});

test("unmounting the event loop removes its visibility listener at once", async () => {
  const added = vi.spyOn(document, "addEventListener");
  const removed = vi.spyOn(document, "removeEventListener");
  const loop = await mountEventLoop();
  const listener = added.mock.calls.find(
    ([type]) => type === "visibilitychange",
  )[1];

  await loop.unmount();

  // Not at the next visibility change: a page that stays visible would keep
  // the listener, and everything it closes over, for good.
  expect(removed).toHaveBeenCalledWith("visibilitychange", listener);
});

test("a mounted event loop reconnects its socket when the page becomes visible", async () => {
  const loop = await mountEventLoop();
  const { socket } = loop;
  socket.connected = true;
  await act(async () => socket.trigger("connect"));
  socket.connect.mockClear();

  socket.connected = false;
  document.dispatchEvent(new Event("visibilitychange"));

  expect(socket.connect).toHaveBeenCalledTimes(1);
  expect(io).toHaveBeenCalledTimes(1);
  await loop.unmount();
});

test("a connection that cannot be attempted is a connection error, not a rejection", async () => {
  // What a browser does when the site may not store data.
  const denied = new DOMException(
    "The operation is insecure.",
    "SecurityError",
  );
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw denied;
  });
  // The app's handler for unhandled rejections reports them with addEvents,
  // which tries to connect again: a rejection here would feed itself.
  const rejections = [];
  const record = (reason) => rejections.push(reason);
  process.on("unhandledRejection", record);

  const loop = await mountEventLoop();
  await act(async () => {
    loop.addEvents([stateful]);
  });
  await act(() => new Promise((done) => setTimeout(done, 0)));
  process.off("unhandledRejection", record);

  expect(rejections).toEqual([]);
  expect(io).not.toHaveBeenCalled();
  expect(loop.connectErrors().at(-1)).toBe(denied);
  await loop.unmount();
});

test.each([
  200, 403, 503,
])("a page denied storage and Web Locks holds queued events until its initial session exchange finishes (%s)", async (status) => {
  // What Chromium does for a cross-site iframe with third-party cookies
  // blocked: reading either storage property throws, and a lock request
  // rejects before its callback runs.
  const denied = ["localStorage", "sessionStorage"].map((name) =>
    vi.spyOn(window, name, "get").mockImplementation(() => {
      throw new DOMException(
        "Access is denied for this document.",
        "SecurityError",
      );
    }),
  );
  const request = vi.fn(() =>
    Promise.reject(
      new DOMException("The request was denied.", "SecurityError"),
    ),
  );
  Object.defineProperty(navigator, "locks", {
    configurable: true,
    value: { request },
  });
  const exchange = deferred();
  const fetch = vi.spyOn(window, "fetch").mockImplementation(async () => {
    await exchange.promise;
    return status === 200
      ? Response.json({ expires_in: 60, refresh_in: 30, client_token: "tab" })
      : new Response("", { status });
  });
  const logged = vi.spyOn(console, "error").mockImplementation(() => {});
  const rejections = [];
  const record = (reason) => rejections.push(reason);
  process.on("unhandledRejection", record);
  let loop;
  try {
    loop = await mountEventLoop();
    const { socket } = loop;
    // Long enough for a retry at the first backoff, were the denied lock retried.
    await act(() => new Promise((done) => setTimeout(done, 500)));
    expect(request).toHaveBeenCalledTimes(1);
    expect(socket.connect).toHaveBeenCalledTimes(1);

    // Socket.IO delivers the buffered token and credential before "connect".
    socket.connected = true;
    await act(async () => socket.trigger("new_token", "tab"));
    const exchanging = socket.trigger("session_token", "credential");
    await act(async () => {
      await socket.trigger("connect");
      loop.addEvents([stateful]);
    });
    expect(sent(socket)).toEqual([]);
    await act(async () => {
      exchange.resolve();
      await exchanging;
    });

    const attempts = status === 503 ? 3 : 1;
    for (let attempt = 1; attempt < attempts; attempt++) {
      expect(sent(socket)).toEqual([]);
      await act(async () => socket.trigger("session_token", "credential"));
    }

    for (const spy of denied) expect(spy).toHaveBeenCalled();
    expect(fetch).toHaveBeenCalledTimes(attempts);
    expect(sent(socket)).toEqual([stateful.name]);
    expect(state.getToken()).toBe("tab");
    expect(logged.mock.calls).toEqual(
      status === 200 ? [] : [[`Session request failed: ${status}.`]],
    );
    expect(rejections).toEqual([]);
    expect(loop.connectErrors()).toEqual([]);
  } finally {
    await loop?.unmount();
    exchange.resolve();
    process.off("unhandledRejection", record);
    delete navigator.locks;
  }
});

test("a failed session exchange is logged once per streak, not reported as a connection error", async () => {
  // What a reverse proxy that does not forward /_reflex/session answers.
  const failed = () => new Response("", { status: 405 });
  // A success that keeps the tab's token, so the socket does not reconnect.
  const succeeded = () =>
    new Response(
      JSON.stringify({ expires_in: 60, refresh_in: 30, client_token: "tab" }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  const fetch = vi
    .spyOn(window, "fetch")
    .mockImplementationOnce(async () => failed())
    .mockImplementationOnce(async () => failed())
    .mockImplementationOnce(async () => succeeded())
    .mockImplementationOnce(async () => failed());
  const logged = vi.spyOn(console, "error").mockImplementation(() => {});
  sessionStorage.setItem("token", "tab");
  const loop = await mountEventLoop();
  const { socket } = loop;
  socket.connected = true;
  await act(async () => socket.trigger("connect"));

  // The socket works, so the exchange failure must not show as a lost
  // connection. A failure that repeats is logged once, and a success ends
  // the streak, so the next failure is logged again.
  for (let attempt = 0; attempt < 4; attempt++) {
    await act(async () => socket.trigger("session_token", "credential"));
  }

  // A production page leaves the backend settings to check out of its console.
  const message = "Session request failed: 405.";
  expect(fetch).toHaveBeenCalledTimes(4);
  expect(loop.connectErrors()).toEqual([]);
  expect(logged.mock.calls).toEqual([[message], [message]]);
  await loop.unmount();
});

test.each([
  ["ws://192.0.2.2:8140/_event", true, true],
  ["ws://localhost:8140/_event", true, false],
  ["ws://127.0.0.1:8140/_event", true, false],
  ["wss://192.0.2.2:8140/_event", true, false],
  ["ws://192.0.2.2:8140/_event", false, false],
])("a successful session exchange warns once for plain HTTP across sites (%s, dev=%s)", async (event, isDevMode, shouldWarn) => {
  vi.doMock("$/env.json", async (importOriginal) => {
    const { default: env } = await importOriginal();
    return { default: { ...env, EVENT: event } };
  });
  await loadApp({ ...appConfig, isDevMode });
  const logged = vi.spyOn(console, "warn").mockImplementation(() => {});
  const fetch = vi
    .spyOn(window, "fetch")
    .mockImplementation(async () =>
      Response.json({ expires_in: 60, refresh_in: 30, client_token: "tab" }),
    );
  sessionStorage.setItem("token", "tab");
  const loop = await mountEventLoop();
  try {
    const { socket } = loop;
    socket.connected = true;
    await act(async () => socket.trigger("connect"));
    await act(async () => socket.trigger("session_token", "credential"));
    await act(async () => socket.trigger("session_token", "credential"));

    const warning =
      "The browser will not keep the session cookie because this page (localhost) " +
      "and the backend (192.0.2.2) are different sites over plain HTTP. " +
      "Open the app at http://192.0.2.2:3000/.";
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(logged.mock.calls).toEqual(shouldWarn ? [[warning]] : []);
  } finally {
    await loop.unmount();
  }
});

test("every connect of a page load sends its page id, and a reload sends a new one", async () => {
  const hydrate = { name: "reflex___state____state.hydrate_and_load" };
  // The CONNECT auth packet socket.io sends for a newly connected socket.
  const connectAuth = async () => {
    registry.registerApp({
      ...appConfig,
      initialEvents: () => [{ ...hydrate }],
    });
    const socketRef = await connectSocket();
    return new Promise((resolve) => socketRef.current.auth(resolve));
  };
  const first = await connectAuth();
  const again = await connectAuth();
  vi.resetModules();
  state = await import("$/utils/state");
  registry = await import("$/utils/context-registry");
  const reloaded = await connectAuth();

  expect(typeof first.page).toBe("string");
  expect(again.page).toBe(first.page);
  expect(reloaded.page).not.toBe(first.page);
  // The tab keeps its client token across the reload.
  expect(typeof first.token).toBe("string");
  expect([again.token, reloaded.token]).toEqual([first.token, first.token]);
  // The page id and token are random; the rest of the packet is not.
  expect(
    [first, again, reloaded].map((auth) => ({
      ...auth,
      page: "<page>",
      token: "<token>",
    })),
  ).toEqual(
    Array(3).fill({
      event: {
        ...hydrate,
        router_data: { pathname: "/", asPath: "/" },
      },
      state_schema: "schema",
      token: "<token>",
      page: "<page>",
      backend_url: "http://localhost:8000/",
    }),
  );
});

test.each([
  // The env.json default bakes in localhost, which the page's own host replaces.
  ["http://app.example.com:3000/dashboard", "http://app.example.com:8000/"],
  // An https page reaches the backend through its load balancer's https port.
  ["https://app.example.com/dashboard?tab=1", "https://app.example.com/"],
])("a page at %s reports %s as its backend url on connect", async (page, backendUrl) => {
  const location = Object.getOwnPropertyDescriptor(window, "location");
  Object.defineProperty(window, "location", {
    configurable: true,
    value: Object.assign(new URL(page), {
      assign: vi.fn(),
      replace: vi.fn(),
      reload: vi.fn(),
    }),
  });
  registry.registerApp({
    ...appConfig,
    initialEvents: () => [{ name: "reflex___state____state.hydrate_and_load" }],
  });
  try {
    const socketRef = await connectSocket();
    const auth = await new Promise((resolve) =>
      socketRef.current.auth(resolve),
    );
    expect(auth.backend_url).toBe(backendUrl);
  } finally {
    Object.defineProperty(window, "location", location);
  }
});

describe("patches of large vars", () => {
  /**
   * Mount an event loop over one substate, and read what it holds.
   * @param {Record<string, any>} values The vars the page starts with.
   */
  const mountState = async (values) => {
    await loadApp({ ...appConfig, resend_vars_event: "resend_vars" });
    const held = { current: values };
    const socketRef = { current: null };
    const dispatch = {
      other: (delta) => {
        held.current = state.applyDelta(held.current, delta);
      },
    };
    registry.eventLoop.dispatch = dispatch;
    await state.connect(
      socketRef,
      dispatch,
      ["websocket"],
      () => {},
      {},
      navigate,
      params,
    );
    looseSockets.push(socketRef);
    const socket = socketRef.current;
    socket.connected = true;
    const receive = async (update) => {
      socket.trigger("event", update);
      await new Promise((resolve) => setTimeout(resolve));
    };
    const resends = () =>
      socket.emit.mock.calls
        .filter(([, event]) => event.name === "resend_vars")
        .map(([, event]) => event.payload);
    return { dispatch, held, receive, resends, socket };
  };

  const rows = [{ id: 0 }, { id: 1 }, { id: 2 }, { id: 3 }];
  const whole = (value, revision) => ({
    delta: { other: { rows: value } },
    revisions: { other: { rows: revision } },
  });
  const patchOf = (...patch) => ({ patches: { other: { rows: patch } } });

  test("a patch changes the items it names and keeps the others", async () => {
    const { held, receive } = await mountState({ rows: [], n: 1 });
    await receive(whole(rows, 7));
    await receive({
      delta: { other: { n: 2 } },
      ...patchOf(7, 8, [1, 1, [{ id: "x" }, { id: "y" }]], { 4: { id: "z" } }),
    });
    expect(held.current).toEqual({
      n: 2,
      rows: [{ id: 0 }, { id: "x" }, { id: "y" }, { id: 2 }, { id: "z" }],
    });
    expect(held.current.rows[0]).toBe(rows[0]);
    expect(held.current.rows[3]).toBe(rows[2]);
    await receive(patchOf(8, 9, null, { 0: { id: "w" } }));
    expect(held.current.rows[0]).toEqual({ id: "w" });
    expect(held.current.rows[3]).toBe(rows[2]);
  });

  test("a patch of an object keeps its key order", async () => {
    const { held, receive } = await mountState({ rows: {} });
    await receive(whole({ a: { id: 1 }, b: 2, c: 3 }, 1));
    const { a } = held.current.rows;
    const changed = JSON.parse('{"c": 4, "__proto__": 5}');
    await receive(patchOf(1, 2, ["b"], changed));
    expect(JSON.stringify(held.current.rows)).toBe(
      '{"a":{"id":1},"c":4,"__proto__":5}',
    );
    expect(held.current.rows.a).toBe(a);
  });

  test("a patch for another value is not applied, and the var asked for once", async () => {
    const { held, receive, resends } = await mountState({ rows: [] });
    await receive(whole(rows, 1));
    await receive(patchOf(2, 3, null, { 0: 9 }));
    await receive(patchOf(3, 4, null, { 1: 9 }));
    expect(held.current.rows).toEqual(rows);
    expect(resends()).toEqual([{ vars: ["other.rows"] }]);
    await receive(whole([1, 2], 5));
    await receive(patchOf(5, 6, null, { 0: 3 }));
    expect(held.current.rows).toEqual([3, 2]);
    expect(resends()).toHaveLength(1);
  });

  test("a var that does not arrive is asked for again after a while", async () => {
    const { held, receive, resends } = await mountState({ rows: [] });
    const now = vi.spyOn(Date, "now");
    try {
      await receive(whole(rows, 1));
      now.mockReturnValue(1000);
      await receive(patchOf(2, 3, null, { 0: 9 }));
      now.mockReturnValue(5000);
      await receive(patchOf(3, 4, null, { 0: 9 }));
      expect(resends()).toHaveLength(1);
      now.mockReturnValue(6001);
      await receive(patchOf(4, 5, null, { 0: 9 }));
      expect(resends()).toHaveLength(2);
      expect(held.current.rows).toEqual(rows);
    } finally {
      now.mockRestore();
    }
  });

  test("a value of a substate the page lacks is not taken for held", async () => {
    const { dispatch, held, receive, resends } = await mountState({ rows: [] });
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const { other } = dispatch;
    delete dispatch.other;
    // A patch reports the mismatch as well.
    await receive(patchOf(0, 1, null, { 0: 9 }));
    expect(warn).toHaveBeenCalledTimes(1);
    warn.mockRestore();
    await receive(whole(rows, 1));
    await receive(patchOf(1, 2, null, { 0: 9 }));
    expect(resends()).toEqual([]);
    // A hot reload adds it, with its default values.
    dispatch.other = other;
    await receive(patchOf(2, 3, null, { 0: 9 }));
    expect(held.current.rows).toEqual([]);
    expect(resends()).toEqual([{ vars: ["other.rows"] }]);
  });

  test("a value sent without a revision takes no patch", async () => {
    const { held, receive, socket } = await mountState({ rows: [] });
    await receive(whole(rows, 1));
    await receive({ delta: { other: { rows: [1] } } });
    await receive(patchOf(1, 2, null, { 0: 9 }));
    expect(held.current.rows).toEqual([1]);
    expect(sent(socket)).toContain("resend_vars");
  });

  const speculate = (value) => ({
    events: [
      {
        name: "_dispatch_value",
        payload: { state: "other", delta: { rows: value } },
      },
    ],
  });

  test("a patch replaces a value set in the browser", async () => {
    const { held, receive, resends } = await mountState({ rows: [], n: 1 });
    await receive(whole(rows, 1));
    await receive(speculate([5]));
    expect(held.current.rows).toEqual([5]);
    // An update of another var leaves it on show.
    await receive({ delta: { other: { n: 2 } } });
    await receive(speculate([6]));
    expect(held.current.rows).toEqual([6]);
    // What follows an update, such as the result of its event, finds it applied.
    await receive(patchOf(1, 2, null, { 0: 9 }));
    expect(held.current.n).toBe(2);
    expect(held.current.rows).toEqual([9, ...rows.slice(1)]);
    expect(held.current.rows[1]).toBe(rows[1]);
    await receive(patchOf(2, 3, null, { 1: 8 }));
    expect(held.current.rows).toEqual([9, 8, ...rows.slice(2)]);
    expect(resends()).toEqual([]);
  });

  test("a value set in the browser that proves right does not render again", async () => {
    const { held, receive } = await mountState({ rows: [] });
    await receive(whole(rows, 1));
    await receive(speculate([{ id: "x" }, ...rows.slice(1)]));
    const shown = held.current;
    await receive(patchOf(1, 2, null, { 0: { id: "x" } }));
    expect(held.current).toBe(shown);
    await receive(patchOf(2, 3, null, { 1: { id: "y" } }));
    expect(held.current.rows).toEqual([
      { id: "x" },
      { id: "y" },
      ...rows.slice(2),
    ]);
  });

  test("a whole value ends one set in the browser", async () => {
    const { held, receive, resends } = await mountState({ rows: [] });
    await receive(whole(rows, 1));
    await receive(speculate([5]));
    await receive(whole([1, 2], 2));
    await receive(patchOf(2, 3, null, { 0: 9 }));
    expect(held.current.rows).toEqual([9, 2]);
    expect(resends()).toEqual([]);
  });

  test("a value that a patch overtook is asked for again", async () => {
    const { held, receive, resends } = await mountState({ rows: [] });
    await receive(whole(rows, 1));
    await receive(patchOf(8, 9, null, { 0: 9 }));
    // Made for the value asked for, which another app instance sends.
    await receive(patchOf(10, 11, null, { 0: 9 }));
    expect(resends()).toHaveLength(1);
    await receive(whole([1, 2], 10));
    expect(resends()).toEqual([
      { vars: ["other.rows"] },
      { vars: ["other.rows"] },
    ]);
    await receive(whole([9, 2], 12));
    await receive(patchOf(12, 13, null, { 1: 9 }));
    expect(held.current.rows).toEqual([9, 9]);
    expect(resends()).toHaveLength(2);
  });

  test("a new store holds nothing of the one before", async () => {
    const { receive } = await mountState({ rows: [] });
    await receive(whole(rows, 12345));
    const held = { current: { rows: [] } };
    const dispatch = {
      other: (delta) => {
        held.current = state.applyDelta(held.current, delta);
      },
    };
    registry.eventLoop.dispatch = dispatch;
    const socketRef = { current: null };
    await state.connect(
      socketRef,
      dispatch,
      ["websocket"],
      () => {},
      {},
      navigate,
      params,
    );
    looseSockets.push(socketRef);
    const socket = socketRef.current;
    socket.connected = true;
    socket.trigger("event", patchOf(12345, 12346, null, { 3: 9 }));
    await new Promise((resolve) => setTimeout(resolve));
    expect(held.current.rows).toEqual([]);
    expect(sent(socket)).toEqual(["resend_vars"]);
  });
});
