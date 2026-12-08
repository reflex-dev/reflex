"""D10b: a tab whose sessionStorage still holds the 0.11 legacy `token` key loads the 0.12 frontend.

usage: python d10b_legacy_token.py <url>
"""

import sys
import time

from qa import Rec, launch, sync_playwright, wait_text

URL = sys.argv[1]
with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "lg")
    ctx.add_init_script("if (!sessionStorage.getItem('qa_done')) { sessionStorage.setItem('token', 'ce25f012-463f-42ef-c5e3-e03260e8b1f0'); sessionStorage.setItem('qa_done','1'); }")
    pg = ctx.new_page()
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(3)
    print("SS after load:", pg.evaluate("() => Object.fromEntries(Object.entries(sessionStorage))"))
    pg.click("#inc")
    print("inc:", wait_text(pg, "#count", "1", 8))
    pg.reload()
    print("reload count (want 1):", wait_text(pg, "#count", "1", 10))
    time.sleep(2)
    print("SS after reload:", pg.evaluate("() => Object.fromEntries(Object.entries(sessionStorage))"))
    print("cookies:", [c["name"] for c in ctx.cookies()], "posts:", [x["status"] for x in rec.requests if "/_reflex/session" in x["url"]])
    print("console:", [m[:200] for m in rec.console if "Hey developer" not in m])
    ctx.close()
    b.close()
