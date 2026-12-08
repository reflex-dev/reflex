"""Queue page: does state survive a reload that cancels a running on_load backlog?

usage: driver/bin/python drive_queue_reload.py <base_url> [backlog: yes|no]
"""

import sys
import time

from qa import launch, sync_playwright, token_of, wait_text

URL = sys.argv[1].rstrip("/")
BACKLOG = (sys.argv[2] if len(sys.argv) > 2 else "yes") == "yes"


def snap(pg, label):
    vals = {k: pg.inner_text(f"#q-{k}").strip() for k in ("ticks", "n", "armed", "poked")}
    print(f"{label}: token={(token_of(pg) or '')[:12]} {vals} cookies={[c['name'][:20] for c in pg.context.cookies()]}")


with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    pg = ctx.new_page()
    pg.on("console", lambda m: print("   console:", m.type, m.text[:200]) if m.type in ("error", "warning") else None)
    pg.goto(URL + "/queue")
    wait_text(pg, "#queue-heading", "queue", 60)
    time.sleep(1.5)
    pg.click("#q-bump"); pg.click("#q-bump"); time.sleep(1.5)
    snap(pg, "after 2 bumps")
    if BACKLOG:
        pg.click("#q-arm"); time.sleep(1)
    pg.reload(); wait_text(pg, "#queue-heading", "queue", 60); time.sleep(3)
    snap(pg, "reload 1 (backlog running)" if BACKLOG else "reload 1")
    pg.reload(); wait_text(pg, "#queue-heading", "queue", 60); time.sleep(3)
    snap(pg, "reload 2")
    time.sleep(3)
    snap(pg, "reload 2 + 3s")
    pg.click("#q-bump"); time.sleep(1.5)
    snap(pg, "after 1 more bump")
    pg.reload(); wait_text(pg, "#queue-heading", "queue", 60); time.sleep(3)
    snap(pg, "reload 3")
    b.close()
