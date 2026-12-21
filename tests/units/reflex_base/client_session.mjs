import assert from "node:assert/strict";
import fs from "node:fs";
import { test as nodeTest } from "node:test";
import { createQueueRuntime } from "./client_event_queue_runtime.mjs";

const source = fs.readFileSync(process.argv[2], "utf8");
const tick = () => new Promise((resolve) => setImmediate(resolve));
/** The development console message for a failed exchange the backend did not deny. */
const exchangeFailure = (
  reason,
  hint = "Check that requests to /_reflex/session reach the backend, for " +
    "example through your reverse proxy.",
) =>
  `${reason}. The browser has no session cookie until the exchange succeeds; ` +
  `it is retried in the background. ${hint}`;
/** The hint for a session credential that a backend did not accept. */
const KEY_HINT =
  "Backends may be using different REFLEX_SECRET_KEY values or clocks about " +
  "a minute or more apart; see the backend log.";

/** Create browser storage with Web Storage's missing-value behavior. */
function storage() {
  const values = new Map();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, String(value)),
    removeItem: (key) => values.delete(key),
    clear: () => values.clear(),
    values,
  };
}

/** Serialize callbacks as the browser's exclusive Web Locks do. */
function locks() {
  let tail = Promise.resolve();
  return {
    request: (_name, callback) => {
      const request = tail.then(callback);
      tail = request.catch(() => {});
      return request;
    },
  };
}

// Whether the running test drives Socket.IO rather than the plain WebSocket.
let socketio = false;

/** Register a test for the plain WebSocket transport and for Socket.IO. */
const test = (name, fn) => {
  for (const transport of [false, true]) {
    nodeTest(`${name} (${transport ? "socket.io" : "websocket"})`, (t) => {
      // Top-level tests run one at a time, so this holds for the whole test.
      socketio = transport;
      return fn(t);
    });
  }
};

/** Evaluate the frontend with a browser and a manually driven transport peer. */
async function browserSession({
  fetch,
  localStorage = storage(),
  sessionStorage = storage(),
  webLocks,
  warm = false,
  eventURL = "ws://localhost:8000/prefix/_event",
  isDevMode = false,
} = {}) {
  const callbacks = new Map();
  const documentListeners = new Map();
  const timeouts = new Map();
  const delays = new Map();
  const errors = [];
  const connections = [];
  const warmups = [];
  const requests = [];
  const emitted = [];
  const uploads = [];
  const socket = { current: null };
  const window = {
    location: {
      hostname: "localhost",
      protocol: "http:",
      origin: "http://localhost:3000",
    },
    navigator: { locks: webLocks },
    localStorage,
    sessionStorage,
    addEventListener() {},
    removeEventListener() {},
    setTimeout(callback, delay) {
      const id = Symbol();
      timeouts.set(id, callback);
      delays.set(id, delay);
      return id;
    },
    clearTimeout: (id) => timeouts.delete(id),
    async fetch(url, options) {
      requests.push([String(url), options]);
      return fetch
        ? await fetch(url, options)
        : {
            ok: true,
            json: async () => ({
              client_token: options.headers["Reflex-Client-Token"],
              expires_in: 3600,
            }),
          };
    },
  };
  const runtime = await createQueueRuntime(source, {
    isDevMode,
    uploadFiles: async (...args) => {
      try {
        await args[10]?.();
        uploads.push(args);
      } catch {}
    },
    browser: {
      window,
      document: {
        cookie: "",
        visibilityState: "visible",
        addEventListener: (event, listener) =>
          documentListeners.set(event, listener),
        removeEventListener() {},
      },
      localStorage,
      sessionStorage,
    },
    env: { EVENT: eventURL, TRANSPORT: "websocket", SOCKETIO: socketio },
    initialState: warm
      ? { test_state: {}, test_exception_state: {} }
      : undefined,
    // The plain WebSocket transport, which state.js uses by default.
    websocket: Peer,
    // The socket.io client, which state.js imports when it is configured.
    io: (url, options) => new Peer(url, options),
  });
  /** A peer with the surface that both transports share. */
  function Peer(url, options) {
    // The token rides in the connect's auth payload, never in the socket URL.
    assert.equal(options.query, undefined);
    const current = {
      connected: false,
      // Socket.IO's packet encoder and decoder, which state.js wraps.
      io: { opts: options, encoder: { encode: () => [] }, decoder: {} },
      // Only the plain WebSocket is dialed ahead, before the app mounts.
      open() {
        warmups.push(url);
      },
      on: (event, callback) => callbacks.set(event, callback),
      off() {},
      emit: (event, payload) => emitted.push([event, payload]),
      connect() {
        // Both clients build the auth payload when they send the connect.
        this.auth((payload) => {
          this.sentAuth = payload;
        });
        connections.push(this.sentAuth.token);
        return this;
      },
      disconnect() {
        this.connected = false;
        callbacks.get("disconnect")?.("io client disconnect");
        return this;
      },
    };
    return current;
  }
  return {
    runtime,
    socket,
    callbacks,
    documentListeners,
    timeouts,
    delays,
    connections,
    warmups,
    requests,
    emitted,
    uploads,
    errors,
    localStorage,
    sessionStorage,
    connect: async () => {
      await runtime.connect(
        socket,
        {},
        ["websocket"],
        (update) => {
          errors.splice(
            0,
            errors.length,
            ...(typeof update === "function" ? update(errors) : update),
          );
        },
        {},
        () => {},
        { current: {} },
      );
      await tick();
    },
    async accept(token = "bound-tab", credential) {
      await callbacks.get("new_token")(token);
      const exchange = credential
        ? callbacks.get("session_token")(credential)
        : undefined;
      socket.current.connected = true;
      await callbacks.get("connect")();
      return { exchange };
    },
  };
}

