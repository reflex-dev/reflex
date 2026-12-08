"""Drive xyapp: charts render (canvas present, non-blank), 'more' updates both charts, hover, navigate away and back.
Usage: driver/bin/python -I drive_xy.py <base_url> <label>  -> out/xy-<label>.json, shots/xy-<label>-*.png"""
import hashlib, json, os, sys, time
from playwright.sync_api import sync_playwright

assert "/envs/driver/" in sys.executable, sys.executable
U, L = sys.argv[1].rstrip("/"), sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "..", "out"); SHOTS = os.path.join(HERE, "..", "shots")
res = {"label": L, "checks": [], "console": [], "page_errors": [], "bad_responses": [], "ws_errors": []}


def check(name, ok, detail=""):
    res["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)[:300]})
    print(("[PASS] " if ok else "[FAIL] ") + name + " " + str(detail)[:300], flush=True)


def shot(pg, sel, tag):
    b = pg.locator(sel).screenshot(path=f"{SHOTS}/xy-{L}-{tag}.png")
    return hashlib.sha1(b).hexdigest()[:12]


def painted(pg, sel):
    return pg.evaluate("""(sel) => { const c = [...document.querySelectorAll(sel + ' canvas')];
      return c.map(x => [x.width, x.height]); }""", sel)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
    pg = b.new_page(viewport={"width": 1100, "height": 1000})
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:300]}"))
    pg.on("pageerror", lambda e: res["page_errors"].append(str(e)[:400]))
    pg.on("response", lambda r: res["bad_responses"].append(f"{r.status} {r.url[:150]}") if r.status >= 400 else None)
    pg.on("websocket", lambda ws: ws.on("socketerror", lambda e: res["ws_errors"].append(str(e)[:200])))
    pg.goto(U + "/")
    pg.wait_for_selector("#points", timeout=90000)
    time.sleep(6)
    c1, f1 = painted(pg, "#cloud"), painted(pg, "#fig")
    check("scatter (@rxy.data) canvas present", len(c1) > 0, c1)
    check("figure (@rxy.figure) canvas present", len(f1) > 0, f1)
    h_c1, h_f1 = shot(pg, "#cloud", "cloud-0"), shot(pg, "#fig", "fig-0")
    pg.screenshot(path=f"{SHOTS}/xy-{L}-page-0.png")
    pg.click("#more")
    try:
        pg.wait_for_function("document.querySelector('#clicks').innerText === '1'", timeout=15000); check("event updates state", True)
    except Exception:
        check("event updates state", False, pg.inner_text("#clicks"))
    time.sleep(4)
    h_c2, h_f2 = shot(pg, "#cloud", "cloud-1"), shot(pg, "#fig", "fig-1")
    check("scatter re-rendered after event", h_c2 != h_c1, f"{h_c1} -> {h_c2}")
    check("figure re-rendered after event", h_f2 != h_f1, f"{h_f1} -> {h_f2}")
    box = pg.locator("#cloud").bounding_box()
    for dx in range(-60, 61, 10):
        pg.mouse.move(box["x"] + box["width"] / 2 + dx, box["y"] + box["height"] / 2)
        time.sleep(0.3)
        if pg.inner_text("#hovered").strip() not in ("", "{}"):
            break
    check("on_point_hover reaches state", pg.inner_text("#hovered").strip() not in ("", "{}"), pg.inner_text("#hovered")[:200])
    pg.click("#lnk-other"); pg.wait_for_selector("#other", timeout=15000)
    pg.click("#lnk-back"); pg.wait_for_selector("#points", timeout=15000); time.sleep(4)
    check("charts after navigate away/back", len(painted(pg, "#cloud")) > 0 and len(painted(pg, "#fig")) > 0, pg.inner_text("#points"))
    shot(pg, "#cloud", "cloud-back")
    pg.reload(); pg.wait_for_selector("#points", timeout=30000); time.sleep(5)
    check("reload keeps state + chart", pg.inner_text("#clicks") == "1" and len(painted(pg, "#cloud")) > 0, pg.inner_text("#clicks"))
    b.close()
json.dump(res, open(f"{OUT}/xy-{L}.json", "w"), indent=1)
noise = ("Hey developer", "React DevTools", "[vite]", "Disconnect websocket")
print("page_errors:", res["page_errors"]); print("bad:", res["bad_responses"]); print("ws_errors:", res["ws_errors"])
print("console:", [c for c in res["console"] if not any(n in c for n in noise) and not c.startswith("debug")][:15])
