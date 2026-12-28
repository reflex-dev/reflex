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
import { afterEach, beforeEach, expect, test, vi } from "vitest";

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

/**
 * Mount an event loop whose socket is connected and disconnects the way the
 * transport does: at once, reporting a deliberate close.
 */
const mountConnectedLoop = async () => {
  vi.spyOn(console, "log").mockImplementation(() => {});
  const loop = await mountEventLoop();
  const { socket } = loop;
  socket.disconnect.mockImplementation(() => {
    socket.connected = false;
    socket.trigger("disconnect", "io client disconnect");
  });
  socket.connected = true;
  await act(async () => socket.trigger("connect"));
  socket.connect.mockClear();
  return loop;
};

/** What React passes a handler for the user's click on a button. */
const userClick = () => {
  const target = document.createElement("button");
  const nativeEvent = { isTrusted: true, type: "click", target };
  return {
    currentTarget: target,
    nativeEvent: { ...nativeEvent, timeStamp: performance.now() },
  };
};
const pageShown = () => document.dispatchEvent(new Event("visibilitychange"));

test("an event added after beforeunload waits until the page is shown again", async () => {
  const loop = await mountConnectedLoop();
  const { socket } = loop;

  window.dispatchEvent(new Event("beforeunload"));
  expect(socket.disconnect).toHaveBeenCalledTimes(1);
  // An interval or an effect of the page still adds events until the next
  // page replaces it. A reconnect would hydrate the route being left.
  await act(async () => {
    loop.addEvents([stateful]);
  });
  expect(socket.connect).not.toHaveBeenCalled();

  pageShown();
  expect(socket.connect).toHaveBeenCalledTimes(1);
  socket.connected = true;
  await act(async () => socket.trigger("connect"));
  expect(sent(socket)).toEqual([stateful.name]);
  await loop.unmount();
});

test("an event the user adds after beforeunload reconnects at once and sends what waited", async () => {
  const loop = await mountConnectedLoop();
  const { socket } = loop;

  window.dispatchEvent(new Event("beforeunload"));
  await act(async () => {
    loop.addEvents([stateful]);
    // Input that adds no event does not show that the page stayed.
    for (const type of ["pointerdown", "click", "keydown"]) {
      window.dispatchEvent(new Event(type));
    }
  });
  expect(socket.connect).not.toHaveBeenCalled();

  await act(async () => {
    loop.addEvents([stateful], [userClick()]);
  });
  expect(socket.connect).toHaveBeenCalledTimes(1);
  socket.connected = true;
  await act(async () => socket.trigger("connect"));
  expect(sent(socket)).toEqual([stateful.name, stateful.name]);
  await loop.unmount();
});

test("a page still there 10 s after beforeunload sends the events that waited", async () => {
  const loop = await mountConnectedLoop();
  const { socket } = loop;
  vi.useFakeTimers();
  try {
    window.dispatchEvent(new Event("beforeunload"));
    await act(async () => {
      loop.addEvents([stateful]);
    });
    await act(async () => vi.advanceTimersByTime(9999));
    expect(socket.connect).not.toHaveBeenCalled();

    await act(async () => vi.advanceTimersByTime(1));
    expect(socket.connect).toHaveBeenCalledTimes(1);
  } finally {
    vi.useRealTimers();
  }
  await loop.unmount();
});

test("the hold lasts 10 s from the answer to a leave prompt, not from beforeunload", async () => {
  const loop = await mountConnectedLoop();
  const { socket } = loop;
  vi.useFakeTimers();
  try {
    // An open prompt stops the timers of the page. Left open for longer than
    // they take, it closes on all of them being due.
    const due = [];
    const { setTimeout } = window;
    window.setTimeout = (callback) => due.push(callback);
    window.dispatchEvent(new Event("beforeunload"));
    window.setTimeout = setTimeout;
    await act(async () => {
      loop.addEvents([stateful]);
      for (const callback of due) callback();
    });
    await act(async () => vi.advanceTimersByTime(9999));
    expect(socket.connect).not.toHaveBeenCalled();

    await act(async () => vi.advanceTimersByTime(1));
    expect(socket.connect).toHaveBeenCalledTimes(1);
  } finally {
    vi.useRealTimers();
  }
  await loop.unmount();
});

test("another navigation during the hold starts its 10 s again", async () => {
  const loop = await mountConnectedLoop();
  const { socket } = loop;
  vi.useFakeTimers();
  try {
    window.dispatchEvent(new Event("beforeunload"));
    await act(async () => vi.advanceTimersByTime(8000));
    window.dispatchEvent(new Event("beforeunload"));
    await act(async () => {
      loop.addEvents([stateful]);
    });
    await act(async () => vi.advanceTimersByTime(9999));
    expect(socket.connect).not.toHaveBeenCalled();

    await act(async () => vi.advanceTimersByTime(1));
    expect(socket.connect).toHaveBeenCalledTimes(1);
  } finally {
    vi.useRealTimers();
  }
  await loop.unmount();
});

