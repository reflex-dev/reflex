"""STATE-20/21: state saved by BASE (0.11.0) under a state manager, then the same app dir upgraded in place.

Usage: drive_sess.py <url> <outdir> <tag> <phase-script> ; phase-script is called as `bash <script> stop_base` / `start_up`.
One browser context and one tab live across the upgrade (stale tab), then a reload, then a new tab.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

assert "/envs/driver/" in sys.executable, sys.executable
from playwright.sync_api import sync_playwright

url, outdir, tag, phase = sys.argv[1], Path(sys.argv[2]), sys.argv[3], sys.argv[4]
outdir.mkdir(parents=True, exist_ok=True)
res = {"tag": tag, "obs": {}, "console": [], "failed": [], "pageerrors": []}


def obs(name, pg):
    v = {k: pg.inner_text(f"#{k}") for k in ("count", "items", "note", "tok")}
    v["ss"] = pg.evaluate("() => JSON.stringify(Object.fromEntries(Object.entries(sessionStorage)))")
    res["obs"][name] = v
    print(f"{name}: {v}")
    return v


def wait_text(pg, sel, val, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if pg.inner_text(sel) == val:
                return True
        except Exception:
            pass
        time.sleep(0.3)
    return False


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    pg = ctx.new_page()
    for x in (pg,):
        x.on("console", lambda m: res["console"].append(f"{time.strftime('%T')} {m.type}: {m.text[:300]}"))
        x.on("pageerror", lambda e: res["pageerrors"].append(str(e)[:300]))
        x.on("response", lambda r: r.status >= 400 and res["failed"].append(f"{r.status} {r.url}"))
    pg.goto(url, timeout=120000)
    pg.wait_for_selector("text=sess probe", timeout=120000)
    time.sleep(2)
    for _ in range(3):
        pg.click("#inc")
        time.sleep(0.4)
    pg.fill("#note-in", "base-note")
    pg.click("#count")
    wait_text(pg, "#count", "3")
    time.sleep(1)
    base = obs("base", pg)
    subprocess.run(["bash", phase, "stop_base"], check=False)
    time.sleep(2)
    obs_down = pg.inner_text("#count")
    subprocess.run(["bash", phase, "start_up"], check=False)
    time.sleep(12)  # socket.io reconnect
    stale = obs("stale_tab_after_upgrade", pg)
    pg.click("#inc")
    time.sleep(2)
    obs("stale_tab_after_click", pg)
    pg.reload()
    pg.wait_for_selector("text=sess probe", timeout=120000)
    time.sleep(4)
    obs("reload", pg)
    pg.click("#inc")
    time.sleep(2)
    obs("reload_after_click", pg)
    pg2 = ctx.new_page()
    pg2.on("console", lambda m: res["console"].append(f"{time.strftime('%T')} tab2 {m.type}: {m.text[:300]}"))
    pg2.goto(url)
    pg2.wait_for_selector("text=sess probe", timeout=120000)
    time.sleep(4)
    obs("new_tab", pg2)
    pg.screenshot(path=str(outdir / f"{tag}.png"))
    b.close()

(outdir / f"{tag}.json").write_text(json.dumps(res, indent=1))
print(f"== {tag}: console={len(res['console'])} pageerrors={len(res['pageerrors'])} failed={len(res['failed'])}")
for c in res["console"] + res["pageerrors"] + res["failed"]:
    if "error" in c.lower() or "warn" in c.lower() or c in res["pageerrors"] or c in res["failed"]:
        print("  ", c[:260])
