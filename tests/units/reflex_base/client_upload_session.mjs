import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { createContext, SourceTextModule, SyntheticModule } from "node:vm";

const source = fs.readFileSync(
  path.join(path.dirname(process.argv[2]), "helpers/upload.js"),
  "utf8",
);

/** Run the actual upload helper with a held cookie exchange and fake XHR. */
async function pendingUpload({
  protocol = "http:",
  hostname = "app.example.test",
  framed = false,
  ancestorOrigins,
  backend = `${protocol}//${hostname}`,
} = {}) {
  const requests = [];
  const origin = `${protocol}//${hostname}`;
  const window = { location: { origin, ancestorOrigins } };
  window.self = window;
  window.top = framed ? {} : window;
  const context = createContext({
    AbortController,
    FormData,
    URL,
    console,
    window,
    XMLHttpRequest: class {
      upload = {};
      open() {}
      setRequestHeader() {}
      send() {
        requests.push(this);
      }
      abort() {
        this.onabort();
      }
    },
  });
  const module = new SourceTextModule(source, { context });
  await module.link((specifier) => {
    const exports =
      specifier === "$/env.json"
        ? { default: { UPLOAD: "/upload" } }
        : { parseJson: JSON.parse };
    return new SyntheticModule(
      Object.keys(exports),
      function () {
        for (const [name, value] of Object.entries(exports))
          this.setExport(name, value);
      },
      { context },
    );
  });
  await module.evaluate();
  let finish;
  const readiness = new Promise((resolve) => {
    finish = resolve;
  });
  const refs = {};
  const socket = { connected: true, _callbacks: { $event: [] } };
  const start = (devMode = false) =>
    module.namespace.uploadFiles(
      "handler",
      [],
      "test",
      null,
      {},
      {},
      socket,
      refs,
      (value) => new URL(value, backend),
      () => "token",
      () => readiness,
      devMode,
    );
  return { start, finish, refs, requests, socket };
}

test("queued uploads are cancellable before the cookie exchange finishes", async () => {
  const upload = await pendingUpload();
  const pending = upload.start();
  assert.ok(upload.refs.__upload_controllers_test);
  assert.equal(upload.requests.length, 0);
  upload.refs.__upload_controllers_test.abort();
  assert.equal(await pending, false);
  assert.equal(upload.requests.length, 0);
  assert.equal(upload.refs.__upload_controllers_test, undefined);
});

test("teardown prevents a queued upload from starting later", async () => {
  const upload = await pendingUpload();
  const pending = upload.start();
  assert.equal(upload.requests.length, 0);
  upload.socket.connected = false;
  upload.finish();
  assert.equal(await pending, false);
  assert.equal(upload.requests.length, 0);
  assert.equal(upload.refs.__upload_controllers_test, undefined);
});

test("duplicate queued uploads reserve their controller before readiness", async () => {
  const upload = await pendingUpload();
  const pending = upload.start();
  assert.equal(await upload.start(), false);
  assert.equal(upload.requests.length, 0);
  upload.refs.__upload_controllers_test.abort();
  upload.finish();
  await pending;
});

test("a ready upload starts once and cleans up its controller", async () => {
  const upload = await pendingUpload();
  const pending = upload.start();
  assert.equal(upload.requests.length, 0);
  upload.finish();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(upload.requests.length, 1);
  const request = upload.requests[0];
  assert.equal(request.withCredentials, true);
  request.status = 200;
  request.responseText = "";
  request.onload();
  assert.equal((await pending).status, 200);
  assert.equal(upload.refs.__upload_controllers_test, undefined);
});

const SESSION_REASON = "The session does not authorize this client token.";
const SESSION_EXPIRED =
  "Your session has expired. Reload the page and try again.";
const CROSS_SITE_HTTP =
  "Plain HTTP can prevent this app from keeping a session in a cross-site frame. Open it directly or serve it over HTTPS.";

for (const [name, devMode, status, reason, description, page] of [
  [
    "production tells the user that the session expired on a direct visit",
    false,
    403,
    SESSION_REASON,
    SESSION_EXPIRED,
  ],
  [
    "production tells the user that the session expired in an HTTPS frame",
    false,
    403,
    SESSION_REASON,
    SESSION_EXPIRED,
    {
      protocol: "https:",
      framed: true,
      ancestorOrigins: ["https://host.other.test"],
    },
  ],
  [
    "production suggests opening directly or using HTTPS in a cross-site HTTP frame",
    false,
    403,
    SESSION_REASON,
    CROSS_SITE_HTTP,
    {
      hostname: "192.0.2.10",
      framed: true,
      ancestorOrigins: ["http://192.0.2.11:3000"],
    },
  ],
  [
    "production checks ancestors beyond the immediate parent",
    false,
    403,
    SESSION_REASON,
    CROSS_SITE_HTTP,
    {
      framed: true,
      ancestorOrigins: {
        0: "http://docs.example.test",
        1: "http://host.other.test",
        length: 2,
      },
    },
  ],
  [
    "production suggests opening directly or using HTTPS when a same-site frame uploads to a cross-site backend",
    false,
    403,
    SESSION_REASON,
    CROSS_SITE_HTTP,
    {
      framed: true,
      ancestorOrigins: ["http://docs.example.test"],
      backend: "http://api.other.test",
    },
  ],
  [
    "production keeps the reload message for a same-site frame",
    false,
    403,
    SESSION_REASON,
    SESSION_EXPIRED,
    {
      framed: true,
      ancestorOrigins: [
        "http://app.example.test",
        "http://docs.example.test:3000",
      ],
    },
  ],
  [
    "production keeps the reload message when ancestor origins are unavailable",
    false,
    403,
    SESSION_REASON,
    SESSION_EXPIRED,
    { framed: true },
  ],
  [
    "production keeps the reload message for an opaque ancestor",
    false,
    403,
    SESSION_REASON,
    SESSION_EXPIRED,
    { framed: true, ancestorOrigins: ["null"] },
  ],
  [
    "production gives no server detail for another rejection",
    false,
    413,
    "Request body too large",
    "The server rejected the upload.",
    { framed: true, ancestorOrigins: ["http://host.other.test"] },
  ],
  [
    "development shows the status and the server's reason",
    true,
    403,
    SESSION_REASON,
    `The server rejected the upload (403): ${SESSION_REASON}`,
    { framed: true, ancestorOrigins: ["http://host.other.test"] },
  ],
]) {
  test(`a rejected upload shows an error: ${name}`, async (t) => {
    t.mock.method(console, "log", () => {});
    const upload = await pendingUpload(page);
    const shown = [];
    upload.refs.__toast = { error: (...args) => shown.push(args) };
    const pending = upload.start(devMode);
    upload.finish();
    await new Promise((resolve) => setImmediate(resolve));
    const request = upload.requests[0];
    request.status = status;
    request.responseText = reason;
    request.onload();
    assert.equal(await pending, false);
    // The options object comes from the module's own realm, so compare by value.
    assert.deepEqual(JSON.parse(JSON.stringify(shown)), [
      [
        "Upload failed.",
        { description, position: "top-center", id: "upload_error" },
      ],
    ]);
  });
}

test("a cancelled upload shows no error", async (t) => {
  t.mock.method(console, "log", () => {});
  const upload = await pendingUpload();
  const shown = [];
  upload.refs.__toast = { error: (...args) => shown.push(args) };
  const pending = upload.start();
  upload.finish();
  await new Promise((resolve) => setImmediate(resolve));
  upload.requests[0].abort();
  assert.equal(await pending, false);
  assert.deepEqual(shown, []);
});
