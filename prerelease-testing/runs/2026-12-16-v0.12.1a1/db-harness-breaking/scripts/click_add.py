"""Open the dbdev page, click #add twice, print #counts plus console errors/warnings and failed requests."""
import sys
from playwright.sync_api import sync_playwright
url, shot = sys.argv[1], sys.argv[2]
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); logs = []
    pg.on("console", lambda m: m.type in ("error", "warning") and logs.append(f"{m.type}: {m.text[:200]}"))
    pg.on("requestfailed", lambda r: logs.append(f"reqfailed {r.url}"))
    pg.on("response", lambda r: r.status >= 400 and logs.append(f"{r.status} {r.url}"))
    pg.goto(url); pg.wait_for_selector("#add")
    pg.wait_for_function("() => document.cookie !== undefined"); pg.wait_for_timeout(1500)
    before = pg.inner_text("#counts")
    for _ in range(2):
        pg.click("#add"); pg.wait_for_timeout(800)
    print("before:", before, "| after:", pg.inner_text("#counts"))
    pg.screenshot(path=shot)
    for l in logs: print("  ", l)
    b.close()
