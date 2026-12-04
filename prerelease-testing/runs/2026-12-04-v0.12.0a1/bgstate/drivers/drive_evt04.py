"""EVT-04: N independent browser contexts (separate tokens, sockets spread over workers) each start a background task;
every backend-initiated delta must reach its tab. Usage: drive_evt04.py BASE N OUT_JSON"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, N, OUT = sys.argv[1], int(sys.argv[2]), Path(sys.argv[3])
OUT.parent.mkdir(parents=True, exist_ok=True)
res = {"tabs": [], "console_errors": []}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pages = []
    for i in range(N):
        ctx = b.new_context()
        pg = ctx.new_page()
        pg.on("console", lambda m, i=i: res["console_errors"].append(f"tab{i} [{m.type}] {m.text[:300]}") if m.type in ("error", "warning") else None)
        pg.goto(BASE + "/")
        pg.wait_for_selector("#progress", timeout=90000)
        pages.append(pg)
    time.sleep(3)
    for pg in pages:
        pg.locator("#btn-progress_loop").dispatch_event("click")
        pg.locator("#btn-spawn_many").dispatch_event("click")
    t0 = time.time()
    while time.time() - t0 < 20:
        vals = [(pg.locator("#progress").inner_text(), pg.locator("#counter").inner_text()) for pg in pages]
        if all(v == ("5", "100") for v in vals):
            break
        time.sleep(0.3)
    res["tabs"] = [{"progress": v[0], "counter": v[1]} for v in vals]
    res["delivered"] = sum(v == ("5", "100") for v in vals)
    res["elapsed_s"] = round(time.time() - t0, 1)
    b.close()
OUT.write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
