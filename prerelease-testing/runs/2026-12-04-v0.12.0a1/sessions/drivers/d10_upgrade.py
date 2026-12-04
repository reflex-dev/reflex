"""D10: tab opened against 0.11.0, server swapped to 0.12.0a1 without reload. Observe, then reload.

usage: python d10_upgrade.py <url> <ctrl_dir>   (writes ctrl/ready, waits ctrl/go)
"""

import os
import sys
import time

from qa import Rec, launch, sync_playwright, token_of, wait_text

URL, CTRL = sys.argv[1], sys.argv[2]
os.makedirs(CTRL, exist_ok=True)
with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "up")
    pg = ctx.new_page()
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(1)
    for _ in range(3):
        pg.click("#inc"); time.sleep(0.2)
    print("old server count:", wait_text(pg, "#count", "3"), "SS:", pg.evaluate("() => Object.keys(sessionStorage)"), flush=True)
    t_old = token_of(pg)
    open(f"{CTRL}/ready", "w").write("1")
    while not os.path.exists(f"{CTRL}/go"):
        time.sleep(0.5)
    n0, w0 = len(rec.console), len(rec.ws)
    for i in range(8):
        time.sleep(5)
        print(f"t={5*(i+1)}s count={wait_text(pg, '#count', None, 2)} token_changed={token_of(pg) != t_old} ws_opened={len(rec.ws) - w0} session_posts={sum(1 for x in rec.requests if '/_reflex/session' in x['url'])}", flush=True)
    body = pg.inner_text("body")
    print("Cannot connect shown:", "Cannot connect" in body)
    pg.screenshot(path=f"{CTRL}/before_reload.png")
    before = wait_text(pg, "#count", None, 2)
    pg.click("#inc")
    print("inc without reload:", before, "->", wait_text(pg, "#count", str(int(before) + 1), 8), flush=True)
    print("console since swap:")
    for m in rec.console[n0:]:
        if "Hey developer" not in m:
            print("   ", m[:250])
    n1 = len(rec.console)
    pg.reload()
    print("after reload count:", wait_text(pg, "#count", None, 15), "SS keys:", pg.evaluate("() => Object.keys(sessionStorage)"))
    time.sleep(2)
    pg.click("#inc")
    print("after reload inc:", wait_text(pg, "#count", None, 5))
    print("console after reload:", [m[:200] for m in rec.console[n1:] if "Hey developer" not in m])
    print("ws urls (last 3):", [w["url"] for w in rec.ws][-3:])
    ctx.close()
    b.close()
