"""handler redirects to /b: d8011r.py <base> <log>"""
import sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import Recorder, count_log, launch, sync_playwright, text, wait_hydrated
BASE, LOG = sys.argv[1:3]
with sync_playwright() as p:
    b = launch(p)
    c = b.new_context(); ctl = c.new_page(); ctl.goto(BASE + "/ctl"); wait_hydrated(ctl)
    if "sync" not in text(ctl, "#broken"):
        ctl.click("#t-sync"); time.sleep(0.5)
    print("broken:", text(ctl, "#broken"))
    ctx = b.new_context(); rec = Recorder(ctx); page = ctx.new_page()
    h0 = count_log(LOG, r"HCHANDLER #")
    page.goto(BASE + "/"); time.sleep(4)
    print("url:", page.url.replace(BASE, ""), "H:", text(page, "#hydrated"), "trace:", text(page, "#trace"),
          "loads_b:", text(page, "#loads_b", 500), "handler calls:", count_log(LOG, r"HCHANDLER #") - h0)
    print("console:", rec.interesting_console()[:5], "perr:", rec.errors[:3])
    ctl.click("#t-sync"); time.sleep(0.5); print("broken after:", text(ctl, "#broken"))
    b.close()