for (const hasWebLock of [false, true]) {
  const name = hasWebLock
    ? "a cold websocket with a Web Lock hydrates and dispatches before the cookie exchange completes"
    : "cold websocket hydrates before cookie exchange completes";
  test(name, async () => {
    let finish;
    const tab = await browserSession({
      webLocks: hasWebLock ? locks() : undefined,
      fetch: () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    });
    assert.equal(tab.runtime.getToken(), "");
    await tab.connect();
    assert.deepEqual(tab.connections, [""]);
    assert.equal(
      tab.socket.current.sentAuth.event.name,
      "reflex___state.test.hydrate_and_load",
    );
    assert.deepEqual(tab.socket.current.sentAuth.event.payload.hashes, {
      test_state: "compiled-defaults",
    });
    assert.equal(tab.requests.length, 0);
    const { exchange } = await tab.accept("bound-tab", "signed-credential");
    assert.equal(tab.runtime.event_queue.length, 0);
    tab.runtime.event_queue.push({ name: "reflex___state.test.after_hydrate" });
    await tab.runtime.processEvent(tab.socket.current, () => {}, {
      current: {},
    });
    assert.equal(tab.emitted.length, hasWebLock ? 1 : 0);
    const [url, options] = tab.requests[0];
    assert.equal(url, "http://localhost:8000/prefix/_reflex/session");
    assert.equal(options.credentials, "include");
    assert.equal(options.headers["Content-Type"], "application/json");
    assert.deepEqual(JSON.parse(options.body), {
      session_token: "signed-credential",
    });
    finish({
      ok: true,
      json: async () => ({ client_token: "bound-tab", expires_in: 3600 }),
    });
    await exchange;
    assert.equal(tab.emitted.length, 1);
    assert.equal(tab.runtime.event_queue.length, 0);
    assert.equal(tab.runtime.getToken(), "bound-tab");
    assert.equal(tab.sessionStorage.getItem("token"), null);
    for (const value of [
      ...tab.sessionStorage.values.values(),
      ...tab.localStorage.values.values(),
    ]) {
      assert.notEqual(value, "signed-credential");
    }
  });
}

