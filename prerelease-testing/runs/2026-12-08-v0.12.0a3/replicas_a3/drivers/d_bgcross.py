"""bg task started on one replica, tab reloaded 1 or 2 times right after (so its socket lands on the other replica
behind a round-robin proxy): do all 5 ticks arrive? usage: python d_bgcross.py <url> [rounds]"""
import sys
import time

from playwright.sync_api import sync_playwright

from qa import Rec, wait_text

URL = sys.argv[1]
R = int(sys.argv[2]) if len(sys.argv) > 2 else 4
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    rec = Rec(ctx, "bg")
    pg = ctx.new_page()
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(1.5)
    base = int(wait_text(pg, "#ticks", None, 5) or 0)
    for k in range(R):
        t = time.time()
        pg.click("#tick")
        time.sleep(0.3)
        for _ in range(k % 2 + 1):
            pg.reload()
            wait_text(pg, "#count", None, 10)
        want = base + 5 * (k + 1)
        got = wait_text(pg, "#ticks", str(want), 15)
        print(f"round {k}: reloads={k % 2 + 1} ticks={got} want={want} took={time.time() - t:.1f}s", flush=True)
    print("console:", [m for m in rec.console if "error" in m.lower()][:6])
    b.close()
