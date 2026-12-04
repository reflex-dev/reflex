"""Upload from the page in real Chromium.

usage: drive_upload.py <base_url> <route> <button_id> <out.json> <shot> <file>...
Sets the files on the page's file input (rx.upload's dropzone input on /up, the custom input on
/custom), clicks the button, waits up to 30 s for #status to change, and records the /_upload
request (headers incl. cookie presence), its response status, console messages and failed requests.
"""
import json, sys, time
from playwright.sync_api import sync_playwright

base, route, btn, out, shot, *files = sys.argv[1:]
res = {"console": [], "failed": [], "upload_requests": [], "dialogs": []}
with sync_playwright() as p:
    import os
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=os.environ.get("CHROME_ARGS", "").split())
    ctx = b.new_context()
    pg = ctx.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text}"))
    pg.on("pageerror", lambda e: res["console"].append(f"pageerror: {e}"))
    pg.on("dialog", lambda d: (res["dialogs"].append(d.message), d.dismiss()))
    pg.on("requestfailed", lambda r: res["failed"].append(f"{r.method} {r.url} {r.failure}"))

    def on_resp(r):
        if r.status >= 400:
            res["failed"].append(f"{r.status} {r.request.method} {r.url}")
        if "/_upload" in r.url:
            h = r.request.all_headers()
            res["upload_requests"].append({
                "url": r.url, "status": r.status,
                "has_cookie_header": "cookie" in h,
                "client_token_header": "reflex-client-token" in h,
                "handler": h.get("reflex-event-handler"),
            })
    pg.on("response", on_resp)
    pg.goto(base.rstrip("/") + route)
    pg.wait_for_selector("#status", timeout=180000)
    pg.wait_for_function("document.querySelector('#status').textContent === 'idle'", timeout=60000)
    time.sleep(1.5)
    sel = "#custom_input" if "custom" in route else "#u1 input[type=file]"
    pg.set_input_files(sel, files)
    time.sleep(0.5)
    res["selected"] = pg.inner_text("#selected")
    pg.click(f"#{btn}")
    res["toasts"] = []
    for _ in range(12):
        time.sleep(0.5)
        t = pg.locator("[data-sonner-toast]").all_inner_texts()
        if t:
            res["toasts"] = t
            pg.screenshot(path=f"{shot}_toast.png")
            break
    try:
        pg.wait_for_function("document.querySelector('#status').textContent !== 'idle'", timeout=30000)
    except Exception as e:
        res["wait_error"] = str(e).splitlines()[0]
    time.sleep(1)
    res["status"] = pg.inner_text("#status")
    res["progress"] = pg.inner_text("#progress")
    res["cookies"] = [{"name": c["name"], "domain": c["domain"], "httpOnly": c["httpOnly"], "sameSite": c["sameSite"]} for c in ctx.cookies()]
    pg.screenshot(path=f"{shot}.png", full_page=True)
    b.close()
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res, indent=1))
