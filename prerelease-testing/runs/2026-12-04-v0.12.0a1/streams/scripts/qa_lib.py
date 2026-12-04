"""Shared Playwright helpers for the streams cluster (run with $SB/envs/driver/bin/python)."""

import json
import os
import time

os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1")
os.environ.setdefault("no_proxy", "localhost,127.0.0.1")

from playwright.sync_api import sync_playwright  # noqa: E402

CHROMIUM = "/opt/pw-browsers/chromium"

INIT = """
window.__unhandled = [];
window.addEventListener('unhandledrejection', (e) => {
  window.__unhandled.push(String(e.reason && (e.reason.stack || e.reason.message) || e.reason));
});
"""

STREAM_JS = """
async ([full, payload, timeoutMs]) => {
  const t0 = performance.now();
  const s = window.__addEvents([window.__RE(full, payload)]);
  const isStream = !!s && typeof s.then === 'function' && typeof s[Symbol.asyncIterator] === 'function';
  const vals = [];
  const iter = (async () => {
    try {
      for await (const v of s) vals.push(v);
      const last = await s;
      return {ok: true, last};
    } catch (e) {
      return {ok: false, err: String(e && e.message || e)};
    }
  })();
  const timeout = new Promise((r) => setTimeout(() => r({ok: false, err: 'DRIVER_TIMEOUT'}), timeoutMs));
  const res = await Promise.race([iter, timeout]);
  const clip = (v) => { const j = JSON.stringify(v); return j === undefined ? 'undefined' : (j.length > 200 ? j.slice(0, 200) + '...(' + j.length + ' chars)' : j); };
  return {isStream, n: vals.length, vals: vals.map(clip), last: clip(res.last), ok: res.ok, err: res.err, ms: Math.round(performance.now() - t0), cancelled: s && s.cancelled};
}
"""


class Session:
    def __init__(self, url, headless=True, context_kwargs=None, init_extra=""):
        self.url = url
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(executable_path=CHROMIUM, headless=headless)
        self.ctx = self.browser.new_context(**(context_kwargs or {}))
        self.ctx.add_init_script(INIT + init_extra)
        self.console = []
        self.failed = []
        self.page = self.new_page()

    def new_page(self):
        page = self.ctx.new_page()
        page.on("console", lambda m: self.console.append(f"[{m.type}] {m.text}"[:600]))
        page.on("pageerror", lambda e: self.console.append(f"[pageerror] {e}"[:600]))
        page.on("requestfailed", lambda r: self.failed.append(f"FAILED {r.method} {r.url} {r.failure}"))
        page.on("response", lambda r: r.status >= 400 and self.failed.append(f"HTTP {r.status} {r.url}"))
        return page

    def open(self, path="/", page=None):
        page = page or self.page
        page.goto(self.url + path)
        page.wait_for_function("window.__exposed === true && window.__sock && window.__sock.connected", timeout=60000)
        return page

    def stream(self, full_name, payload=None, timeout_ms=15000, page=None):
        page = page or self.page
        return page.evaluate(STREAM_JS, [full_name, payload or {}, timeout_ms])

    def s(self, handler, payload=None, **kw):
        page = kw.get("page") or self.page
        full = page.evaluate("window.__S")
        return self.stream(f"{full}.{handler}", payload, **kw)

    def b(self, handler, payload=None, page=None):
        page = page or self.page
        page.evaluate("([h, p]) => { window.__addEvents([window.__RE(window.__B + '.' + h, p)]); }", [handler, payload or {}])

    def b_result(self, prefix_count, timeout=40, page=None):
        """Wait until B.results has more than prefix_count entries; return the new one."""
        page = page or self.page
        t0 = time.time()
        while time.time() - t0 < timeout:
            n = page.locator(".b_results").count()
            if n > prefix_count:
                return page.locator(".b_results").nth(prefix_count).inner_text()
            time.sleep(0.2)
        return "NO_RESULT_WITHIN_%ss" % timeout

    def b_count(self, page=None):
        return (page or self.page).locator(".b_results").count()

    def unhandled(self, page=None):
        return (page or self.page).evaluate("window.__unhandled")

    def close(self):
        try:
            self.browser.close()
        finally:
            self.pw.stop()


def dump(obj):
    print(json.dumps(obj, indent=1, default=str))
