"""#8166 adversarial scenarios on ONE healthy backend (single-port prod on :3466, restarted by this driver via single.sh).

usage: python d_8166.py <ver:new|ctrl> <label>     (run with QA_TTL=60 QA_REFRESH=15 in the environment; they pass to the server)
Tabs: ctxA has A1 and A2 (they share the cookie), ctxB has B1. Scenarios, in order (state carries over):
  S1 restart with the same key          S2 restart with a NEW key (KEYB only)        S3 backend down 10 s (clicks queued), up with the same key
  S4 B1 paused in the debugger (a suspended/hidden tab) across a restart with another new key (KEYA only), then resumed
  S5 ctxA cookies deleted mid-session: A1 clicks + upload without reload, then reload
  S6 legit adoption: ctxA cookies deleted, a fresh tab A3 opens (new cookie session); A1/A2 renew within QA_REFRESH and must adopt it
For every scenario: per-tab session POST statuses, socket opens, token changes, counts after a click, after a reload, upload status, console.
Prints one JSON line per scenario and a final summary.
"""
import collections
import json
import os
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

from qa import token_of, wait_text

VER, LBL = sys.argv[1], sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
URL = "http://localhost:3466/"
KEYA = "qa-" + "a" * 64
KEYB = "qa-" + "b" * 64
UPF = os.path.join(HERE, "..", "out", "up.txt")
T0 = time.time()


def now():
    return round(time.time() - T0, 1)


def srv(*args):
    r = subprocess.run([os.path.join(HERE, "single.sh"), *args], capture_output=True, text=True)
    return (r.stdout + r.stderr).strip().splitlines()[-1:] if (r.stdout + r.stderr).strip() else []


class Tab:
    def __init__(self, ctx, name):
        self.name = name
        self.pg = ctx.new_page()
        self.posts, self.ws, self.console, self.uploads = [], 0, [], []
        self.pg.on("response", self._resp)
        self.pg.on("websocket", self._ws)
        self.pg.on("console", lambda m: self.console.append(f"[{m.type}] {m.text}"[:220]))
        self.pg.on("pageerror", lambda e: self.console.append(f"[pageerror] {e}"[:220]))

    def _resp(self, r):
        if "/_reflex/session" in r.url:
            self.posts.append(r.status)
        elif "/_upload" in r.url:
            self.uploads.append(r.status)

    def _ws(self, w):
        if "/_event" in w.url:
            self.ws += 1

    def mark(self):
        return (len(self.posts), self.ws, len(self.console), len(self.uploads))

    def since(self, m):
        return {"posts": dict(collections.Counter(self.posts[m[0]:])), "ws": self.ws - m[1],
                "console": [c for c in self.console[m[2]:] if "Hey developer" not in c]}

    def count(self):
        try:
            return int(self.pg.inner_text("#count", timeout=2000).strip())
        except Exception:  # noqa: BLE001
            return None

    def click(self, n=1):
        for _ in range(n):
            self.pg.click("#inc", timeout=5000)
            time.sleep(0.15)

    def reload(self, want="same"):
        """Reload; wait (<=8 s) for the pre-reload count, else settle 3 s (the prerendered 0 shows before hydration)."""
        if want == "same":
            want = self.count()
        self.pg.reload()
        got = wait_text(self.pg, "#count", str(want), 8)
        if got != str(want):
            time.sleep(3)
            got = self.pg.inner_text("#count").strip()
        return {"before": want, "after": int(got) if got and got.isdigit() else got, "kept": got == str(want)}

    def upload(self):
        n = len(self.uploads)
        self.pg.set_input_files("#up1 input[type=file]", UPF)
        self.pg.click("#send")
        end = time.time() + 6
        while time.time() < end and len(self.uploads) == n:
            time.sleep(0.2)
            self.pg.inner_text("#count")
        return self.uploads[n:] or ["none"]


