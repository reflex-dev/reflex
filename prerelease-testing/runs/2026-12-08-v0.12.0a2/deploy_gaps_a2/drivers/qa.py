"""Shared Playwright helpers for the sessions cluster (driver venv)."""

import json
import os
import re
import time

os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1")
os.environ.setdefault("no_proxy", "localhost,127.0.0.1")

from playwright.sync_api import sync_playwright  # noqa: E402

CHROME = "/opt/pw-browsers/chromium"


class Rec:
    """Record console, network and websocket traffic of one browser context."""

    def __init__(self, ctx, tag):
        self.tag = tag
        self.console = []
        self.requests = []
        self.failed = []
        self.ws = []
        ctx.on("page", self._page)
        for p in ctx.pages:
            self._page(p)

    def _page(self, page):
        page.on("console", lambda m: self.console.append(f"[{m.type}] {m.text}"))
        page.on("pageerror", lambda e: self.console.append(f"[pageerror] {e}"))
        page.on("requestfailed", lambda r: self.failed.append(f"{r.method} {r.url} {r.failure}"))
        page.on("response", self._resp)
        page.on("websocket", self._ws)

    def _resp(self, resp):
        req = resp.request
        entry = {"method": req.method, "url": req.url, "status": resp.status}
        if "/_reflex/session" in req.url:
            try:
                entry["req_headers"] = req.all_headers()
                entry["req_body"] = req.post_data
                entry["resp_headers"] = resp.all_headers()
                entry["resp_body"] = resp.text()
            except Exception as e:  # noqa: BLE001
                entry["err"] = str(e)
        self.requests.append(entry)

    def _ws(self, ws):
        rec = {"url": ws.url, "sent": [], "recv": []}
        ws.on("framesent", lambda f: rec["sent"].append(f if isinstance(f, str) else repr(f)))
        ws.on("framereceived", lambda f: rec["recv"].append(f if isinstance(f, str) else repr(f)))
        self.ws.append(rec)


def storage(page):
    """Return local/session storage of the page and the context's cookies."""
    st = page.evaluate(
        "() => ({ls: Object.fromEntries(Object.entries(localStorage)), ss: Object.fromEntries(Object.entries(sessionStorage)), doc_cookie: document.cookie})"
    )
    st["cookies"] = page.context.cookies()
    return st


def token_of(page):
    """Return the client token from sessionStorage (key ending in ':token' or legacy 'token')."""
    ss = page.evaluate("() => Object.fromEntries(Object.entries(sessionStorage))")
    for k, v in ss.items():
        if k.endswith(":token") or k == "token":
            return v
    return None


def wait_text(page, sel, want=None, timeout=30):
    """Wait until selector has text (optionally equal to want); return text."""
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = page.inner_text(sel, timeout=1000).strip()
            if want is None or last == str(want):
                return last
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.2)
    return last


def wait_connected(page, timeout=30):
    """Wait for the hydrated page: pid shows after a whoami-like event is not needed; wait for count."""
    return wait_text(page, "#count", None, timeout)


def click_inc(page, n=1, sel="#inc"):
    for _ in range(n):
        page.click(sel)
        time.sleep(0.15)


def dump(path, obj):
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, default=str)


def scan_token(token, rec, extra_texts=()):
    """Find where the full client token occurs: URLs, ws URLs, ws frames, extra texts."""
    hits = []
    if not token:
        return ["NO TOKEN"]
    for r in rec.requests:
        if token in r["url"]:
            hits.append(f"request url {r['url']}")
    for w in rec.ws:
        if token in w["url"]:
            hits.append(f"ws url {w['url']}")
        for f in w["sent"]:
            if token in f:
                hits.append(f"ws sent frame: {f[:200]}")
        for f in w["recv"]:
            if token in f:
                hits.append(f"ws recv frame: {f[:200]}")
    for name, t in extra_texts:
        if token in t:
            hits.append(f"{name}")
    return hits


def launch(p):
    return p.chromium.launch(executable_path=CHROME)
