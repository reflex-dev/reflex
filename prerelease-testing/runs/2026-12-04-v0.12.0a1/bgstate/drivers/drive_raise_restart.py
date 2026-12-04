"""#7769: changes made by a handler that raises / is cancelled survive in the disk state manager (default).
Keeps ONE browser tab (same client token) across a backend restart.
Usage: drive_raise_restart.py BASE OUT_JSON RESTART_SCRIPT   (RESTART_SCRIPT stops+starts the server, blocking until up)"""
import json
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, OUT, RESTART = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
OUT.parent.mkdir(parents=True, exist_ok=True)
res = {}


def t(page, i):
    return page.locator(f"#{i}").inner_text()


def wait_hydrated(page):
    page.wait_for_selector("#r", timeout=90000)
    t0 = time.time()
    while time.time() - t0 < 60:
        if page.locator("#counter").inner_text() != "":
            break
        time.sleep(0.2)
    time.sleep(2.0)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    page = b.new_page()
    cons = []
    page.on("console", lambda m: cons.append(f"[{m.type}] {m.text[:300]}"))
    page.goto(BASE + "/")
    wait_hydrated(page)
    res["token"] = page.evaluate("() => window.sessionStorage.getItem('token')")
    page.locator("#btn-change_then_raise").dispatch_event("click")
    time.sleep(1.5)
    page.locator("#btn-change_then_raise").dispatch_event("click")
    time.sleep(1.5)
    res["after_2_raises"] = {"r": t(page, "r"), "note": t(page, "note")}
    page.locator("#btn-fg_inc").dispatch_event("click")
    time.sleep(1.0)
    res["after_fg_inc"] = {"counter": t(page, "counter")}
    # cancellation: start a 30 s handler that changed r, then leave the page (disconnect)
    page.locator("#btn-change_then_slow").dispatch_event("click")
    time.sleep(1.0)
    res["during_slow"] = {"r": t(page, "r")}
    page.goto("about:blank")
    time.sleep(3.0)
    t0 = time.time()
    page.goto(BASE + "/")
    wait_hydrated(page)
    res["return_after_disconnect"] = {"r": t(page, "r"), "note": t(page, "note"), "hydrate_s": round(time.time() - t0, 1)}
    # restart backend (disk manager persists to .states)
    page.goto("about:blank")
    r = subprocess.run(["bash", RESTART], capture_output=True, text=True)
    res["restart_out"] = r.stdout[-300:]
    t0 = time.time()
    page.goto(BASE + "/")
    wait_hydrated(page)
    res["token_after_restart"] = page.evaluate("() => window.sessionStorage.getItem('token')")
    res["after_restart"] = {"r": t(page, "r"), "note": t(page, "note"), "counter": t(page, "counter"), "hydrate_s": round(time.time() - t0, 1)}
    res["console"] = [c for c in cons if "Hey developer" not in c and "DevTools" not in c and "[vite]" not in c]
    b.close()
OUT.write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
