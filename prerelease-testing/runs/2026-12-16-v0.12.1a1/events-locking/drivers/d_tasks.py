"""asyncio task growth across tab open/close cycles (/lock task_stats). FP, TAG, EVLOCK_OUT, CYCLES."""
import json, os, time
from drv import *

LOG = os.path.join(os.environ["EVLOCK_OUT"], "tasks.log")
N = int(os.environ.get("CYCLES", "30"))
with sync_playwright() as p:
    b = launch(p); ctx = b.new_context()
    ctl = ctx.new_page(); ctl.goto(BASE + "/lock"); wait_hydrated(ctl)

    def snap():
        ctl.click("#task_stats"); ctl.wait_for_timeout(500)
        return json.loads(open(LOG).read().splitlines()[-1])

    a = snap()
    for i in range(N):
        pg = ctx.new_page(); pg.goto(BASE + "/lock"); wait_hydrated(pg)
        pg.click("#inc"); pg.click("#bg_gather"); pg.wait_for_timeout(700)
        if i % 2:
            pg.reload(); wait_hydrated(pg)
        pg.close()
    time.sleep(3)
    z = snap()
    print("before:", a["total"], "after:", z["total"])
    for k in sorted(set(a["names"]) | set(z["names"])):
        if a["names"].get(k, 0) != z["names"].get(k, 0):
            print("  ", k, a["names"].get(k, 0), "->", z["names"].get(k, 0))
    b.close()
