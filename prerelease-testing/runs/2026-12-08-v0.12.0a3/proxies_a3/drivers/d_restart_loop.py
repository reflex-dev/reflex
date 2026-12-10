"""Backend restart loop: one tab, N backend restarts; after each, the tab must reconnect with the same client token and count.

usage: d_restart_loop.py <page url> <N> --restart CMD [--hosts RULES]
Prints per round: seconds to the first new socket, the count right after reconnect (expected = count before), whether the
sessionStorage token changed, and the count after one more click. Ends with every >=400 response, session POST statuses
and console messages.
"""

import argparse
import json
import subprocess
import time

from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument("url")
ap.add_argument("n", type=int)
ap.add_argument("--restart", required=True)
ap.add_argument("--hosts", default=None)
args = ap.parse_args()
STORE = "() => JSON.stringify(Object.entries(sessionStorage).filter(([k]) => k.startsWith('reflex')).map(([k, v]) => v))"


def wait_text(pg, sel, want, timeout):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = pg.inner_text(sel, timeout=1000)
            if last == want:
                return last
        except Exception:
            pass
        pg.wait_for_timeout(200)
    return last


with sync_playwright() as p:
    la = ["--ignore-certificate-errors", "--no-proxy-server"] + ([f"--host-resolver-rules={args.hosts}"] if args.hosts else [])
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=la)
    ctx = b.new_context(ignore_https_errors=True)
    pg = ctx.new_page()
    console, bad, sockets, sess = [], [], [], []
    pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"))
    pg.on("response", lambda r: bad.append(f"{r.status} {r.request.method} {r.url}") if r.status >= 400 else None)
    pg.on("response", lambda r: sess.append(r.status) if "/_reflex/session" in r.url else None)
    pg.on("websocket", lambda ws: sockets.append(time.time()))
    pg.goto(args.url)
    wait_text(pg, "#count", "0", 20)
    pg.wait_for_timeout(2500)
    for _ in range(3):
        pg.click("#inc")
        pg.wait_for_timeout(200)
    expect = 3
    print("start count:", wait_text(pg, "#count", "3", 8), "token:", pg.evaluate(STORE), flush=True)
    for i in range(args.n):
        tok = pg.evaluate(STORE)
        n0, t0 = len(sockets), time.time()
        r = subprocess.run(args.restart, shell=True, capture_output=True, text=True, timeout=900)
        while time.time() < t0 + 60 and len(sockets) <= n0:
            pg.wait_for_timeout(250)
        first = f"{sockets[n0] - t0:.1f}s" if len(sockets) > n0 else "none"
        pg.wait_for_timeout(3000)
        c = pg.inner_text("#count")
        tok2 = pg.evaluate(STORE)
        pg.click("#inc")
        expect = (expect if c == str(expect) else int(c or 0)) + 1
        c2 = wait_text(pg, "#count", str(expect), 15)
        print(f"round {i + 1}: restart rc={r.returncode} {time.time() - t0:.0f}s, first new socket {first}, sockets +{len(sockets) - n0}, "
              f"count after reconnect {c}, token {'SAME' if tok2 == tok else 'CHANGED ' + tok2}, after inc {c2}", flush=True)
    print("session POST statuses:", sess)
    print("bad responses:", json.dumps([x for x in bad if "favicon" not in x][:20]))
    print("console:", json.dumps([m[:250] for m in console if "WebSocket connection" not in m and "Hey developer" not in m][:30]))
    print("websocket handshake errors in console:", sum("WebSocket connection" in m for m in console))
    ctx.close()
    b.close()
