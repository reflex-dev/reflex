"""Drive probes/dlgform: for each dialog section and reduced-motion on/off, open -> type a name -> click a control,
then record State.log (which handlers ran, in order) and whether the dialog closed.

Usage: drive_dlgform.py <url> <out.json> <label>
"""
import json
import os
import sys
import time

assert "/envs/" + os.environ.get("DRIVER", "driver") + "/" in sys.executable, sys.executable
from playwright.sync_api import sync_playwright  # noqa: E402

URL, OUT, LABEL = sys.argv[1:4]
CASES = [("A", "A-cancel"), ("A", "A-submit"), ("B", "B-save"), ("C", "C-confirm"), ("C", "C-cancel"),
         ("D", "D-save"), ("E", "E-item")]
res = {"label": LABEL, "cases": [], "console": [], "page_errors": []}

with sync_playwright() as p:
    b = p.chromium.launch()
    for rm in ("no-preference", "reduce"):
        ctx = b.new_context(reduced_motion=rm)
        page = ctx.new_page()
        page.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:200]}") if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: res["page_errors"].append(str(e)[:300]))
        page.goto(URL, wait_until="load")
        page.locator("#open-A").wait_for(timeout=60000)
        time.sleep(1.5)
        for sec, btn in CASES:
            page.locator("#clear").click()
            time.sleep(0.4)
            page.locator(f"#open-{sec}").click()
            page.locator(f"#name-{sec}").wait_for(timeout=10000)
            page.locator(f"#name-{sec}").fill(f"n{sec}")
            page.locator(f"#{btn}").click()
            time.sleep(1.5)
            log = page.locator("#log").inner_text()
            still_open = page.locator(f"#name-{sec}").count() > 0 and page.locator(f"#name-{sec}").is_visible()
            if still_open:
                page.keyboard.press("Escape")
                time.sleep(0.8)
            row = {"reduced_motion": rm, "case": btn, "log": log, "dialog_still_open": still_open}
            res["cases"].append(row)
            print(json.dumps(row))
        ctx.close()
    b.close()
open(OUT, "w").write(json.dumps(res, indent=1))
print("console:", res["console"][:10], "page_errors:", res["page_errors"][:5])
