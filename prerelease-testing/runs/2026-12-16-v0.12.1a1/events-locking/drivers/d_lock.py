"""#8252 in the browser (/lock). FP=<port> TAG=<new|prev>. Records value sequences seen in the page and timings."""
import json, os, time
from drv import *

TAG = os.environ.get("TAG", "new")
res = {}
with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    page = ctx.new_page()
    rec = Rec(); rec.attach(page)
    page.goto(BASE + "/lock"); wait_hydrated(page)

    def seq(btn, dur, also=None):
        """Click btn, then sample #n/#x/#log every 40 ms for dur seconds; return the distinct states with times."""
        page.click("#reset_all"); page.wait_for_timeout(400)
        t0 = time.monotonic(); page.click(f"#{btn}")
        seen = []
        fired = False
        while time.monotonic() - t0 < dur:
            cur = page.evaluate("() => [document.getElementById('n').innerText, document.getElementById('x').innerText, document.getElementById('log').innerText]")
            if not seen or seen[-1][1] != cur:
                seen.append((round(time.monotonic() - t0, 2), cur))
            if also and not fired and time.monotonic() - t0 > also[0]:
                fired = True
                page.click(f"#{also[1]}")
            page.wait_for_timeout(40)
        return seen

    res["await_task"] = seq("await_task", 2.5)
    res["no_await"] = seq("no_await", 3)
    res["no_await + inc at 0.3s (next event waits?)"] = seq("no_await", 3.5, also=(0.3, "inc"))
    res["progressive"] = seq("progressive", 4)
    res["gather_other"] = seq("gather_other", 2)
    res["yield_between"] = seq("yield_between", 4)
    res["task_raises"] = seq("task_raises", 2)
    res["bg_gather"] = seq("bg_gather", 3)
    res["share_long + bg_slow at 0.1s"] = seq("share_long", 4, also=(0.1, "bg_slow"))
    res["bg_slow + share_long at 0.1s"] = seq("bg_slow", 4, also=(0.1, "share_long"))
    # last: a sharer that never exits. Does the UI stall forever? does a reload recover?
    page.click("#reset_all"); page.wait_for_timeout(400)
    page.click("#never_exits"); page.wait_for_timeout(500)
    page.click("#inc")
    v, t = wait_txt(page, "#n", lambda s: s == "1", timeout=12)
    res["never_exits then inc"] = {"n": v, "seconds": t, "log": txt(page, "#log")}
    page.reload(); 
    try:
        wait_hydrated(page)
        page.click("#inc")
        v, t = wait_txt(page, "#n", lambda s: s not in ("0", ""), timeout=10)
        res["never_exits then reload then inc"] = {"n": v, "seconds": t, "log": txt(page, "#log")}
    except Exception as e:
        res["never_exits then reload then inc"] = f"EXC {type(e).__name__} {str(e)[:200]}"
    # a brand-new tab in the same context (new client token): is the app still usable?
    p2 = ctx.new_page(); rec.attach(p2, "tab2")
    p2.goto(BASE + "/lock"); wait_hydrated(p2)
    p2.click("#inc")
    v, t = wait_txt(p2, "#n", lambda s: s == "1", timeout=10)
    res["other tab after never_exits"] = {"n": v, "seconds": t}
    page.screenshot(path=os.path.join(os.environ.get("DRV_OUT", "out"), f"lock-{TAG}.png"), full_page=True)
    res["_capture"] = rec.summary()
    b.close()
out(f"lock-{TAG}.json", res)
for k, v in res.items():
    print(k, "=>", json.dumps(v)[:700])
