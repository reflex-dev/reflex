"""usage: drive_formmemo.py <url> <out.json>"""
import json, sys, time
from playwright.sync_api import sync_playwright

url, out = sys.argv[1:]
res = {"console": []}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:200]}"))
    pg.goto(url)
    pg.wait_for_function("document.querySelector('#count')?.textContent === '0'", timeout=180000)
    time.sleep(2)
    pg.click("#submit")
    pg.wait_for_function("document.querySelector('#count').textContent === '1'", timeout=20000)
    res["payload"] = json.loads(pg.inner_text("#got"))
    b.close()
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res["payload"], sort_keys=True))
print([c for c in res["console"] if "Hey developer" not in c and "[vite]" not in c and "DevTools" not in c])
