"""Variant: start at '/', client-nav to /long1, scroll, nav /long2, back. Also start at '/long1/' (no redirect)."""
import json, sys
from playwright.sync_api import sync_playwright
base, tag = sys.argv[1], sys.argv[2]
out = {}
with sync_playwright() as p:
    b = p.chromium.launch()
    for start in ["/", "/long1/"]:
        pg = b.new_page(viewport={"width": 1000, "height": 700}); r = {}
        pg.goto(base + start, wait_until="networkidle"); pg.wait_for_timeout(500)
        if start == "/":
            pg.click("#nav-long1"); pg.wait_for_function("location.pathname.startsWith('/long1')"); pg.wait_for_timeout(500)
        pg.evaluate("window.scrollTo(0, 3000)"); pg.wait_for_timeout(400)
        r["before"] = pg.evaluate("scrollY")
        pg.evaluate("document.querySelector('#nav-long2').click()"); pg.wait_for_function("location.pathname.startsWith('/long2')"); pg.wait_for_timeout(500)
        r["long2"] = pg.evaluate("scrollY")
        pg.go_back(); pg.wait_for_function("location.pathname.startsWith('/long1')"); pg.wait_for_timeout(800)
        r["long1_after_back"] = pg.evaluate("scrollY")
        r["ss"] = pg.evaluate("sessionStorage.getItem('react-router-scroll-positions')")
        out[start] = r; pg.close()
    b.close()
print(json.dumps({tag: out}))
