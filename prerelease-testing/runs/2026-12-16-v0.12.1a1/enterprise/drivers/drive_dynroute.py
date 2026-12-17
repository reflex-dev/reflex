"""Visit / and /post/7 (direct + client nav) of the dynroute repro. usage: drive_dynroute.py <base> <label>"""
import json, sys, time
from playwright.sync_api import sync_playwright
assert "/envs/driver/" in sys.executable, sys.executable
U, L = sys.argv[1].rstrip("/"), sys.argv[2]
res = {"label": L, "console": [], "page_errors": [], "bad": []}
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:200]}"))
    pg.on("pageerror", lambda e: res["page_errors"].append(str(e)[:200]))
    pg.on("response", lambda r: r.status >= 400 and res["bad"].append(f"{r.status} {r.url[:120]}"))
    try:
        pg.goto(U + "/post/7", timeout=30000); pg.wait_for_selector("#title", timeout=30000); time.sleep(1.5)
        res["direct"] = pg.inner_text("#title")
        pg.goto(U + "/"); pg.wait_for_selector("#lnk", timeout=30000); time.sleep(1); pg.click("#lnk"); pg.wait_for_selector("#title", timeout=15000); time.sleep(1.5)
        res["nav"] = pg.inner_text("#title")
    except Exception as e:
        res["error"] = repr(e)[:300]
    pg.screenshot(path=f"{sys.path[0]}/../shots/dynroute-{L}.png"); b.close()
print(json.dumps(res))
print(("[PASS] " if res.get("direct") == "post 7" and res.get("nav") == "post 7" else "[FAIL] ") + f"dynroute {L}: direct={res.get('direct')!r} nav={res.get('nav')!r}")
