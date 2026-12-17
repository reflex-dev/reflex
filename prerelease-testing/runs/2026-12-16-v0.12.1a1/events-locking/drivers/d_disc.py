"""#6126 in the browser (/disc): which disconnect watchers fire on close / reload / navigation / socket drop / shared token.

FP=<port> TAG=<label> EVLOCK_OUT=<dir the server logs to>. Reads <EVLOCK_OUT>/disc.log written by the app.
"""
import json, os, time
from drv import *

TAG = os.environ.get("TAG", "new")
LOG = os.path.join(os.environ["EVLOCK_OUT"], "disc.log")
CYCLES = int(os.environ.get("CYCLES", "25"))
WS_HOOK = """
(() => { const O = window.WebSocket; window.__ws = [];
  window.WebSocket = new Proxy(O, { construct(t, a) { const w = new t(...a); window.__ws.push(w); return w; } }); })();
"""
res = {}


def lines(since=0):
    if not os.path.exists(LOG):
        return []
    return [json.loads(l) for l in open(LOG).read().splitlines()][since:]


def mark():
    return len(lines())


def ev(since, settle=2.0):
    time.sleep(settle)
    return [(l["what"], l.get("sid", "")[-6:], l.get("already", l.get("passes", ""))) for l in lines(since)]


def stats(page):
    page.click("#get_stats"); page.wait_for_timeout(500)
    return json.loads(txt(page, "#stats") or "{}")


def arm(page, *btns):
    before = int(txt(page, "#armed"))
    for b_ in btns:
        page.click(f"#{b_}")
    page.wait_for_timeout(800)
    return int(txt(page, "#armed")) - before


with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    ctx.add_init_script(WS_HOOK)
    rec = Rec()

    def open_tab(tag):
        pg = ctx.new_page(); rec.attach(pg, tag)
        pg.goto(BASE + "/disc"); wait_hydrated(pg)
        return pg

    # baseline stats from a control tab that stays open throughout
    ctl = open_tab("ctl")
    res["stats0"] = stats(ctl)

    # A: close the tab
    pg = open_tab("A"); m = mark()
    res["A armed"] = arm(pg, "watch_token", "watch_sid", "watch_loop")
    pg.wait_for_timeout(1000); ticks = txt(pg, "#ticks")
    res["A before close"] = ev(m, 0.2); m = mark()
    pg.close()
    res["A after tab close"] = ev(m); res["A ticks seen"] = ticks

    # B: reload
    pg = open_tab("B"); m = mark()
    arm(pg, "watch_token", "watch_sid", "watch_loop"); sid1 = txt(pg, "#sid"); tok1 = txt(pg, "#tok"); m = mark()
    pg.reload(); wait_hydrated(pg)
    res["B after reload"] = ev(m); res["B same token after reload"] = txt(pg, "#tok") == tok1; res["B new sid"] = txt(pg, "#sid") != sid1
    m = mark(); arm(pg, "watch_token")
    res["B re-armed after reload"] = ev(m, 0.5)
    pg.close(); time.sleep(1)

    # C: client-side navigation keeps the socket
    pg = open_tab("C"); m = mark()
    arm(pg, "watch_token", "watch_sid", "watch_loop"); m = mark()
    pg.click("#nav_lock"); pg.wait_for_url("**/lock"); pg.wait_for_timeout(1500)
    res["C after client-side nav (expect nothing)"] = ev(m, 1.0); m = mark()
    pg.goto(BASE + "/click"); wait_hydrated(pg)
    res["C after full navigation"] = ev(m); pg.close(); time.sleep(1)

    # D: the websocket drops and the client reconnects with the same token
    pg = open_tab("D"); m = mark()
    arm(pg, "watch_token", "watch_sid", "watch_loop"); sid1 = txt(pg, "#sid"); tok1 = txt(pg, "#tok"); m = mark()
    nws = pg.evaluate("() => { const n = window.__ws.length; window.__ws.forEach(w => w.close()); return n; }")
    pg.wait_for_timeout(4000)
    res["D sockets closed"] = nws
    res["D after socket drop"] = ev(m, 0.5)
    res["D reconnected same token"] = txt(pg, "#tok") == tok1
    m = mark(); res["D re-arm count"] = arm(pg, "watch_token", "watch_sid")
    res["D re-armed"] = ev(m, 0.5); sid2 = txt(pg, "#sid"); res["D sid changed in page"] = sid2 != sid1
    m = mark(); pg.close(); res["D close after re-arm"] = ev(m)

    # E: a second tab with the first tab's sessionStorage (same client token), as a duplicated tab has
    pg = open_tab("E1"); m = mark()
    arm(pg, "watch_token", "watch_sid"); tok1 = txt(pg, "#tok")
    store = pg.evaluate("() => Object.fromEntries(Object.entries(sessionStorage))")
    pg2 = ctx.new_page(); rec.attach(pg2, "E2")
    pg2.add_init_script("(() => { const s = %s; for (const [k, v] of Object.entries(s)) sessionStorage.setItem(k, v); })();" % json.dumps(store))
    m = mark(); pg2.goto(BASE + "/disc"); wait_hydrated(pg2); pg2.wait_for_timeout(1500)
    res["E tab2 token == tab1 token"] = txt(pg2, "#tok") == tok1
    res["E after duplicate tab opens"] = ev(m, 0.5); m = mark()
    arm(pg2, "watch_token", "watch_sid"); res["E tab2 armed"] = ev(m, 0.3); m = mark()
    # is tab1 still live?
    pg.click("#get_stats"); pg.wait_for_timeout(600); res["E tab1 still answers"] = bool(txt(pg, "#stats"))
    pg2.close(); res["E after tab2 closes (tab1 open)"] = ev(m); m = mark()
    pg.close(); res["E after tab1 closes"] = ev(m)

    # F: leak check
    res["stats before cycles"] = stats(ctl)
    m = mark()
    for i in range(CYCLES):
        pg = ctx.new_page(); pg.goto(BASE + "/disc"); wait_hydrated(pg)
        arm(pg, "watch_token", "watch_sid", "watch_loop")
        if i % 2:
            pg.reload(); wait_hydrated(pg)
        pg.close()
    time.sleep(3)
    got = [l["what"] for l in lines(m)]
    res["F cycles"] = {w: got.count(w) for w in sorted(set(got))}
    res["stats after cycles"] = stats(ctl)
    res["_capture"] = rec.summary()
    b.close()
out(f"disc-{TAG}.json", res)
for k, v in res.items():
    print(k, "=>", json.dumps(v)[:600])
