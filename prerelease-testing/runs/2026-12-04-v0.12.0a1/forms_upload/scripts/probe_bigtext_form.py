"""Submit a form whose text input holds 2 MB of text (is the >1 MB silent drop pre-existing?). usage: probe_bigtext_form.py <url>"""
import sys, time
from playwright.sync_api import sync_playwright

url = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    log = []
    pg.on("websocket", lambda ws: ws.on("close", lambda w: log.append("ws close")))
    pg.goto(url)
    pg.wait_for_function("document.querySelector('#count')?.textContent === '0'", timeout=180000)
    time.sleep(2)
    pg.evaluate("() => { document.querySelector('input[name=d_txt]').value = 'x'.repeat(2000000); }")
    pg.click("#submit_dict")
    time.sleep(12)
    print("count after 2MB text submit:", pg.inner_text("#count"), log)
    b.close()
