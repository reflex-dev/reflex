"""Verifier probe for FINDING-020 (independent of the explorer's qa.Rec): counts per tab through a CDP Network listener.

usage: python v_probe.py <url> <scenario> [--reloads K] [--idle N] [--ignore-cert] [--clicks C]
scenarios:
  gate     fresh context, one tab: inc once, K reloads, idle window N s (stats at 8 s and at N s), C quick clicks, reload, console.
  twotabs  one context, two tabs (shared cookie): tab1 inc, K reloads of tab1, tab2 opens; 8 s and 60 s windows per tab;
           3 clicks on each tab; reload each.
  idle     like gate but the idle window is N s (default 130) and then the tab clicks C times.
  storm    inc once, then 5 reloads within ~5 s (reload every 1 s, not waiting for hydration), idle N s, C clicks, reload.
Per tab: POST /_reflex/session count + statuses, websocket creations + handshake statuses, distinct client tokens seen in
socket.io connect frames (auth payload) and in sessionStorage samples, uploads. Prints one JSON object.
"""

import collections
import json
import re
import sys
import time

from playwright.sync_api import sync_playwright

URL = sys.argv[1]
SCEN = sys.argv[2]


def opt(name, default):
    return type(default)(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


K = opt("--reloads", 0)
IGN = "--ignore-cert" in sys.argv
CLICKS = opt("--clicks", 5)
TOKRE = re.compile(r'"token"\s*:\s*"([^"]+)"')


class Tab:
    """One page with its own CDP Network listener."""

    def __init__(self, ctx, name):
        self.name = name
        self.page = ctx.new_page()
        self.console = []
        self.page.on("console", lambda m: self.console.append((round(time.time() - T0, 2), f"[{m.type}] {m.text}")))
        self.page.on("pageerror", lambda e: self.console.append((round(time.time() - T0, 2), f"[pageerror] {e}")))
        self.cdp = ctx.new_cdp_session(self.page)
        self.ev = []  # (t, kind, detail)
        self.req = {}
        self.idx = {}
        self.ws_status = {}
        self.conn_tokens = []
        self.cdp.on("Network.requestWillBeSent", self._req)
        self.cdp.on("Network.responseReceived", self._resp)
        self.cdp.on("Network.webSocketCreated", self._wsc)
        self.cdp.on("Network.webSocketHandshakeResponseReceived", self._wsh)
        self.cdp.on("Network.webSocketFrameSent", self._wsf)
        self.cdp.send("Network.enable")
        self.ss_tokens = []

    def _req(self, e):
        r = e["request"]
        if "/_reflex/session" in r["url"] and r["method"] == "POST":
            self.req[e["requestId"]] = "session"
            self.idx[e["requestId"]] = len(self.ev)
            self.ev.append([time.time() - T0, "session", None, e["requestId"]])
        elif "/_upload" in r["url"]:
            self.req[e["requestId"]] = "upload"
            self.idx[e["requestId"]] = len(self.ev)
            self.ev.append([time.time() - T0, "upload", None, e["requestId"]])

    def _resp(self, e):
        i = self.idx.get(e["requestId"])
        if i is not None:
            self.ev[i][2] = e["response"]["status"]

    def _wsc(self, e):
        self.idx[e["requestId"]] = len(self.ev)
        self.ev.append([time.time() - T0, "ws", None, e["requestId"]])

    def _wsh(self, e):
        i = self.idx.get(e["requestId"])
        if i is not None:
            self.ev[i][2] = e["response"]["status"]

    def _wsf(self, e):
        d = e["response"].get("payloadData", "")
        if d.startswith("40"):
            m = TOKRE.search(d)
            self.conn_tokens.append((time.time() - T0, m.group(1) if m else None))

    def mark(self):
        return (len(self.ev), len(self.conn_tokens), len(self.ss_tokens))

    def stats(self, since=(0, 0, 0)):
        ev = self.ev[since[0]:]
        s = [x[2] for x in ev if x[1] == "session"]
        w = [x[2] for x in ev if x[1] == "ws"]
        u = [x[2] for x in ev if x[1] == "upload"]
        ct = [t for _, t in self.conn_tokens[since[1]:]]
        st = self.ss_tokens[since[2]:]
        return {"session_posts": len(s), "session_status": dict(collections.Counter(map(str, s))),
                "ws_opens": len(w), "ws_status": dict(collections.Counter(map(str, w))),
                "connect_tokens": len(set(ct)), "ss_tokens": len(set(st)), "uploads": u}

    def token(self):
        try:
            ss = self.page.evaluate("() => Object.fromEntries(Object.entries(sessionStorage))")
        except Exception:  # noqa: BLE001
            return None
        for k, v in ss.items():
            if k.endswith(":token"):
                return v
        return None

    def sample(self):
        t = self.token()
        self.ss_tokens.append(t)
        return t

    def count(self):
        try:
            return self.page.inner_text("#count", timeout=2000).strip()
        except Exception:  # noqa: BLE001
            return None

    def wait_count(self, want=None, timeout=10.0):
        end = time.time() + timeout
        last = None
        while time.time() < end:
            last = self.count()
            if last not in (None, "") and (want is None or last == str(want)):
                return last
            self.page.wait_for_timeout(200)
        return last

    def clicks(self, n, gap_ms=300):
        c0 = num(self.wait_count())
        for _ in range(n):
            self.page.click("#inc")
            self.page.wait_for_timeout(gap_ms)
        exp = (c0 or 0) + n
        shown = self.wait_count(exp, 6)
        return {"before": c0, "expected": exp, "shown": shown, "lost": exp - (num(shown) or 0)}

    def reload_check(self):
        exp = self.count()
        tok = self.token()
        self.page.reload()
        got = self.wait_count(exp, 10)
        return {"expected": exp, "got": got, "token_same": self.token() == tok}

    def console_summary(self):
        return dict(collections.Counter(m[:240] for _, m in self.console if "Hey developer" not in m))


def num(s):
    try:
        return int(s)
    except Exception:  # noqa: BLE001
        return None


def window(tabs, seconds, marks_at=(8,)):
    """Idle for `seconds`, sampling tokens each second; return per-tab stats at each mark and at the end."""
    m0 = {t.name: t.mark() for t in tabs}
    res = {}
    for i in range(1, seconds + 1):
        tabs[0].page.wait_for_timeout(1000)
        for t in tabs:
            t.sample()
        if i in marks_at and i != seconds:
            res[f"{i}s"] = {t.name: t.stats(m0[t.name]) for t in tabs}
    res[f"{seconds}s"] = {t.name: t.stats(m0[t.name]) for t in tabs}
    res["count_end"] = {t.name: t.count() for t in tabs}
    return res


T0 = time.time()
out = {"url": URL, "scenario": SCEN, "reloads": K}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--ignore-certificate-errors"] if IGN else [])
    ctx = b.new_context(ignore_https_errors=IGN)
    a = Tab(ctx, "tab1")
    a.page.goto(URL)
    out["first_count"] = a.wait_count(None, 15)
    a.page.wait_for_timeout(1500)
    a.page.click("#inc")
    out["after_first_inc"] = a.wait_count("1", 5)
    if SCEN == "storm":
        for _ in range(5):
            a.page.reload(wait_until="commit")
            a.page.wait_for_timeout(1000)
        a.wait_count(None, 10)
    else:
        for _ in range(K):
            a.page.reload()
            a.wait_count(None, 10)
            a.page.wait_for_timeout(300)
    out["count_before_window"] = a.count()
    tabs = [a]
    if SCEN == "twotabs":
        bt = Tab(ctx, "tab2")
        bt.page.goto(URL)
        out["tab2_first_count"] = bt.wait_count(None, 15)
        tabs.append(bt)
    idle = opt("--idle", 130 if SCEN == "idle" else 8)
    marks = (8, 60) if idle > 8 else (8,)
    out["window"] = window(tabs, idle, marks)
    out["clicks"] = {t.name: t.clicks(CLICKS if SCEN != "twotabs" else 3) for t in tabs}
    if SCEN == "twotabs":
        m = {t.name: t.mark() for t in tabs}
        tabs[0].page.wait_for_timeout(4000)
        out["after_clicks_4s"] = {t.name: t.stats(m[t.name]) for t in tabs}
        out["counts_after"] = {t.name: t.count() for t in tabs}
        out["tokens_differ"] = tabs[0].token() != tabs[1].token()
    out["reload"] = {t.name: t.reload_check() for t in tabs}
    out["totals"] = {t.name: t.stats() for t in tabs}
    out["console"] = {t.name: t.console_summary() for t in tabs}
    out["seconds"] = round(time.time() - T0, 1)
    print(json.dumps(out, indent=1))
    b.close()
