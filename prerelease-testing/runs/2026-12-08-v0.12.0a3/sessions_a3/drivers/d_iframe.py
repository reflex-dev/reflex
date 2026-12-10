"""Embed the sessapp in a cross-site parent page, count 3, reload the parent, upload, read the jar.

usage: python d_iframe.py <parent url with ?src=<app url>> <upload file>
"""
import sys
import time

from playwright.sync_api import sync_playwright

URL, FILE = sys.argv[1], sys.argv[2]


def frame_text(fr, sel, want=None, timeout=15):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = fr.inner_text(sel, timeout=1000)
            if want is None or last == want:
                return last
        except Exception:
            pass
        time.sleep(0.2)
    return last


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    console, bad = [], []
    pg = ctx.new_page()
    pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"))
    pg.on("response", lambda r: bad.append(f"{r.status} {r.request.method} {r.url}") if r.status >= 400 else None)
    cdp = ctx.new_cdp_session(pg)
    cdp.send("Network.enable")
    blocked = []
    cdp.on("Network.responseReceivedExtraInfo", lambda e: blocked.extend(
        (c.get("blockedReasons"), c.get("cookieLine", "").split("=", 1)[0]) for c in e.get("blockedCookies", [])))
    pg.goto(URL)
    time.sleep(1)
    fr = pg.frame_locator("#app")
    frame = pg.frames[1]
    print("frame url:", frame.url)
    print("initial count:", frame_text(frame, "#count", "0"))
    time.sleep(3)
    for _ in range(3):
        frame.click("#inc")
        time.sleep(0.2)
    print("count:", frame_text(frame, "#count", "3", 8))
    frame.set_input_files("#up1 input[type=file]", FILE)
    time.sleep(0.4)
    frame.click("#send")
    time.sleep(3)
    print("upload:", repr(frame.inner_text("#uploaded")))
    pg.reload()
    time.sleep(2)
    frame = pg.frames[1]
    print("after parent reload:", frame_text(frame, "#count", "3", 10))
    print("blocked:", sorted(set((tuple(r or []), n) for r, n in blocked)))
    print("jar:", [(c["name"], c["domain"], c["secure"], c["sameSite"], c.get("partitionKey")) for c in ctx.cookies()])
    print("bad responses:", [x for x in bad if "favicon" not in x])
    print("console:", [m[:300] for m in console if "Hey developer" not in m and "DevTools" not in m])
    ctx.close()
    b.close()
