import { strict as assert } from "node:assert";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const code = readFileSync(new URL("../assets/cookie-consent.js", import.meta.url), "utf8");
const key = "reflex:cookie-consent:v1";

function visit({
  country = "DE", saved, signal = {}, blocked = false, full = false, bus,
  document = { cookie: "" }, storage = {},
  history = { state: {}, replaceState(state) { this.state = state; } },
} = {}) {
  const values = new Map([...Object.entries(storage), [key, saved]]);
  const window = new EventTarget();
  if (bus) {
    window.BroadcastChannel = class {
      constructor(name) { this.name = name; bus.add(this); }
      close() { bus.delete(this); }
      postMessage(data) {
        for (const peer of bus) {
          if (peer !== this && peer.name === this.name) queueMicrotask(() => peer.onmessage({ data }));
        }
      }
    };
  }
  let starts = 0, reloads = 0, lookups = 0;
  vm.runInNewContext(code, {
    window, Event, AbortController, setTimeout, clearTimeout,
    navigator: signal, history,
    document, location: { reload() { reloads++; } },
    localStorage: {
      ...Object.fromEntries(values),
      getItem(name) { if (blocked) throw Error(); return values.get(name); },
      setItem(name, value) {
        if (full) throw Error("Quota exceeded");
        values.set(name, value);
      },
      removeItem(name) { values.delete(name); delete this[name]; },
    },
    fetch: async (url, options) => {
      lookups++;
      assert.equal(url, "/cdn-cgi/trace");
      assert.equal(options.credentials, "omit");
      assert.equal(options.referrerPolicy, "no-referrer");
      if (!country) throw Error();
      return new Response("loc=" + country);
    },
  });
  const consent = window.__reflexCookieConsent;
  consent.whenAccepted(() => starts++);
  return { consent, values, window, counts: () => [starts, reloads, lookups] };
}

const settle = () => new Promise(resolve => setImmediate(resolve));

test("regional defaults never persist a choice", async () => {
  for (const country of ["DE", "GB", "NO", "AX", "GF", "GP", "MF", "MQ", "RE", "YT", "", "XX", "T1", "ZZ", "invalid", "US", "JP"]) {
    const page = visit({ country });
    assert.equal(page.consent.mode, "pending");
    await settle();
    const allowed = ["US", "JP", "", "XX", "T1", "ZZ", "invalid"].includes(country);
    assert.deepEqual(page.counts(), [Number(allowed), 0, 1]);
    assert.equal(page.consent.mode, allowed ? "all" : "prompt");
    assert.equal(page.values.get(key), undefined);
  }
});

test("a failed lookup permits tracking without saving a choice and still allows withdrawal", async () => {
  const page = visit({ country: "" });
  await settle();
  assert.equal(page.consent.mode, "all");
  assert.equal(page.values.get(key), undefined);
  assert.deepEqual(page.counts(), [1, 0, 1]);
  page.consent.choose("essential");
  assert.equal(page.values.get(key), "essential");
  assert.deepEqual(page.counts(), [1, 1, 1]);
});

test("saved choices, storage failure and browser signals precede regional defaults", async () => {
  for (const options of [{ saved: "essential" }, { blocked: true },
    { saved: "all", signal: { globalPrivacyControl: true } },
    { saved: "all", signal: { doNotTrack: "1" } }]) {
    const page = visit({ ...options, country: "US" });
    if (options.signal) page.consent.choose("all");
    await settle();
    assert.deepEqual(page.counts(), [0, 0, 0]);
    assert.equal(page.consent.mode, "essential");
    if (options.signal) assert.equal(page.values.get(key), "essential");
  }
});

test("a choice during lookup wins, acceptance starts once and withdrawal reloads", async () => {
  const page = visit({ country: "US" });
  page.consent.choose("essential");
  await settle();
  assert.deepEqual(page.counts(), [0, 0, 1]);
  page.consent.choose("all");
  page.consent.choose("all");
  await settle();
  assert.deepEqual(page.counts(), [1, 0, 1]);
  page.consent.choose("essential");
  assert.equal(page.values.get(key), "essential");
  assert.deepEqual(page.counts(), [1, 1, 1]);
});

test("another tab can withdraw saved acceptance", async () => {
  const page = visit({ saved: "all" });
  await settle();
  page.values.set(key, "essential");
  page.window.dispatchEvent(Object.assign(new Event("storage"), { key }));
  assert.deepEqual(page.counts(), [1, 1, 0]);
});

test("fallback withdrawal stops another active tab without a saved key", async () => {
  const options = { country: "US", full: true, bus: new Set(), document: { cookie: "" } };
  const first = visit(options);
  const second = visit(options);
  await settle();
  assert.deepEqual(second.counts(), [1, 0, 1]);
  first.consent.choose("essential");
  await settle();
  assert.equal(second.consent.mode, "essential");
  assert.deepEqual(second.counts(), [1, 1, 1]);
  assert.deepEqual(first.counts(), [1, 1, 1]);
});

