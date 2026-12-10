"""Upload N times from one tab (no reload in between) and report each /_upload status and the #uploaded text.
usage: python d_uploads.py <url> <file> [N] [--reload-first K]"""
import sys
import time

from playwright.sync_api import sync_playwright

from qa import Rec, wait_text

URL, F = sys.argv[1], sys.argv[2]
N = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else 6
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    rec = Rec(ctx, "up")
    pg = ctx.new_page()
    pg.goto(URL)
    wait_text(pg, "#count", None, 15)
    time.sleep(3)
    for k in range(int(sys.argv[sys.argv.index("--reload-first") + 1]) if "--reload-first" in sys.argv else 0):
        pg.reload(); wait_text(pg, "#count", None, 10); time.sleep(2)
    res = []
    for i in range(N):
        n0 = len(rec.requests)
        pg.set_input_files("#up1 input[type=file]", F)
        pg.click("#send")
        time.sleep(1.2)
        pg.inner_text("#count")  # pump events
        st = [r["status"] for r in rec.requests[n0:] if "/_upload" in r["url"]]
        res.append(st)
    print("upload statuses:", res)
    print("console:", sorted(set(m[:120] for m in rec.console if "Hey developer" not in m)))
    b.close()
