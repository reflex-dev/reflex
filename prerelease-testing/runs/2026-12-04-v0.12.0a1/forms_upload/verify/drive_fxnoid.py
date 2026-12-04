"""usage: drive_fxnoid.py <url> <out.json> <small_file> <big_file>
Submits form n (name-only file input) and form i (id==name file input) with the small file,
then form n with the big file, then form n with the small file again. Records count/got and ws events."""
import json, sys, time
from playwright.sync_api import sync_playwright

url, out, small, big = sys.argv[1:]
res = {"console": [], "ws": [], "steps": []}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:200]}"))
    t0 = time.time()

    def on_ws(ws):
        if "_event" not in ws.url:
            return
        res["ws"].append(f"{time.time()-t0:.1f}s open")
        ws.on("close", lambda w: res["ws"].append(f"{time.time()-t0:.1f}s close"))
        ws.on("framesent", lambda fr: len(fr) > 500 and res["ws"].append(f"{time.time()-t0:.1f}s sent {type(fr).__name__} {len(fr)}"))
    pg.on("websocket", on_ws)
    pg.goto(url)
    pg.wait_for_function("document.querySelector('#count')?.textContent === '0'", timeout=180000)
    time.sleep(2)
    for form, sel, f, wait in (("n", "input[name=n_doc]", small, 6), ("i", "#i_doc", small, 6), ("n", "input[name=n_doc]", big, 15), ("n", "input[name=n_doc]", small, 8)):
        pg.set_input_files(sel, [f])
        pg.click(f"#submit_{form}")
        time.sleep(wait)
        res["steps"].append({"form": form, "file": f.rsplit("/", 1)[-1], "t": f"{time.time()-t0:.1f}s", "count": pg.inner_text("#count"), "got": pg.inner_text("#got")})
    b.close()
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res, indent=1))
