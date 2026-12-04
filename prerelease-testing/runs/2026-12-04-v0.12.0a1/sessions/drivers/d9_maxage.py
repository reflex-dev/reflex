"""D9: idle tab past session refresh / ttl / max_age; sample count, token, session POSTs every 5 s; inc periodically.

usage: python d9_maxage.py <url> <seconds> [hidden=0|1]
"""

import sys
import time

from qa import Rec, launch, sync_playwright, token_of, wait_text

URL, SECS = sys.argv[1], int(sys.argv[2])
with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "ma")
    pg = ctx.new_page()
    t0 = time.time()
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(1)
    pg.click("#inc"); pg.click("#inc")
    wait_text(pg, "#count", "2")
    tok0 = token_of(pg)
    last_tok, nlog = tok0, 0
    while time.time() - t0 < SECS:
        time.sleep(5)
        el = int(time.time() - t0)
        tok = token_of(pg)
        posts = [(x["status"], x.get("resp_body", "")[:60]) for x in rec.requests if "/_reflex/session" in x["url"]]
        cnt = wait_text(pg, "#count", None, 2)
        new_console = [m for m in rec.console[nlog:] if "Hey developer" not in m]
        nlog = len(rec.console)
        print(f"t={el:3d}s count={cnt} token_changed_since_last={tok != last_tok} posts={len(posts)} last_post={posts[-1][0] if posts else None} console={new_console}", flush=True)
        last_tok = tok
        if el % 20 < 5:
            before = cnt
            pg.click("#inc")
            after = wait_text(pg, "#count", str(int(before) + 1), 5)
            print(f"     inc: {before} -> {after}", flush=True)
    print("cookies:", [(c["name"], int(c["expires"] - time.time())) for c in ctx.cookies()])
    print("all session POST statuses:", [x["status"] for x in rec.requests if "/_reflex/session" in x["url"]])
    pg.screenshot(path="/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/apps/sessions/out/d9_end.png")
    ctx.close()
    b.close()
