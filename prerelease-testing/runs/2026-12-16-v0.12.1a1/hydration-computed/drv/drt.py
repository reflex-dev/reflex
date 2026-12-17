"""#8269 driver: client-side navigation across route args; compare every cv with a fresh full load.

usage: drt.py <base> <out.json>
"""
import os
import sys
import time

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import Recorder, dump, launch, sync_playwright, text, wait_hydrated

BASE, OUT = sys.argv[1:3]
IDS = ["via_get_state", "via_get_state_tid", "via_two_hops", "direct_qid", "two_args", "via_property",
       "explicit_rid", "via_backend_cv", "extra_cv", "child_reads_parent_cv", "child_via_get_state",
       "mixin_pid", "inh_rid", "shown_sid", "slug_cv", "card_pid", "raw_path"]
SEQ = os.environ["SEQ"].split(",") if os.environ.get("SEQ") else ["/p/2", "/p/3", "/t/1", "/t/2", "/r/1", "/r/2", "/q/1", "/q/2", "/multi/1/2", "/multi/3/4",
       "/x/a/b", "/x/c", "/s/1", "/t/1", "/p/1", "BACK", "BACK", "BACK", "FWD", "FWD", "/t/2", "BUMP"]


def read(page):
    return {i: text(page, f"#{i}") for i in IDS}


def settle(page, prev=None):
    # wait until values stop changing (async cvs)
    last = None
    for _ in range(20):
        time.sleep(0.25)
        cur = read(page)
        if cur == last:
            return cur
        last = cur
    return last


with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context(); rec = Recorder(ctx); page = ctx.new_page()
    page.goto(BASE + "/p/1"); wait_hydrated(page); settle(page)
    rows = []; mism_total = 0
    for step in SEQ:
        if step == "BACK":
            page.go_back()
        elif step == "FWD":
            page.go_forward()
        elif step == "BUMP":
            page.click("#bump")
        else:
            page.click("#nav" + step.replace("/", "_"))
            page.wait_for_url("**" + step)
        cur = settle(page)
        path = page.url.replace(BASE, "")
        rc = b.new_context(); ref = rc.new_page()
        ref.goto(BASE + path); wait_hydrated(ref); want = settle(ref); rc.close()
        mism = {k: (cur[k], want[k]) for k in IDS if cur[k] != want[k]}
        mism_total += len(mism)
        rows.append(dict(step=step, path=path, got=cur, fresh=want, mismatch=mism))
        print(f"{step:>10} {path:<12} mismatches={mism}", flush=True)
    # second tab of the same session follows its own route
    print("TOTAL_MISMATCHES", mism_total)
    print("console:", rec.interesting_console()[:10]); print("pageerrors:", rec.errors[:5]); print("failed:", rec.failed[:5])
    dump(dict(rows=rows, console=rec.console, errors=rec.errors, failed=rec.failed), OUT)
    b.close()
