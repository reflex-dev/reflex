"""Load the denv page, wait for the probe output, print it."""

import json
import sys

from playwright.sync_api import sync_playwright

url = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    errs = []
    pg.on("console", lambda m: errs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    pg.goto(url)
    pg.wait_for_function("document.querySelector('#info') && document.querySelector('#info').textContent.length > 2", timeout=120000)
    print(json.dumps(json.loads(pg.text_content("#info")), indent=1))
    for e in errs:
        print("CONSOLE", e)
    b.close()
