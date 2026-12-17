"""#8011 driver: usage d8011.py <base> <server log> <out.json> [shots dir]"""

import sys
import time

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import Recorder, count_log, dump, launch, sync_playwright, text, wait_hydrated

BASE, LOG, OUT = sys.argv[1:4]
SHOTS = sys.argv[4] if len(sys.argv) > 4 else None
IDS = ["profile", "greeting", "aprofile", "hyd", "issue_style", "loads_a", "loads_b",
       "unc", "other_cv", "item_name"]
steps = []


def snap(page, rec, label, last):
    time.sleep(1.2)  # let toasts / trailing deltas land
    hc = count_log(LOG, r"HCHANDLER #")
    exc = count_log(LOG, r"Traceback|Exception")
    present = {}
    for i in IDS:
        if page.locator(f"#{i}").count():
            present[i] = text(page, f"#{i}")
    toasts = page.locator("[data-sonner-toast]").all_inner_texts()
    st = {
        "step": label,
        "url": page.url,
        "hydrated": text(page, "#hydrated"),
        "vals": present,
        "trace": text(page, "#trace"),
        "handler_total": hc,
        "handler_delta": hc - last["hc"],
        "toasts": toasts,
        "console_new": rec.interesting_console()[last["con"]:],
        "pageerrors_new": rec.errors[last["err"]:],
        "failed_new": rec.failed[last["fail"]:],
    }
    last.update(hc=hc, con=len(rec.interesting_console()), err=len(rec.errors), fail=len(rec.failed))
    steps.append(st)
    print(f"--- {label}: url={page.url.replace(BASE, '')} H={st['hydrated']} dHandler={st['handler_delta']} "
          f"vals={present} trace=[{st['trace']}] toasts={[t[:60] for t in toasts]} "
          f"console={st['console_new'][:3]} perr={st['pageerrors_new'][:2]}", flush=True)
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/{len(steps):02d}_{label}.png")
    return st


def full(page, path):
    page.goto(BASE + path)
    wait_hydrated(page)


def clientnav(page, link_id, path):
    page.click(f"#{link_id}")
    page.wait_for_url(f"**{path}", timeout=10000)
    time.sleep(0.5)


def toggle(page, name):
    # /ctl via client nav, toggle, come back
    page.click("#nav-ctl")
    page.wait_for_url("**/ctl")
    page.click(f"#t-{name}")
    time.sleep(0.6)
    page.click("#clear")
    time.sleep(0.3)
    print("    broken now:", text(page, "#broken"))


with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Recorder(ctx)
    page = ctx.new_page()
    last = dict(hc=count_log(LOG, r"HCHANDLER #"), con=0, err=0, fail=0)

    full(page, "/"); snap(page, rec, "s01_fresh_index", last)
    toggle(page, "sync")
    full(page, "/"); snap(page, rec, "s02_sync_broken_reload_index", last)
    full(page, "/b"); snap(page, rec, "s03_sync_broken_full_b", last)
    full(page, "/b"); snap(page, rec, "s04_sync_broken_reload_b_again", last)
    clientnav(page, "nav-a", "/"); snap(page, rec, "s05_clientnav_b_to_a", last)
    page.click("#rename"); snap(page, rec, "s06_event_recompute_raising", last)
    toggle(page, "sync")
    clientnav(page, "nav-a", "/"); snap(page, rec, "s07_unbroken_clientnav_a", last)
    page.click("#rename"); snap(page, rec, "s08_unbroken_event_rename_noop", last)
    full(page, "/"); snap(page, rec, "s09_unbroken_reload_index", last)

    toggle(page, "async"); full(page, "/"); snap(page, rec, "s10_async_broken_reload", last)
    toggle(page, "sync"); full(page, "/"); snap(page, rec, "s11_sync_and_async_broken_reload", last)
    toggle(page, "other"); full(page, "/b"); snap(page, rec, "s12_three_broken_reload_b", last)
    toggle(page, "sync"); toggle(page, "async"); toggle(page, "other")
    full(page, "/"); snap(page, rec, "s13_all_fixed", last)

    # the issue's shape: logout -> KeyError in an event, then load other pages
    page.click("#logout"); snap(page, rec, "s14_logout_event", last)
    full(page, "/b"); snap(page, rec, "s15_after_logout_full_b", last)
    full(page, "/"); snap(page, rec, "s16_after_logout_full_index", last)
    page.click("#login"); snap(page, rec, "s17_login_event", last)
    full(page, "/"); snap(page, rec, "s18_after_login_reload", last)

    # route arg dependent raising var
    full(page, "/item/bad"); snap(page, rec, "s19_full_item_bad", last)
    clientnav(page, "nav-item1", "/item/1"); snap(page, rec, "s20_clientnav_item1", last)
    clientnav(page, "nav-itembad", "/item/bad"); snap(page, rec, "s21_clientnav_item_bad", last)
    page.go_back(); time.sleep(1); snap(page, rec, "s22_back_item1", last)
    full(page, "/item/1"); snap(page, rec, "s23_full_item1", last)

    # documented limits: uncached / is_hydrated readers still stop the load
    toggle(page, "hyd"); full(page, "/b"); snap(page, rec, "s24_hyd_broken_full_b", last)
    toggle(page, "hyd") if page.locator("#nav-ctl").count() else None
    full(page, "/b"); snap(page, rec, "s25_hyd_fixed_full_b", last)
    toggle(page, "unc"); full(page, "/b"); snap(page, rec, "s26_unc_broken_full_b", last)
    full(page, "/ctl"); page.click("#t-unc"); time.sleep(0.6)
    full(page, "/b"); snap(page, rec, "s27_unc_fixed_full_b", last)

    dump({"steps": steps, "console_all": rec.console, "errors": rec.errors,
          "failed": rec.failed, "ws_opens": rec.ws_opens}, OUT)
    b.close()
