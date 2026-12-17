"""Keep one tab open across a dev hot reload and a full `reflex run` restart; report count / token / session POSTs.
usage: d_restart.py <url> <app file to touch> <flag dir>   (the shell restarts the server when <flag dir>/want_restart
appears and then creates <flag dir>/restarted)"""
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

URL, APPFILE, FLAGS = sys.argv[1:4]


def wait_text(pg, sel, pat, timeout=20000):
    waited, last = 0, None
    while waited < timeout:
        try:
            last = pg.inner_text(sel, timeout=1000)
            if re.fullmatch(pat, last, re.S):
                return last
        except Exception as e:  # noqa: BLE001
            last = f"ERR {type(e).__name__}"
        pg.wait_for_timeout(200)
        waited += 200
    return last


def token(pg):
    return [v[:12] for k, v in pg.evaluate("Object.entries(sessionStorage)") if k.endswith(":token")]


with sync_playwright() as p:
    br = p.chromium.launch()
    ctx = br.new_context()
    pg = ctx.new_page()
    console, sess = [], []
    pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"[:300]) if not re.search(r"Hey developer|\[vite\]|DevTools|favicon", m.text) else None)
    pg.on("response", lambda r: sess.append(f"{r.request.method} {r.status}") if "/_reflex/session" in r.url else None)
    pg.goto(URL)
    wait_text(pg, "#li", r"[1-9]\d*")
    for _ in range(3):
        pg.click("#inc")
        pg.wait_for_timeout(200)
    print("start: count", wait_text(pg, "#count", "3", 5000), "token", token(pg), "session", sess, flush=True)
    # hot reload: touch the app module
    del sess[:], console[:]
    with open(APPFILE, "a") as f:
        f.write(f"\n# touched {time.time()}\n")
    pg.wait_for_timeout(12000)
    pg.click("#inc")
    print("after hot reload + inc (no page reload): count", wait_text(pg, "#count", "4", 8000), "token", token(pg), "session", sess, flush=True)
    pg.reload()
    print("after hot reload + page reload: count", wait_text(pg, "#count", "4", 8000), "token", token(pg), "session", sess, "console", console, flush=True)
    # full restart
    del sess[:], console[:]
    open(os.path.join(FLAGS, "want_restart"), "w").close()
    for _ in range(240):
        if os.path.exists(os.path.join(FLAGS, "restarted")):
            break
        pg.wait_for_timeout(500)
    pg.wait_for_timeout(6000)
    pg.click("#inc")
    c1 = wait_text(pg, "#count", r"5", 8000)
    print("after restart + inc (no page reload): count", c1, "token", token(pg), "session", sess, flush=True)
    pg.reload()
    pg.wait_for_timeout(3000)
    print("after restart + page reload: count", pg.inner_text("#count"), "token", token(pg), "session", sess, "console", console, flush=True)
    br.close()
