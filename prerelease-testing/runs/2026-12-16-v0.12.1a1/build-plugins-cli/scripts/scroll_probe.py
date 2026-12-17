"""Scroll position across client nav, back, forward, reload. usage: scroll_probe.py <base> <tag>"""
import json, sys
from playwright.sync_api import sync_playwright

base, tag = sys.argv[1], sys.argv[2]
r = {}
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1000, "height": 700}); logs = []
    pg.on("console", lambda m: m.type in ("error", "warning") and logs.append(f"{m.type}: {m.text}"))
    pg.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
    pg.goto(base + "/long1", wait_until="networkidle"); pg.wait_for_timeout(500)
    r["history.scrollRestoration"] = pg.evaluate("history.scrollRestoration")
    r["rr_scroll_script_in_html"] = pg.evaluate("Array.from(document.scripts).some(s => s.textContent.includes('react-router-scroll-positions'))")
    pg.evaluate("window.scrollTo(0, 3000)"); pg.wait_for_timeout(300)
    r["long1_before"] = pg.evaluate("scrollY")
    pg.evaluate("document.querySelector('#nav-long2').click()")
    pg.wait_for_function("location.pathname.startsWith('/long2')"); pg.wait_for_timeout(500)
    r["long2_after_nav"] = pg.evaluate("scrollY")
    pg.evaluate("window.scrollTo(0, 1500)"); pg.wait_for_timeout(300)
    pg.go_back(); pg.wait_for_function("location.pathname.startsWith('/long1')"); pg.wait_for_timeout(700)
    r["long1_after_back"] = pg.evaluate("scrollY")
    pg.go_forward(); pg.wait_for_function("location.pathname.startsWith('/long2')"); pg.wait_for_timeout(700)
    r["long2_after_forward"] = pg.evaluate("scrollY")
    pg.reload(wait_until="networkidle"); pg.wait_for_timeout(700)
    r["long2_after_reload"] = pg.evaluate("scrollY")
    # bottom link (in-content) navigation
    pg.evaluate("window.scrollTo(0, document.body.scrollHeight)"); pg.wait_for_timeout(300)
    pg.click("#bottom-link"); pg.wait_for_function("location.pathname.startsWith('/long1')"); pg.wait_for_timeout(500)
    r["long1_after_bottom_link"] = pg.evaluate("scrollY")
    r["console"] = logs
    b.close()
print(json.dumps({tag: r}))
