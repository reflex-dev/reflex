"""#6841: events from a client linked to an rx.SharedState should not re-send router data with every update.
Two contexts join the same room; capture websocket frames each tab RECEIVES while tab1 runs Room.shared_bg (3 deltas)
and while tab1 clicks fg_inc on its private state. Usage: drive_shared_ws.py BASE OUT_JSON"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, OUT = sys.argv[1], Path(sys.argv[2])
OUT.parent.mkdir(parents=True, exist_ok=True)
frames = {"t1": [], "t2": []}
res = {}


def hook(pg, tag):
    pg.on("websocket", lambda ws: ws.on("framereceived", lambda payload: frames[tag].append(payload if isinstance(payload, str) else payload.decode("utf-8", "replace"))))


def summarize(fr):
    deltas = [f for f in fr if "delta" in f]
    return {"frames": len(fr), "delta_frames": len(deltas), "with_router": sum("router" in f for f in deltas),
            "bytes": sum(len(f) for f in deltas), "sample": [f[:500] for f in deltas[:2]]}


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pgs = []
    for tag in ("t1", "t2"):
        ctx = b.new_context()
        pg = ctx.new_page()
        hook(pg, tag)
        pg.goto(BASE + "/")
        pg.wait_for_selector("#shared", timeout=60000)
        pgs.append(pg)
    time.sleep(2)
    for pg in pgs:
        pg.locator("#btn-join").dispatch_event("click")
    time.sleep(1.5)
    for k in ("shared_bg", "fg_inc"):
        for t in frames:
            frames[t].clear()
        pgs[0].locator(f"#btn-{k}").dispatch_event("click")
        time.sleep(1.5)
        res[k] = {t: summarize(frames[t]) for t in frames}
    b.close()
OUT.write_text(json.dumps(res, indent=1))
for k, v in res.items():
    for t, s in v.items():
        print(k, t, {x: s[x] for x in ("frames", "delta_frames", "with_router", "bytes")})
print(json.dumps(res["shared_bg"]["t1"]["sample"], indent=1)[:1500])
