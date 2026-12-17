"""#8252: a task that never leaves `async with self`, not awaited by its regular handler. How long is the tab stuck?

BASE, TAG. Click never_exits, then inc; wait up to 30 s; reload and try again; then a long-but-finite variant (no_await).
"""
import json, os, time
from drv import *

TAG = os.environ.get("TAG", "new")
res = {}
with sync_playwright() as p:
    b = launch(p); ctx = b.new_context(); page = ctx.new_page(); rec = Rec(); rec.attach(page)
    page.goto(BASE + "/lock"); wait_hydrated(page)
    page.click("#never_exits"); page.wait_for_timeout(500)
    w0 = len(rec.ws)
    page.click("#inc")
    v, t = wait_txt(page, "#n", lambda s: s == "1", timeout=30)
    res["inc after never_exits"] = {"n": v, "seconds_until_applied": t, "log": txt(page, "#log")}
    res["was the inc event sent on the socket"] = any(w[1] == "sent" and "lock_state.inc" in str(w[3]) for w in rec.ws[w0:])
    if t is None:
        page.reload(); wait_hydrated(page)
        page.click("#inc")
        v, t = wait_txt(page, "#n", lambda s: s not in ("0", ""), timeout=20)
        res["after reload: inc"] = {"n": v, "seconds_until_applied": t}
    res["_capture"] = rec.summary()
    b.close()
out(f"never-{TAG}.json", res)
for k, v in res.items():
    print(k, "=>", json.dumps(v)[:500])
