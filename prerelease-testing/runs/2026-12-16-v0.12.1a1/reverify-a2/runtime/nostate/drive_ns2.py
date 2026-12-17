import sys, time
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); con = []
    pg.on("console", lambda m: con.append(f"{m.type}: {m.text[:160]}"))
    pg.goto(sys.argv[1], wait_until="networkidle"); time.sleep(2)
    pg.click("text=redirect"); time.sleep(3)
    print("url:", pg.url, "| body:", pg.inner_text("body")[:30].replace("\n", " "))
    print("evaluated location:", pg.evaluate("location.pathname"))
    print([c for c in con if "UNSAFE" in c or "error" in c[:6]])
    b.close()