test("an event still debounced when the hold ends has a connection to be sent on", async () => {
  const loop = await mountConnectedLoop();
  const { socket } = loop;
  vi.useFakeTimers();
  try {
    window.dispatchEvent(new Event("beforeunload"));
    await act(async () => vi.advanceTimersByTime(9900));
    await act(async () => {
      loop.addEvents([stateful], [], { debounce: 500 });
    });
    expect(socket.connect).not.toHaveBeenCalled();
    await act(async () => vi.advanceTimersByTime(100));
    expect(socket.connect).toHaveBeenCalledTimes(1);

    socket.connected = true;
    await act(async () => socket.trigger("connect"));
    expect(sent(socket)).toEqual([]);
    await act(async () => vi.advanceTimersByTime(400));
    expect(sent(socket)).toEqual([stateful.name]);
  } finally {
    vi.useRealTimers();
  }
  await loop.unmount();
});

test("a page still there after beforeunload stays offline without an event to send", async () => {
  const loop = await mountConnectedLoop();
  const { socket } = loop;
  vi.useFakeTimers();
  try {
    window.dispatchEvent(new Event("beforeunload"));
    await act(async () => vi.runAllTimers());
    expect(socket.connect).not.toHaveBeenCalled();

    // The hold is over: an event reconnects at once, as before it.
    await act(async () => {
      loop.addEvents([stateful]);
    });
    expect(socket.connect).toHaveBeenCalledTimes(1);
  } finally {
    vi.useRealTimers();
  }
  await loop.unmount();
});

test("an unmounted event loop is not reconnected by an event or the end of the hold after beforeunload", async () => {
  const loop = await mountConnectedLoop();
  const { socket } = loop;
  vi.useFakeTimers();
  try {
    window.dispatchEvent(new Event("beforeunload"));
    await act(async () => {
      loop.addEvents([stateful]);
    });
    const removed = vi.spyOn(window, "removeEventListener");
    await loop.unmount();

    // Released with the socket, not after 10 s.
    expect(removed.mock.calls.map(([type]) => type)).toEqual(
      expect.arrayContaining(["click", "keydown"]),
    );
    expect(vi.getTimerCount()).toBe(0);
    loop.addEvents([stateful], [userClick()]);
    vi.advanceTimersByTime(10000);
    expect(socket.connect).not.toHaveBeenCalled();
  } finally {
    vi.useRealTimers();
  }
});

/** Make the fake socket disconnect the way socket.io does: only a connected one reports it. */
const disconnectLikeSocketIo = (socket) =>
  socket.disconnect.mockImplementation(() => {
    if (!socket.connected) return;
    socket.connected = false;
    socket.trigger("disconnect", "io client disconnect");
  });

test("a first connection still in progress at beforeunload is cancelled until the page shows it stayed", async () => {
  vi.spyOn(console, "log").mockImplementation(() => {});
  const loop = await mountEventLoop();
  const { socket } = loop;
  disconnectLikeSocketIo(socket);
  expect(socket.connect).toHaveBeenCalledTimes(1);

  window.dispatchEvent(new Event("beforeunload"));
  // Connected, the attempt would hydrate the route being left.
  expect(socket.disconnect).toHaveBeenCalledTimes(1);
  await act(async () => {
    loop.addEvents([stateful]);
  });
  expect(socket.connect).toHaveBeenCalledTimes(1);

  pageShown();
  expect(socket.connect).toHaveBeenCalledTimes(2);

  // A socket that never connected reports no disconnect to remove them.
  const removed = vi.spyOn(window, "removeEventListener");
  await loop.unmount();
  expect(removed.mock.calls.map(([type]) => type)).toEqual(
    expect.arrayContaining(["beforeunload", "pagehide"]),
  );
});

test("a retry waiting for its backoff at beforeunload waits for the hold, then connects without an event", async () => {
  const loop = await mountConnectedLoop();
  const { socket } = loop;
  disconnectLikeSocketIo(socket);
  vi.useFakeTimers();
  try {
    // The connection drops, and the attempt to reconnect fails.
    socket.connected = false;
    await act(async () => socket.trigger("disconnect", "transport close"));
    expect(socket.connect).toHaveBeenCalledTimes(1);
    await act(async () => socket.trigger("connect_error", new Error("down")));

    window.dispatchEvent(new Event("beforeunload"));
    await act(async () => vi.advanceTimersByTime(9999));
    expect(socket.connect).toHaveBeenCalledTimes(1);

    // The page wanted a connection before the hold, so it connects at its end.
    await act(async () => vi.advanceTimersByTime(1));
    expect(socket.connect).toHaveBeenCalledTimes(2);
  } finally {
    vi.useRealTimers();
  }
  await loop.unmount();
});