test("a legacy token stays the tab token until the server replaces it", async () => {
  const sessionStorage = storage();
  sessionStorage.setItem("token", "legacy-unbound");
  const tab = await browserSession({ sessionStorage });
  // HTTP helpers such as uploads send this token before any replacement.
  assert.equal(tab.runtime.getToken(), "legacy-unbound");
  await tab.connect();
  assert.deepEqual(tab.connections, ["legacy-unbound"]);
  await tab.accept("bound-tab");
  assert.equal(tab.runtime.getToken(), "bound-tab");
  assert.equal(sessionStorage.getItem("token"), "legacy-unbound");
});

test("cold tabs wait for the first cookie while its socket hydrates", async () => {
  const webLocks = locks();
  const localStorage = storage();
  let finish;
  const first = await browserSession({
    webLocks,
    localStorage,
    fetch: () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  });
  const second = await browserSession({ webLocks, localStorage });
  await Promise.all([first.connect(), first.connect(), second.connect()]);
  assert.deepEqual(first.connections, [""]);
  assert.deepEqual(second.connections, []);
  const { exchange } = await first.accept("first-tab", "credential");
  assert.equal(first.socket.current.connected, true);
  assert.deepEqual(second.connections, []);
  finish({
    ok: true,
    json: async () => ({ client_token: "first-tab", expires_in: 3600 }),
  });
  await exchange;
  await tick();
  assert.deepEqual(second.connections, [""]);
  await second.accept("second-tab");
  assert.equal(second.requests.length, 0);
});

test("fresh hint reconnects directly without HTTP or a lock", async () => {
  const first = await browserSession();
  await first.connect();
  await (await first.accept("existing-tab", "credential")).exchange;
  const tab = await browserSession({
    warm: true,
    localStorage: first.localStorage,
    sessionStorage: first.sessionStorage,
    webLocks: {
      request() {
        throw new Error("fresh session must not wait");
      },
    },
  });
  await tick();
  // Socket.IO's client loads on connect, so only the WebSocket is dialed ahead.
  assert.deepEqual(
    tab.warmups,
    socketio ? [] : ["ws://localhost:8000/prefix/_event"],
  );
  assert.deepEqual(tab.connections, []);
  await tab.connect();
  assert.deepEqual(tab.connections, ["existing-tab"]);
  assert.equal(tab.requests.length, 0);
  await tab.accept("existing-tab");
  // The cookie is not due yet, so the connection asks for no new credential.
  assert.deepEqual(tab.emitted, []);
  tab.socket.current.disconnect();
  await tab.socket.current.reconnect();
  assert.deepEqual(tab.connections, ["existing-tab", "existing-tab"]);
  assert.equal(tab.socket.current.sentAuth.event.payload.hashes, undefined);
  assert.equal(tab.requests.length, 0);
});

test("cold transport cannot capture cookies before the session lock", async () => {
  const tab = await browserSession({ warm: true, webLocks: locks() });
  await tick();
  assert.deepEqual(tab.warmups, []);
  await tab.connect();
  assert.deepEqual(tab.connections, [""]);
  await (await tab.accept("bound-tab", "credential")).exchange;
});

test("cookie-wins exchange adopts its token and reconnects the provisional socket", async () => {
  const tab = await browserSession({
    fetch: async () => ({
      ok: true,
      json: async () => ({ client_token: "cookie-tab", expires_in: 3600 }),
    }),
  });
  await tab.connect();
  await (await tab.accept("provisional-tab", "credential")).exchange;
  assert.deepEqual(tab.connections, ["", "cookie-tab"]);
  assert.equal(tab.runtime.getToken(), "cookie-tab");
});

