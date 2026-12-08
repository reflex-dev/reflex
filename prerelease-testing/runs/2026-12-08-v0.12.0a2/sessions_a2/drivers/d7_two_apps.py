"""D7: two apps on the same host, different ports, one browser profile; alternate reloads and check neither loses state.

usage: python d7_two_apps.py <url1> <url2>
"""

import sys
import time

from qa import Rec, launch, sync_playwright, token_of, wait_text

U1, U2 = sys.argv[1:3]
with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "two")
    t1 = ctx.new_page(); t1.goto(U1); wait_text(t1, "#count", "0"); time.sleep(1.5)
    for _ in range(3):
        t1.click("#inc"); time.sleep(0.15)
    wait_text(t1, "#count", "3")
    t2 = ctx.new_page(); t2.goto(U2); wait_text(t2, "#count", "0"); time.sleep(1.5)
    for _ in range(5):
        t2.click("#inc"); time.sleep(0.15)
    wait_text(t2, "#count", "5")
    print("cookies:", [(c["name"], c["domain"]) for c in ctx.cookies()])
    for r in range(3):
        t1.reload(); c1 = wait_text(t1, "#count", "3", 10)
        t2.reload(); c2 = wait_text(t2, "#count", "5", 10)
        print(f"round {r}: app1 count={c1} (want 3)  app2 count={c2} (want 5)", flush=True)
        if c1 != "3":
            t1.click("#inc"); t1.click("#inc"); t1.click("#inc"); wait_text(t1, "#count", None, 3)
        if c2 != "5":
            for _ in range(5):
                t2.click("#inc")
            wait_text(t2, "#count", None, 3)
    print("session POSTs:", [(x["url"].split("/_reflex")[0], x["status"]) for x in rec.requests if "/_reflex/session" in x["url"]])
    print("console errors:", [m[:160] for m in rec.console if "error" in m.lower() and "favicon" not in m][:6])
    ctx.close()
    b.close()
