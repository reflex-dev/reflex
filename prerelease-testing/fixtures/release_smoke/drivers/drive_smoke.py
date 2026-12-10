"""Drive the smoke app: click x3, reload keeps count, nav keeps count, second context starts at 0.
Usage: driver/bin/python -I drive_smoke.py <base_url> <label> <out_dir>"""
import json, sys, time
from playwright.sync_api import sync_playwright

U, L, OUT = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
res = {"label": L, "checks": [], "console": [], "page_errors": [], "bad_responses": []}


def check(name, ok, detail=""):
    res["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)[:200]})
    print(("[PASS] " if ok else "[FAIL] ") + name + " " + str(detail)[:200], flush=True)


def wait_text(pg, sel, val, timeout=20000):
    try:
        pg.wait_for_function("([s, v]) => document.querySelector(s) && document.querySelector(s).innerText.trim() === v", arg=[sel, val], timeout=timeout)
        return True
    except Exception:
        return False


def hook(pg):
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:300]}") if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: res["page_errors"].append(str(e)[:400]))
    pg.on("response", lambda r: res["bad_responses"].append(f"{r.status} {r.url[:150]}") if r.status >= 400 else None)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context(); pg = ctx.new_page(); hook(pg)
    pg.goto(U + "/", timeout=120000)
    pg.wait_for_selector("#count", timeout=120000)
    check("page renders, count 0", wait_text(pg, "#count", "0", 60000), pg.inner_text("#count"))
    for _ in range(3):
        pg.click("#inc"); time.sleep(0.3)
    check("3 clicks -> 3", wait_text(pg, "#count", "3"), pg.inner_text("#count"))
    check("markdown renders bold", pg.locator("strong", has_text="bold").count() == 1)
    pg.reload(); pg.wait_for_selector("#count", timeout=60000)
    check("reload keeps state (3)", wait_text(pg, "#count", "3"), pg.inner_text("#count"))
    pg.click("#inc")
    check("click after reload -> 4", wait_text(pg, "#count", "4"), pg.inner_text("#count"))
    pg.click("#lnk-other"); pg.wait_for_selector("#other", timeout=20000)
    check("client nav keeps state (4)", wait_text(pg, "#count2", "4"), pg.inner_text("#count2"))
    pg.goto(U + "/other"); pg.wait_for_selector("#other", timeout=60000)
    check("direct load /other keeps state (4)", wait_text(pg, "#count2", "4"), pg.inner_text("#count2"))
    pg.click("#lnk-back"); pg.wait_for_selector("#count", timeout=20000)
    ctx2 = b.new_context(); pg2 = ctx2.new_page(); hook(pg2)
    pg2.goto(U + "/"); pg2.wait_for_selector("#count", timeout=60000)
    check("new browser context starts at 0", wait_text(pg2, "#count", "0"), pg2.inner_text("#count"))
    pg2.click("#inc")
    check("ctx2 click -> 1, ctx1 still 4", wait_text(pg2, "#count", "1") and wait_text(pg, "#count", "4"), f"{pg2.inner_text('#count')} / {pg.inner_text('#count')}")
    b.close()
noise = ("Download the React DevTools", "[vite]")
res["console"] = [c for c in res["console"] if not any(n in c for n in noise)]
json.dump(res, open(f"{OUT}/smoke-{L}.json", "w"), indent=1)
print("page_errors:", res["page_errors"]); print("bad:", res["bad_responses"]); print("console err/warn:", res["console"][:10])
print(f"RESULT {L}: {sum(c['ok'] for c in res['checks'])}/{len(res['checks'])} pass")
