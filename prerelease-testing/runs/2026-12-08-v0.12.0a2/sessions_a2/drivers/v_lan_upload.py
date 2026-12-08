"""VERIFIER: dev app opened via LAN IP (default api_url): does an upload work? usage: python v_lan_upload.py <url> <file>"""

import sys
import time

from qa import Rec, launch, sync_playwright, wait_text

URL, FILE, SHOT = sys.argv[1:4]
with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "lanup")
    pg = ctx.new_page()
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(3)
    pg.set_input_files("#up1 input[type=file]", FILE)
    time.sleep(0.5)
    pg.click("#send")
    time.sleep(4)
    print("uploaded text:", repr(pg.inner_text("#uploaded")))
    print("upload requests:", [(r["method"], r["url"], r["status"]) for r in rec.requests if "_upload" in r["url"]])
    print("cookies:", [(c["name"], c["secure"]) for c in ctx.cookies()])
    print("console:", [m[:220] for m in rec.console if "Hey developer" not in m and "vite" not in m and "DevTools" not in m])
    pg.screenshot(path=SHOT)
    ctx.close()
    b.close()
