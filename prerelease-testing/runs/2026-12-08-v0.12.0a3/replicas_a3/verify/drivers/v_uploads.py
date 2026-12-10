"""Verifier upload probe: N uploads from one tab, statuses via a CDP Network listener (not the explorer's qa.Rec).

usage: python v_uploads.py <url> <file> [N] [--reloads K]
Fresh context; waits 3 s after the page shows #count; reloads K times (2 s settle each); then N uploads (1.5 s apart).
Reports per upload: /_upload status and 403 response body, #uploaded text, the tab's client token, plus dialogs, page text
containing 'session', console lines. Prints one JSON object.
"""

import collections
import json
import sys
import time

from playwright.sync_api import sync_playwright

URL, F = sys.argv[1], sys.argv[2]
N = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else 6
K = int(sys.argv[sys.argv.index("--reloads") + 1]) if "--reloads" in sys.argv else 0
out = {"url": URL, "reloads": K}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    pg = ctx.new_page()
    console, dialogs, ups, bodies = [], [], {}, {}
    pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"))
    pg.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
    cdp = ctx.new_cdp_session(pg)
    cdp.send("Network.enable")
    order = []

    def req(e):
        if "/_upload" in e["request"]["url"]:
            order.append(e["requestId"])
            ups[e["requestId"]] = None

    def resp(e):
        if e["requestId"] in ups:
            ups[e["requestId"]] = e["response"]["status"]

    def fin(e):
        if e["requestId"] in ups and ups[e["requestId"]] != 200:
            try:
                bodies[e["requestId"]] = cdp.send("Network.getResponseBody", {"requestId": e["requestId"]})["body"][:300]
            except Exception as ex:  # noqa: BLE001
                bodies[e["requestId"]] = f"<{ex}>"[:120]

    cdp.on("Network.requestWillBeSent", req)
    cdp.on("Network.responseReceived", resp)
    cdp.on("Network.loadingFinished", fin)

    def token():
        ss = pg.evaluate("() => Object.fromEntries(Object.entries(sessionStorage))")
        return next((v for k, v in ss.items() if k.endswith(":token")), None)

    pg.goto(URL)
    pg.wait_for_selector("#count")
    pg.wait_for_timeout(3000)
    for _ in range(K):
        pg.reload()
        pg.wait_for_selector("#count")
        pg.wait_for_timeout(2000)
    res = []
    for i in range(N):
        n0 = len(order)
        pg.set_input_files("#up1 input[type=file]", F)
        pg.click("#send")
        pg.wait_for_timeout(1500)
        mine = order[n0:]
        res.append({"status": [ups[r] for r in mine], "body": [bodies.get(r) for r in mine if r in bodies],
                    "uploaded": pg.inner_text("#uploaded").strip(), "token": (token() or "")[:8]})
    out["uploads"] = res
    out["statuses"] = [r["status"] for r in res]
    out["dialogs"] = dialogs
    out["session_text_on_page"] = [t for t in pg.inner_text("body").split("\n") if "session" in t.lower()]
    out["cookies"] = sorted(c["name"] for c in ctx.cookies())
    out["console"] = dict(collections.Counter(m[:200] for m in console if "Hey developer" not in m))
    print(json.dumps(out, indent=1))
    b.close()
