import sys, json
from playwright.sync_api import sync_playwright
url = sys.argv[1]
out = {"console": [], "failed": []}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("console", lambda m: out["console"].append(f"{m.type}: {m.text}"))
    pg.on("requestfailed", lambda r: out["failed"].append(r.url))
    pg.on("response", lambda r: r.status >= 400 and out["failed"].append(f"{r.status} {r.url}"))
    pg.goto(url); pg.wait_for_selector("#inc")
    pg.wait_for_timeout(1500)
    for _ in range(3): pg.click("#inc"); pg.wait_for_timeout(200)
    pg.click("#tick"); pg.wait_for_timeout(1500)
    out["after_inc"] = pg.inner_text("#count"); out["bg"] = pg.inner_text("#bg"); out["gil"] = pg.inner_text("#gil")
    pg.reload(); pg.wait_for_selector("#inc"); pg.wait_for_timeout(1500)
    out["after_reload"] = pg.inner_text("#count")
    pg.click("#thread"); pg.wait_for_timeout(1000)
    out["after_thread"] = pg.inner_text("#count")
    b.close()
print(json.dumps(out, indent=1))