for (const isDevMode of [false, true]) {
  test(`a backend that does not accept the cookie gets one reconnect, not a loop, isDevMode=${isDevMode}`, async (t) => {
    const logged = t.mock.method(console, "error", () => {});
    // Replicas with different keys behind a round-robin balancer: each session
    // request reaches the replica that signed the cookie, and each socket the
    // other one, so every exchange answers with the cookie's session.
    let exchanges = 0;
    const tab = await browserSession({
      isDevMode,
      fetch: async () => ({
        ok: true,
        json: async () => ({
          client_token: `cookie-tab-${++exchanges}`,
          expires_in: 100,
        }),
      }),
    });
    await tab.connect();
    await (await tab.accept("socket-tab-1", "credential-1")).exchange;
    // The first answer moves the socket to the cookie's session, as for a cold
    // tab that raced another.
    assert.deepEqual(tab.connections, ["", "cookie-tab-1"]);
    // The connection opened for the cookie gets a session of its own again.
    await (await tab.accept("socket-tab-2", "credential-2")).exchange;
    await tick();
    assert.deepEqual(tab.connections, ["", "cookie-tab-1"]);
    assert.equal(tab.socket.current.connected, true);
    assert.equal(tab.runtime.getToken(), "socket-tab-2");
    await tab.runtime.waitForSession();
    // A renewal on that connection keeps it too.
    await tab.callbacks.get("session_token")("credential-3");
    assert.equal(exchanges, 3);
    assert.deepEqual(tab.connections, ["", "cookie-tab-1"]);
    assert.equal(tab.runtime.getToken(), "socket-tab-2");
    // A production page leaves the cause to the backend log, which names the
    // signing key it did not recognize.
    const expected = isDevMode
      ? [
          [
            "The backend of this connection did not accept the session cookie, " +
              "so this page keeps the session of its connection. " +
              KEY_HINT,
          ],
        ]
      : [];
    assert.deepEqual(
      logged.mock.calls.map((call) => call.arguments),
      expected,
    );
    // A connection that the network dropped may reach a backend that accepts
    // the cookie, so it gets its reconnect again.
    tab.socket.current.connected = false;
    tab.callbacks.get("disconnect")("transport close");
    await tick();
    assert.deepEqual(tab.connections, ["", "cookie-tab-1", "socket-tab-2"]);
    await (await tab.accept("socket-tab-3", "credential-4")).exchange;
    assert.deepEqual(tab.connections, [
      "",
      "cookie-tab-1",
      "socket-tab-2",
      "cookie-tab-4",
    ]);
    await tab.accept("cookie-tab-4");
    assert.equal(tab.runtime.getToken(), "cookie-tab-4");
    assert.deepEqual(
      logged.mock.calls.map((call) => call.arguments),
      expected,
    );
  });
}

for (const teardown of [false, true]) {
  test(`cookie-wins readiness waits for reconnect and respects teardown=${teardown}`, async () => {
    let finish;
    const tab = await browserSession({
      fetch: () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    });
    await tab.connect();
    const { exchange } = await tab.accept("provisional-tab", "credential");
    let ready = false;
    const pending = tab.runtime.waitForSession().then(() => {
      ready = true;
    });
    pending.catch(() => {});
    await tab.runtime.applyRestEvent(
      { name: "upload", handler: "uploadFiles", payload: { files: [] } },
      tab.socket.current,
    );
    finish({
      ok: true,
      json: async () => ({ client_token: "cookie-tab", expires_in: 3600 }),
    });
    await exchange;
    await tick();
    assert.equal(tab.socket.current.connected, false);
    assert.equal(ready, false);
    assert.equal(tab.uploads.length, 0);
    if (teardown) {
      tab.socket.current.releaseSessionBootstrap();
      await assert.rejects(pending, { message: "Session connection closed" });
      await tick();
      assert.equal(tab.uploads.length, 0);
    } else {
      await tab.accept("cookie-tab");
      await pending;
      await tick();
      assert.equal(ready, true);
      assert.equal(tab.uploads.length, 1);
      assert.equal(tab.runtime.getToken(), "cookie-tab");
    }
  });
}

test("refresh and duplicate-tab updates preserve a socket with matching identity", async () => {
  const tab = await browserSession();
  await tab.connect();
  await tab.accept("first-tab");
  await tab.callbacks.get("new_token")("duplicated-tab");
  await tab.callbacks.get("session_refresh")();
  assert.equal(tab.emitted.at(-1)[0], "session_refresh");
  await tab.callbacks.get("session_token")("renewed-credential");
  assert.equal(
    tab.requests[0][1].headers["Reflex-Client-Token"],
    "duplicated-tab",
  );
  assert.deepEqual(JSON.parse(tab.requests[0][1].body), {
    session_token: "renewed-credential",
  });
  assert.deepEqual(tab.connections, [""]);
});

