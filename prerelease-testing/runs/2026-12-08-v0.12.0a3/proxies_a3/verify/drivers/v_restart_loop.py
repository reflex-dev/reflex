"""Restart loop: one tab, inc once per round, run --restart CMD, require reconnect with the same token and the count kept.

usage: v_restart_loop.py <url> <rounds> --restart CMD
"""

import argparse
import subprocess
import time

from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument("url")
ap.add_argument("rounds", type=int)
ap.add_argument("--restart", required=True)
a = ap.parse_args()
STORE = "() => JSON.stringify(Object.values(Object.fromEntries(Object.entries(sessionStorage).filter(([k]) => k.startsWith('reflex')))))"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--ignore-certificate-errors", "--no-proxy-server"])
    pg = b.new_context(ignore_https_errors=True).new_page()
    socks = []
    pg.on("websocket", lambda w: socks.append(w.url))
    pg.goto(a.url)
    pg.wait_for_timeout(3000)
    want = 0
    ok = 0
    for i in range(1, a.rounds + 1):
        pg.click("#inc")
        want += 1
        pg.wait_for_timeout(800)
        before = pg.evaluate(STORE)
        got_before = pg.inner_text("#count")
        n = len(socks)
        subprocess.run(a.restart, shell=True, capture_output=True, text=True, timeout=600)
        end = time.time() + 60
        while time.time() < end and len(socks) <= n:
            pg.wait_for_timeout(500)
        pg.wait_for_timeout(2500)
        after = pg.evaluate(STORE)
        got = pg.inner_text("#count")
        good = after == before and got == str(want)
        ok += good
        print(f"round {i}: count before={got_before} after={got} want={want} same_token={after == before} -> {'OK' if good else 'LOST'}", flush=True)
        if not good:
            want = int(got)
    print(f"summary: {ok}/{a.rounds} rounds kept token and state")
    b.close()
