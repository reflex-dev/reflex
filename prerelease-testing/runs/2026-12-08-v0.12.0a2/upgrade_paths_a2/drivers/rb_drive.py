"""Rollback / version-switch driver (upgrade_paths_a2): keep 3 tabs open across server version switches.

usage: python rb_drive.py <url> <out.json> <redis_port> <shotdir> <label>::<shell cmd> [<label>::<shell cmd> ...]
Tabs: A1, A2 (context A) and B1 (context B). Setup: A1 inc x3 + add x2 + note; A2 inc x2 + add; B1 inc + long bg task.
Per phase: run the shell cmd (stop / pip / start), observe the still-open tabs without reload (+5 s, +30 s), click inc in
each stale tab, reload all, inc + add + upload in A1, start a new long bg task in B1 (in flight at the next switch).
Redis keys (type, ttl, size) dumped after setup and after every phase.
"""

import json
import os
import subprocess
import sys
import time

from qa import Rec, launch, sync_playwright

URL, OUT, RPORT, SHOTS = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
PHASES = [a.split("::", 1) for a in sys.argv[5:]]
UPFILE = "/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/apps/upgrade_paths_a2/run/up.txt"
os.makedirs(os.path.dirname(UPFILE), exist_ok=True)
open(UPFILE, "w").write("x" * 1234)
os.makedirs(SHOTS, exist_ok=True)
RES = {"phases": []}


def rcli(*a):
    return subprocess.run(["redis-cli", "-p", RPORT, *a], capture_output=True, text=True).stdout.strip()


def redis_dump():
    keys = sorted(k for k in rcli("--scan").splitlines() if k)
    out = []
    for k in keys:
        t = rcli("type", k)
        out.append({"key": k, "type": t, "pttl": rcli("pttl", k), "len": rcli("strlen", k) if t == "string" else rcli("hlen", k) if t == "hash" else ""})
    return out


def txt(pg, sel):
    try:
        return pg.inner_text(sel, timeout=800).strip()
    except Exception as e:  # noqa: BLE001
        return f"<{type(e).__name__}>"


def snap(name, pg):
    try:
        ss = pg.evaluate("() => Object.fromEntries(Object.entries(sessionStorage))")
    except Exception as e:  # noqa: BLE001
        ss = {"err": str(e)}
    try:
        body = pg.inner_text("body", timeout=1000)
    except Exception:  # noqa: BLE001
        body = ""
    banner = [ln for ln in body.splitlines() if "onnect" in ln or "rror" in ln][:3]
    return {"tab": name, **{k: txt(pg, f"#{k}") for k in ("count", "note", "lt", "ltruns", "items", "dlen", "tok", "uploaded")},
            "ss_token": {k: v for k, v in ss.items() if "token" in k}, "banner": banner}


def snap_all(tabs):
    return [snap(n, p) for n, p in tabs.items()]


def wait_sel(pg, sel, timeout=40):
    end = time.time() + timeout
    while time.time() < end:
        t = txt(pg, sel)
        if not t.startswith("<"):
            return t
        time.sleep(0.3)
    return None


with sync_playwright() as p:
    b = launch(p)
    ca, cb = b.new_context(), b.new_context()
    ra, rb = Rec(ca, "A"), Rec(cb, "B")
    tabs = {"A1": ca.new_page(), "A2": ca.new_page(), "B1": cb.new_page()}
    for n, pg in tabs.items():
        pg.goto(URL)
        wait_sel(pg, "#count")
    time.sleep(3)
    A1, A2, B1 = tabs["A1"], tabs["A2"], tabs["B1"]
    for _ in range(3):
        A1.click("#inc"); time.sleep(0.2)
    A1.click("#add"); time.sleep(0.2); A1.click("#add"); time.sleep(0.2)
    A1.fill("#noteinput", "a1-note"); time.sleep(0.5)
    for _ in range(2):
        A2.click("#inc"); time.sleep(0.2)
    A2.click("#add"); time.sleep(0.2)
    B1.click("#inc"); time.sleep(0.2)
    B1.click("#long")
    time.sleep(4)
    RES["setup"] = {"tabs": snap_all(tabs), "redis": redis_dump()}
    print("SETUP", json.dumps(RES["setup"]["tabs"]), flush=True)
    for label, cmd in PHASES:
        ph = {"label": label, "cmd": cmd}
        nA, nB = len(ra.console), len(rb.console)
        rqA, rqB = len(ra.requests), len(rb.requests)
        wsA, wsB = len(ra.ws), len(rb.ws)
        t0 = time.time()
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        ph["cmd_out"] = (r.stdout[-1500:], r.stderr[-800:])
        ph["switch_s"] = round(time.time() - t0, 1)
        print(label, "switch done in", ph["switch_s"], r.stdout[-300:], flush=True)
        time.sleep(5)
        ph["stale_5s"] = snap_all(tabs)
        time.sleep(25)
        ph["stale_30s"] = snap_all(tabs)
        for n, pg in tabs.items():
            pg.screenshot(path=f"{SHOTS}/{label}-stale-{n}.png")
            try:
                pg.click("#inc", timeout=2000)
            except Exception as e:  # noqa: BLE001
                ph.setdefault("click_err", []).append(f"{n}: {e}")
        time.sleep(3)
        ph["stale_after_inc"] = snap_all(tabs)
        ph["redis_before_reload"] = redis_dump()
        for n, pg in tabs.items():
            try:
                pg.reload()
            except Exception as e:  # noqa: BLE001
                ph.setdefault("reload_err", []).append(f"{n}: {e}")
            wait_sel(pg, "#count")
        time.sleep(4)
        ph["after_reload"] = snap_all(tabs)
        A1.click("#inc"); time.sleep(0.3); A1.click("#add"); time.sleep(0.3)
        try:
            A1.set_input_files("#up1 input[type=file]", UPFILE)
            time.sleep(0.3)
            A1.click("#send")
        except Exception as e:  # noqa: BLE001
            ph["upload_err"] = str(e)
        B1.click("#long")
        time.sleep(4)
        ph["after_interact"] = snap_all(tabs)
        for n, pg in tabs.items():
            pg.screenshot(path=f"{SHOTS}/{label}-end-{n}.png")
        ph["redis_end"] = redis_dump()
        ph["console_A"] = ra.console[nA:]
        ph["console_B"] = rb.console[nB:]
        reqs = ra.requests[rqA:] + rb.requests[rqB:]
        ph["bad_requests"] = [f"{x['method']} {x['url']} {x['status']}" for x in reqs if x["status"] >= 400]
        ph["session_posts"] = [x["status"] for x in reqs if "/_reflex/session" in x["url"]]
        ph["ws_opened"] = (len(ra.ws) - wsA) + (len(rb.ws) - wsB)
        ph["failed"] = (ra.failed + rb.failed)[-20:]
        RES["phases"].append(ph)
        print(label, "after_reload", json.dumps(ph["after_reload"]), "\n after_interact", json.dumps(ph["after_interact"]), flush=True)
        with open(OUT, "w") as f:
            json.dump(RES, f, indent=1, default=str)
    b.close()
with open(OUT, "w") as f:
    json.dump(RES, f, indent=1, default=str)