for (const isDevMode of [false, true]) {
  test(`failed exchange releases the cold-tab lock and logs the failure, isDevMode=${isDevMode}`, async (t) => {
    const logged = t.mock.method(console, "error", () => {});
    const webLocks = locks();
    const first = await browserSession({
      webLocks,
      isDevMode,
      fetch: async () => ({ ok: false, status: 503 }),
    });
    const second = await browserSession({ webLocks });
    await first.connect();
    await second.connect();
    await (await first.accept("first-tab", "credential")).exchange;
    await tick();
    assert.deepEqual(second.connections, [""]);
    // The socket works, so the failure is logged, not shown as a lost connection.
    assert.deepEqual(first.errors, []);
    // Only a development page names the backend settings to check.
    assert.deepEqual(
      logged.mock.calls.map((call) => call.arguments),
      [
        [
          isDevMode
            ? exchangeFailure("Session request failed: 503")
            : "Session request failed: 503.",
        ],
      ],
    );
    assert.equal(first.runtime.getToken(), "first-tab");
  });
}

for (const isDevMode of [false, true]) {
  test(`a credential the backend cannot verify points at the signing key, isDevMode=${isDevMode}`, async (t) => {
    const logged = t.mock.method(console, "error", () => {});
    // The session request reached a replica with another key than the socket's.
    const tab = await browserSession({
      isDevMode,
      fetch: async () => ({ ok: false, status: 401 }),
    });
    await tab.connect();
    await (await tab.accept("first-tab", "credential")).exchange;
    assert.deepEqual(tab.errors, []);
    assert.deepEqual(
      logged.mock.calls.map((call) => call.arguments),
      [
        [
          isDevMode
            ? exchangeFailure("Session request failed: 401", KEY_HINT)
            : "Session request failed: 401.",
        ],
      ],
    );
    // Another attempt can reach the replica that issued the credential.
    assert.deepEqual(
      [...tab.timeouts.keys()].map((id) => tab.delays.get(id)),
      [1000],
    );
  });
}

test("stalled exchange times out without holding up hydration", async (t) => {
  const logged = t.mock.method(console, "error", () => {});
  const tab = await browserSession({
    isDevMode: true,
    fetch: (_url, { signal }) =>
      new Promise((_resolve, reject) => {
        signal.addEventListener("abort", () => reject(new Error("timed out")));
      }),
  });
  await tab.connect();
  const { exchange } = await tab.accept("first-tab", "credential");
  assert.equal(tab.socket.current.connected, true);
  tab.timeouts.values().next().value();
  await exchange;
  assert.deepEqual(tab.errors, []);
  assert.deepEqual(
    logged.mock.calls.map((call) => call.arguments),
    [[exchangeFailure("timed out")]],
  );
});

test("disconnecting before acceptance releases the cold-tab lock", async () => {
  const webLocks = locks();
  const first = await browserSession({ webLocks });
  const second = await browserSession({ webLocks });
  await first.connect();
  await second.connect();
  first.socket.current.disconnect();
  await tick();
  assert.deepEqual(second.connections, [""]);
});

test("backend apps have independent token and freshness storage", async () => {
  const first = await browserSession();
  await first.connect();
  await (await first.accept("first-tab", "credential")).exchange;
  const second = await browserSession({
    localStorage: first.localStorage,
    sessionStorage: first.sessionStorage,
    eventURL: "ws://localhost:9000/other/_event",
  });
  assert.equal(second.runtime.getToken(), "");
  await second.connect();
  assert.deepEqual(second.connections, [""]);
});

for (const hasWebLock of [false, true]) {
  test(`uploads wait for the cookie during a cold exchange, Web Lock=${hasWebLock}`, async () => {
    let finish;
    const tab = await browserSession({
      webLocks: hasWebLock ? locks() : undefined,
      fetch: () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    });
    await tab.connect();
    const { exchange } = await tab.accept("first-tab", "credential");
    await tab.runtime.queueEvents(
      [
        {
          name: "reflex___state.test.upload",
          handler: "uploadFiles",
          payload: { files: [] },
        },
        { name: "reflex___state.test.ordinary" },
      ],
      tab.socket,
      false,
      () => {},
      { current: {} },
    );
    assert.equal(tab.uploads.length, 0);
    assert.equal(tab.emitted.length, hasWebLock ? 1 : 0);
    finish({
      ok: true,
      json: async () => ({ client_token: "first-tab", expires_in: 3600 }),
    });
    await exchange;
    await tick();
    assert.equal(tab.uploads.length, 1);
    assert.equal(tab.emitted.length, 1);
  });
}

