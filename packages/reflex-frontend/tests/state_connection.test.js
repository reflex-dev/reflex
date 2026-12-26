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
import {
  createMemoryRouter,
  MemoryRouter,
  Outlet,
  RouterProvider,
  useNavigate,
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
  document.documentElement.removeAttribute("data-reflex-loaded-route");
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

// The root route's component, which React Router renders once the route's
// module loaded.
const Page = () => {
  state.usePageRendered();
  return null;
};

// The root route's component of an app with child routes.
const RootRoute = () => {
  state.usePageRendered();
  return createElement(Outlet);
};

/**
 * Mount a component running the event loop, as the app's root layout does.
 * @param dispatch The reducers of the app's states, by state name. One object
 *   for the life of the loop, as the app's dispatch context is: the loop
 *   reloads the route when it changes.
 * @param options.page Whether the route's page is rendered from the start.
 * @param options.lazyRoute A route module for "/lazy", loaded on the first
 *   navigation there, as React Router's framework mode loads a page's module:
 *   with it, a data router renders the root route's component around "/".
 */
const mountEventLoop = async (
  dispatch = {},
  { page = true, lazyRoute } = {},
) => {
  const mounted = {};
  let pageShown = page;
  const Probe = () => {
    [mounted.addEvents, mounted.connectErrors] = state.useEventLoop(dispatch);
    mounted.navigate = useNavigate();
    if (lazyRoute !== undefined) {
      return createElement(RootRoute);
    }
    return pageShown ? createElement(Page) : null;
  };
  const container = document.body.appendChild(document.createElement("div"));
  const root = createRoot(container);
  const router =
    lazyRoute &&
    createMemoryRouter([
      {
        path: "/",
        Component: Probe,
        children: [
          { index: true, Component: () => null },
          // Framework mode's per-property form, as createClientRoutes builds it.
          {
            path: "lazy",
            lazy: { Component: async () => (await lazyRoute).Component },
          },
        ],
      },
    ]);
  const render = () =>
    act(async () => {
      root.render(
        router
          ? createElement(RouterProvider, { router })
          : createElement(MemoryRouter, null, createElement(Probe)),
      );
    });
  await render();
  return {
    addEvents: (...args) => mounted.addEvents(...args),
    connectErrors: () => mounted.connectErrors,
    navigate: (...args) => mounted.navigate(...args),
    socket: io.mock.results[0]?.value,
    render,
    showPage: (shown) => {
      pageShown = shown;
      return render();
    },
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
const MAIN_STATE = "reflex___state____state";
// A state's event, as in an app: the queue holds it while the socket is down.
const ON_LOAD_INTERNAL = `${MAIN_STATE}.on_load_internal`;
const loadedRoute = () =>
  document.documentElement.getAttribute("data-reflex-loaded-route");

/**
 * Mount an event loop on "/" and connect it, without the hydrate's answer.
 * The helpers send backend updates, each rendered before they return.
 * @param options Passed on to mountEventLoop.
 */
const connectLoop = async (options) => {
  registry.registerApp({
    ...appConfig,
    on_load_internal_event: ON_LOAD_INTERNAL,
    initialEvents: () => [{ name: `${MAIN_STATE}.hydrate_and_load` }],
    onLoadInternalEvent: () => [{ name: ON_LOAD_INTERNAL }],
  });
  const loop = await mountEventLoop({ [MAIN_STATE]: () => {} }, options);
  const { socket } = loop;
  const update = (value) => socket.trigger("event", { delta: {}, ...value });
  const send = (value) => act(async () => update(value));
  const hydrated = (value) =>
    update({ delta: { [MAIN_STATE]: { is_hydrated_rx_state_: value } } });
  const connect = async () => {
    await new Promise((resolve) => socket.auth(resolve));
    socket.connected = true;
    await act(async () => socket.trigger("connect"));
  };
  await connect();
  return {
    loop,
    socket,
    connect,
    send,
    hydrated,
    sendHydrated: (value) => act(async () => hydrated(value)),
    redirect: (path) =>
      update({ events: [{ name: "_redirect", payload: { path } }] }),
    // The backend's answer to the newest on_load_internal request.
    answerOnLoad: (record = {}) =>
      send({
        results: [
          {
            id: socket.emit.mock.calls.findLast(
              ([name, event]) =>
                name === "event" && event.name === ON_LOAD_INTERNAL,
            )[1].id,
            done: true,
            ...record,
          },
        ],
      }),
  };
};

/**
 * Mount an event loop whose page loaded "/".
 * @param options Passed on to mountEventLoop.
 */
const loadRoot = async (options) => {
  const loop = await connectLoop(options);
  await loop.sendHydrated(false);
  await loop.sendHydrated(true);
  expect(loadedRoute()).toBe("/");
  return loop;
};

test("the root element names the route once the connect's hydrate set is_hydrated", async () => {
  const { loop, sendHydrated } = await connectLoop();
  const seen = [loadedRoute()];
  // The previous connection's chain can still finish before the snapshot.
  await sendHydrated(true);
  seen.push(loadedRoute());
  await sendHydrated(false);
  seen.push(loadedRoute());
  await sendHydrated(true);
  seen.push(loadedRoute());
  expect(seen).toEqual([null, null, null, "/"]);
  await loop.unmount();
});

test("the route shows once React rendered the update that set is_hydrated", async () => {
  const { loop, sendHydrated, hydrated } = await connectLoop();
  await sendHydrated(false);
  let beforeRender;
  await act(async () => {
    hydrated(true);
    beforeRender = loadedRoute();
  });
  expect([beforeRender, loadedRoute()]).toEqual([null, "/"]);
  await loop.unmount();
});

test("the route waits for its page, which React Router renders once the route's module loaded", async () => {
  const { loop, sendHydrated } = await connectLoop({ page: false });
  await sendHydrated(false);
  await sendHydrated(true);
  const seen = [loadedRoute()];
  await loop.showPage(true);
  seen.push(loadedRoute());
  await loop.showPage(false);
  seen.push(loadedRoute());
  expect(seen).toEqual([null, "/", null]);
  await loop.unmount();
});

test("a redirect clears the route before the next page shows, the next chain counts once the backend answered it", async () => {
  const { loop, redirect, hydrated, sendHydrated, send, answerOnLoad } =
    await loadRoot();
  const seen = [];
  // The chain that redirected still sets is_hydrated as it finishes.
  await act(async () => {
    redirect("/next");
    seen.push(loadedRoute());
    hydrated(true);
  });
  seen.push(loadedRoute());
  await sendHydrated(true);
  seen.push(loadedRoute());
  await send({ delta: { [MAIN_STATE]: { is_hydrated_rx_state_: false } } });
  await answerOnLoad();
  seen.push(loadedRoute());
  await sendHydrated(true);
  seen.push(loadedRoute());
  expect(seen).toEqual([null, null, null, null, "/next"]);
  await loop.unmount();
});

test.each([
  ["no path", null],
  ["a blocked url", "javascript:alert(1)"],
  ["an email", "mailto:someone@example.com"],
  ["a phone number", "tel:+4930123456"],
  ["an ftp url, which browsers hand to another app", "ftp://files.example/a"],
  ["a custom url handler", "zoommtg://zoom.us/join?confno=1"],
])("a redirect to %s keeps the route", async (_, path) => {
  const { loop, redirect } = await loadRoot();
  vi.spyOn(console, "error").mockImplementation(() => {});
  // jsdom's location.assign is unforgeable, so swap the whole location.
  const location = Object.getOwnPropertyDescriptor(window, "location");
  const { host, href, origin, pathname } = window.location;
  Object.defineProperty(window, "location", {
    configurable: true,
    value: { host, href, origin, pathname, assign: vi.fn() },
  });
  try {
    await act(async () => redirect(path));
  } finally {
    Object.defineProperty(window, "location", location);
  }
  expect(loadedRoute()).toBe("/");
  await loop.unmount();
});

test.each([
  "https://idp.example/login",
  "file:///srv/page.html",
  "about:blank",
])("a redirect off the app to %s clears the route", async (path) => {
  const { loop, redirect } = await loadRoot();
  const location = Object.getOwnPropertyDescriptor(window, "location");
  const { host, href, origin, pathname } = window.location;
  const assign = vi.fn();
  Object.defineProperty(window, "location", {
    configurable: true,
    value: { host, href, origin, pathname, assign },
  });
  try {
    await act(async () => redirect(path));
  } finally {
    Object.defineProperty(window, "location", location);
  }
  expect([assign.mock.calls, loadedRoute()]).toEqual([[[path]], null]);
  await loop.unmount();
});

test("a cancelled on_load_internal counts: the hydrate that superseded it sets is_hydrated", async () => {
  const { loop, redirect, sendHydrated, answerOnLoad } = await loadRoot();
  await act(async () => redirect("/next"));
  await answerOnLoad({ cancelled: true });
  await sendHydrated(true);
  expect(loadedRoute()).toBe("/next");
  await loop.unmount();
});

test("a redirect to an anchor keeps the route, a link leaves it", async () => {
  const { loop, socket, redirect, sendHydrated } = await loadRoot();
  const seen = [];
  await act(async () => {
    redirect("/#part");
    seen.push(loadedRoute());
  });
  seen.push(loadedRoute());
  // The next page's on_load_internal waits for the socket to reconnect.
  socket.connected = false;
  await act(async () => loop.navigate("/other"));
  seen.push(loadedRoute());
  await sendHydrated(true);
  seen.push(loadedRoute());
  // An anchor of the next page does not bring back the previous route.
  await act(async () => loop.navigate("/other#part"));
  seen.push(loadedRoute());
  expect(seen).toEqual([null, "/", null, null, null]);
  await loop.unmount();
});

test("a link to a page whose module still loads keeps the route until that page rendered", async () => {
  const lazyRoute = deferred();
  const { loop, socket, sendHydrated, answerOnLoad } = await loadRoot({
    lazyRoute: lazyRoute.promise,
  });
  const onLoads = () =>
    sent(socket).filter((name) => name === ON_LOAD_INTERNAL);
  const before = onLoads().length;
  const lazyPage = () => document.getElementById("lazy-page");
  const seen = [];
  // The data router's navigate settles only once the module loaded.
  await act(async () => {
    loop.navigate("/lazy");
  });
  // React Router keeps the location and the page until the module loaded.
  seen.push([loadedRoute(), lazyPage() !== null, onLoads().length - before]);
  await act(async () =>
    lazyRoute.resolve({
      Component: () => createElement("p", { id: "lazy-page" }),
    }),
  );
  seen.push([loadedRoute(), lazyPage() !== null, onLoads().length - before]);
  await answerOnLoad();
  await sendHydrated(true);
  seen.push([loadedRoute(), lazyPage() !== null, onLoads().length - before]);
  expect(seen).toEqual([
    ["/", false, 0],
    [null, true, 1],
    ["/lazy", true, 1],
  ]);
  await loop.unmount();
});

test("a page hidden for the back-forward cache drops its route", async () => {
  const { loop } = await loadRoot();
  window.dispatchEvent(
    new PageTransitionEvent("pagehide", { persisted: true }),
  );
  expect(loadedRoute()).toBe(null);
  await loop.unmount();
});

test("a reconnect names the route again once its hydrate set is_hydrated", async () => {
  const { loop, socket, connect, sendHydrated } = await loadRoot();
  socket.connected = false;
  await act(async () => socket.trigger("disconnect", "transport close"));
  await connect();
  const seen = [loadedRoute()];
  // The previous connection's chain can still finish before the snapshot.
  await sendHydrated(true);
  seen.push(loadedRoute());
  await sendHydrated(false);
  seen.push(loadedRoute());
  await sendHydrated(true);
  seen.push(loadedRoute());
  expect(seen).toEqual([null, null, null, "/"]);
  await loop.unmount();
});

test("an app embedded in another page leaves the host's root element alone", async () => {
  vi.doMock("$/env.json", async (importOriginal) => {
    const { default: env } = await importOriginal();
    return { default: { ...env, MOUNT_TARGET: "#widget" } };
  });
  await loadApp();
  const { loop, sendHydrated } = await connectLoop();
  await sendHydrated(false);
  await sendHydrated(true);
  expect(loadedRoute()).toBe(null);
  await loop.unmount();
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