def wait_connected(tabs, timeout=30):
    """Wait until a click on every tab registers (the socket is back)."""
    out = {}
    for t in tabs:
        c0 = t.count()
        end = time.time() + timeout
        ok = False
        while time.time() < end:
            try:
                t.click()
            except Exception:  # noqa: BLE001
                time.sleep(1)
                continue
            got = wait_text(t.pg, "#count", None, 1)
            time.sleep(1)
            c1 = t.count()
            if c1 is not None and c0 is not None and c1 > c0:
                ok = True
                break
            if c1 is not None and c0 is not None and c1 < c0:  # reset, then the click registered
                ok = True
                break
            c0 = c1 if c1 is not None else c0
        out[t.name] = {"click_registered": ok, "count_now": t.count()}
    return out


def snapshot(tabs):
    return {t.name: {"count": t.count(), "token": (token_of(t.pg) or "")[:8]} for t in tabs}


report = {"ver": VER, "label": LBL, "scenarios": []}


def scen(name, tabs, fn):
    marks = {t.name: t.mark() for t in tabs}
    before = snapshot(tabs)
    res = fn()
    after = snapshot(tabs)
    entry = {"t": now(), "scenario": name, "before": before, "result": res, "after": after,
             "traffic": {t.name: t.since(marks[t.name]) for t in tabs},
             "token_changed": {t.name: before[t.name]["token"] != after[t.name]["token"] for t in tabs}}
    report["scenarios"].append(entry)
    print(json.dumps(entry), flush=True)


