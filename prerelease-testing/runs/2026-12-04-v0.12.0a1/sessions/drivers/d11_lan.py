"""D11: dev app loaded through a non-loopback host (LAN IP) with the default api_url; show where the session exchange goes
and whether the browser keeps the cookie.

usage: NO_PROXY=...,<ip> python d11_lan.py <url>
"""

import sys
import time

from qa import Rec, launch, sync_playwright, token_of, wait_text

URL = sys.argv[1]
with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "lan")
    pg = ctx.new_page()
    cdp = ctx.new_cdp_session(pg)
    cdp.send("Network.enable")
    blocked = []
    cdp.on("Network.responseReceivedExtraInfo", lambda e: blocked.extend(
        [(c.get("blockedReasons"), c.get("cookieLine", "")[:40]) for c in e.get("blockedCookies", [])]))
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(3)
    pg.click("#inc"); pg.click("#inc")
    print("count:", wait_text(pg, "#count", "2", 8))
    t = token_of(pg)
    pg.reload()
    time.sleep(3)
    print("after reload:", wait_text(pg, "#count", None, 5), "token same:", token_of(pg) == t)
    for x in rec.requests:
        if "/_reflex/session" in x["url"]:
            print("POST", x["url"], x["status"], "set-cookie attrs:", x.get("resp_headers", {}).get("set-cookie", "").split(";")[1:])
    print("ws:", [w["url"] for w in rec.ws if "_event" in w["url"]][:2])
    print("blocked cookies (CDP):", blocked[:4])
    print("cookies:", ctx.cookies())
    print("console:", [m[:200] for m in rec.console if "Hey developer" not in m and "vite" not in m and "DevTools" not in m])
    ctx.close()
    b.close()
