"""#7769 v2: does the default disk manager keep changes of a handler that raised / was cancelled across a backend restart?
One tab (same client token) throughout. Usage: drive_raise_restart2.py BASE OUT_JSON RESTART_SCRIPT"""
import json
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, OUT, RESTART = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
OUT.parent.mkdir(parents=True, exist_ok=True)
res = {}
TOK_JS = "() => Object.entries(window.sessionStorage).filter(([k]) => k.endsWith('token')).map(([k,v]) => k + '=' + v).join(' ')"


def snap(page):
    return {i: page.locator(f"#{i}").inner_text() for i in ("r", "note", "counter")}


def load(page, expect_r=None, timeout=40):
    t0 = time.time()
    page.goto(BASE + "/")
    page.wait_for_selector("#r", timeout=90000)
    time.sleep(2.0)
    while expect_r is not None and time.time() - t0 < timeout and page.locator("#r").inner_text() != expect_r:
        time.sleep(0.3)
    return round(time.time() - t0, 1)


def restart(page, label):
    page.goto("about:blank")
    r = subprocess.run(["bash", RESTART], capture_output=True, text=True)
    res[f"restart_{label}"] = r.stdout.strip()[-200:]


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    page = b.new_page()
    load(page)
    res["token0"] = page.evaluate(TOK_JS)
    for _ in range(2):
        page.locator("#btn-change_then_raise").dispatch_event("click")
        time.sleep(1.0)
    page.locator("#btn-fg_inc").dispatch_event("click")
    time.sleep(4.0)  # > 2 s disk debounce
    res["A_before_restart"] = snap(page)
    restart(page, "A")
    res["A_load_s"] = load(page, expect_r=res["A_before_restart"]["r"], timeout=15)
    res["A_token"] = page.evaluate(TOK_JS)
    res["A_after_restart"] = snap(page)
    # cancelled by shutdown: handler did r += 100 then sleeps 30 s
    page.locator("#btn-change_then_slow").dispatch_event("click")
    time.sleep(2.0)
    restart(page, "B")
    res["B_load_s"] = load(page, timeout=10)
    res["B_after_restart"] = snap(page)
    # cancelled by disconnect? click slow, leave, come back and wait until it shows (<=40 s)
    r0 = int(res["B_after_restart"]["r"] or 0)
    page.locator("#btn-change_then_slow").dispatch_event("click")
    time.sleep(1.5)
    page.goto("about:blank")
    time.sleep(2.0)
    res["C_return_s"] = load(page, expect_r=str(r0 + 100), timeout=45)
    res["C_after_return"] = snap(page)
    res["C_expected_r"] = str(r0 + 100)
    b.close()
OUT.write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
