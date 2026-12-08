"""Drive sweep1 pages and print observed values.

usage: driver/bin/python drive_sweep1.py <base_url> <out_prefix> [pages...]
pages: vars events memo grid block queue (default: all)
"""

import sys
import time

from qa import Rec, launch, sync_playwright, wait_text

URL = sys.argv[1].rstrip("/")
OUT = sys.argv[2]
PAGES = sys.argv[3:] or ["vars", "events", "memo", "grid", "block", "queue"]


def t(pg, sel):
    try:
        return pg.inner_text(sel, timeout=3000).strip()
    except Exception as e:  # noqa: BLE001
        return f"<ERR {type(e).__name__}>"


def show(pg, *sels):
    for s in sels:
        print(f"   {s} = {t(pg, s)!r}")


def settle(s=1.0):
    time.sleep(s)


def do_vars(pg):
    pg.goto(URL + "/vars")
    wait_text(pg, "#vars-heading", "vars", 60)
    wait_text(pg, "#d-summary", "2-1-1-1", 30)
    print("[vars] initial")
    show(pg, "#split-default", "#split-empty", "#split-b", "#emoji-len", "#emoji-rev",
         "#range-up", "#range-down", "#range-stop", "#td-pa", "#td-ps", "#td-opt",
         "#un-d", "#un-t", "#match-set", "#bool-child", "#obj-child", "#foreach-cls", "#foreach-inst")
    print("   fp-img fetchpriority attr:", pg.get_attribute("#fp-img", "fetchpriority"))
    for v in (0, 3, -3, 1):
        pg.click(f"#step{v}")
        settle(0.8)
        print(f"[vars] step={v}")
        show(pg, "#range-up", "#range-down", "#range-stop")
    pg.click("#td-assign"); settle()
    pg.click("#un-assign"); settle()
    pg.click("#set-take"); settle()
    print("[vars] after td/un/set")
    show(pg, "#td-pa", "#td-ps", "#td-opt", "#un-d", "#un-t", "#set-got")
    pg.click("#set-take-bad"); settle()
    show(pg, "#set-got")
    pg.click("#reorder"); settle()
    print("[vars] after reorder:"); show(pg, "#match-set")
    pg.click("#other"); settle()
    print("[vars] after other:"); show(pg, "#match-set")
    print("[vars] deltas before")
    ids = ["#d-li", "#d-di", "#d-st", "#d-tu", "#d-nested", "#d-dt", "#d-dec", "#d-color", "#d-pt", "#d-pts", "#d-opt", "#d-summary", "#bool-child", "#obj-child"]
    show(pg, *ids)
    pg.click("#mutate"); settle()
    print("[vars] after mutate"); show(pg, *ids)
    pg.click("#mutate2"); settle()
    print("[vars] after mutate2"); show(pg, *ids)
    pg.click("#bad-assign"); settle()
    print("[vars] after bad-assign"); show(pg, "#d-li", "#d-summary")
    pg.screenshot(path=OUT + "_vars.png", full_page=True)


def do_events(pg):
    pg.goto(URL + "/events")
    wait_text(pg, "#events-heading", "events", 60)
    wait_text(pg, "#shared", "initial", 30)
    settle()
    pg.type("#star-input", "ab")
    settle()
    pg.type("#kw-input", "c")
    settle()
    print("[events] n after typing 3 chars (want 3):", t(pg, "#ev-n"))
    pg.click("#clr-r1"); settle()
    vals = pg.evaluate("() => ['r1','r2','r3'].map(r => document.getElementById('row-'+r).value)")
    print("[events] values after clr-r1 (want ['', 'r2', 'r3']):", vals)
    pg.click("#focus-r1"); settle(0.5)
    print("[events] active after focus-r1:", pg.evaluate("() => document.activeElement && document.activeElement.id"))
    pg.click("#focus-r3"); settle(0.5)
    print("[events] active after focus-r3:", pg.evaluate("() => document.activeElement && document.activeElement.id"))
    pg.click("#focus-var"); settle(0.5)
    print("[events] active after focus-var (target row-r2):", pg.evaluate("() => document.activeElement && document.activeElement.id"))
    pg.click("#script-set"); settle()
    print("[events] shared after script-set:", t(pg, "#shared"))
    pg.click("#script-read"); settle()
    print("[events] retrieved after script-read:", t(pg, "#retrieved"))
    pg.click("#push-echo"); settle()
    print("[events] echoed after push-echo:", t(pg, "#echoed"))
    pg.click("#cond-set"); settle()
    print("[events] condcs after cond-set with flag false (want 0):", t(pg, "#condcs"))
    pg.click("#toggle"); settle()
    pg.click("#cond-set"); settle()
    print("[events] condcs after toggle + cond-set (want 5):", t(pg, "#condcs"))
    pg.click("#events-heading")
    pg.keyboard.press("q"); settle()
    pg.click("#mode-m2"); settle()
    pg.click("#csmode-b"); settle()
    pg.click("#events-heading")
    pg.keyboard.press("w"); settle()
    print("[events] keys (want q:m1:cs-a then w:m2:cs-b):", t(pg, "#keys"))
    pg.screenshot(path=OUT + "_events.png", full_page=True)


