"""Bypass probe for FINDING-016 / #8018: several quoting payloads as the toast id passed to rx.toast.dismiss.

Usage: drive_toast_multi.py <url> <tag>
"""

import sys
import time

assert "/envs/driver/" in sys.executable, sys.executable
from playwright.sync_api import sync_playwright

url, tag = sys.argv[1], sys.argv[2]
payloads = [
    "x' + (window.__qa_pwned = 1) + '",
    'x" + (window.__qa_pwned = 2) + "',
    "x\\' + (window.__qa_pwned = 3) + '",
    "x` + (window.__qa_pwned = 4) + `${window.__qa_pwned = 5}",
    "x ' + (window.__qa_pwned = 6) + '",
    "x</script><script>window.__qa_pwned = 7</script>",
    "x') ; window.__qa_pwned = 8; ('",
]
cons = []
res = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("console", lambda m: cons.append(f"{m.type}: {m.text[:200]}"))
    pg.on("pageerror", lambda e: cons.append(f"pageerror: {str(e)[:200]}"))
    pg.goto(url, timeout=120000)
    pg.wait_for_selector("text=toast probe", timeout=120000)
    time.sleep(2)
    for pl in payloads:
        pg.fill("#tid", pl)
        time.sleep(0.7)
        pg.click("#dismiss-user")
        time.sleep(1.2)
        res.append((pl, pg.evaluate("() => window.__qa_pwned ?? null")))
    pg.click("#show")
    pg.wait_for_selector("text=qa hello", timeout=5000)
    pg.fill("#tid", "qa-t1")
    time.sleep(1)
    pg.click("#dismiss-user")
    time.sleep(2)
    gone = pg.locator("text=qa hello").count() == 0
    b.close()
print(f"== {tag}: plain_id_dismissed={gone}")
for pl, v in res:
    print(f"  payload={pl!r} pwned={v}")
for c in cons:
    if c.startswith(("error", "pageerror")):
        print("  ", c)
