"""Load a page for ~10 s, click #inc once, print websocket URLs, failed requests, console errors and #count (FINDING-036 probe)."""
import sys
from playwright.sync_api import sync_playwright

url = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--ignore-certificate-errors", "--no-proxy-server"])
    pg = b.new_context(ignore_https_errors=True).new_page()
    ws, failed, cons = [], [], []
    pg.on("websocket", lambda w: ws.append(w.url.split("?")[0]))
    pg.on("requestfailed", lambda r: failed.append(f"{r.method} {r.url.split('?')[0]} {r.failure}"))
    pg.on("console", lambda m: cons.append(f"[{m.type}] {m.text[:200]}") if m.type in ("error", "warning") else None)
    pg.goto(url)
    pg.wait_for_timeout(5000)
    pg.click("#inc")
    pg.wait_for_timeout(5000)
    print("url:", url)
    print("websockets:", sorted(set(ws)))
    print("count_after_click:", pg.inner_text("#count"))
    print("failed:", sorted(set(failed))[:5])
    print("console:", sorted(set(cons))[:6])
    b.close()