test("a timed-out exchange keeps mount events and uploads for the replacement session", async (t) => {
  t.mock.method(console, "error", () => {});
  let retry = false;
  const tab = await browserSession({
    fetch: (_url, { signal }) =>
      retry
        ? Promise.resolve({
            ok: true,
            json: async () => ({
              client_token: "cookie-tab",
              expires_in: 3600,
            }),
          })
        : new Promise((_resolve, reject) => {
            signal.addEventListener("abort", () =>
              reject(new Error("aborted")),
            );
          }),
  });
  await tab.connect();
  const mount = "reflex___state.test.mount";
  tab.runtime.event_queue.push({ name: mount });
  const { exchange } = await tab.accept("first-tab", "credential");
  assert.deepEqual(tab.emitted, []);
  await tab.runtime.applyRestEvent(
    { name: "upload", handler: "uploadFiles", payload: { files: [] } },
    tab.socket.current,
  );
  const timer = [...tab.timeouts.keys()].find(
    (id) => tab.delays.get(id) === 10000,
  );
  assert.ok(timer);
  tab.timeouts.get(timer)();
  await exchange;
  await tick();
  assert.deepEqual(tab.emitted, []);
  assert.equal(tab.uploads.length, 0);
  retry = true;
  await tab.callbacks.get("session_token")("new-credential");
  assert.equal(tab.socket.current.connected, false);
  assert.deepEqual(tab.emitted, []);
  assert.equal(tab.uploads.length, 0);
  await tab.accept("cookie-tab");
  await tick();
  assert.equal(tab.runtime.getToken(), "cookie-tab");
  assert.equal(tab.uploads.length, 1);
  assert.deepEqual(
    tab.emitted.map(([event, data]) => [event, data.name]),
    [["event", mount]],
  );
});

test("failed initial exchange holds HTTP readiness until recovery or disconnect", async () => {
  const tab = await browserSession({
    fetch: async () => ({ ok: false, status: 503 }),
  });
  await tab.connect();
  await (await tab.accept("first-tab", "credential")).exchange;
  let ready = false;
  const pending = tab.runtime.waitForSession().then(() => {
    ready = true;
  });
  pending.catch(() => {});
  await tick();
  assert.equal(ready, false);
  await tab.runtime.applyRestEvent(
    { name: "upload", handler: "uploadFiles", payload: { files: [] } },
    tab.socket.current,
  );
  await tick();
  assert.equal(tab.uploads.length, 0);
  tab.socket.current.disconnect();
  await assert.rejects(pending, { message: "Session connection closed" });
  await tick();
  assert.equal(tab.uploads.length, 0);
});

test("idle sessions schedule renewal without an application event", async () => {
  const tab = await browserSession({
    fetch: async () => ({
      ok: true,
      json: async () => ({
        client_token: "bound-tab",
        expires_in: 100,
        refresh_in: 20,
      }),
    }),
  });
  await tab.connect();
  await (await tab.accept("bound-tab", "credential")).exchange;
  const timer = [...tab.timeouts.keys()].find(
    (id) => tab.delays.get(id) === 20000,
  );
  assert.ok(timer, "renewal uses the server's configured refresh interval");
  tab.timeouts.get(timer)();
  await tick();
  assert.equal(tab.emitted.at(-1)[0], "session_refresh");
  await tab.callbacks.get("session_token")("renewed-credential");
  assert.equal(
    JSON.parse(tab.requests.at(-1)[1].body).session_token,
    "renewed-credential",
  );
  tab.socket.current.disconnect();
  assert.equal(tab.timeouts.size, 0, "disconnect clears renewal timers");
});

