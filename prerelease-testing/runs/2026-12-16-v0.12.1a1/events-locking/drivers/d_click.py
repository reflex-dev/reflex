"""#8271 / #8078 in the browser: click every case on /click and record ClickState.last.  FP=<port> TAG=<new|prev>"""
import json, os, sys
from drv import *

TAG = os.environ.get("TAG", "new")
res = {}
with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    page = ctx.new_page()
    rec = Rec(); rec.attach(page)
    page.goto(BASE + "/click"); wait_hydrated(page)
    ids = page.eval_on_selector_all("button[id]", "els => els.map(e => e.id)")

    def act(name, fn, settle=600):
        before = int(txt(page, "#count"))
        try:
            fn()
        except Exception as e:
            res[name] = f"DRIVER-EXC {type(e).__name__}: {str(e)[:200]}"
            return
        page.wait_for_timeout(settle)
        res[name] = {"count+": int(txt(page, "#count")) - before, "last": txt(page, "#last")}

    for i in ids:
        if i in ("c_dbl", "c_ctx", "c_both"):
            continue
        act(i, lambda i=i: page.click(f"#{i}"))
    act("c_dbl(dblclick)", lambda: page.dblclick("#c_dbl"))
    act("c_ctx(right)", lambda: page.click("#c_ctx", button="right"))
    act("c_both(click)", lambda: page.click("#c_both"))
    act("c_both(dblclick)", lambda: page.dblclick("#c_both"), settle=900)
    act("c_onearg(triple)", lambda: page.click("#c_onearg", click_count=3), settle=900)
    act("c_onearg(shift+click)", lambda: page.click("#c_onearg", modifiers=["Shift"]))
    act("c_typed(keyboard Enter)", lambda: (page.focus("#c_typed"), page.keyboard.press("Enter")))
    act("c_onearg(programmatic el.click())", lambda: page.evaluate("document.getElementById('c_onearg').click()"))
    act("c_div", lambda: page.click("#c_div"))
    act("c_throttle(x3 fast)", lambda: [page.click("#c_throttle") for _ in range(3)], settle=900)
    for i in ["i_pos", "i_kw_first", "i_kw_second", "i_kw3_mid", "i_kw3_last", "i_kw3_first"]:
        act(i, lambda i=i: page.fill(f"#{i}", "T"))
    page.screenshot(path=os.path.join(os.environ.get("DRV_OUT", "out"), f"click-{TAG}.png"), full_page=True)
    res["_capture"] = rec.summary()
    b.close()
out(f"click-{TAG}.json", res)
for k, v in res.items():
    print(k, "=>", json.dumps(v)[:330])