def do_memo(pg):
    pg.goto(URL + "/memo")
    wait_text(pg, "#memo-heading", "memo", 60)
    settle(2)
    print("[memo] log after load (want items x,y,z + match-a, no cond-mount):", t(pg, "#memo-log"))
    pg.click("#memo-toggle"); settle()
    print("[memo] after show:", t(pg, "#memo-log"))
    pg.click("#memo-toggle"); settle()
    print("[memo] after hide:", t(pg, "#memo-log"))
    pg.click("#memo-mode-b"); settle()
    print("[memo] after mode b:", t(pg, "#memo-log"))
    pg.click("#memo-add"); settle()
    print("[memo] after add w:", t(pg, "#memo-log"))


def do_grid(pg):
    pg.goto(URL + "/grid")
    wait_text(pg, "#grid-heading", "grid", 60)
    settle(2)
    pg.screenshot(path=OUT + "_grid_before.png")
    canvas = pg.locator("canvas").first
    box = canvas.bounding_box()
    print("[grid] canvas box:", box)
    # click the first data cell of column 'name' (row 0): header ~36px high, rows ~34px
    pg.mouse.click(box["x"] + 60, box["y"] + 36 + 17)
    settle(0.5)
    pg.keyboard.press("Delete")
    settle(1.5)
    print("[grid] deleted selection:", t(pg, "#grid-deleted"))
    print("[grid] edits:", t(pg, "#grid-edits"))
    pg.screenshot(path=OUT + "_grid_after.png")


def do_block(pg):
    pg.goto(URL + "/block")
    wait_text(pg, "#block-heading", "block", 60)
    settle()
    for b, wait in (("#slow-app", 2), ("#import-slow", 2.5), ("#import-slow", 1), ("#pkg", 2), ("#pkg", 2), ("#gc", 12), ("#gc", 6), ("#gc-sleep", 4)):
        pg.click(b)
        settle(wait)
        print(f"[block] after {b}: msg={t(pg, '#block-msg')!r} pkg={t(pg, '#pkg-calls')}")


def do_queue(pg):
    pg.goto(URL + "/queue")
    wait_text(pg, "#queue-heading", "queue", 60)
    settle()
    pg.click("#q-arm"); settle()
    print("[queue] armed:", t(pg, "#q-armed"))
    pg.reload()
    wait_text(pg, "#queue-heading", "queue", 60)
    settle(3)
    print("[queue] ticks after 3s of backlog:", t(pg, "#q-ticks"))
    pg.reload()
    wait_text(pg, "#queue-heading", "queue", 60)
    settle(2)
    a = t(pg, "#q-ticks")
    settle(2)
    b = t(pg, "#q-ticks")
    print(f"[queue] ticks after reload: {a} -> {b} (should stop growing: backlog cancelled)")
    pg.click("#q-bump"); settle(1.5)
    pg.click("#q-bump"); settle(1.5)
    print("[queue] n after 2 bumps (want 2):", t(pg, "#q-n"))


with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "s1")
    pg = ctx.new_page()
    for name in PAGES:
        try:
            globals()[f"do_{name}"](pg)
        except Exception as e:  # noqa: BLE001
            print(f"[{name}] DRIVER EXC {type(e).__name__}: {e}")
    print("bad responses:", [(r["status"], r["url"]) for r in rec.requests if r["status"] >= 400])
    print("failed:", rec.failed[:10])
    print("console:")
    for m in rec.console:
        if any(s in m for s in ("Hey developer", "[vite]", "DevTools", "Disconnect websocket on page navigation")):
            continue
        print("   ", m[:500])
    b.close()
