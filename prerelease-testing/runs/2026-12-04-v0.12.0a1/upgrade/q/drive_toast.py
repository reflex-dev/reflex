"""#8018 probe: type an id with a quote into the input, let the backend return rx.toast.dismiss(id); report whether script ran.

Usage: drive_toast.py <url> <tag>
"""

import sys
import time

assert "/envs/driver/" in sys.executable, sys.executable
from playwright.sync_api import sync_playwright

url, tag = sys.argv[1], sys.argv[2]
payload = "x' + (window.__qa_pwned = 1) + '"
cons = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("console", lambda m: cons.append(f"{m.type}: {m.text[:200]}"))
    pg.on("pageerror", lambda e: cons.append(f"pageerror: {str(e)[:200]}"))
    pg.goto(url, timeout=120000)
    pg.wait_for_selector("text=toast probe", timeout=120000)
    time.sleep(2)
    pg.click("#show")
    pg.wait_for_selector("text=qa hello", timeout=5000)
    pg.fill("#tid", payload)
    time.sleep(1)
    pg.click("#dismiss-user")
    time.sleep(2)
    pwned = pg.evaluate("() => window.__qa_pwned === 1")
    # control: a plain id dismisses the matching toast
    pg.fill("#tid", "qa-t1")
    time.sleep(1)
    pg.click("#dismiss-user")
    time.sleep(2)
    gone = pg.locator("text=qa hello").count() == 0
    b.close()
print(f"== {tag}: injected_script_ran={pwned} plain_id_dismissed={gone}")
for c in cons:
    if c.startswith(("error", "warning", "pageerror")):
        print("  ", c)
