"""#8141 realism in a real tab: background handlers that use executors. usage: python d_bg_exec.py <url>"""
import sys
import time

from qa import Rec, launch, sync_playwright, wait_text

URL = sys.argv[1]
with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "bg")
    pg = ctx.new_page()
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(2)
    for btn in ("bg_exec", "bg_exec_inner", "bg_exec_inner_session"):
        pg.click(f"#{btn}")
        time.sleep(3)
        print(f"{btn}: msg={pg.inner_text('#msg')!r}", flush=True)
    pg.click("#inc"); time.sleep(1)
    print("count after inc:", pg.inner_text("#count"))
    print("console:", [m[:300] for m in rec.console if "Hey developer" not in m and "vite" not in m and "DevTools" not in m])
    ctx.close()
    b.close()
