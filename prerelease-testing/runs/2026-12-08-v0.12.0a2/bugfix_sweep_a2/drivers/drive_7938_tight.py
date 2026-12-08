"""#7938: right after a client's first connection, update its state from another worker (API route) and
check the update reaches the page.

usage: driver/bin/python drive_7938.py <base_url> <iterations>
"""

import sys
import time

import httpx

from qa import launch, sync_playwright, token_of, wait_text

URL = sys.argv[1].rstrip("/")
N = int(sys.argv[2])
lost, pids = [], {}
with sync_playwright() as p:
    b = launch(p)
    for i in range(N):
        ctx = b.new_context()
        pg = ctx.new_page()
        pg.goto(URL + "/queue")
        tok = None
        end = time.time() + 30
        while time.time() < end and not tok:
            tok = token_of(pg)
            time.sleep(0.02)
        # wait until the socket is connected: the page's first state arrived
        pass  # tight variant: poke as soon as the token exists
        with httpx.Client(trust_env=False, timeout=20, headers={"Connection": "close"}) as h:
            r = h.get(URL + "/qa/poke", params={"token": tok})
        pid = r.json().get("pid") if r.status_code == 200 else f"HTTP{r.status_code}"
        pids[pid] = pids.get(pid, 0) + 1
        got = wait_text(pg, "#q-poked", "1", 6)
        if got != "1":
            lost.append((i, pid, got, r.text[:200]))
        ctx.close()
    b.close()
print(f"iterations={N} lost={len(lost)} poke-pids={pids}")
for x in lost[:10]:
    print("   LOST", x)
