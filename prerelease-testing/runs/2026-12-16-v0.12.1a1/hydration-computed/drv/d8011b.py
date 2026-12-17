"""#8011 fresh-session driver: d8011b.py <base> <log> <out.json> [shots]"""

import sys
import time

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import Recorder, count_log, dump, launch, sync_playwright, text, wait_hydrated

BASE, LOG, OUT = sys.argv[1:4]
SHOTS = sys.argv[4] if len(sys.argv) > 4 else None
IDS = ["profile", "greeting", "aprofile", "hyd", "issue_style", "loads_a", "loads_b",
       "unc", "other_cv", "item_name"]
res = []


def set_broken(ctl, names):
    ctl.goto(BASE + "/ctl"); wait_hydrated(ctl)
    cur = set(filter(None, text(ctl, "#broken").split(",")))
    for n in cur ^ set(names):
        ctl.click(f"#t-{n}"); time.sleep(0.4)
    ctl.click("#refresh"); time.sleep(0.4)
    assert set(filter(None, text(ctl, "#broken").split(","))) == set(names), text(ctl, "#broken")


def obs(page, rec, label, last):
    time.sleep(1.5)
    hc = count_log(LOG, r"HCHANDLER #")
    vals = {i: text(page, f"#{i}") for i in IDS if page.locator(f"#{i}").count()}
    r = dict(label=label, url=page.url.replace(BASE, ""), H=text(page, "#hydrated"), vals=vals,
             trace=text(page, "#trace"), dHandler=hc - last["hc"],
             toasts=page.locator("[data-sonner-toast]").all_inner_texts(),
             console=rec.interesting_console()[last["con"]:], perr=rec.errors[last["err"]:])
    last.update(hc=hc, con=len(rec.interesting_console()), err=len(rec.errors))
    res.append(r)
    print(f"--- {label}: {r['url']} H={r['H']} dHandler={r['dHandler']} vals={vals} trace=[{r['trace']}] "
          f"toasts={[t[:90] for t in r['toasts']]} console={[c[:160] for c in r['console']][:4]} perr={r['perr'][:2]}", flush=True)
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/{len(res):02d}_{label}.png")


SCEN = [
    ("A_sync", ["sync"], "/", "/b"),
    ("B_async", ["async"], "/", "/b"),
    ("C_sync_other", ["sync", "other"], "/b", "/"),
    ("D_other_page", ["other"], "/other", "/b"),
    ("E_async_sync_other", ["async", "sync", "other"], "/other", "/"),
]

with sync_playwright() as p:
    b = launch(p)
    cctx = b.new_context(); ctl = cctx.new_page()
    for name, broken, path, path2 in SCEN:
        set_broken(ctl, broken)
        ctx = b.new_context(); rec = Recorder(ctx); page = ctx.new_page()
        last = dict(hc=count_log(LOG, r"HCHANDLER #"), con=0, err=0)
        page.goto(BASE + path); wait_hydrated(page); obs(page, rec, f"{name}_fresh{path.replace('/', '_')}", last)
        page.reload(); wait_hydrated(page); obs(page, rec, f"{name}_reload", last)
        page.goto(BASE + path2); wait_hydrated(page); obs(page, rec, f"{name}_full{path2.replace('/', '_')}", last)
        set_broken(ctl, [])
        page.goto(BASE + path); wait_hydrated(page); obs(page, rec, f"{name}_fixed_full{path.replace('/', '_')}", last)
        ctx.close()
    dump(res, OUT)
    b.close()
