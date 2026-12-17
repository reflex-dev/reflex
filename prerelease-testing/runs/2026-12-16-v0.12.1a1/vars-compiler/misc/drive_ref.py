import json, sys, time
from playwright.sync_api import sync_playwright
base = sys.argv[1]; con = []; bad = []; res = {}
def outs(pg):
    return {k: pg.text_content(f"#out-{k}") for k in ["static", "stateful", "late", "never", "memo"]}
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    pg.on("console", lambda m: con.append(f"{m.type}: {m.text[:200]}"))
    pg.on("pageerror", lambda e: con.append(f"pageerror: {e}"))
    pg.on("response", lambda r: r.status >= 400 and bad.append(f"{r.status} {r.url}"))
    pg.goto(base + "/", wait_until="networkidle"); time.sleep(2)
    res["initial"] = outs(pg); res["js_repr"] = pg.text_content("#js-repr")
    pg.click("#toggle"); time.sleep(1); res["after_show"] = outs(pg)
    pg.fill("#stateful-input", "typed"); time.sleep(1); res["after_type"] = outs(pg)
    pg.click("#toggle"); time.sleep(1); res["after_hide"] = outs(pg)
    pg.click("#toggle"); time.sleep(1); res["after_reshow"] = outs(pg)
    pg.goto(base + "/other", wait_until="networkidle"); time.sleep(1); pg.click("#back"); time.sleep(2); res["after_nav"] = outs(pg)
    pg.goto(base + "/memo-map", wait_until="networkidle"); time.sleep(1.5); res["memo_map"] = [pg.text_content("#memo-map"), pg.text_content("#memo-map2")]
    pg.click("#flip"); time.sleep(1); res["memo_map"] += [pg.text_content("#memo-map"), pg.text_content("#memo-map2")]
    b.close()
res["console"] = [c for c in con if not any(x in c for x in ("Hey developer", "[vite]", "React DevTools"))]; res["bad"] = bad
print(json.dumps(res, indent=1)); json.dump(res, open(sys.argv[2], "w"), indent=1)
