"""Click start, then inc 0.3 s later; report when #n turns 1. usage: drive_ev14.py <base_url>"""
import sys, time
from playwright.sync_api import sync_playwright
base = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    errs = []
    pg.on("console", lambda m: errs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    pg.goto(base); pg.wait_for_selector("#n"); time.sleep(2)
    pg.click("#start"); time.sleep(0.3)
    t0 = time.monotonic(); pg.click("#inc")
    try:
        pg.wait_for_function("document.querySelector('#n').innerText === '1'", timeout=40000)
        r = f"inc applied after {time.monotonic()-t0:.1f}s"
    except Exception:
        r = f"inc NOT applied within 40 s"
    time.sleep(1)
    print(r, "| ticks shown:", pg.locator("#ticks").inner_text(), "| console err/warn:", errs)
    b.close()