with sync_playwright() as p:
    print("start", srv("start", VER, f"{LBL}-k0", KEYA), flush=True)
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctxA, ctxB = b.new_context(), b.new_context()
    A1 = Tab(ctxA, "A1")
    A1.pg.goto(URL); wait_text(A1.pg, "#count", "0", 20); time.sleep(1.5)
    A2 = Tab(ctxA, "A2")
    A2.pg.goto(URL); wait_text(A2.pg, "#count", "0", 20)
    B1 = Tab(ctxB, "B1")
    B1.pg.goto(URL); wait_text(B1.pg, "#count", "0", 20); time.sleep(1)
    A1.click(3); A2.click(5); B1.click(7); time.sleep(1)
    tabs = [A1, A2, B1]
    print("setup", snapshot(tabs), "cookieA", [c["name"] for c in ctxA.cookies()], flush=True)

    def s1():
        r = {"restart": srv("stop") + srv("start", VER, f"{LBL}-k1", KEYA)}
        r["reconnect"] = wait_connected(tabs)
        time.sleep(10)
        r["reload"] = {t.name: t.reload() for t in tabs}
        r["upload"] = {t.name: t.upload() for t in tabs}
        return r
    scen("S1 restart same key", tabs, s1)

    def s2():
        r = {"restart": srv("stop") + srv("start", VER, f"{LBL}-k2", KEYB)}
        r["reconnect"] = wait_connected(tabs)
        time.sleep(12)
        r["counts_12s_after"] = {t.name: t.count() for t in tabs}
        r["upload_before_reload"] = {t.name: t.upload() for t in tabs}
        r["reload1"] = {t.name: t.reload() for t in tabs}
        r["click_after_reload"] = {}
        for t in tabs:
            c = t.count(); t.click(); time.sleep(0.8); r["click_after_reload"][t.name] = (c, t.count())
        r["reload2"] = {t.name: t.reload() for t in tabs}
        r["upload_after_reloads"] = {t.name: t.upload() for t in tabs}
        r["cookiesA"] = sorted(c["name"] for c in ctxA.cookies())
        return r
    scen("S2 restart NEW key", tabs, s2)

    def s3():
        r = {"stop": srv("stop")}
        time.sleep(3)
        c = {t.name: t.count() for t in tabs}
        try:
            A1.click(2); B1.click(1)
        except Exception as e:  # noqa: BLE001
            r["click_err"] = str(e)[:100]
        time.sleep(8)
        r["start"] = srv("start", VER, f"{LBL}-k3", KEYB)
        time.sleep(8)
        r["counts_before_outage"] = c
        r["counts_after_up"] = {t.name: t.count() for t in tabs}
        r["reload"] = {t.name: t.reload() for t in tabs}
        return r
    scen("S3 down 10s then up, same key, clicks queued", tabs, s3)

    def s4():
        cdp = ctxB.new_cdp_session(B1.pg)
        cdp.send("Debugger.enable")
        cdp.send("Debugger.pause")
        r = {"restart": srv("stop") + srv("start", VER, f"{LBL}-k4", KEYA)}
        time.sleep(5)
        cdp.send("Debugger.resume")
        cdp.detach()
        time.sleep(5)
        r["reconnect"] = wait_connected(tabs)
        time.sleep(5)
        r["reload"] = {t.name: t.reload() for t in tabs}
        r["click_after_reload"] = {}
        for t in tabs:
            c = t.count(); t.click(); time.sleep(0.8); r["click_after_reload"][t.name] = (c, t.count())
        r["reload2"] = {t.name: t.reload() for t in tabs}
        r["upload"] = {t.name: t.upload() for t in tabs}
        return r
    scen("S4 paused tab across a key change", tabs, s4)

    def s5():
        ctxA.clear_cookies()
        r = {}
        c = A1.count(); A1.click(); time.sleep(0.8); r["A1_click_no_reload"] = (c, A1.count())
        r["A1_upload_no_reload"] = A1.upload()
        r["A1_reload"] = A1.reload()
        c = A1.count(); A1.click(); time.sleep(0.8); r["A1_click_after_reload"] = (c, A1.count())
        r["A1_reload2"] = A1.reload()
        r["A1_upload_after_reload"] = A1.upload()
        r["A2_reload"] = A2.reload()
        r["A2_upload"] = A2.upload()
        r["cookiesA"] = sorted(c["name"] for c in ctxA.cookies())
        return r
    scen("S5 cookie deleted mid-session", tabs, s5)

    def s6():
        ctxA.clear_cookies()
        A3 = Tab(ctxA, "A3")
        A3.pg.goto(URL); wait_text(A3.pg, "#count", None, 15); time.sleep(1); A3.click(4); time.sleep(0.5)
        tabs.append(A3)
        m = {t.name: t.mark() for t in (A1, A2)}
        tok = {t.name: token_of(t.pg) for t in (A1, A2)}
        time.sleep(22)  # > QA_REFRESH: A1/A2 renew with A3's cookie
        r = {"A3_count": A3.count(), "adoption": {}}
        for t in (A1, A2):
            r["adoption"][t.name] = {"token_changed": token_of(t.pg) != tok[t.name], "count": t.count(), **t.since(m[t.name])}
        r["click"] = {}
        for t in (A1, A2, A3):
            c = t.count(); t.click(); time.sleep(0.8); r["click"][t.name] = (c, t.count())
        r["upload"] = {t.name: t.upload() for t in (A1, A2, A3)}
        r["reload"] = {t.name: t.reload() for t in (A1, A2, A3)}
        r["cookiesA"] = sorted(c["name"] for c in ctxA.cookies())
        return r
    scen("S6 legit adoption of another tab's cookie session", [A1, A2, B1], s6)

    report["totals"] = {t.name: {"posts": dict(collections.Counter(t.posts)), "ws": t.ws, "uploads": t.uploads,
                                 "console": dict(collections.Counter(c for c in t.console if "Hey developer" not in c))} for t in tabs}
    print("TOTALS", json.dumps(report["totals"], indent=1), flush=True)
    json.dump(report, open(os.path.join(HERE, "..", "out", f"d8166-{LBL}.json"), "w"), indent=1)
    b.close()
    print("stop", srv("stop"), flush=True)
