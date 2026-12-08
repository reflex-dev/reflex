"""VERIFIER probe: does react-plotly attach its plotly_relayout listener, and does the state get the event?
usage: vprobe_relayout.py <base> <path> <plot-id> [click-selector-before]"""
import sys, time
from playwright.sync_api import sync_playwright
base, path, pid = sys.argv[1:4]
import base64, os
pre = sys.argv[4] if len(sys.argv) > 4 else None
FAKE_TILES = os.environ.get("VP_FAKE_TILES") == "1"  # serve a local 256x256 PNG for tile.openstreetmap.org
GD = f"(document.getElementById('{pid}').querySelector('.js-plotly-plot') || document.getElementById('{pid}'))"
LCOUNT = f"() => {{ const gd = {GD}; const ev = gd._ev; return ev ? (ev.listeners ? ev.listeners('plotly_relayout').length : 'noapi') : 'no _ev' }}"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"])
    pg = b.new_page(viewport={"width": 1200, "height": 900})
    if FAKE_TILES:
        png = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tile.png"), "rb").read()
        pg.route("https://tile.openstreetmap.org/**", lambda r: r.fulfill(status=200, content_type="image/png", body=png, headers={"Access-Control-Allow-Origin": "*"}))
    logs = []
    pg.on("console", lambda m: logs.append(f"{m.type}: {m.text[:160]}") if "tile" not in m.text and "Failed to load" not in m.text and "AJAXError" not in m.text else None)
    pg.on("pageerror", lambda e: logs.append(f"pageerror: {str(e)[:160]}"))
    pg.goto(base + path); pg.wait_for_selector("#ready"); time.sleep(8)
    print("react-plotly relayout listeners (before probe):", pg.evaluate(LCOUNT))
    if pre:
        pg.click(pre); time.sleep(3)
        print(f"after clicking {pre}: listeners:", pg.evaluate(LCOUNT), "title:", pg.evaluate(f"() => ({GD}.querySelector('.gtitle')||{{}}).textContent || null"))
    pg.evaluate(f"() => {{ const gd = {GD}; window.__rl = []; gd.on('plotly_relayout', e => window.__rl.push(Object.keys(e))); }}")
    box = pg.locator(f"#{pid}").bounding_box(); print("box", box)
    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    pg.mouse.move(cx, cy)
    pg.mouse.wheel(0, -400); time.sleep(2)
    pg.mouse.move(cx - 80, cy - 50); pg.mouse.down(); pg.mouse.move(cx + 60, cy + 30, steps=8); pg.mouse.up(); time.sleep(3)
    print("plotly_relayout seen by probe:", pg.evaluate("() => window.__rl"))
    print("state: relayout-keys=%r relayout-plain=%r" % (pg.evaluate("() => (document.getElementById('relayout-keys')||{}).textContent"), pg.evaluate("() => (document.getElementById('relayout-plain')||{}).textContent")))
    print("--- console (first 12, tiles filtered)"); print("\n".join(logs[:12]))
    b.close()
