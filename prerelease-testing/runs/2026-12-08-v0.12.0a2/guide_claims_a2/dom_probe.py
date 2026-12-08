"""print outerHTML (trimmed) of the gridjs wrappers on /table. usage: dom_probe.py <base> <path> <selector> [n]"""
import sys, time
from playwright.sync_api import sync_playwright
base, path, sel = sys.argv[1], sys.argv[2], sys.argv[3]
n = int(sys.argv[4]) if len(sys.argv) > 4 else 600
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.goto(base + path); pg.wait_for_selector(sel, timeout=120000); time.sleep(1.5)
    for h in pg.evaluate(f"() => Array.from(document.querySelectorAll({sel!r})).map(e => (e.parentElement ? e.parentElement.outerHTML : e.outerHTML).replace(/<tbody.*<\\/tbody>/s, '<tbody…/>'))"):
        print(h[:n]); print('---')
    b.close()
