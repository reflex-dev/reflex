"""E2: click never_exits then inc; record when inc applies (up to WAIT s) and the ws frames after the click."""
import json, os, time
from drv import *
TAG = os.environ.get("TAG", "new"); WAIT = float(os.environ.get("WAIT", "45"))
res = {}
with sync_playwright() as p:
    b = launch(p); ctx = b.new_context(); page = ctx.new_page(); rec = Rec(); rec.attach(page)
    page.goto(BASE + "/lock"); wait_hydrated(page)
    page.click("#never_exits"); page.wait_for_timeout(500)
    w0 = len(rec.ws); t0 = time.monotonic()
    page.click("#inc")
    v, t = wait_txt(page, "#n", lambda s: s == "1", timeout=WAIT)
    res["inc"] = {"n": v, "seconds_until_applied": t, "log": txt(page, "#log")}
    res["frames"] = [(w[1], str(w[3])[:300]) for w in rec.ws[w0:] if w[1] in ("sent", "recv") and w[3] not in ("2", "3")]
    # second tab, same browser context -> different token, should be unaffected
    p2 = ctx.new_page(); p2.goto(BASE + "/lock"); wait_hydrated(p2); p2.click("#inc")
    res["other tab inc"] = wait_txt(p2, "#n", lambda s: s == "1", timeout=10)
    page.reload(); wait_hydrated(page); page.click("#inc")
    res["after reload inc"] = wait_txt(page, "#n", lambda s: s not in ("0", ""), timeout=20)
    res["_capture"] = rec.summary()
    b.close()
out(f"never2-{TAG}.json", res)
for k, v in res.items():
    print(k, "=>", json.dumps(v)[:1500])
