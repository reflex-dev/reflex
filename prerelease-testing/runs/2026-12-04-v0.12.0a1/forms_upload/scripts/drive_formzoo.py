"""Drive formzoo: submit each form, record what the handler received. usage: drive_formzoo.py <url> <out.json> <shot_prefix>"""
import json, sys, time
from playwright.sync_api import sync_playwright

url, out, shot = sys.argv[1], sys.argv[2], sys.argv[3]
res = {"console": [], "failed": [], "forms": {}}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text}"))
    pg.on("pageerror", lambda e: res["console"].append(f"pageerror: {e}"))
    pg.on("requestfailed", lambda r: res["failed"].append(f"{r.url} {r.failure}"))
    pg.on("response", lambda r: r.status >= 400 and res["failed"].append(f"{r.status} {r.url}"))
    pg.goto(url)
    pg.wait_for_selector("#count", timeout=120000)
    pg.wait_for_function("document.querySelector('#count').textContent === '0'", timeout=120000)
    time.sleep(2)
    n = 0
    for sid in ["submit_dict", "submit_noann", "submit_fd", "submit_td"]:
        n += 1
        pg.click(f"#{sid}")
        pg.wait_for_function(f"document.querySelector('#count').textContent === '{n}'", timeout=30000)
        res["forms"][sid] = json.loads(pg.inner_text("#got"))
    # reset_on_submit: after reset, check values in form b
    res["after_reset_b_name_only"] = pg.input_value("input[name=b_name_only]")
    pg.screenshot(path=f"{shot}.png", full_page=True)
    b.close()
json.dump(res, open(out, "w"), indent=1, sort_keys=True)
print(json.dumps(res, indent=1, sort_keys=True)[:6000])
