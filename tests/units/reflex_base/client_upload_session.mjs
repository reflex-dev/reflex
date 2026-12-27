import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { createContext, SourceTextModule, SyntheticModule } from "node:vm";

const source = fs.readFileSync(
  path.join(path.dirname(process.argv[2]), "helpers/upload.js"),
  "utf8",
);
// Dependency-free, so evaluated for real: the tests read the toast it shows.
const showErrorSource = fs.readFileSync(
  path.join(path.dirname(process.argv[2]), "helpers/show_error.js"),
  "utf8",
);

/** Run the actual upload helper with a held cookie exchange and fake XHR. */
async function pendingUpload({ framed = false, protocol = "http:" } = {}) {
  const requests = [];
  const window = { location: { origin: `${protocol}//app.example.test` } };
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
  // Node before 22.21 and 24.6 lets go of a linked module once linking is done
  // and segfaults evaluating one the GC freed since (nodejs/node#59117), so
  // keep every one alive.
  const linked = [];
  await module.link((specifier) => {
    let dependency;
    if (specifier === "$/utils/helpers/show_error") {
      dependency = new SourceTextModule(showErrorSource, { context });
    } else {
      const exports =
        specifier === "$/env.json"
          ? { default: { UPLOAD: "/upload" } }
          : specifier === "$/utils/context-registry"
            ? { app: {} }
            : { parseJson: JSON.parse };
      dependency = new SyntheticModule(
        Object.keys(exports),
        function () {
          for (const [name, value] of Object.entries(exports))
            this.setExport(name, value);
        },
        { context },
      );
    }
    linked.push(dependency);
    return dependency;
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
      (value) => new URL(value, `${protocol}//app.example.test`),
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
    { protocol: "https:", framed: true },
  ],
  [
    "production gives conditional guidance for an HTTP frame without ancestor information",
    false,
    403,
    SESSION_REASON,
    "Your session may have expired. Reload the page and try again. If this frame cannot keep a session over HTTP, open the app directly or use HTTPS.",
    { framed: true },
  ],
  [
    "production gives no server detail for another rejection",
    false,
    413,
    "Request body too large",
    "The server rejected the upload.",
    { framed: true },
  ],
  [
    "development shows the status and the server's reason",
    true,
    403,
    SESSION_REASON,
    `The server rejected the upload (403): ${SESSION_REASON}`,
    { framed: true },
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
