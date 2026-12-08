"""D3: present tab A's client token from other browser contexts; save A's token/cookie/frames for the raw socket client.

usage: python d3_steal_browser.py <frontend_url> <backend_ws_url e.g. ws://localhost:8140/_event> <out.json>
"""

import json
import sys
import time

from qa import Rec, dump, launch, storage, sync_playwright, token_of, wait_text

URL, WSURL, OUT = sys.argv[1:4]
KEY = f"reflex:{WSURL}:token"
SECRET = "secretA-" + str(int(time.time()))
res = {"checks": {}, "secret": SECRET}
C = res["checks"]


def frames_have(rec, s):
    return [f[:160] for w in rec.ws for f in w["recv"] if s in f]


with sync_playwright() as p:
    b = launch(p)
    ca = b.new_context()
    ra = Rec(ca, "A")
    pa = ca.new_page()
    pa.goto(URL)
    wait_text(pa, "#count", "0")
    time.sleep(2)
    for _ in range(5):
        pa.click("#inc"); time.sleep(0.15)
    pa.fill("#noteinput", SECRET)
    C["A_count"] = wait_text(pa, "#count", "5")
    C["A_note"] = wait_text(pa, "#note", SECRET)
    ta = token_of(pa)
    res["tokenA"] = ta
    res["cookiesA"] = ca.cookies()
    res["connect_frames"] = [f for w in ra.ws for f in w["sent"] if f.startswith("40/_event")][:1]
    res["event_frames"] = [f for w in ra.ws for f in w["sent"] if f.startswith("42/_event")][:2]
    # close A's tab so the duplicate-tab check (token linked to a live sid) cannot mask the session check
    pa.close()
    time.sleep(1)

    # B1: brand-new context (no cookie) whose sessionStorage holds A's token before the app boots
    cb = b.new_context()
    rb = Rec(cb, "B1")
    cb.add_init_script(f"if (!sessionStorage.getItem('qa_done')) {{ sessionStorage.setItem({KEY!r}, {ta!r}); sessionStorage.setItem('qa_done','1'); }}")
    pb = cb.new_page()
    pb.goto(URL)
    time.sleep(3)
    C["B1_count"] = wait_text(pb, "#count", None, 5)
    C["B1_note"] = wait_text(pb, "#note", None, 2)
    C["B1_token_changed"] = token_of(pb) != ta
    C["B1_frames_with_secret"] = frames_have(rb, SECRET)
    pb.click("#inc"); time.sleep(1)
    C["B1_after_inc"] = wait_text(pb, "#count", None, 2)
    res["B1_console"] = rb.console

    # B2: context with its OWN valid session cookie, then swap in A's token and reload
    cc = b.new_context()
    rc = Rec(cc, "B2")
    pc = cc.new_page()
    pc.goto(URL)
    wait_text(pc, "#count", "0")
    time.sleep(2)
    own = token_of(pc)
    pc.evaluate(f"() => sessionStorage.setItem({KEY!r}, {ta!r})")
    pc.reload()
    time.sleep(3)
    C["B2_count"] = wait_text(pc, "#count", None, 5)
    C["B2_note"] = wait_text(pc, "#note", None, 2)
    t2 = token_of(pc)
    C["B2_token_changed_from_A"] = t2 != ta
    C["B2_token_vs_own"] = "own" if t2 == own else "new"
    C["B2_frames_with_secret"] = frames_have(rc, SECRET)
    res["B2_console"] = rc.console

    # B3: A's own cookie copied into another context + A's token => should be accepted (positive control: cookie+token = full credential)
    cd = b.new_context()
    rd = Rec(cd, "B3")
    cd.add_cookies([{k: c[k] for k in ("name", "value", "domain", "path", "httpOnly", "secure", "sameSite", "expires") if k in c} | ({"partitionKey": c["partitionKey"]} if c.get("partitionKey") else {}) for c in res["cookiesA"]])
    cd.add_init_script(f"if (!sessionStorage.getItem('qa_done')) {{ sessionStorage.setItem({KEY!r}, {ta!r}); sessionStorage.setItem('qa_done','1'); }}")
    pd = cd.new_page()
    pd.goto(URL)
    time.sleep(3)
    C["B3_cookie_and_token_count"] = wait_text(pd, "#count", None, 5)
    C["B3_token_same"] = token_of(pd) == ta
    res["A_console"] = ra.console
    for c in (ca, cb, cc, cd):
        c.close()
    b.close()

dump(OUT, res)
for k, v in C.items():
    print(f"{k}: {v}")
print("consoles:", res["B1_console"][-5:], res["B2_console"][-5:])
