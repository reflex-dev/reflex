"""Shared Playwright helpers for runtime_gaps_a2 (run with $SB2/envs/driver/bin/python)."""

import json
import os
import subprocess
import time

os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1")
os.environ.setdefault("no_proxy", "localhost,127.0.0.1")

from playwright.sync_api import sync_playwright  # noqa: E402

CHROMIUM = "/opt/pw-browsers/chromium"

INIT = r"""
window.__unhandled = [];
window.addEventListener('unhandledrejection', (e) => {
  window.__unhandled.push(String(e.reason && (e.reason.stack || e.reason.message) || e.reason));
});
window.__runs = {};
window.__fire = (name, payload, key) => {
  const r = {state: 'pending', vals: [], t0: Date.now(), t1: null, err: null, last: undefined, isStream: false};
  window.__runs[key] = r;
  let s;
  try { s = window.__addEvents([window.__RE(name, payload || {})]); } catch (e) { r.state = 'throw'; r.err = String(e); return; }
  r.isStream = !!s && typeof s[Symbol.asyncIterator] === 'function';
  if (!r.isStream) { Promise.resolve(s).then((v) => { r.state = 'resolved-promise'; r.last = v; r.t1 = Date.now(); }); return; }
  (async () => {
    try { for await (const v of s) r.vals.push(v); r.last = await s; r.state = 'resolved'; }
    catch (e) { r.state = 'rejected'; r.err = String(e && e.message || e); }
    r.t1 = Date.now(); r.cancelled = s.cancelled;
  })();
};
"""

CONNECTED = "window.__exposed === true && window.__sock && (window.__sock.current || window.__sock).connected"

NOISE = ("Hey developer", "[vite]", "DevTools", "React.Fragment", "Download the React")


class Browser:
    def __init__(self, base):
        self.base = base
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(executable_path=CHROMIUM, headless=True)
        self.console = []
        self.failed = []

    def page(self, path, label, ctx=None):
        ctx = ctx or self.browser.new_context()
        ctx.add_init_script(INIT)
        p = ctx.new_page()
        p.on("console", lambda m: self.console.append(f"{label} [{m.type}] {m.text}"[:700]))
        p.on("pageerror", lambda e: self.console.append(f"{label} [pageerror] {e}"[:700]))
        p.on("requestfailed", lambda r: self.failed.append(f"{label} FAILED {r.method} {r.url} {r.failure}"))
        p.on("response", lambda r: r.status >= 400 and self.failed.append(f"{label} HTTP {r.status} {r.url}"))
        p.goto(self.base + path)
        p.wait_for_function(CONNECTED, timeout=90000)
        p.__ctx = ctx
        return p

    def close(self):
        try:
            self.browser.close()
        finally:
            self.pw.stop()

    def clean_console(self):
        return [c for c in self.console if not any(n in c for n in NOISE)]


def fire(p, state_var, handler, payload, key):
    p.evaluate("([sv, h, pl, k]) => window.__fire(window[sv] + '.' + h, pl, k)", [state_var, handler, payload, key])


def run(p, key):
    return p.evaluate("(k) => { const r = window.__runs[k]; if (!r) return null; const o = {...r}; o.ms = r.t1 ? r.t1 - r.t0 : null; return JSON.parse(JSON.stringify(o, (kk, v) => v === undefined ? '<undefined>' : v)); }", key)


def wait_runs(p, keys, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if all((run(p, k) or {}).get("state") not in (None, "pending") for k in keys):
            break
        time.sleep(0.2)
    return {k: run(p, k) for k in keys}


def redis_locks(port):
    keys = subprocess.run(["redis-cli", "-p", str(port), "--scan", "--pattern", "*lock*"], capture_output=True, text=True).stdout.split()
    out = {}
    for k in keys:
        ttl = subprocess.run(["redis-cli", "-p", str(port), "pttl", k], capture_output=True, text=True).stdout.strip()
        out[k[-60:]] = ttl
    return out


def dump(obj):
    print(json.dumps(obj, indent=1, default=str))
