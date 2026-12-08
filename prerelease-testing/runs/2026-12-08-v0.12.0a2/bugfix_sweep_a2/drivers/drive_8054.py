"""#8054: with REFLEX_OPLOCK_ENABLED, per-token locks are dropped after leases end.

usage: driver/bin/python drive_8054.py <base_url> <tabs>
"""

import sys
import time

import httpx

from qa import launch, sync_playwright, wait_text

URL, N = sys.argv[1].rstrip("/"), int(sys.argv[2])
h = httpx.Client(trust_env=False, timeout=10)
print("before:", h.get(URL + "/qa/info").json())
with sync_playwright() as p:
    b = launch(p)
    for i in range(N):
        ctx = b.new_context()
        pg = ctx.new_page()
        pg.goto(URL + "/queue")
        wait_text(pg, "#q-n", "0", 30)
        time.sleep(0.5)
        pg.click("#q-bump")
        wait_text(pg, "#q-n", "1", 10)
        ctx.close()
    print("right after tabs:", h.get(URL + "/qa/info").json())
    b.close()
for s in (3, 6):
    time.sleep(3)
    print(f"+{s}s:", h.get(URL + "/qa/info").json())
