"""Minimal W3C WebDriver client for safaridriver (stdlib only)."""

import base64
import json
import time
import urllib.request

BASE = "http://127.0.0.1:4444"


class WD:
    def __init__(self, sid=None):
        self.sid = sid or self._req("POST", "/session", {"capabilities": {"alwaysMatch": {"browserName": "safari"}}})["sessionId"]

    def _req(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)["value"]
        except urllib.error.HTTPError as e:
            raise RuntimeError(e.read().decode()[:500]) from None

    def cmd(self, method, path, body=None):
        return self._req(method, f"/session/{self.sid}{path}", body)

    def get(self, url):
        return self.cmd("POST", "/url", {"url": url})

    def js(self, script, *args):
        return self.cmd("POST", "/execute/sync", {"script": script, "args": list(args)})

    def text(self, css):
        return self.js("const e = document.querySelector(arguments[0]); return e ? e.textContent : null;", css)

    def wait_text(self, css, pred, timeout=15):
        end = time.time() + timeout
        val = None
        while time.time() < end:
            val = self.text(css)
            if val is not None and pred(val):
                return val
            time.sleep(0.3)
        return val

    def cookies(self):
        return self.cmd("GET", "/cookie")

    def shot(self, path):
        png = self.cmd("GET", "/screenshot")
        with open(path, "wb") as f:
            f.write(base64.b64decode(png))
        return path

    def new_tab(self):
        return self.cmd("POST", "/window/new", {"type": "tab"})["handle"]

    def switch(self, handle):
        return self.cmd("POST", "/window", {"handle": handle})

    def handle(self):
        return self.cmd("GET", "/window")

    def frame(self, index):
        return self.cmd("POST", "/frame", {"id": index})

    def top(self):
        return self.cmd("POST", "/frame", {"id": None})

    def refresh(self):
        return self.cmd("POST", "/refresh", {})

    def quit(self):
        return self.cmd("DELETE", "")
