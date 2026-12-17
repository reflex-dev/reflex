"""Show each styled toast and record its computed style + whether it is inside .radix-themes, and dialog z-order.

Usage: drive_toaststyle.py <url> <out.json> <label> <shotdir>
"""
import json
import os
import sys
import time

assert "/envs/" + os.environ.get("DRIVER", "driver") + "/" in sys.executable, sys.executable
from playwright.sync_api import sync_playwright  # noqa: E402

URL, OUT, LABEL, SHOTS = sys.argv[1:5]
JS = """(text) => { const t = [...document.querySelectorAll('[data-sonner-toast]')].find(e => e.innerText.includes(text));
 if (!t) return null; const cs = getComputedStyle(t);
 return {bg: cs.backgroundColor, color: cs.color, radius: cs.borderTopLeftRadius, font: cs.fontFamily.slice(0, 60),
         in_radix_theme: !!t.closest('.radix-themes'), toaster_parent: t.closest('section') ? t.closest('section').parentElement.tagName + '.' + t.closest('section').parentElement.className.slice(0,40) : null,
         z: getComputedStyle(t.closest('[data-sonner-toaster]') || t).zIndex,
         top_el_at_center: (() => { const r = t.getBoundingClientRect(); const e = document.elementFromPoint(r.x + r.width/2, r.y + r.height/2); return e ? (e.closest('[data-sonner-toast]') ? 'toast' : e.tagName + '.' + (e.className||'').toString().slice(0,30)) : null; })()};}"""
res = {"label": LABEL, "toasts": {}, "console": []}
with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1200, "height": 800})
    page.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:200]}") if m.type in ("error", "warning") else None)
    page.goto(URL, wait_until="load")
    page.locator("#t-accent").wait_for(timeout=60000)
    time.sleep(1.5)
    for bid, text in [("t-accent", "accent toast"), ("t-gray", "gray toast"), ("t-panel", "panel toast"),
                      ("t-plain", "plain toast"), ("t-backend", "backend styled")]:
        page.locator(f"#{bid}").click()
        time.sleep(1.0)
        res["toasts"][bid] = page.evaluate(JS, text)
        print(bid, json.dumps(res["toasts"][bid]))
    page.screenshot(path=f"{SHOTS}/toaststyle-{LABEL}.png")
    page.locator("#open-dlg").click()
    time.sleep(0.8)
    page.locator("#t-dlg").click()
    time.sleep(1.0)
    res["toasts"]["t-dlg"] = page.evaluate(JS, "dialog toast")
    print("t-dlg", json.dumps(res["toasts"]["t-dlg"]))
    page.screenshot(path=f"{SHOTS}/toaststyle-{LABEL}-dialog.png")
    b.close()
open(OUT, "w").write(json.dumps(res, indent=1))
print("console:", res["console"][:8])
