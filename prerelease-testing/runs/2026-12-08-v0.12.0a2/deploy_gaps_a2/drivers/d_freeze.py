"""Freeze a tab (CDP Page.setWebLifecycleState frozen) past the refresh interval / ttl, then resume.
usage: python d_freeze.py <url> <freeze_seconds> [--hidden] [--pause]   (server with short QA_TTL/QA_REFRESH)
Reports count/token before and after the freeze, the session POST timeline, cookie expiry, and a reload afterwards."""
import json
import sys
import time

from playwright.sync_api import sync_playwright

from qa import Rec, token_of, wait_text

URL, FS = sys.argv[1], int(sys.argv[2])
t0 = time.time()
ev = []


def log(*a):
    ev.append(f"t={time.time() - t0:5.1f} " + " ".join(str(x) for x in a))


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    rec = Rec(ctx, "fz")
    pg = ctx.new_page()
    pg.on("response", lambda r: log("POST", r.status) if "/_reflex/session" in r.url else None)
    pg.on("websocket", lambda w: log("WS open"))
    pg.on("console", lambda m: log("console", m.type, m.text[:160]) if "Hey developer" not in m.text else None)
    cdp = ctx.new_cdp_session(pg)
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(1.5)
    tok = token_of(pg)
    for i in range(3):
        pg.click("#inc")
        wait_text(pg, "#count", str(i + 1), 8)
    log("before freeze count", pg.inner_text("#count"), "cookie exp in", [round(c["expires"] - time.time()) for c in ctx.cookies()])
    if "--hidden" in sys.argv:
        # make the page hidden: open another tab and bring it to front
        other = ctx.new_page()
        other.goto("about:blank")
        other.bring_to_front()
        log("hidden: visibilityState", pg.evaluate("document.visibilityState"))
    PAUSE = "--pause" in sys.argv
    if PAUSE:  # headless ignores lifecycle freezing; a debugger pause stops every timer and socket handler
        cdp.send("Debugger.enable")
        cdp.send("Debugger.pause")
        log("PAUSED (debugger)")
    else:
        cdp.send("Page.setWebLifecycleState", {"state": "frozen"})
        log("FROZEN")
    time.sleep(FS)
    log("cookies while frozen (exp in)", [round(c["expires"] - time.time()) for c in ctx.cookies()])
    if PAUSE:
        cdp.send("Debugger.resume")
        cdp.send("Debugger.disable")
    else:
        cdp.send("Page.setWebLifecycleState", {"state": "active"})
    if "--hidden" in sys.argv:
        pg.bring_to_front()
    log("RESUMED")
    time.sleep(6)
    log("after resume count", pg.inner_text("#count"), "token_same", token_of(pg) == tok,
        "cookie exp in", [round(c["expires"] - time.time()) for c in ctx.cookies()])
    pg.click("#inc")
    time.sleep(1)
    AFTER_INC = pg.inner_text("#count").strip()
    log("after inc", AFTER_INC)
    pg.reload()
    want = pg.evaluate("1") and None
    pg.wait_for_timeout(300)
    log("after reload", wait_text(pg, "#count", AFTER_INC, 10), "token_same", token_of(pg) == tok)
    print("\n".join(ev))
    b.close()
