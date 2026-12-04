"""D1: fresh profile storage/cookies/session exchange + continuity (reload, nav, back/fwd, tabs, fresh ctx).

usage: python d1_fresh_continuity.py <frontend_url> <out.json> [server_log]
"""

import sys
import time

from qa import Rec, dump, launch, scan_token, storage, sync_playwright, token_of, wait_text

URL, OUT = sys.argv[1], sys.argv[2]
LOG = sys.argv[3] if len(sys.argv) > 3 else None
res = {"url": URL, "checks": {}}
C = res["checks"]

with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    rec = Rec(ctx, "ctx1")
    p1 = ctx.new_page()
    p1.goto(URL)
    C["first_count"] = wait_text(p1, "#count", "0")
    time.sleep(3)
    res["fresh_storage"] = storage(p1)
    t1 = token_of(p1)
    res["token1"] = t1
    p1.click("#inc"); time.sleep(0.2); p1.click("#inc"); time.sleep(0.2); p1.click("#inc")
    C["after_inc"] = wait_text(p1, "#count", "3")
    p1.fill("#noteinput", "alpha")
    C["note"] = wait_text(p1, "#note", "alpha")
    p1.click("#tick")
    C["ticks"] = wait_text(p1, "#ticks", "5", 10)
    p1.reload()
    C["reload_count"] = wait_text(p1, "#count", "3", 15)
    C["reload_note"] = wait_text(p1, "#note", "alpha", 5)
    C["reload_token_same"] = token_of(p1) == t1
    p1.click("#tolink")
    C["nav_other"] = wait_text(p1, "#ocount", "3", 10)
    p1.go_back()
    C["back_count"] = wait_text(p1, "#count", "3", 10)
    p1.go_forward()
    C["fwd_other"] = wait_text(p1, "#ocount", "3", 10)
    p1.click("#oinc")
    C["other_inc"] = wait_text(p1, "#ocount", "4", 10)
    p1.go_back()
    C["back_after_inc"] = wait_text(p1, "#count", "4", 10)
    # direct navigation (full load) to /other
    p1.goto(URL.rstrip("/") + "/other")
    C["direct_other"] = wait_text(p1, "#ocount", "4", 15)
    C["direct_token_same"] = token_of(p1) == t1
    p1.goto(URL)
    wait_text(p1, "#count", "4", 15)
    # new tab in the same context
    p2 = ctx.new_page()
    p2.goto(URL)
    C["newtab_count"] = wait_text(p2, "#count", None, 15)
    time.sleep(1.5)
    C["newtab_count_settled"] = wait_text(p2, "#count", None, 2)
    t2 = token_of(p2)
    C["newtab_token_same"] = t2 == t1
    p2.click("#inc")
    time.sleep(1)
    C["newtab_after_inc"] = wait_text(p2, "#count", None, 3)
    C["tab1_after_tab2_inc"] = wait_text(p1, "#count", None, 3)
    # window.open from tab1 (opener relationship copies sessionStorage in Chromium)
    with ctx.expect_page() as pinfo:
        p1.evaluate(f"() => window.open({URL!r}, '_blank')")
    p3 = pinfo.value
    p3.wait_for_load_state()
    C["windowopen_count"] = wait_text(p3, "#count", None, 15)
    time.sleep(1.5)
    C["windowopen_count_settled"] = wait_text(p3, "#count", None, 2)
    C["windowopen_token_same"] = token_of(p3) == t1
    p3.close()
    # close tab1 and reopen in same context
    p1.close()
    p4 = ctx.new_page()
    p4.goto(URL)
    time.sleep(2)
    C["reopen_count"] = wait_text(p4, "#count", None, 15)
    C["reopen_token_same"] = token_of(p4) == t1
    res["cookies_end_ctx1"] = ctx.cookies()
    # raw HTML and DOM scans for the token
    html_raw = p4.request.get(URL).text()
    dom = p4.content()
    # fresh context
    ctx2 = b.new_context()
    rec2 = Rec(ctx2, "ctx2")
    q = ctx2.new_page()
    q.goto(URL)
    C["fresh_ctx_count"] = wait_text(q, "#count", None, 15)
    time.sleep(1.5)
    C["fresh_ctx_count_settled"] = wait_text(q, "#count", None, 2)
    C["fresh_ctx_token_differs"] = token_of(q) != t1
    log_text = open(LOG).read() if LOG else ""
    res["token_hits"] = scan_token(
        t1, rec, [("raw_html", html_raw), ("dom", dom), ("server_log", log_text)]
    )
    res["session_requests"] = [r for r in rec.requests + rec2.requests if "/_reflex/session" in r["url"]]
    res["ws_urls"] = [w["url"] for w in rec.ws + rec2.ws]
    res["non2xx"] = [r for r in rec.requests + rec2.requests if r["status"] >= 400]
    res["failed"] = rec.failed + rec2.failed
    res["console"] = rec.console + rec2.console
    ctx2.close()
    ctx.close()
    b.close()

dump(OUT, res)
for k, v in C.items():
    print(f"{k}: {v}")
print("token_hits:", res["token_hits"])
print("ws_urls:", res["ws_urls"][:3])
print("session_requests:", [(r["method"], r["status"]) for r in res["session_requests"]])
print("non2xx:", [(r["url"], r["status"]) for r in res["non2xx"]])
print("console:", [c for c in res["console"] if "Hey developer" not in c and "vite" not in c and "DevTools" not in c][:20])
fs = res["fresh_storage"]
print("fresh LS:", fs["ls"])
print("fresh SS:", fs["ss"])
print("doc.cookie:", fs["doc_cookie"])
for c in fs["cookies"]:
    print("cookie:", {k: c[k] for k in ("name", "domain", "path", "httpOnly", "secure", "sameSite", "expires")}, "partitionKey" in c and c.get("partitionKey"))
