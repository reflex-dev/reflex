"""D6: many reloads + events in prod multi-worker; check state/token continuity and which worker pid answered.

usage: python d6_flap.py <frontend_url> <rounds> [n_fresh_contexts]
"""

import sys
import time

from qa import Rec, launch, sync_playwright, token_of, wait_text

URL, ROUNDS = sys.argv[1], int(sys.argv[2])
NFRESH = int(sys.argv[3]) if len(sys.argv) > 3 else 6
bad = []
pids = set()
with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "flap")
    pg = ctx.new_page()
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(1.5)
    tok = token_of(pg)
    expect = 0
    for i in range(ROUNDS):
        pg.click("#inc")
        expect += 1
        got = wait_text(pg, "#count", str(expect), 8)
        pids.add(wait_text(pg, "#pid", None, 2))
        if got != str(expect):
            bad.append(f"round {i}: after inc expected {expect} got {got}")
            try:
                expect = int(got)
            except Exception:  # noqa: BLE001
                pass
        pg.reload()
        got = wait_text(pg, "#count", str(expect), 10)
        t = token_of(pg)
        if got != str(expect) or t != tok:
            bad.append(f"round {i}: after reload expected {expect} got {got} token_same={t == tok}")
            try:
                expect = int(got)
            except Exception:  # noqa: BLE001
                pass
            tok = t
    # fresh contexts: each should keep its state across 3 reloads
    fresh_bad = []
    for j in range(NFRESH):
        c = b.new_context()
        r = Rec(c, f"f{j}")
        q = c.new_page()
        q.goto(URL)
        wait_text(q, "#count", "0")
        time.sleep(1)
        t0 = token_of(q)
        q.click("#inc"); q.click("#inc")
        wait_text(q, "#count", "2", 8)
        for k in range(3):
            q.reload()
            got = wait_text(q, "#count", "2", 10)
            if got != "2" or token_of(q) != t0:
                fresh_bad.append(f"ctx{j} reload{k}: count={got} token_same={token_of(q) == t0}")
        errs = [m for m in r.console if "error" in m.lower()]
        if errs:
            fresh_bad.append(f"ctx{j} console: {errs[:3]}")
        c.close()
    print("pids seen:", pids)
    print("main tab problems:", len(bad), bad[:10])
    print("fresh ctx problems:", len(fresh_bad), fresh_bad[:10])
    print("session POST statuses:", [x["status"] for x in rec.requests if "/_reflex/session" in x["url"]])
    print("non2xx:", [(x["url"], x["status"]) for x in rec.requests if x["status"] >= 400][:10])
    print("console errors:", [m for m in rec.console if "error" in m.lower()][:10])
    ctx.close()
    b.close()