test("transient exchange failure retries and recovers HTTP readiness on the live socket", async () => {
  let fail = true;
  const tab = await browserSession({
    fetch: async () =>
      fail
        ? { ok: false, status: 503 }
        : {
            ok: true,
            json: async () => ({ client_token: "bound-tab", expires_in: 100 }),
          },
  });
  await tab.connect();
  await (await tab.accept("bound-tab", "credential")).exchange;
  let ready = false;
  const readiness = tab.runtime.waitForSession().then(() => {
    ready = true;
  });
  // Observe rejection so a failing regression does not leak an unhandled promise.
  readiness.catch(() => {});
  await tick();
  assert.equal(ready, false);
  fail = false;
  for (const callback of [...tab.timeouts.values()]) callback();
  await tick();
  assert.equal(tab.emitted.at(-1)?.[0], "session_refresh");
  await tab.callbacks.get("session_token")("fresh-credential");
  await readiness;
  assert.equal(ready, true);
  await tab.runtime.waitForSession();
  assert.deepEqual(tab.connections, [""]);
});

test("an exchange completing after disconnect cannot replace a newer connection's token", async () => {
  let finish;
  const tab = await browserSession({
    fetch: () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  });
  await tab.connect();
  const { exchange } = await tab.accept("first-tab", "credential");
  const ready = tab.runtime.waitForSession();
  ready.catch(() => {});
  tab.socket.current.disconnect();
  await assert.rejects(ready, { message: "Session connection closed" });
  await tab.callbacks.get("new_token")("next-tab");
  finish({
    ok: true,
    json: async () => ({ client_token: "stale-tab", expires_in: 100 }),
  });
  await exchange;
  assert.equal(tab.runtime.getToken(), "next-tab");
  assert.equal(tab.timeouts.size, 0);
});

for (const isDevMode of [false, true]) {
  test(`an untrusted origin ends the exchange without blocking uploads, isDevMode=${isDevMode}`, async (t) => {
    const logged = t.mock.method(console, "error", () => {});
    const tab = await browserSession({
      isDevMode,
      fetch: async () => ({ ok: false, status: 403 }),
    });
    await tab.connect();
    await (await tab.accept("first-tab", "credential")).exchange;
    // The socket works, so the page shows no connection error.
    assert.deepEqual(tab.errors, []);
    // A production page leaves the origin to check to the backend log.
    assert.deepEqual(
      logged.mock.calls.map((call) => call.arguments),
      [
        [
          isDevMode
            ? "Session request failed: 403. The backend does not trust the " +
              "origin http://localhost:3000; add it to deploy_url or " +
              "cors_allowed_origins to persist the browser session."
            : "Session request failed: 403.",
        ],
      ],
    );
    await tab.runtime.waitForSession();
    await tab.runtime.applyRestEvent(
      { name: "upload", handler: "uploadFiles", payload: { files: [] } },
      tab.socket.current,
    );
    await tick();
    assert.equal(tab.uploads.length, 1);
    // The server configuration decides the answer, so a retry cannot change it.
    assert.equal(tab.timeouts.size, 0);
    assert.equal(tab.requests.length, 1);
  });
}

test("a failed cookie renewal does not hold HTTP readiness", async () => {
  const tab = await browserSession({
    fetch: async () => ({ ok: false, status: 503 }),
  });
  await tab.connect();
  await tab.accept("bound-tab");
  // The socket connected with a valid cookie, so the server sends no credential.
  await tab.callbacks.get("session_token")(null);
  assert.deepEqual(JSON.parse(tab.requests[0][1].body), {});
  await tab.runtime.waitForSession();
  await tab.runtime.applyRestEvent(
    { name: "upload", handler: "uploadFiles", payload: { files: [] } },
    tab.socket.current,
  );
  await tick();
  assert.equal(tab.uploads.length, 1);
});

test("a refresh interval over the timer limit does not fire at once", async () => {
  const tab = await browserSession({
    fetch: async () => ({
      ok: true,
      json: async () => ({
        client_token: "bound-tab",
        expires_in: 60 * 86400,
        refresh_in: 30 * 86400,
      }),
    }),
  });
  await tab.connect();
  await (await tab.accept("bound-tab", "credential")).exchange;
  // A browser runs a timer over 2**31 - 1 ms with no delay.
  assert.deepEqual(
    [...tab.timeouts.keys()].map((id) => tab.delays.get(id)),
    [2 ** 31 - 1],
  );
});

