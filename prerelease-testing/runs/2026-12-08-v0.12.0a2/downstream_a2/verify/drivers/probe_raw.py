"""Verifier: is the data route still enforcing the session after the rxe fix? Browser context A loads <route>, we capture
its grid data request (URL + X-Reflex-Client-Token) and cookies; context B opens / for a second session. Then a raw httpx
client replays A's request: no cookie, A's cookies, B's cookies, only the plain #8132 cookie, only the __Host- cookie.
Usage: driver/bin/python -I probe_raw.py <frontend_url> <route> <out_json>"""
import json, sys, time
import httpx
from playwright.sync_api import sync_playwright

assert "/envs/driver/" in sys.executable, sys.executable
U, ROUTE, OUT = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
res = {"frontend": U, "route": ROUTE}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    def session(path):
        ctx = b.new_context(); pg = ctx.new_page(); reqs = []
        pg.on("request", lambda r: reqs.append(r) if "wrapper-data" in r.url or "ssrm" in r.url.lower() and "data" in r.url else None)
        pg.goto(U + path); time.sleep(8)
        return ctx, reqs
    ctxA, reqsA = session(ROUTE)
    ctxB, _ = session("/")
    r0 = reqsA[0]
    url, tok = r0.url, r0.headers["x-reflex-client-token"]
    res["data_url"] = url
    ck = lambda ctx: {c["name"]: c["value"] for c in ctx.cookies(url)}
    A, B = ck(ctxA), ck(ctxB)
    res["cookie_names_A"] = sorted(A)
    b.close()
def hdr(cookies, origin=None):
    h = {"X-Reflex-Client-Token": tok}
    if origin:
        h["Origin"] = origin
    if cookies:
        h["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    return h
cases = {
    "no_cookie": {},
    "own_cookies": A,
    "other_session_cookies": B,
    "own_plain_only": {k: v for k, v in A.items() if not k.startswith("__Host-")},
    "own_host_only": {k: v for k, v in A.items() if k.startswith("__Host-")},
}
res["cases"] = {}
with httpx.Client(trust_env=False, timeout=20) as c:
    page_origin = U.split("/", 3)[:3]; page_origin = "/".join(page_origin)
    cases["own_plain_only+Origin(page)"] = cases["own_plain_only"]
    cases["own_plain_only+SecFetchSite"] = cases["own_plain_only"]
    for name, cookies in cases.items():
        h = hdr(cookies, page_origin if "+Origin" in name else None)
        if "SecFetch" in name:
            h["Sec-Fetch-Site"] = "same-origin"
        r = c.get(url, headers=h)
        body = r.text
        res["cases"][name] = {"sent": sorted(cookies), "extra_headers": sorted(k for k in h if k not in ("X-Reflex-Client-Token", "Cookie")), "status": r.status_code, "body": body[:160]}
json.dump(res, open(OUT, "w"), indent=1)
print(json.dumps(res, indent=1))
