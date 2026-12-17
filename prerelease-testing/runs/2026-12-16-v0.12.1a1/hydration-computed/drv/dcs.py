"""#8029 driver: usage dcs.py <base> <out.json>"""
import sys
import time

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import Recorder, dump, launch, sync_playwright, text, wait_hydrated

BASE, OUT = sys.argv[1:3]
HOOK = open(__file__.rsplit("/", 1)[0] + "/render_hook.js").read()
WATCH = ["setter_btn", "inc_btn", "bare_btn", "reader", "both_btn", "big", "small", "memo_setter", "memo_reader",
         "memo_both", "fe_7", "fe_8", "feb_7", "inp", "inp_ctl", "txt_reader", "show_btn", "late_reader",
         "dup_setter", "dup_reader", "local_setter", "memo_local_setter", "local_reader", "leg_setter",
         "leg_reader", "push_btn", "got", "seed_setter", "memo_seed_setter", "seed_reader", "lseed_setter", "lseed_reader"]
VALS = ["reader", "both_btn", "big", "small", "memo_reader", "memo_both", "feb_7", "txt_reader", "late_reader",
        "dup_reader", "local_reader", "leg_reader", "got", "seed_reader", "lseed_reader"]
log = []

with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context(); ctx.add_init_script(HOOK); rec = Recorder(ctx); page = ctx.new_page()
    page.goto(BASE + "/"); wait_hydrated(page); time.sleep(1)

    def act(label, fn):
        before = page.evaluate("() => ({...window.__renders})")
        fn(); time.sleep(0.6)
        after = page.evaluate("() => ({...window.__renders})")
        d = {k: after.get(k, 0) - before.get(k, 0) for k in WATCH if after.get(k, 0) - before.get(k, 0)}
        vals = {k: text(page, f"#{k}", 500) for k in VALS if page.locator(f"#{k}").count()}
        log.append(dict(action=label, rerenders=d, vals=vals))
        print(f"{label:<22} rerendered={d}\n{'':<22} vals={vals}", flush=True)

    act("click setter_btn", lambda: page.click("#setter_btn"))
    act("click inc_btn", lambda: page.click("#inc_btn"))
    act("click inc_btn again", lambda: page.click("#inc_btn"))
    act("click both_btn", lambda: page.click("#both_btn"))
    act("click memo_setter", lambda: page.click("#memo_setter"))
    act("click memo_both", lambda: page.click("#memo_both"))
    act("click fe_8", lambda: page.click("#fe_8"))
    act("click feb_7", lambda: page.click("#feb_7"))
    act("type inp abc", lambda: page.fill("#inp", "abc"))
    act("type inp_ctl xyz", lambda: page.fill("#inp_ctl", "xyz"))
    act("click setter_btn(1)", lambda: page.click("#setter_btn"))
    act("click show_btn", lambda: page.click("#show_btn"))
    act("click inc w/ late", lambda: page.click("#inc_btn"))
    act("click dup_setter", lambda: page.click("#dup_setter"))
    act("click local_setter", lambda: page.click("#local_setter"))
    act("click memo_local_setter", lambda: page.click("#memo_local_setter"))
    act("click leg_setter", lambda: page.click("#leg_setter"))
    act("click seed_setter", lambda: page.click("#seed_setter"))
    act("click memo_seed_setter", lambda: page.click("#memo_seed_setter"))
    act("click lseed_setter", lambda: page.click("#lseed_setter"))
    act("click push_btn", lambda: page.click("#push_btn"))
    act("click ask_btn", lambda: page.click("#ask_btn"))
    act("nav other", lambda: (page.click("#nav_other"), page.wait_for_url("**/other")))
    other = {k: text(page, f"#{k}") for k in ("other_reader", "other_local_reader")}
    print("other page:", other)
    page.click("#other_setter"); time.sleep(0.4)
    print("after other_setter:", text(page, "#other_reader"))
    page.click("#nav_index"); page.wait_for_url(BASE + "/"); time.sleep(0.6)
    back = {k: text(page, f"#{k}") for k in ("reader", "local_reader")}
    print("back on index:", back)
    print("commits:", page.evaluate("window.__commits"))
    print("console:", rec.interesting_console()[:10]); print("pageerrors:", rec.errors[:5]); print("failed:", rec.failed[:5])
    dump(dict(log=log, other=other, back=back, console=rec.console, errors=rec.errors, failed=rec.failed), OUT)
    b.close()
