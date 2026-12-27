/**
 * The connection lifecycle of `utils/state.js`, with the socket replaced by a
 * fake the test drives: what happens to queued events when the connection
 * drops at an awkward moment, and what a torn-down event loop leaves behind.
 *
 * `state.js` keeps its event queue, token and socket bookkeeping in module
 * scope, so every test loads a fresh copy of the module.
 */
import { act, createElement, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  MemoryRouter,
  Outlet,
  RouterProvider,
  createMemoryRouter,
} from "react-router";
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

test("a connect while React renders a navigation hydrates the router's route, and loads it once", async () => {
  const hydrate = { name: "reflex___state____state.hydrate_and_load" };
  const onLoad = { name: "on_load_internal" };
  registry.registerApp({
    ...appConfig,
    initialEvents: () => [{ ...hydrate }],
    onLoadInternalEvent: () => [{ ...onLoad }],
  });
  // Navigation resets is_hydrated through this, before the page's on_load.
  const dispatch = { reflex___state____state: vi.fn() };
  const Layout = () => {
    state.useEventLoop(dispatch);
    return createElement(Outlet);
  };
  // Under a frontend_path, as reflex writes it into the router config.
  const router = createMemoryRouter(
    [
      {
        path: "/",
        Component: Layout,
        children: [{ path: "post/:pid", Component: () => null }],
      },
    ],
    { basename: "/app/", initialEntries: ["/app/post/1"] },
  );
  const root = createRoot(
    document.body.appendChild(document.createElement("div")),
  );
  await act(async () => {
    root.render(createElement(RouterProvider, { router }));
  });
  const socket = io.mock.results[0].value;
  const sentEvents = () =>
    socket.emit.mock.calls
      .filter(([name]) => name === "event")
      .map(([, event]) => ({ ...event, id: "<id>" }));

  // The router commits a navigation at once and React renders it in a
  // transition, which act holds back until its callback returns: the socket
  // opens in between.
  let auth;
  await act(async () => {
    await router.navigate("/post/2");
    auth = await new Promise((resolve) => socket.auth(resolve));
    socket.connected = true;
    await socket.trigger("connect");
  });

  expect(auth.event).toEqual({
    ...hydrate,
    router_data: {
      pathname: "/post/2",
      asPath: "/post/2",
      query: { pid: "2" },
    },
  });
  // The hydrate ran /post/2's on_load: rendering the navigation sends no other.
  expect(sentEvents()).toEqual([]);
  expect(dispatch.reflex___state____state.mock.calls).toEqual([]);

  // Leaving that history entry and coming back to it loads it again.
  await act(() => router.navigate(-1));
  await act(() => router.navigate(1));
  const loaded = (pid) => ({
    ...onLoad,
    id: "<id>",
    router_data: {
      pathname: `/post/${pid}`,
      asPath: `/post/${pid}`,
      query: { pid },
    },
  });
  expect(sentEvents()).toEqual([loaded("1"), loaded("2")]);
  expect(dispatch.reflex___state____state.mock.calls).toEqual([
    [{ is_hydrated_rx_state_: false }],
    [{ is_hydrated_rx_state_: false }],
  ]);
  await act(async () => root.unmount());

  // Navigating the old router cannot change a new connection's route.
  const next = await connectSocket();
  const readAuth = () => new Promise((resolve) => next.current.auth(resolve));
  const before = await readAuth();
  await router.navigate("/post/3");
  expect((await readAuth()).event.router_data).toEqual(
    before.event.router_data,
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

/** Drive CONNECT and navigation in the same React transition. */
const navigationLoop = async (sendLeave = false) => {
  // Named as an app names them, so they wait in the queue for the socket.
  const onLoad = `${appConfig.state_name}.on_load_internal`;
  registry.registerApp({
    ...appConfig,
    initialEvents: () => [{ name: `${appConfig.state_name}.hydrate_and_load` }],
    onLoadInternalEvent: () => [{ name: onLoad }],
    on_load_internal_event: onLoad,
  });
  const dispatch = { reflex___state____state: vi.fn() };
  let addEvents;
  const Layout = () => {
    [addEvents] = state.useEventLoop(dispatch);
    return createElement(Outlet);
  };
  const Post = () => {
    useEffect(
      () => () => {
        if (sendLeave) addEvents([{ name: "leave" }]);
      },
      [],
    );
    return null;
  };
  const router = createMemoryRouter(
    [
      {
        path: "/",
        Component: Layout,
        children: [
          { path: "post/:pid", Component: Post },
          { path: "other", Component: () => null },
        ],
      },
    ],
    {
      initialEntries: [
        { pathname: "/post/1", key: "default" },
        { pathname: "/post/2", key: "default" },
      ],
      initialIndex: 0,
    },
  );
  const root = createRoot(
    document.body.appendChild(document.createElement("div")),
  );
  await act(async () => {
    root.render(createElement(RouterProvider, { router }));
  });
  const socket = io.mock.results[0].value;
  const boot = async () => {
    const auth = await new Promise((resolve) => socket.auth(resolve));
    return auth.event.router_data.pathname;
  };
  const acknowledge = async () => {
    socket.connected = true;
    await socket.trigger("connect");
  };
  const open = async () => {
    const pathname = await boot();
    await acknowledge();
    return pathname;
  };
  return {
    router,
    boot,
    acknowledge,
    open,
    addEvents: (events) => addEvents(events),
    events: () =>
      socket.emit.mock.calls
        .filter(([name]) => name === "event")
        .map(([, event]) => [
          event.name.split(".").pop(),
          event.router_data.pathname,
          event.router_data.query?.pid,
        ]),
    unmount: () => act(async () => root.unmount()),
  };
};

test("unmount sends the committed post params", async () => {
  const loop = await navigationLoop(true);
  await act(loop.open);
  await act(() => loop.router.navigate("/other"));
  const events = loop.events();
  await loop.unmount();
  expect(events).toContainEqual(["leave", "/post/1", "1"]);
});

test("history entries sharing the default key still load distinct posts", async () => {
  const loop = await navigationLoop();
  await act(loop.open);
  await act(() => loop.router.navigate(1));
  const events = loop.events();
  await loop.unmount();
  expect(events).toEqual([["on_load_internal", "/post/2", "2"]]);
});

test("back before commit reloads the original post after hydrating the next", async () => {
  const loop = await navigationLoop();
  await act(async () => {
    await loop.router.navigate("/post/2");
    expect(await loop.open()).toBe("/post/2");
    await loop.router.navigate(-1);
  });
  const events = loop.events();
  await loop.unmount();
  expect(events).toEqual([["on_load_internal", "/post/1", "1"]]);
});

test("a hash change before commit preserves the hydrate", async () => {
  const loop = await navigationLoop();
  await act(async () => {
    await loop.router.navigate("/post/2");
    expect(await loop.open()).toBe("/post/2");
    await loop.router.navigate("/post/2#comments");
  });
  const events = loop.events();
  await loop.unmount();
  expect(events).toEqual([]);
});

test("events of the page being left do not keep the backend on its route", async () => {
  const loop = await navigationLoop(true);
  await act(async () => {
    loop.addEvents([{ name: stateful.name }]);
    await loop.router.navigate("/other");
    expect(await loop.open()).toBe("/other");
  });
  const events = loop.events();
  await loop.unmount();
  // The hydrate ran /other's on_load, so an event without vars restores the route.
  expect(events).toEqual([
    ["handler", "/post/1", "1"],
    ["leave", "/post/1", "1"],
    ["update_vars_internal", "/other", undefined],
  ]);
});

test("a queued on_load sent during the next navigation is not repeated by its commit", async () => {
  const loop = await navigationLoop();
  expect(await loop.boot()).toBe("/post/1");
  await act(() => loop.router.navigate("/post/2"));
  await act(async () => {
    await loop.router.navigate("/post/3");
    await loop.acknowledge();
  });
  const events = loop.events();
  await loop.unmount();
  expect(events).toEqual([["on_load_internal", "/post/3", "3"]]);
});

test("clearing browser storage during a navigation loads only the new page, once", async () => {
  const loop = await navigationLoop();
  await act(loop.open);
  await act(async () => {
    await loop.router.navigate("/post/2");
    loop.addEvents([{ name: "_clear_local_storage" }]);
  });
  const events = loop.events();
  await loop.unmount();
  expect(events).toEqual([["hydrate_and_load", "/post/2", "2"]]);
});

test.each([
  "/post/1",
  "/post/1?tab=2",
])("a hydrate built after a navigation to %s loads the page once", async (target) => {
  const loop = await navigationLoop();
  await act(async () => {
    await loop.router.navigate(target);
    expect(await loop.open()).toBe("/post/1");
  });
  const hydrated = loop.events();
  // Once connected, following the same link loads the page again.
  await act(() => loop.router.navigate(target));
  const events = loop.events();
  await loop.unmount();
  expect(hydrated).toEqual([]);
  expect(events).toEqual([["on_load_internal", "/post/1", "1"]]);
});

test("going back before React renders a navigation does not load the page again", async () => {
  const loop = await navigationLoop();
  await act(loop.open);
  // A pushed entry: React Router rebuilds its location when Back restores it.
  await act(() => loop.router.navigate("/post/2"));
  await act(async () => {
    await loop.router.navigate("/post/3");
    await loop.router.navigate(-1);
  });
  const loads = loop.events();
  // Leaving a hash for the entry before it does load the page again.
  await act(() => loop.router.navigate("/post/2#comments"));
  await act(() => loop.router.navigate(-1));
  const events = loop.events();
  await loop.unmount();
  expect(loads).toEqual([["on_load_internal", "/post/2", "2"]]);
  expect(events).toEqual([
    ["on_load_internal", "/post/2", "2"],
    ["on_load_internal", "/post/2", "2"],
  ]);
});
