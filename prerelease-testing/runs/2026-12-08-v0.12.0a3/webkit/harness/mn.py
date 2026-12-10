"""Minimal Marionette client for Firefox (stdlib only)."""

import base64
import json
import socket
import time


class MN:
    def __init__(self, port=2828, timeout=60):
        end = time.time() + timeout
        while True:
            try:
                self.s = socket.create_connection(("127.0.0.1", port), timeout=120)
                break
            except OSError:
                if time.time() > end:
                    raise
                time.sleep(0.5)
        self.buf = b""
        self.hello = self._recv()
        self.mid = 0
        self.caps = self.cmd("WebDriver:NewSession", {"pageLoadStrategy": "normal"})

    def _recv(self):
        while b":" not in self.buf:
            self.buf += self.s.recv(65536)
        n, _, rest = self.buf.partition(b":")
        n = int(n)
        while len(rest) < n:
            rest += self.s.recv(65536)
        self.buf = rest[n:]
        return json.loads(rest[:n])

    def cmd(self, name, params=None):
        self.mid += 1
        data = json.dumps([0, self.mid, name, params or {}]).encode()
        self.s.sendall(str(len(data)).encode() + b":" + data)
        while True:
            msg = self._recv()
            if msg[0] == 1 and msg[1] == self.mid:
                break
        if msg[2]:
            raise RuntimeError(f"{name}: {msg[2].get('error')}: {msg[2].get('message')}")
        r = msg[3]
        return r["value"] if isinstance(r, dict) and set(r) == {"value"} else r

    def get(self, url):
        return self.cmd("WebDriver:Navigate", {"url": url})

    def js(self, script, *args):
        return self.cmd("WebDriver:ExecuteScript", {"script": script, "args": list(args)})

    def text(self, css):
        return self.js("const e = document.querySelector(arguments[0]); return e ? e.textContent : null;", css)

    def cookies(self):
        return self.cmd("WebDriver:GetCookies")

    def shot(self, path):
        png = self.cmd("WebDriver:TakeScreenshot", {"full": False, "hash": False})
        with open(path, "wb") as f:
            f.write(base64.b64decode(png))
        return path

    def frame(self, index):
        return self.cmd("WebDriver:SwitchToFrame", {"id": index})

    def top(self):
        return self.cmd("WebDriver:SwitchToFrame", {"id": None})

    def context(self, ctx):
        return self.cmd("Marionette:SetContext", {"value": ctx})

    def chrome_js(self, script, *args):
        self.context("chrome")
        try:
            return self.js(script, *args)
        finally:
            self.context("content")

    def jar(self, needle="reflex_session"):
        """Every cookie in Firefox's store whose name contains needle, with its partition key."""
        return self.chrome_js(
            "return Services.cookies.cookies.filter(c => c.name.includes(arguments[0])).map(c => ({"
            "name: c.name, host: c.host, secure: c.isSecure, httpOnly: c.isHttpOnly, sameSite: c.sameSite, "
            "partitioned: c.isPartitioned, partitionKey: c.originAttributes.partitionKey}));",
            needle,
        )

    def quit(self):
        try:
            self.cmd("Marionette:Quit", {"flags": ["eForceQuit"]})
        except Exception:
            pass
