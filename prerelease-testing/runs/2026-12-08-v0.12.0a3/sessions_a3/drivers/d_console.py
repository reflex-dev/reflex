"""Load a sessapp page, click inc 3x, reload, and print EVERY console message plus failed responses and session POSTs.

usage: python d_console.py <page url> [--ignore-cert]
"""

import sys
import time

from playwright.sync_api import sync_playwright

URL = sys.argv[1]
IGN = "--ignore-cert" in sys.argv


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
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--ignore-certificate-errors"] if IGN else [])
    ctx = b.new_context(ignore_https_errors=IGN)
    console, resp = [], []
    pg = ctx.new_page()
    pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"))
    pg.on("pageerror", lambda e: console.append(f"[pageerror] {e}"))
    pg.on(
        "response",
        lambda r: resp.append(f"{r.status} {r.request.method} {r.url}")
        if r.status >= 400 or "/_reflex/session" in r.url
        else None,
    )
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(4)
    for _ in range(3):
        pg.click("#inc")
        time.sleep(0.2)
    print("count:", wait_text(pg, "#count", "3", 8))
    pg.reload()
    time.sleep(4)
    print("after reload:", wait_text(pg, "#count", "3", 8))
    print("cookies:", [(c["name"], c["domain"], c["secure"]) for c in ctx.cookies()])
    print("responses:")
    for r in resp:
        print("  ", r)
    print("console:")
    for m in console:
        if "Hey developer" in m or "DevTools" in m:
            continue
        print("  ", m[:400])
    ctx.close()
    b.close()