test("a full localStorage does not hold HTTP readiness after the cookie is set", async () => {
  const localStorage = storage();
  localStorage.setItem = () => {
    throw new Error("QuotaExceededError");
  };
  const tab = await browserSession({ localStorage });
  await tab.connect();
  await (await tab.accept("bound-tab", "credential")).exchange;
  // The refresh time is a hint; the cookie exchange itself succeeded.
  assert.deepEqual(tab.errors, []);
  await tab.runtime.waitForSession();
  assert.equal(tab.requests.length, 1);
});

test("a tab that becomes visible does not repeat an exchange the backend denied", async () => {
  const tab = await browserSession({
    fetch: async () => ({ ok: false, status: 403 }),
  });
  await tab.connect();
  await (await tab.accept("first-tab", "credential")).exchange;
  assert.equal(tab.requests.length, 1);
  const emitted = tab.emitted.length;
  tab.documentListeners.get("visibilitychange")();
  assert.equal(tab.emitted.length, emitted);
  // The backend's own refresh notice does not restart it either.
  await tab.callbacks.get("session_refresh")();
  assert.equal(tab.emitted.length, emitted);
});

test("an exchange that keeps failing releases HTTP calls and socket events after three attempts", async (t) => {
  const logged = t.mock.method(console, "error", () => {});
  // A proxy that does not forward /_reflex/session answers 404 without end.
  let stall = false;
  const tab = await browserSession({
    isDevMode: true,
    fetch: (_url, { signal }) =>
      stall
        ? new Promise((_resolve, reject) => {
            signal.addEventListener("abort", () =>
              reject(new Error("aborted")),
            );
          })
        : Promise.resolve({ ok: false, status: 404 }),
  });
  await tab.connect();
  const mount = "reflex___state.test.mount";
  tab.runtime.event_queue.push({ name: mount });
  await (await tab.accept("first-tab", "credential")).exchange;
  let ready = false;
  const readiness = tab.runtime.waitForSession().then(() => {
    ready = true;
  });
  readiness.catch(() => {});
  for (const attempt of [2, 3]) {
    await tick();
    assert.deepEqual(tab.emitted, []);
    assert.equal(ready, false, `still waiting before attempt ${attempt}`);
    await tab.callbacks.get("session_token")("credential");
  }
  await readiness;
  assert.equal(tab.requests.length, 3);
  assert.deepEqual(
    tab.emitted.map(([event, data]) => [event, data.name]),
    [["event", mount]],
  );
  // The retry continues. The streak is logged once, and the page shows no
  // connection error.
  assert.equal(tab.timeouts.size, 1);
  assert.deepEqual(tab.errors, []);
  assert.deepEqual(
    logged.mock.calls.map((call) => call.arguments),
    [[exchangeFailure("Session request failed: 404")]],
  );
  // A later retry does not hold HTTP calls again while its request is open.
  stall = true;
  const retry = tab.callbacks.get("session_token")("credential");
  await tick();
  assert.equal(tab.requests.length, 4);
  const state = await Promise.race([
    tab.runtime.waitForSession().then(() => "released"),
    tick().then(() => "held"),
  ]);
  assert.equal(state, "released");
  tab.socket.current.disconnect();
  await retry;
});

test("an exchange that succeeds after a denial schedules the next refresh", async () => {
  let denied = true;
  const tab = await browserSession({
    fetch: async () =>
      denied
        ? { ok: false, status: 403 }
        : {
            ok: true,
            json: async () => ({ client_token: "first-tab", expires_in: 100 }),
          },
  });
  await tab.connect();
  await (await tab.accept("first-tab", "credential")).exchange;
  assert.equal(tab.timeouts.size, 0);
  denied = false;
  await tab.callbacks.get("session_token")("credential");
  assert.deepEqual(
    [...tab.timeouts.keys()].map((id) => tab.delays.get(id)),
    [50000],
  );
});
