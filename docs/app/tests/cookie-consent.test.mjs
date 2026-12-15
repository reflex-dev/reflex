import { strict as assert } from "node:assert";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const code = readFileSync(new URL("../assets/cookie-consent.js", import.meta.url), "utf8");
const key = "reflex:cookie-consent:v1";

function visit({ country = "DE", saved, signal = {}, blocked = false } = {}) {
  const values = new Map([[key, saved]]);
  const window = new EventTarget();
  let starts = 0, reloads = 0, lookups = 0;
  vm.runInNewContext(code, {
    window, Event, AbortController, setTimeout, clearTimeout,
    navigator: signal, history: { state: {} },
    document: { cookie: "" }, location: { reload() { reloads++; } },
    localStorage: {
      getItem(name) { if (blocked) throw Error(); return values.get(name); },
      setItem(name, value) { values.set(name, value); },
      removeItem(name) { values.delete(name); },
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
  for (const country of ["DE", "GB", "NO", "", "XX", "invalid", "US", "JP"]) {
    const page = visit({ country });
    assert.equal(page.consent.mode, "pending");
    await settle();
    const allowed = ["US", "JP"].includes(country);
    assert.deepEqual(page.counts(), [Number(allowed), 0, 1]);
    assert.equal(page.consent.mode, allowed ? "all" : "prompt");
    assert.equal(page.values.get(key), undefined);
  }
});

test("saved choices, storage failure and browser signals precede regional defaults", async () => {
  for (const options of [{ saved: "essential" }, { blocked: true },
    { saved: "all", signal: { globalPrivacyControl: true } },
    { saved: "all", signal: { doNotTrack: "1" } }]) {
    const page = visit({ ...options, country: "US" });
    if (options.signal) page.consent.choose("all");
    await settle();
    assert.deepEqual(page.counts(), [0, 0, 0]);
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
