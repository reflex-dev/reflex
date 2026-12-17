"""Shared Playwright helpers for the hydration-computed cluster."""

import json
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

assert "/envs/driver/" in sys.prefix + "/", sys.prefix

NP = {"NO_PROXY": "localhost,127.0.0.1", "no_proxy": "localhost,127.0.0.1"}
os.environ.update(NP)


class Recorder:
    """Collect console, page errors, failed requests and ws frames for a context."""

    def __init__(self, ctx, frames=False):
        self.console = []
        self.errors = []
        self.failed = []
        self.frames_in = []
        self.frames_out = []
        self.ws_opens = 0
        self._frames = frames
        ctx.on("page", self.attach)
        for p in ctx.pages:
            self.attach(p)

    def attach(self, page):
        tag = f"p{id(page) % 1000}"
        page.on("console", lambda m: self.console.append(f"[{tag}] {m.type}: {m.text}"))
        page.on("pageerror", lambda e: self.errors.append(f"[{tag}] {e}"))
        page.on(
            "requestfailed",
            lambda r: self.failed.append(f"[{tag}] {r.method} {r.url} {r.failure}"),
        )
        page.on(
            "response",
            lambda r: r.status >= 400
            and self.failed.append(f"[{tag}] {r.status} {r.request.method} {r.url}"),
        )

        def on_ws(ws):
            self.ws_opens += 1
            if self._frames:
                ws.on("framereceived", lambda f: self.frames_in.append((time.time(), tag, f)))
                ws.on("framesent", lambda f: self.frames_out.append((time.time(), tag, f)))

        page.on("websocket", on_ws)

    BENIGN = (
        "Hey developer",
        "[vite] connect",
        "Download the React DevTools",
        "favicon.ico",
    )

    def interesting_console(self):
        return [c for c in self.console if not any(b in c for b in self.BENIGN)]


def text(page, sel, timeout=3000):
    try:
        return page.locator(sel).first.inner_text(timeout=timeout)
    except Exception as e:  # noqa: BLE001
        return f"<missing: {type(e).__name__}>"


def wait_hydrated(page, timeout=15000):
    try:
        page.wait_for_function(
            "() => document.querySelector('#hydrated')?.innerText === 'true'",
            timeout=timeout,
        )
        return True
    except Exception:  # noqa: BLE001
        return False


def count_log(logfile, pat):
    with open(logfile, errors="replace") as f:
        return len(re.findall(pat, f.read()))


def launch(p, headless=True):
    return p.chromium.launch(headless=headless)


def dump(obj, path):
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, default=str)
