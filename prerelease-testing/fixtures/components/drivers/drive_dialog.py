"""Drive the dialog cases: click Save / press Enter, record whether on_submit ran.

usage: drive_dialog.py <url> <label> [motion...]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))  # output goes to ../out next to this copy

from playwright.sync_api import sync_playwright

URL, LABEL = sys.argv[1], sys.argv[2]
MOTIONS = [m for m in sys.argv[3:] if not m.isupper()] or ["no-preference", "reduce"]
CASES = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3].isupper() else "ABCDEFGHIJKL"
out = {"label": LABEL, "results": [], "console": []}

with sync_playwright() as p:
    b = p.chromium.launch()
    for motion in MOTIONS:
        pg = b.new_page()
        pg.on("console", lambda m: out["console"].append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        pg.emulate_media(reduced_motion=motion)
        pg.goto(URL)
        pg.wait_for_function("() => document.cookie !== undefined && !!window.__reflex", timeout=30000) if False else None
        pg.wait_for_timeout(3000)
        for case in CASES:
            for mode in ("click", "enter"):
                pg.click("#reset")
                pg.wait_for_function("() => document.querySelector('#log').textContent === '[]'")
                pg.get_by_role("button", name=f"Open {case}", exact=True).click()
                dlg = pg.locator("[role=dialog],[role=alertdialog]")
                dlg.wait_for()
                inp = pg.locator(f"#in-{case}")
                inp.fill(f"v{case}")
                save = dlg.get_by_role("button", name="Save")
                dom = save.evaluate(
                    "e => ({btnType: e.getAttribute('type'), effType: e.type, parent: e.parentElement.tagName + (e.parentElement.getAttribute('type') ? '[type=' + e.parentElement.getAttribute('type') + ']' : '') + '.' + e.parentElement.className})"
                )
                if mode == "click":
                    save.click()
                else:
                    inp.press("Enter")
                pg.wait_for_timeout(1500)
                still_open = dlg.count() > 0
                log = pg.locator("#log").text_content()
                if still_open:
                    pg.keyboard.press("Escape")
                    pg.wait_for_timeout(600)
                r = {"motion": motion, "case": case, "mode": mode, "log": log, "dialog_open_after": still_open, **dom}
                out["results"].append(r)
                print(json.dumps(r))
        pg.close()
    b.close()
print("CONSOLE:", json.dumps(sorted(set(out["console"])), indent=1))
json.dump(out, open(f"{HERE}/../out/dialog-{LABEL}.json", "w"), indent=1)
