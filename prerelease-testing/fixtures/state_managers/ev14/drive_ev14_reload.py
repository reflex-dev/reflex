"""Click start then inc; wait until the task should be done, reload, read the persisted n / ticks. usage: drive_ev14_reload.py <base_url> <wait_s>"""
import sys, time
from playwright.sync_api import sync_playwright
base, wait_s = sys.argv[1], float(sys.argv[2])
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); errs = []
    pg.on("console", lambda m: errs.append(f"{m.type}: {m.text[:200]}") if m.type in ("error", "warning") else None)
    pg.goto(base); pg.wait_for_selector("#n"); time.sleep(2)
    pg.click("#start"); time.sleep(0.3)
    t0 = time.monotonic(); pg.click("#inc")
    try:
        pg.wait_for_function("document.querySelector('#n').innerText === '1'", timeout=45000)
        r = f"inc applied after {time.monotonic()-t0:.1f}s"
    except Exception:
        r = "inc NOT applied within 45 s"
    time.sleep(max(0, wait_s - (time.monotonic() - t0)))
    live = (pg.locator("#n").inner_text(), pg.locator("#ticks").inner_text())
    toasts = pg.locator("[data-sonner-toast]").all_inner_texts()
    pg.reload(); pg.wait_for_selector("#n"); time.sleep(3)
    print(r, "| live n,ticks:", live, "| after reload n,ticks:", (pg.locator("#n").inner_text(), pg.locator("#ticks").inner_text()), "| toasts:", toasts, "| console:", errs)
    b.close()
