"""#8166 regression probe in one browser context: two tabs opened at the same moment (cookie adoption race), then backend
restarts driven from outside (same key, then another key), watching tokens, counts, session POSTs and socket connects.

usage: python d_restart_tabs.py <page url> <ctrl dir> <rounds>
After setup it writes <ctrl>/ready0; for round i it waits for <ctrl>/go<i> (the server was restarted), observes 25 s,
prints a line, writes <ctrl>/ready<i>.
"""

import os
import sys
import time

from playwright.sync_api import sync_playwright

URL, CTRL, ROUNDS = sys.argv[1], sys.argv[2], int(sys.argv[3])
os.makedirs(CTRL, exist_ok=True)
t0 = time.time()


def tok(pg):
    ss = pg.evaluate("() => Object.fromEntries(Object.entries(sessionStorage))")
    return next((v for k, v in ss.items() if k.endswith(":token") or k == "token"), None)


def text(pg, sel):
    try:
        return pg.inner_text(sel, timeout=2000)
    except Exception as e:  # noqa: BLE001
        return f"<{type(e).__name__}>"


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    ev = {"session_post": [], "ws": [], "console": [], "bad": []}
    ctx.on("request", lambda r: ev["session_post"].append(round(time.time() - t0, 1)) if "/_reflex/session" in r.url else None)
    ctx.on("response", lambda r: ev["bad"].append(f"{r.status} {r.request.method} {r.url}") if r.status >= 400 and "favicon" not in r.url else None)
    tabs = [ctx.new_page(), ctx.new_page()]
    for i, pg in enumerate(tabs):
        pg.on("console", lambda m, i=i: ev["console"].append(f"t{i} [{m.type}] {m.text[:220]}"))
        pg.on("websocket", lambda ws: ev["ws"].append(round(time.time() - t0, 1)))
    # open both tabs at once: neither has a cookie yet, so both get a credential and race to exchange it
    for pg in tabs:
        pg.goto(URL, wait_until="commit")
    for pg in tabs:
        pg.wait_for_selector("#count", timeout=30000)
    time.sleep(5)
    for pg, n in zip(tabs, (3, 5)):
        for _ in range(n):
            pg.click("#inc")
            time.sleep(0.2)
    time.sleep(2)
    toks = [tok(pg) for pg in tabs]
    print(f"setup: counts {text(tabs[0], '#count')}/{text(tabs[1], '#count')} (want 3/5) tokens differ: {toks[0] != toks[1]} "
          f"cookies: {[(c['name'], c['value'][:10]) for c in ctx.cookies()]}", flush=True)
    for pg in tabs:
        pg.reload()
    time.sleep(5)
    print(f"after reload: {text(tabs[0], '#count')}/{text(tabs[1], '#count')} tokens kept: {[tok(pg) == t for pg, t in zip(tabs, toks)]}", flush=True)
    open(os.path.join(CTRL, "ready0"), "w").close()
    for r in range(1, ROUNDS + 1):
        while not os.path.exists(os.path.join(CTRL, f"go{r}")):
            time.sleep(0.5)
        n_post, n_ws = len(ev["session_post"]), len(ev["ws"])
        time.sleep(25)
        cookies = [(c["name"], c["value"][:10]) for c in ctx.cookies()]
        print(f"round {r}: counts {text(tabs[0], '#count')}/{text(tabs[1], '#count')} tokens kept: "
              f"{[tok(pg) == t for pg, t in zip(tabs, toks)]} session POSTs +{len(ev['session_post']) - n_post} "
              f"ws +{len(ev['ws']) - n_ws} cookies {cookies}", flush=True)
        for pg in tabs:
            pg.click("#inc")
        time.sleep(1)
        print(f"round {r} after inc: {text(tabs[0], '#count')}/{text(tabs[1], '#count')}", flush=True)
        open(os.path.join(CTRL, f"ready{r}"), "w").close()
    print("session POST times:", ev["session_post"])
    print("ws opens:", ev["ws"])
    print("bad:", ev["bad"])
    print("console:", [m for m in ev["console"] if "Hey developer" not in m and "DevTools" not in m])
    ctx.close()
    b.close()
