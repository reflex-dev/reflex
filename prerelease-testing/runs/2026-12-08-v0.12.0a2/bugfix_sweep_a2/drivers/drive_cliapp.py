"""Drive cliapp: stylesheet applied (#8048), shared logo with dirs loads (#8048), backend
exception handler with app-defined annotation + functools.wraps runs (#7714).

usage: driver/bin/python drive_cliapp.py <base_url> <shot_prefix>
"""

import sys
import time

from qa import Rec, launch, sync_playwright, wait_text

URL = sys.argv[1].rstrip("/")
SHOT = sys.argv[2]
with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "cli")
    pg = ctx.new_page()
    pg.goto(URL + "/")
    print("heading:", wait_text(pg, "#heading", "cliapp index", 60))
    time.sleep(1.5)
    print("styled color:", pg.eval_on_selector("#styled", "e => getComputedStyle(e).color"))
    print("logo naturalWidth:", pg.eval_on_selector("#logo", "e => [e.complete, e.naturalWidth, e.currentSrc]"))
    pg.click("#boom")
    time.sleep(3)
    body = pg.inner_text("body")
    print("toast 'handled: boom-from-handler' visible:", "handled: boom-from-handler" in body)
    pg.screenshot(path=SHOT + "_index.png")
    pg.goto(URL + "/about")
    print("about:", wait_text(pg, "#about", None, 30))
    print("bad responses:", [(r["status"], r["url"]) for r in rec.requests if r["status"] >= 400])
    print("failed:", rec.failed)
    print("console:")
    for m in rec.console:
        if any(s in m for s in ("Hey developer", "[vite]", "DevTools")):
            continue
        print("   ", m[:400])
    b.close()
