"""Drive the reflex-examples `basic_crud` app (api_transformer=FastAPI router + SQLModel + background reload task).

Usage: drive_crud.py <url> <outdir> <tag> <backend_url> [code_suffix]
Flows: list loads (on_load -> yield background task), POST via the UI query form (rx.select method, textarea body,
Send -> state handler calls the app's own /products API with httpx) -> status 200 -> background task picks up
_db_updated and re-lists; GET list; PUT; GET one; DELETE; direct HTTP calls to the API routes from outside;
reload keeps the list.
"""
import json
import re
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from harness import CHROMIUM, Run, guard_driver_python, wait_for  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402

guard_driver_python()
URL, OUT, TAG, BACKEND = sys.argv[1:5]
SUFFIX = sys.argv[5] if len(sys.argv) > 5 else TAG
run = Run(TAG, OUT)
CODE = f"QA-{SUFFIX}"


def found(page):
    m = re.search(r"(\d+)\s*products found", page.inner_text("body"))
    return int(m.group(1)) if m else None


def status(page):
    m = re.search(r"Status:\s*(\d*)", page.inner_text("body"))
    return m.group(1) if m else None


def response_text(page):
    return page.locator("pre").last.inner_text() if page.locator("pre").count() else ""


def send(page, method, url, body=None):
    page.get_by_role("combobox").click()
    page.get_by_role("option", name=method, exact=True).click()
    time.sleep(0.3)
    inp = page.locator("input").first
    inp.fill(url)
    if body is not None:
        page.locator("textarea").fill(body)
    time.sleep(0.4)
    before = len(run.ws)
    page.get_by_role("button", name="Send").click()
    wait_for(lambda: any(f["dir"] == "in" and "response_code" in f.get("payload", "") for f in run.ws[before:]), 10)
    time.sleep(0.5)
    return status(page), response_text(page)


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROMIUM)
    page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
    run.attach(page, "main")
    page.goto(URL, wait_until="load")
    # wait for the hydrate delta carrying the product list (the heading renders "0 products found" before hydration)
    wait_for(lambda: any(f["dir"] == "in" and "total_rx_state_" in f.get("payload", "") for f in run.ws), 40)
    time.sleep(0.5)
    ok = wait_for(lambda: found(page) is not None, 40)
    n0 = found(page)
    run.check("load: '<N> products found' heading (on_load + yield bg task)", bool(ok), n0)
    run.shot(page, "01_loaded")

    body = json.dumps({"code": CODE, "label": "QA label", "image": "/favicon.ico", "quantity": 3,
                       "category": "qa", "seller": "s", "sender": "t"})
    st, resp = send(page, "POST", "products", body)
    run.check("POST via UI: status 200, response \"OK\"", st == "200" and '"OK"' in resp, f"status={st} resp={resp[:200]}")
    ok = wait_for(lambda: found(page) == (n0 or 0) + 1 and f"({CODE})" in page.inner_text("body"), 12)
    run.check("POST via UI: background reload task re-lists the new product (_db_updated computed var)", bool(ok),
              f"found={found(page)}")
    run.shot(page, "02_posted")

    st, resp = send(page, "GET", "products")
    try:
        items = json.loads(resp)
        mine = [i for i in items if i.get("code") == CODE]
    except Exception as e:  # noqa: BLE001
        items, mine = None, []
        run.notes["get_parse_error"] = str(e)
    run.check("GET list via UI: JSON list includes the product", st == "200" and len(mine) == 1, f"status={st} n={len(items or [])}")
    pid = mine[0]["id"] if mine else None
    run.notes["product"] = mine[0] if mine else None

    st, resp = send(page, "PUT", f"products/{pid}", json.dumps({"label": "QA edited"}))
    run.check("PUT via UI: status 200", st == "200", f"status={st} resp={resp[:200]}")
    ok = wait_for(lambda: f"({CODE}) QA edited" in page.inner_text("body"), 12)
    run.check("PUT via UI: list shows edited label", bool(ok))
    st, resp = send(page, "GET", f"products/{pid}")
    run.check("GET one via UI: edited label", st == "200" and "QA edited" in resp, f"status={st} resp={resp[:200]}")

    # direct HTTP calls to the API routes
    with httpx.Client(timeout=10) as c:
        r = c.get(f"{BACKEND}/products")
        run.check("direct GET /products on backend: 200 JSON list", r.status_code == 200 and isinstance(r.json(), list),
                  f"{r.status_code} {r.headers.get('content-type')}")
        r2 = c.get(f"{BACKEND}/products/{pid}")
        run.check("direct GET /products/{id}: 200 + code", r2.status_code == 200 and r2.json().get("code") == CODE, r2.text[:200])
        r3 = c.get(f"{BACKEND}/openapi.json")
        paths = sorted((r3.json().get("paths") or {}).keys()) if r3.status_code == 200 else None
        run.notes["openapi_paths"] = paths
        run.check("direct GET /openapi.json lists the product routes", bool(paths) and "/products" in paths, paths)
        r4 = c.get(f"{BACKEND}/ping")
        run.check("direct GET /ping: 200", r4.status_code == 200, f"{r4.status_code} {r4.text[:50]}")

    st, resp = send(page, "DELETE", f"products/{pid}")
    run.check("DELETE via UI: status 200", st == "200", f"status={st}")
    ok = wait_for(lambda: f"({CODE})" not in page.inner_text("body") and found(page) == n0, 12)
    run.check("DELETE via UI: list no longer shows product", bool(ok), found(page))

    # leave one persistent product for the upgrade check
    keep = f"KEEP-{SUFFIX}"
    st, _ = send(page, "POST", "products", body.replace(CODE, keep))
    wait_for(lambda: f"({keep})" in page.inner_text("body"), 12)
    page.reload(wait_until="load")
    ok = wait_for(lambda: f"({keep})" in page.inner_text("body"), 30)
    run.check("reload: kept product listed after reload", bool(ok), found(page))
    run.notes["listed_codes"] = re.findall(r"\(((?:KEEP|QA)-[^)]*)\)", page.inner_text("body"))
    run.shot(page, "03_reload")
    browser.close()
sys.exit(run.finish())
