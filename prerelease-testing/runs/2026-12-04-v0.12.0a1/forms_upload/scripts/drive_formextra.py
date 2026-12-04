"""usage: drive_formextra.py <url> <out.json> <file_to_attach>"""
import json, sys, time
from playwright.sync_api import sync_playwright

url, out, f = sys.argv[1:]
res = {"console": [], "forms": {}, "ws_frames_sent_bytes": []}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:300]}"))
    pg.on("pageerror", lambda e: res["console"].append(f"pageerror: {e}"))
    pg.on("websocket", lambda ws: ws.on("framesent", lambda fr: res["ws_frames_sent_bytes"].append(len(fr) if isinstance(fr, (bytes, str)) else -1)))
    pg.goto(url)
    pg.wait_for_function("document.querySelector('#count')?.textContent === '0'", timeout=180000)
    time.sleep(2)
    n = 0
    for p_, sid in (("d_", "submit_dict"), ("f_", "submit_fd")):
        pg.set_input_files(f"#{p_}doc", [f])
        pg.set_input_files(f"#{p_}up input[type=file]", [f])
        pg.select_option(f"#{p_}msel", ["a", "c"])
        n += 1
        pg.click(f"#{sid}")
        try:
            pg.wait_for_function(f"document.querySelector('#count').textContent === '{n}'", timeout=20000)
            res["forms"][sid] = json.loads(pg.inner_text("#got"))
        except Exception as e:
            res["forms"][sid] = f"TIMEOUT {str(e).splitlines()[0]}"
            n -= 1
    b.close()
res["ws_frames_sent_bytes"] = sorted(res["ws_frames_sent_bytes"])[-5:]
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res, indent=1)[:6000])
