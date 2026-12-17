"""Load <base>/post/<pid> directly, then client-navigate from / to /post/7; capture console, page errors, HTTP >= 400.

usage: drive_dynroute.py <base> <label> <pid> <shots_dir>   (JSON on stdout, then one RESULT line)
"""
import json, sys, time
from playwright.sync_api import sync_playwright
assert "/envs/" in sys.executable, sys.executable
U, L, PID, SHOTS = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3], sys.argv[4]
res = {"label": L, "console": [], "page_errors": [], "bad": []}
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:200]}"))
    pg.on("pageerror", lambda e: res["page_errors"].append(str(e)[:200]))
    pg.on("response", lambda r: r.status >= 400 and res["bad"].append(f"{r.status} {r.url[:120]}"))
    try:
        pg.goto(f"{U}/post/{PID}", timeout=60000); pg.wait_for_selector("#title", timeout=60000); time.sleep(2)
        res["direct"] = pg.inner_text("#title")
        pg.screenshot(path=f"{SHOTS}/dynroute-{L}-direct.png")
        pg.goto(U + "/"); pg.wait_for_selector("#lnk", timeout=30000); time.sleep(1); pg.click("#lnk"); pg.wait_for_selector("#title", timeout=15000); time.sleep(2)
        res["nav7"] = pg.inner_text("#title")
    except Exception as e:
        res["error"] = repr(e)[:300]
    b.close()
print(json.dumps(res, indent=1))
print(f"RESULT {L}: direct={res.get('direct')!r} nav7={res.get('nav7')!r} page_errors={len(res['page_errors'])} http>=400={len(res['bad'])} error={res.get('error')}")
