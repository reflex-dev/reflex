"""Load the logging probe, click emit once, print the reflex logger's level/handlers as the worker sees them.

usage: drive_log.py <url>
"""
import sys

assert "/envs/driver/" in sys.executable, sys.executable
from playwright.sync_api import sync_playwright

url = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    cons = []
    pg.on("console", lambda m: m.type in ("error", "warning") and cons.append(f"{m.type}: {m.text[:200]}"))
    pg.goto(url, timeout=120000)
    pg.wait_for_selector("#emit", timeout=120000)
    pg.wait_for_timeout(2000)
    pg.click("#emit")
    pg.wait_for_function("document.querySelector('#n')?.textContent === '1'", timeout=30000)
    print("LVL", pg.text_content("#lvl"))
    print("CONSOLE", [c for c in cons if "favicon" not in c])
    b.close()