test("restoring a regional default keeps the page, removing a saved choice unloads trackers", async () => {
  const page = visit({ country: "US" });
  await settle();
  const restore = () => page.window.dispatchEvent(Object.assign(new Event("pageshow"), { persisted: true }));
  restore();
  await settle();
  assert.deepEqual(page.counts(), [1, 0, 1]);
  page.consent.choose("all");
  page.values.delete(key);
  restore();
  assert.deepEqual(page.counts(), [1, 1, 1]);
});

test("focus honors a new privacy signal over saved or regional acceptance", async () => {
  for (const saved of ["all", undefined]) {
    const signal = {};
    const page = visit({ country: "US", signal, saved });
    await settle();
    if (saved) signal.globalPrivacyControl = true;
    else signal.doNotTrack = "1";
    page.window.dispatchEvent(new Event("focus"));
    assert.equal(page.consent.mode, "essential");
    assert.deepEqual(page.counts(), [1, 1, saved ? 0 : 1]);
    if (saved) assert.equal(page.values.get(key), "essential");
  }
});

test("a delayed withdrawal cannot replace a newer saved acceptance", async () => {
  const bus = new Set();
  const page = visit({ country: "US", bus });
  await settle();
  page.consent.choose("all");
  const [channel] = bus;
  channel.onmessage({ data: "essential" });
  assert.equal(page.consent.mode, "all");
  assert.deepEqual(page.counts(), [1, 0, 1]);
});

test("a receiving tab keeps withdrawal through reload with full storage and blocked cookies", async () => {
  const options = {
    country: "US", full: true, bus: new Set(),
    document: { get cookie() { return ""; }, set cookie(_) {} },
  };
  // Only the receiving tab's own history survives its reload.
  const history = { state: { route: "article" }, replaceState(state) { this.state = state; } };
  const sender = visit(options);
  const receiver = visit({ ...options, history });
  await settle();
  assert.deepEqual(receiver.counts(), [1, 0, 1]);
  sender.consent.choose("essential");
  await settle();
  assert.deepEqual(receiver.counts(), [1, 1, 1]);
  assert.equal(history.state.route, "article");
  assert.equal(history.state[key], "essential");
  assert.equal(receiver.values.get(key), undefined);
  receiver.window.dispatchEvent(new Event("pagehide"));

  const reloaded = visit({ ...options, history });
  await settle();
  assert.equal(reloaded.consent.mode, "essential");
  assert.deepEqual(reloaded.counts(), [0, 0, 0]);
});

test("restoring an unanswered prompt never repeats the country lookup", async () => {
  const page = visit({ country: "DE" });
  await settle();
  assert.equal(page.consent.mode, "prompt");
  page.window.dispatchEvent(Object.assign(new Event("pageshow"), { persisted: true }));
  await settle();
  assert.equal(page.consent.mode, "prompt");
  assert.deepEqual(page.counts(), [0, 0, 1]);
});

test("focus dismisses the prompt after a cookie-only rejection in another tab", async () => {
  const document = { cookie: "" };
  const page = visit({ country: "GB", document });
  await settle();
  assert.equal(page.consent.mode, "prompt");
  document.cookie = "reflex_marketing_opt_out=1";
  page.window.dispatchEvent(new Event("focus"));
  assert.equal(page.consent.mode, "essential");
  assert.deepEqual(page.counts(), [0, 0, 1]);
});

test("only a confirmed new acceptance supersedes the history fallback", async () => {
  const history = { state: { route: "docs", [key]: "essential" }, replaceState(state) { this.state = state; } };
  const page = visit({ history });
  const notify = () => page.window.dispatchEvent(Object.assign(new Event("storage"), { key, newValue: "all" }));
  notify();
  await settle();
  assert.equal(page.consent.mode, "essential");
  assert.equal(history.state[key], "essential");
  page.values.set(key, "all");
  notify();
  await settle();
  assert.equal(history.state[key], undefined);
  assert.equal(history.state.route, "docs");
  assert.equal(page.consent.mode, "all");
  assert.deepEqual(page.counts(), [1, 0, 0]);
});

test("withdrawal removes analytics identifiers and preserves unrelated preferences", async () => {
  const cookies = new Set(["_ga", "_gid", "ph_phc_demo_posthog", "theme"]);
  const document = {
    get cookie() { return [...cookies].map(name => name + "=1").join("; "); },
    set cookie(value) {
      if (value.includes("Max-Age=0")) cookies.delete(value.split("=")[0]);
    },
  };
  const storage = { ph_phc_demo_posthog: "id", theme: "dark" };
  const page = visit({ saved: "all", document, storage });
  await settle();
  page.consent.choose("essential");
  assert.deepEqual([...cookies], ["theme"]);
  assert.equal(page.values.has("ph_phc_demo_posthog"), false);
  assert.equal(page.values.get("theme"), "dark");
});
