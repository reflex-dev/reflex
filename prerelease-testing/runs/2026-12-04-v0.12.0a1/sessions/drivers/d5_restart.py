"""D5: keep one tab open across backend restarts; after each restart reload and report whether state/token survived.

usage: python d5_restart.py <frontend_url> <ctrl_dir> <rounds>
Protocol: writes <ctrl>/ready0 after setup (count=3); for round i waits for <ctrl>/go<i>, reloads, writes <ctrl>/res<i>
(json: count, token_same, cookie value changed), increments once more, then ready<i>.
"""

import json
import os
import sys
import time

from qa import Rec, launch, sync_playwright, token_of, wait_text

URL, CTRL, ROUNDS = sys.argv[1], sys.argv[2], int(sys.argv[3])
os.makedirs(CTRL, exist_ok=True)

with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "r")
    pg = ctx.new_page()
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(2)
    for _ in range(3):
        pg.click("#inc"); time.sleep(0.2)
    expect = 3
    wait_text(pg, "#count", "3")
    tok = token_of(pg)
    ck = {c["name"]: c["value"] for c in ctx.cookies()}
    open(f"{CTRL}/ready0", "w").write(json.dumps({"token": tok}))
    for i in range(1, ROUNDS + 1):
        while not os.path.exists(f"{CTRL}/go{i}"):
            time.sleep(0.5)
        nconsole = len(rec.console)
        pg.reload()
        time.sleep(4)
        cnt = wait_text(pg, "#count", None, 20)
        t = token_of(pg)
        ck2 = {c["name"]: c["value"] for c in ctx.cookies()}
        r = {
            "round": i,
            "count": cnt,
            "expected_if_survived": expect,
            "token_same": t == tok,
            "cookie_changed": ck2 != ck,
            "new_console": rec.console[nconsole:],
            "session_posts": [x["status"] for x in rec.requests if "/_reflex/session" in x["url"]],
        }
        tok, ck = t, ck2
        pg.click("#inc")
        time.sleep(0.5)
        try:
            expect = int(wait_text(pg, "#count", None, 5))
        except Exception:  # noqa: BLE001
            expect = None
        open(f"{CTRL}/res{i}", "w").write(json.dumps(r))
        print(json.dumps(r), flush=True)
    ctx.close()
    b.close()
