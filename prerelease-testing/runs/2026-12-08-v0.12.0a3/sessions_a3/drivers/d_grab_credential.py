"""Grab the WebSocket bootstrap session credential a real page would exchange, without letting the page exchange it.

usage: python d_grab_credential.py <page url> <n>   -> prints n credentials (one fresh browser context each), one per line
The page's POST /_reflex/session carrying {"session_token": ...} is aborted, so the credential stays unused.
"""

import json
import sys
import time

from playwright.sync_api import sync_playwright

URL, N = sys.argv[1], int(sys.argv[2])
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    for _ in range(N):
        ctx = b.new_context()
        got = []

        def handle(route, request):
            body = request.post_data or ""
            if "session_token" in body:
                got.append(json.loads(body)["session_token"])
                route.abort()
            else:
                route.continue_()

        ctx.route("**/_reflex/session", handle)
        pg = ctx.new_page()
        pg.goto(URL)
        end = time.time() + 20
        while not got and time.time() < end:
            pg.wait_for_timeout(200)
        print(got[0] if got else "NONE", flush=True)
        ctx.close()
    b.close()
