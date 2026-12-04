"""Clear the session cookie mid-session, then upload from the page. usage: cleared_cookie.py <base> <out.json> <shot>"""
import json, sys, time
from playwright.sync_api import sync_playwright

base, out, shot = sys.argv[1:]
res = {"console": [], "upload": [], "dialogs": []}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    pg = ctx.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text}"))
    pg.on("dialog", lambda d: (res["dialogs"].append(d.message), d.dismiss()))
    pg.on("response", lambda q: ("/_upload" in q.url or "/_reflex/session" in q.url) and res["upload"].append(f"{q.status} {q.request.method} {q.url}"))
    pg.goto(base.rstrip("/") + "/up")
    pg.wait_for_function("document.querySelector('#status')?.textContent === 'idle'", timeout=180000)
    time.sleep(1.5)
    pg.click("#bump")
    pg.wait_for_function("document.querySelector('#count').textContent === '1'")
    ctx.clear_cookies()
    pg.set_input_files("#u1 input[type=file]", [{"name": "y.txt", "mimeType": "text/plain", "buffer": b"y"}])
    pg.click("#btn_buf")
    res["toasts"] = []
    for _ in range(16):
        time.sleep(0.5)
        t = pg.locator("[data-sonner-toast]").all_inner_texts()
        if t:
            res["toasts"] = t
            pg.screenshot(path=f"{shot}_toast.png")
            break
    time.sleep(3)
    res["status"] = pg.inner_text("#status")
    res["count"] = pg.inner_text("#count")
    pg.click("#bump")
    time.sleep(2)
    res["count_after_bump"] = pg.inner_text("#count")
    b.close()
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res, indent=1))
