"""Drive the gplot app in Chromium. usage: drive_gplot.py <base_url> <out.json>"""

import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1].rstrip("/")
OUT = Path(sys.argv[2])
NOISE = ("HydrateFallback", "[vite]", "React DevTools", "Hey developer")
res = {}

PLOTS_JS = """() => Array.from(document.querySelectorAll('.js-plotly-plot')).map(gd => ({
  id: gd.id || (gd.closest('[id]') || {}).id,
  svg: !!gd.querySelector('svg.main-svg'),
  gl: gd.querySelectorAll('canvas').length,
  traces: (gd.data || []).map(t => t.type),
  layout_keys: Object.keys(gd.layout || {}).filter(k => /map/.test(k)),
  full_map: gd._fullLayout ? Object.keys(gd._fullLayout).filter(k => /^map/.test(k)) : null,
  title: (gd.querySelector('.gtitle') || {}).textContent || null,
  points: gd.querySelectorAll('.point, .bars path, .slice, .hm, image').length,
}))"""

VERSION_JS = """() => ({window_Plotly: window.Plotly ? window.Plotly.version : null,
  gd_version: (() => { const gd = document.querySelector('.js-plotly-plot'); return gd && gd._context ? Object.keys(gd._context).length : null })()})"""


def wheel_on(page, sel):
    box = page.locator(sel).bounding_box()
    if not box:
        return False
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, -400)
    time.sleep(1.5)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2 + 60, box["y"] + box["height"] / 2 + 30, steps=8)
    page.mouse.up()
    time.sleep(2)
    return True


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"])
    for path in ("/", "/none", "/mapbox", "/mapbox-ns", "/map"):
        ctx = browser.new_context(viewport={"width": 1200, "height": 900})
        page = ctx.new_page()
        r = res.setdefault(path, {})
        cons, errs, bad = [], [], []
        page.on("console", lambda m, c=cons: c.append(f"{m.type}: {m.text[:400]}") if not any(n in m.text for n in NOISE) else None)
        page.on("pageerror", lambda e, l=errs: l.append(str(e)[:400]))
        page.on("requestfailed", lambda q, l=bad: l.append(f"FAILED {q.url[:120]} {q.failure}"))
        page.on("response", lambda resp, l=bad: l.append(f"{resp.status} {resp.url[:120]}") if resp.status >= 400 else None)
        try:
            page.goto(BASE + path)
            if path == "/":
                page.wait_for_selector("#n", timeout=180000)
                for _ in range(60):
                    if page.evaluate("() => document.querySelectorAll('.js-plotly-plot').length") >= 6:
                        break
                    time.sleep(1)
                time.sleep(3)
                r["plots"] = page.evaluate(PLOTS_JS)
                r["version"] = page.evaluate(VERSION_JS)
                page.screenshot(path=str(OUT.with_suffix(".figs.png")), full_page=True)
                page.click("#bump")
                time.sleep(2.5)
                r["after_bump"] = [x for x in page.evaluate(PLOTS_JS) if x["id"] == "p-state"]
                r["n"] = page.text_content("#n")
            else:
                page.wait_for_selector("#ready", timeout=180000)
                time.sleep(6)
                r["plots"] = page.evaluate(PLOTS_JS)
                r["body_head"] = page.evaluate("() => document.body.innerText.slice(0, 200)")
                page.screenshot(path=str(OUT.with_suffix(f".{path.strip('/')}.png")))
                if path == "/none":
                    page.click("#set-fig")
                    time.sleep(3)
                    r["after_set"] = page.evaluate(PLOTS_JS)
                if path in ("/mapbox", "/map", "/mapbox-ns"):
                    sel = {"/mapbox": "#p-mapbox", "/map": "#p-map", "/mapbox-ns": "#p-mapbox-ns"}[path]
                    if page.query_selector(sel):
                        r["wheeled"] = wheel_on(page, sel)
                        r["relayout_keys"] = page.evaluate("() => (document.getElementById('relayout-keys') || {}).textContent || null")
                        r["relayout_plain"] = page.evaluate("() => (document.getElementById('relayout-plain') || {}).textContent || null")
                        r["map_canvas"] = page.evaluate("() => ({maplibre: document.querySelectorAll('.maplibregl-canvas').length, mapbox: document.querySelectorAll('.mapboxgl-canvas').length})")
                        page.screenshot(path=str(OUT.with_suffix(f".{path.strip('/')}-after.png")))
        except Exception as e:
            r["driver_error"] = f"{type(e).__name__}: {str(e)[:300]}"
            try:
                r["body"] = page.evaluate("() => document.body.innerText.slice(0, 500)")
            except Exception:
                pass
        r["console"] = cons
        r["pageerrors"] = errs
        r["net"] = sorted(set(bad))[:15]
        ctx.close()
    browser.close()
OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False))
print(json.dumps(res, indent=1, ensure_ascii=False)[:6000])
