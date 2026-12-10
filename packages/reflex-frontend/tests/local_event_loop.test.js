/**
 * The event loop of an app compiled without state (`useLocalEventLoop` in
 * `utils/local_event_loop.js`): the browser applies frontend events itself, an event for
 * the backend is reported instead of sent, and nothing connects.
 */
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

const io = vi.hoisted(() => vi.fn());
vi.mock("socket.io-client", () => ({ default: io }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let state;
let localLoop;
let registry;
let unmount;

beforeEach(async () => {
  vi.resetModules();
  io.mockReset();
  // The context module of an app without state imports both.
  state = await import("$/utils/state");
  localLoop = await import("$/utils/local_event_loop");
  registry = await import("$/utils/context-registry");
  // What the context module of an app without state registers.
  registry.registerApp({
    initialState: {},
    clientStorage: {},
    state_name: undefined,
    onLoadInternalEvent: () => [],
    initialEvents: () => [],
  });
});

afterEach(async () => {
  await unmount?.();
  unmount = undefined;
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

/**
 * Mount the local event loop, as the context module's EventLoopProvider does.
 * @param path The route pattern the probe renders under.
 * @param url The URL to start at.
 */
const mountLocalLoop = async (path = "*", url = "/") => {
  const mounted = { renders: [] };
  const Probe = () => {
    const [addEvents, connectErrors] = localLoop.useLocalEventLoop();
    registry.eventLoop.addEvents = addEvents;
    mounted.addEvents = addEvents;
    mounted.renders.push(connectErrors);
    mounted.location = useLocation();
    return null;
  };
  const container = document.body.appendChild(document.createElement("div"));
  const root = createRoot(container);
  await act(async () => {
    root.render(
      createElement(
        MemoryRouter,
        { initialEntries: [url] },
        createElement(
          Routes,
          null,
          createElement(Route, { path, element: createElement(Probe) }),
        ),
      ),
    );
  });
  unmount = () => act(async () => root.unmount());
  return {
    mounted,
    dispatch: (events, args, actions) =>
      act(async () => {
        await mounted.addEvents(events, args, actions);
      }),
  };
};

const call = (fn, callback) => ({
  name: "_call_function",
  payload: { function: fn, callback },
});
const script = (javascript_code, callback) => ({
  name: "_call_script",
  payload: { javascript_code, callback },
});

test("frontend events apply in order and nothing connects", async () => {
  const { mounted, dispatch } = await mountLocalLoop();
  const seen = [];
  await dispatch([
    call(() => seen.push(1)),
    [call(() => seen.push(2)), null],
    call(() => seen.push(3)),
  ]);
  expect(seen).toEqual([1, 2, 3]);
  expect(io).not.toHaveBeenCalled();
  expect(mounted.renders.every((errors) => errors.length === 0)).toBe(true);
  // One array for the life of the loop, so the provider's memo holds.
  expect(new Set(mounted.renders).size).toBe(1);
});

test("a redirect navigates within the app", async () => {
  const { mounted, dispatch } = await mountLocalLoop();
  await dispatch([{ name: "_redirect", payload: { path: "/next?q=1#top" } }]);
  expect(mounted.location.pathname).toBe("/next");
  expect(mounted.location.search).toBe("?q=1");
  expect(mounted.location.hash).toBe("#top");
});

test("a function's result reaches its callback", async () => {
  const { dispatch } = await mountLocalLoop();
  const seen = [];
  await dispatch([
    call(
      async () => 41 + 1,
      (result) => seen.push(result),
    ),
  ]);
  expect(seen).toEqual([42]);
});

test("client state set and read through events", async () => {
  const { dispatch } = await mountLocalLoop();
  const seen = [];
  await dispatch([
    { name: "_client_state_set", payload: { var_name: "count", value: 3 } },
    {
      name: "_client_state_get",
      payload: { var_name: "count", callback: (value) => seen.push(value) },
    },
  ]);
  expect(seen).toEqual([3]);
});

test("scripts see every export of the runtime, addEvents, navigate and params", async () => {
  const { mounted, dispatch } = await mountLocalLoop("/items/:id", "/items/7");
  const runtime = await import("$/utils/runtime");
  const names = Object.keys(runtime);
  const seen = [];
  await dispatch([
    script(
      `[typeof addEvents, typeof navigate, params.current.id, [${names.join(", ")}]]`,
      (result) => seen.push(result),
    ),
  ]);
  expect(seen).toEqual([
    ["function", "function", "7", names.map((name) => runtime[name])],
  ]);

  await dispatch([script('navigate("/items/8")')]);
  expect(mounted.location.pathname).toBe("/items/8");
});

test("scripts see nothing of the transport", async () => {
  const { dispatch } = await mountLocalLoop();
  const seen = [];
  await dispatch([
    script(
      "[typeof socket, typeof token, typeof connect, typeof getToken, typeof queueEvents]",
      (result) => seen.push(result),
    ),
  ]);
  expect(seen).toEqual([
    ["undefined", "undefined", "undefined", "undefined", "undefined"],
  ]);
});

test("a compiled callback string dispatches through the mounted loop", async () => {
  const { mounted, dispatch } = await mountLocalLoop("/items/:id", "/items/7");
  // What format_queue_events builds for `callback=rx.redirect(...)`.
  await dispatch([
    script(
      "9",
      '(_result) => {addEvents([ReflexEvent("_redirect", {path:"/items/" + _result})])}',
    ),
  ]);
  await act(() => new Promise((done) => setTimeout(done, 0)));
  expect(mounted.location.pathname).toBe("/items/9");
});

test("a splat route's params reach scripts as a list", async () => {
  const { dispatch } = await mountLocalLoop("/files/*", "/files/a/b");
  const seen = [];
  await dispatch([
    script("params.current.splat", (result) => seen.push(result)),
  ]);
  expect(seen).toEqual([["a", "b"]]);
});

const backendError = (name) =>
  `The event "${name}" needs the backend, but this app is compiled without state (rx.App(enable_state=False)).`;

test("an event for the backend is reported, and the next event still applies", async () => {
  const error = vi.spyOn(console, "error").mockImplementation(() => {});
  const { dispatch } = await mountLocalLoop();
  const seen = [];
  await dispatch([
    { name: "reflex___state____state.handler", payload: {} },
    {
      name: "reflex___state____state.upload",
      payload: { files: [] },
      handler: "uploadFiles",
    },
    call(() => seen.push("after")),
  ]);
  expect(seen).toEqual(["after"]);
  expect(error.mock.calls).toEqual([
    [backendError("reflex___state____state.handler")],
    [backendError("reflex___state____state.upload")],
  ]);
  expect(io).not.toHaveBeenCalled();
});

test("an event dispatched while an earlier one awaits runs after the events queued before it", async () => {
  const { mounted } = await mountLocalLoop();
  const seen = [];
  let release;
  const gate = new Promise((resolve) => {
    release = resolve;
  });
  let first;
  await act(async () => {
    first = mounted.addEvents([
      call(
        () => gate,
        () => seen.push("callback"),
      ),
      call(() => seen.push("queued with it")),
    ]);
  });
  await act(async () => {
    await mounted.addEvents([call(() => seen.push("dispatched later"))]);
  });
  expect(seen).toEqual(["queued with it", "dispatched later"]);
  await act(async () => {
    release();
    await first;
  });
  expect(seen).toEqual(["queued with it", "dispatched later", "callback"]);
});

test("browser storage events apply without a backend", async () => {
  localStorage.setItem("local", "1");
  localStorage.setItem("kept", "1");
  sessionStorage.setItem("session", "1");
  sessionStorage.setItem("kept", "1");
  document.cookie = "crumb=1; path=/";
  const { dispatch } = await mountLocalLoop();

  await dispatch([
    { name: "_remove_local_storage", payload: { key: "local" } },
    { name: "_remove_session_storage", payload: { key: "session" } },
    {
      name: "_remove_cookie",
      payload: { key: "crumb", options: { path: "/" } },
    },
  ]);
  expect({ ...localStorage }).toEqual({ kept: "1" });
  expect({ ...sessionStorage }).toEqual({ kept: "1" });
  expect(document.cookie).toBe("");

  await dispatch([
    { name: "_clear_local_storage" },
    { name: "_clear_session_storage" },
  ]);
  expect(localStorage.length).toBe(0);
  expect(sessionStorage.length).toBe(0);
});

test("temporal events are dropped, as while the backend is down", async () => {
  const error = vi.spyOn(console, "error").mockImplementation(() => {});
  const { dispatch } = await mountLocalLoop();
  const seen = [];
  await dispatch([call(() => seen.push("temporal"))], [], { temporal: true });
  await dispatch([
    {
      name: "reflex___state____state.handler",
      event_actions: { temporal: true },
    },
  ]);
  await dispatch([call(() => seen.push("plain"))]);
  expect(seen).toEqual(["plain"]);
  expect(error.mock.calls).toEqual([]);
});

test("addEvents returns a result stream that completes once the events applied", async () => {
  const { mounted } = await mountLocalLoop();
  const seen = [];
  const values = [];
  await act(async () => {
    const stream = mounted.addEvents([
      call(() => seen.push(1)),
      call(() => seen.push(2)),
    ]);
    for await (const value of stream) {
      values.push(value);
    }
  });
  expect(seen).toEqual([1, 2]);
  expect(values).toEqual([]);
});

test("event actions apply to the dispatching DOM event", async () => {
  const { dispatch } = await mountLocalLoop();
  const domEvent = { preventDefault: vi.fn(), stopPropagation: vi.fn() };
  const seen = [];
  await dispatch([call(() => seen.push(1))], [domEvent], {
    preventDefault: true,
    stopPropagation: true,
  });
  expect(domEvent.preventDefault).toHaveBeenCalledTimes(1);
  expect(domEvent.stopPropagation).toHaveBeenCalledTimes(1);
  expect(seen).toEqual([1]);
});

test("isFrontendEvent accepts the events the browser applies itself", () => {
  const names = [
    "_redirect",
    "_download",
    "_set_focus",
    "_blur_focus",
    "_dispatch_value",
    "_set_value",
    "_client_state_set",
    "_client_state_get",
    "_call_function",
    "_call_script",
    "_remove_cookie",
    "_clear_local_storage",
    "_remove_local_storage",
    "_clear_session_storage",
    "_remove_session_storage",
    "reflex___state____state.handler",
    "_sync_local_storage",
    "constructor",
  ];
  expect(names.filter((name) => state.isFrontendEvent({ name }))).toEqual(
    names.slice(0, 15),
  );
});
