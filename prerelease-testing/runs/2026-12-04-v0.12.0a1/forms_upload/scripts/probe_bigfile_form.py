"""Submit a form whose named <input type=file> holds a big file; watch the websocket.

usage: probe_bigfile_form.py <url> <out.json> <bigfile> <smallfile>
"""
import json, sys, time
from playwright.sync_api import sync_playwright

url, out, big, small = sys.argv[1:]
res = {"console": [], "ws": []}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:200]}"))
    t0 = time.time()

    def on_ws(ws):
        res["ws"].append(f"{time.time()-t0:.1f}s open {ws.url}")
        ws.on("close", lambda w: res["ws"].append(f"{time.time()-t0:.1f}s close"))
        ws.on("framesent", lambda fr: len(fr) > 10000 and res["ws"].append(f"{time.time()-t0:.1f}s sent {len(fr)} bytes"))
    pg.on("websocket", on_ws)
    pg.goto(url)
    pg.wait_for_function("document.querySelector('#count')?.textContent === '0'", timeout=180000)
    time.sleep(2)
    pg.set_input_files("#d_doc", [big])
    res["t_submit_big"] = f"{time.time()-t0:.1f}s"
    pg.click("#submit_dict")
    time.sleep(15)
    res["count_after_big"] = pg.inner_text("#count")
    pg.set_input_files("#d_doc", [small])
    res["t_submit_small"] = f"{time.time()-t0:.1f}s"
    pg.click("#submit_dict")
    time.sleep(8)
    res["count_after_small"] = pg.inner_text("#count")
    res["got_after_small"] = pg.inner_text("#got")[:200]
    b.close()
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res, indent=1))
