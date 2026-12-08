"""SharedState fan-out across two SESSIONS (two browser contexts), updated by clients and by server code.
usage: python d_room.py <frontend url> <backend base>"""
import json
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

URL, B = sys.argv[1], sys.argv[2].rstrip("/")
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def wait_text(pg, sel, want=None, timeout=15):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = pg.inner_text(sel, timeout=1000)
            if want is None or last == want:
                return last
        except Exception:
            pass
        time.sleep(0.2)
    return last


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pages, console = [], []
    for i in range(2):
        ctx = b.new_context()
        pg = ctx.new_page()
        pg.on("console", lambda m, i=i: console.append(f"tab{i} [{m.type}] {m.text[:200]}"))
        pg.goto(URL); wait_text(pg, "#count", "0"); time.sleep(2)
        pages.append(pg)
    for pg in pages:
        pg.click("#rlink"); time.sleep(1)
    print("after link:", [pg.inner_text("#room") for pg in pages])
    pages[0].click("#rbump"); time.sleep(1.5)
    print("after tab0 bump (other session should follow):", [pg.inner_text("#room") for pg in pages])
    for how in ("request", "request_system", "thread_none", "thread_system", "lifespan"):
        with op.open(f"{B}/api/room_bump?how={how}", timeout=15) as r:
            out = json.loads(r.read())
        time.sleep(1.5)
        print(f"server bump {how}: {out if not out.get('err') else {**out, 'err': out['err'][:90]}} -> tabs {[pg.inner_text('#room') for pg in pages]}")
    print("console:", [m for m in console if "Hey developer" not in m and "vite" not in m and "DevTools" not in m][:8])
    b.close()