test("a page left while its connection waits for the session lock does not connect when it gets the lock", async () => {
  vi.spyOn(console, "log").mockImplementation(() => {});
  localStorage.clear();
  const grants = [];
  const request = vi.fn(
    (_name, callback) =>
      new Promise((resolve) => {
        // The lock is held until the promise the callback returns settles.
        grants.push(() => {
          const held = callback();
          resolve(held);
          return held;
        });
      }),
  );
  Object.defineProperty(navigator, "locks", {
    configurable: true,
    value: { request },
  });
  let loop;
  try {
    loop = await mountEventLoop();
    const { socket } = loop;
    disconnectLikeSocketIo(socket);
    expect(request).toHaveBeenCalledTimes(1);

    window.dispatchEvent(new Event("beforeunload"));
    // Another tab lets go of the lock while the navigation is on its way.
    let released = false;
    await act(async () => {
      grants[0]().then(() => {
        released = true;
      });
    });
    expect(socket.connect).not.toHaveBeenCalled();
    // Kept, the lock would keep every other new tab from connecting.
    expect(released).toBe(true);

    pageShown();
    expect(request).toHaveBeenCalledTimes(2);
    await act(async () => {
      grants[1]();
    });
    expect(socket.connect).toHaveBeenCalledTimes(1);
  } finally {
    await loop?.unmount();
    delete navigator.locks;
  }
});

test("a page left during its initial session exchange runs the frontend events it held once the hold ends", async () => {
  vi.spyOn(console, "log").mockImplementation(() => {});
  localStorage.clear();
  const answers = [];
  vi.spyOn(window, "fetch").mockImplementation(
    () => new Promise((resolve) => answers.push(resolve)),
  );
  sessionStorage.setItem("token", "tab");
  const loop = await mountEventLoop();
  const { socket } = loop;
  disconnectLikeSocketIo(socket);
  const connectWithCredential = async () => {
    socket.connected = true;
    // Socket.IO delivers the buffered credential before "connect".
    void socket.trigger("session_token", "credential");
    await act(async () => socket.trigger("connect"));
  };
  await connectWithCredential();
  vi.useFakeTimers();
  try {
    window.dispatchEvent(new Event("beforeunload"));
    const ran = vi.fn();
    await act(async () => {
      loop.addEvents([
        { name: "_call_function", payload: { function: ran, callback: null } },
      ]);
    });
    expect(ran).not.toHaveBeenCalled();

    socket.connect.mockClear();
    await act(async () => vi.advanceTimersByTime(10000));
    expect(socket.connect).toHaveBeenCalledTimes(1);
    await connectWithCredential();
    await act(async () => {
      answers.at(-1)(
        Response.json({ expires_in: 60, refresh_in: 30, client_token: "tab" }),
      );
    });
    expect(ran).toHaveBeenCalledTimes(1);
  } finally {
    vi.useRealTimers();
  }
  await loop.unmount();
});

test("a connection cancelled by beforeunload leaves no session credential to the next one", async () => {
  vi.spyOn(console, "log").mockImplementation(() => {});
  const loop = await mountEventLoop();
  const { socket } = loop;
  disconnectLikeSocketIo(socket);
  // Socket.IO keeps what arrives before "connect" here, also over a disconnect,
  // and delivers it on the next one.
  socket.receiveBuffer = [["session_token", "cancelled"]];

  window.dispatchEvent(new Event("beforeunload"));
  pageShown();
  expect(socket.connect).toHaveBeenCalledTimes(2);
  expect(socket.receiveBuffer).toEqual([]);
  await loop.unmount();
});

test("a page offline for a hydrate over the server limit stays offline after a navigation that kept it", async () => {
  vi.spyOn(console, "log").mockImplementation(() => {});
  vi.spyOn(console, "error").mockImplementation(() => {});
  const loop = await mountEventLoop();
  const { socket } = loop;
  disconnectLikeSocketIo(socket);
  socket.io.engine = { _maxPayload: 0, transport: { name: "websocket" } };
  // The CONNECT packet, which is reported instead of sent.
  await act(async () => {
    expect(socket.io.encoder.encode({ type: 0 })).toEqual([]);
  });
  expect(loop.connectErrors()).toHaveLength(1);
  socket.connect.mockClear();

  window.dispatchEvent(new Event("beforeunload"));
  await act(async () => {
    loop.addEvents([stateful], [userClick()]);
  });
  document.dispatchEvent(new Event("visibilitychange"));
  expect(socket.connect).not.toHaveBeenCalled();
  await loop.unmount();
});
