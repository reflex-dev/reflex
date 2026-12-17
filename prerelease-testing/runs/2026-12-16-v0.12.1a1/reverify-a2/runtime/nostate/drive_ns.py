import sys, time
from playwright.sync_api import sync_playwright
base = sys.argv[1]; con = []; bad = []
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    pg.on("console", lambda m: con.append(f"{m.type}: {m.text[:200]}"))
    pg.on("pageerror", lambda e: con.append(f"pageerror: {e}"))
    pg.on("response", lambda r: r.status >= 400 and bad.append(f"{r.status} {r.url}"))
    pg.on("websocket", lambda ws: con.append(f"websocket opened: {ws.url}"))
    pg.goto(base, wait_until="networkidle"); time.sleep(2)
    print("heading:", pg.text_content("h1, h2, h3"))
    pg.click("text=toast"); time.sleep(1); print("toast visible:", pg.locator("text=hi").count())
    pg.click("text=console"); time.sleep(0.5)
    pg.click("text=redirect"); time.sleep(1.5); print("url after redirect:", pg.url, pg.text_content("body")[:40])
    pg.screenshot(path=sys.argv[2]) if len(sys.argv) > 2 else None
    b.close()
print("\n".join(con)); print("bad:", bad)
