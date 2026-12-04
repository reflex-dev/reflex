"""D8 (#8061): app behind a proxy that does not forward /_reflex/session.

usage: python d8_proxy.py <url_via_proxy> [wait_s]
Loads, increments, reloads twice, waits for retries; prints console, toasts/'Cannot connect' text, counts.
"""

import sys
import time

from qa import Rec, launch, sync_playwright, token_of, wait_text

URL = sys.argv[1]
WAIT = int(sys.argv[2]) if len(sys.argv) > 2 else 20
with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "px")
    pg = ctx.new_page()
    pg.goto(URL)
    print("first count:", wait_text(pg, "#count", "0", 30))
    time.sleep(2)
    pg.click("#inc"); pg.click("#inc")
    print("after inc:", wait_text(pg, "#count", "2", 10))
    t = token_of(pg)
    time.sleep(WAIT)
    body = pg.inner_text("body")
    print("'Cannot connect' on page:", "Cannot connect" in body, "| connection-error toast/ banner:", pg.locator("text=/Cannot connect|Connection Error/").count())
    pg.screenshot(path="/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/apps/sessions/out/d8_after_wait.png")
    pg.reload()
    print("after reload count:", wait_text(pg, "#count", "2", 15), "token same:", token_of(pg) == t)
    pg.click("#inc")
    print("event after reload (want 1):", wait_text(pg, "#count", "1", 10))
    print("cookies:", [c["name"] for c in ctx.cookies()])
    print("session POSTs:", [(x["status"]) for x in rec.requests if "/_reflex/session" in x["url"]])
    print("console (filtered):")
    for m in rec.console:
        if "Hey developer" in m or "vite" in m or "DevTools" in m:
            continue
        print("   ", m[:300])
    ctx.close()
    b.close()
