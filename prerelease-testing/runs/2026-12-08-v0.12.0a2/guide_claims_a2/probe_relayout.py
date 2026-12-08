"""Check whether plotly_relayout fires on the map and whether the state handler gets it. usage: probe_relayout.py <base> <path> <plot-id>"""
import sys, time
from playwright.sync_api import sync_playwright
base, path, pid = sys.argv[1:4]
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"])
    pg = b.new_page(viewport={"width": 1200, "height": 900})
    logs = []
    pg.on("console", lambda m: logs.append(f"{m.type}: {m.text[:200]}") if "tile" not in m.text and "Failed to load" not in m.text else None)
    pg.goto(base + path); pg.wait_for_selector("#ready"); time.sleep(8)
    print("zoom before", pg.evaluate(f"() => {{ const gd = document.getElementById('{pid}').querySelector('.js-plotly-plot') || document.getElementById('{pid}'); window.__rl = []; gd.on && gd.on('plotly_relayout', e => window.__rl.push(Object.keys(e))); return gd._fullLayout && gd._fullLayout.map ? gd._fullLayout.map.zoom : null }}"))
    box = pg.locator(f"#{pid}").bounding_box(); print("box", box)
    pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    pg.mouse.wheel(0, -400); time.sleep(2)
    pg.mouse.down(); pg.mouse.move(box["x"] + box["width"] / 2 + 60, box["y"] + box["height"] / 2 + 30, steps=8); pg.mouse.up(); time.sleep(3)
    print("zoom after", pg.evaluate(f"() => {{ const gd = document.getElementById('{pid}').querySelector('.js-plotly-plot') || document.getElementById('{pid}'); return [gd._fullLayout && gd._fullLayout.map ? gd._fullLayout.map.zoom : null, window.__rl] }}"))
    print("relayout-keys", pg.evaluate("() => (document.getElementById('relayout-keys')||{}).textContent"), "plain", pg.evaluate("() => (document.getElementById('relayout-plain')||{}).textContent"))
    print("elementFromPoint", pg.evaluate(f"() => {{ const e = document.elementFromPoint({box['x'] + box['width']/2}, {box['y'] + box['height']/2}); return e.tagName + '.' + e.className }}"))
    print("\n".join(logs[:10]))
    b.close()
