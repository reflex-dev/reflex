"""Multi-replica session continuity through a round-robin proxy.

usage: python d_replica.py <url> <upload-file> [--renew SECONDS] [--ignore-cert] [--tag NAME]
Steps: open, inc x3 (record which worker pid answered), 6 reloads (count/token kept?), navigation to /other and back,
upload a file (200? #uploaded text), bg task `tick` then an immediate reload (do the 5 ticks still arrive?),
then optionally stay open SECONDS while the session renews, sampling count; then a final reload.
Prints one JSON-ish report; console errors and non-2xx responses included.
"""
import json
import sys
import time

from playwright.sync_api import sync_playwright

from qa import Rec, token_of, wait_text

URL = sys.argv[1]
UPF = sys.argv[2]
RENEW = int(sys.argv[sys.argv.index("--renew") + 1]) if "--renew" in sys.argv else 0
IGN = "--ignore-cert" in sys.argv
TAG = sys.argv[sys.argv.index("--tag") + 1] if "--tag" in sys.argv else "rep"
t0 = time.time()
out = {"url": URL, "steps": []}


def step(name, **kw):
    kw = {"t": round(time.time() - t0, 1), "step": name, **kw}
    out["steps"].append(kw)
    print(json.dumps(kw), flush=True)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--ignore-certificate-errors"] if IGN else [])
    ctx = b.new_context(ignore_https_errors=IGN)
    rec = Rec(ctx, TAG)
    pg = ctx.new_page()
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(1.5)
    tok = token_of(pg)
    pids = []
    for i in range(3):
        pg.click("#inc")
        wait_text(pg, "#count", str(i + 1), 8)
        pids.append(wait_text(pg, "#pid", None, 2))
    step("inc3", count=wait_text(pg, "#count", None, 2), pids=pids,
         cookies=[(c["name"], c["secure"], c.get("sameSite"), c.get("partitionKey")) for c in ctx.cookies()])
    expect = 3
    for i in range(6):
        pg.reload()
        got = wait_text(pg, "#count", str(expect), 10)
        pg.click("#whoami") if pg.query_selector("#whoami") else None
        step(f"reload{i}", count=got, token_same=token_of(pg) == tok)
        if got != str(expect):
            tok = token_of(pg)
            expect = int(got or 0)
    pg.click("#tolink")
    oc = wait_text(pg, "#ocount", str(expect), 8)
    pg.click("#home")
    hc = wait_text(pg, "#count", str(expect), 8)
    step("nav", other=oc, home=hc)
    # upload
    pg.set_input_files("#up1 input[type=file]", UPF)
    pg.click("#send")
    up = wait_text(pg, "#uploaded", None, 10)
    for _ in range(20):
        up = pg.inner_text("#uploaded").strip()
        if up:
            break
        time.sleep(0.5)
    step("upload", uploaded=up, statuses=[(r["method"], r["status"]) for r in rec.requests if "/_upload" in r["url"]])
    # bg task then immediate reload
    pg.click("#tick")
    time.sleep(0.3)
    pg.reload()
    ticks = wait_text(pg, "#ticks", "5", 15)
    step("bg_tick_after_reload", ticks=ticks, count=wait_text(pg, "#count", None, 2))
    pg.click("#tick")
    ticks2 = wait_text(pg, "#ticks", "10", 15)
    step("bg_tick_same_page", ticks=ticks2)
    if RENEW:
        samples = []
        end = time.time() + RENEW
        while time.time() < end:
            time.sleep(5)
            samples.append(f"{round(time.time() - t0)}s:{pg.inner_text('#count').strip()}")
        step("renew_window", samples=samples)
        pg.reload()
        step("after_renew_reload", count=wait_text(pg, "#count", str(expect), 10), token_same=token_of(pg) == tok)
    posts = [(r["status"], r.get("resp_headers", {}).get("set-cookie", "").count("Max-Age")) for r in rec.requests if "/_reflex/session" in r["url"]]
    step("summary", session_posts=posts,
         non2xx=[(r["method"], r["url"], r["status"]) for r in rec.requests if r["status"] >= 400][:12],
         console=[m for m in rec.console if ("error" in m.lower() or "warn" in m.lower()) and "Hey developer" not in m][:12])
    b.close()
