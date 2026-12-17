"""Shared Playwright helpers: every page records console, page errors, failed requests and websocket frames."""
import json, os, re, sys, time
from playwright.sync_api import sync_playwright

FP = int(os.environ.get("FP", "3140"))
BASE = os.environ.get("BASE", f"http://localhost:{FP}")
BENIGN = re.compile(r"Hey developer|\[vite\]|React DevTools|favicon")


class Rec:
    def __init__(self):
        self.console, self.errors, self.bad, self.ws = [], [], [], []

    def attach(self, page, tag=""):
        page.on("console", lambda m: self.console.append((tag, m.type, m.text[:600])))
        page.on("pageerror", lambda e: self.errors.append((tag, str(e)[:600])))
        page.on("requestfailed", lambda r: self.bad.append((tag, "FAILED", r.url[:200], r.failure)))
        page.on("response", lambda r: r.status >= 400 and self.bad.append((tag, r.status, r.url[:200])))

        def on_ws(ws):
            self.ws.append((tag, "open", ws.url[:120]))
            ws.on("framesent", lambda p: self.ws.append((tag, "sent", len(p) if isinstance(p, (str, bytes)) else -1, (p[:1600] if isinstance(p, str) else "<bin>"))))
            ws.on("framereceived", lambda p: self.ws.append((tag, "recv", len(p) if isinstance(p, (str, bytes)) else -1, (p[:1600] if isinstance(p, str) else "<bin>"))))
            ws.on("close", lambda *_: self.ws.append((tag, "close", ws.url[:120])))

        page.on("websocket", on_ws)

    def noise_free(self):
        return [c for c in self.console if c[1] in ("error", "warning") and not BENIGN.search(c[2])]

    def summary(self):
        return {"console_err_warn": self.noise_free(), "pageerrors": self.errors, "bad_requests": [b for b in self.bad if "favicon" not in b[2]]}


def wait_hydrated(page, timeout=30000):
    page.wait_for_function("() => document.querySelector('h1,h2') !== null", timeout=timeout)
    page.wait_for_timeout(1200)


def txt(page, sel):
    return page.locator(sel).inner_text()


def wait_txt(page, sel, pred, timeout=8.0, poll=0.05):
    """Poll an element's text until pred(text); return (text, seconds) or (last, None) on timeout."""
    t0 = time.monotonic()
    last = None
    while time.monotonic() - t0 < timeout:
        try:
            last = page.locator(sel).inner_text(timeout=1000)
        except Exception as e:
            last = f"<{type(e).__name__}>"
        if pred(last):
            return last, round(time.monotonic() - t0, 2)
        page.wait_for_timeout(int(poll * 1000))
    return last, None


def out(name, obj):
    d = os.environ.get("DRV_OUT", "out")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), "w") as f:
        json.dump(obj, f, indent=1, default=str)


def launch(p, **kw):
    return p.chromium.launch(**kw)
