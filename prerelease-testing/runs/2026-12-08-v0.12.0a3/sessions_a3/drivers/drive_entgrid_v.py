"""Drive entgrid: / (bump, bg ticker, state grid), /model (infinite ModelWrapper), /ssrm, /coldefs.
Usage: driver/bin/python -I drive_entgrid.py <base_url> <label>   -> out/entgrid-<label>.json, shots/entgrid-<label>-*.png"""
import json, sys, time, os, re
from playwright.sync_api import sync_playwright

assert "/envs/driver/" in sys.executable, sys.executable
U, L = sys.argv[1].rstrip("/"), sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "out"); SHOTS = os.path.join(HERE, "..", "shots")
res = {"label": L, "checks": [], "console": [], "bad_responses": [], "data_requests": [], "page_errors": []}

def check(name, ok, detail=""):
    res["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)[:400]})
    print(("[PASS] " if ok else "[FAIL] ") + name + " " + str(detail)[:300], flush=True)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    pg = ctx.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:300]}"))
    pg.on("pageerror", lambda e: res["page_errors"].append(str(e)[:300]))
    def on_resp(r):
        if r.status >= 400:
            res["bad_responses"].append(f"{r.status} {r.request.method} {r.url[:200]}")
        if "data" in r.url and ("wrapper" in r.url or "model" in r.url or "ssrm" in r.url.lower()):
            try:
                body = r.text()[:200]
            except Exception as e:
                body = f"<{e}>"
            res["data_requests"].append({"url": r.url[:250], "status": r.status, "body": body,
                                         "req_cookie": "cookie" in r.request.all_headers(), "req_origin": r.request.all_headers().get("origin"), "sec_fetch_site": r.request.all_headers().get("sec-fetch-site")})
    pg.on("response", on_resp)
    pg.goto(U + "/")
    pg.wait_for_selector("#counter", timeout=60000)
    time.sleep(2)
    pg.click("#bump"); 
    try:
        pg.wait_for_function("document.querySelector('#counter').innerText === '1'", timeout=10000); check("bump ws", True)
    except Exception as e:
        check("bump ws", False, pg.inner_text("#counter"))
    pg.click("#ticker")
    try:
        pg.wait_for_function("document.querySelector('#note').innerText === 'bg done 5'", timeout=15000); check("bg ticker", True)
    except Exception:
        check("bg ticker", False, pg.inner_text("#note") + " bg=" + pg.inner_text("#bg"))
    hdrs = pg.locator(".ag-header-cell-text").all_inner_texts()
    check("state grid headers on /", hdrs == ["Make", "Price"], hdrs)
    pg.screenshot(path=f"{SHOTS}/entgrid-{L}-index.png")
    for route, gid in (("/model", None), ("/ssrm", None)):
        pg.goto(U + route)
        time.sleep(6)
        names = [t for t in pg.locator(".ag-row .ag-cell[col-id='name']").all_inner_texts() if t.strip()]
        rows = len(names); cells = names[:4]
        loading = pg.locator(".ag-loading, .ag-skeleton-container, .ag-overlay-loading-center").count()
        check(f"{route} rows rendered", rows > 0 and any(c.strip() for c in cells), f"rows={rows} first={cells[:4]} loading_markers={loading}")
        pg.screenshot(path=f"{SHOTS}/entgrid-{L}{route.replace('/', '-')}.png")
    pg.goto(U + "/coldefs"); time.sleep(3)
    hdrs = pg.locator(".ag-header-cell-text").all_inner_texts()
    check("/coldefs direct load headers", hdrs == ["Make", "Price"], hdrs)
    pg.reload(); time.sleep(3)
    hdrs = pg.locator(".ag-header-cell-text").all_inner_texts()
    check("/coldefs reload headers", hdrs == ["Make", "Price"], hdrs)
    res["cookies"] = [{k: c[k] for k in ("name", "domain", "path", "httpOnly", "sameSite")} for c in ctx.cookies()]
    b.close()
json.dump(res, open(f"{OUT}/entgrid-{L}.json", "w"), indent=1)
print("bad_responses:", res["bad_responses"][:10])
print("data_requests:", json.dumps(res["data_requests"][:4], indent=0)[:1500])
print("page_errors:", res["page_errors"][:5])
print("console (non-debug):", [c for c in res["console"] if not c.startswith(("debug", "info"))][:12])
print("cookies:", res["cookies"])
