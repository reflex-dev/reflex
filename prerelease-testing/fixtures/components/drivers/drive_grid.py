"""Drive gridapp: vertical-border pixels, dropdown copy values, edit round trip, image overlay (CMP-31), plotly, moment (CMP-11)."""
import json, sys, time
from playwright.sync_api import sync_playwright

base, label, out, shots = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3], sys.argv[4]
vb = len(sys.argv) <= 5 or sys.argv[5] != "novb"
SAMPLE = """(wid) => { const w = document.getElementById(wid); if (!w) return null;
  const c = w.querySelector('canvas[data-testid="data-grid-canvas"]') || w.querySelector('canvas');
  const ctx = c.getContext('2d'); const s = c.width / c.clientWidth; const y = Math.round(53 * s);
  return [0, 100, 200, 300, 400].map(xb => { let red = false;
    for (let x = Math.max(0, xb - 2); x <= xb + 2; x++) { const d = ctx.getImageData(Math.round(x * s), y, 1, 1).data;
      if (d[0] > 150 && d[1] < 120 && d[2] < 120) red = true; } return red; }); }"""
res, console = {"label": label}, []
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1100, "height": 1000})
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
    page = ctx.new_page()
    page.on("console", lambda m: console.append(f"{m.type}: {m.text}"))
    page.on("pageerror", lambda e: console.append(f"PAGEERROR: {e}"))
    page.on("response", lambda r: r.status >= 400 and console.append(f"HTTP {r.status} {r.url}"))
    page.goto(base + "/"); page.wait_for_selector("#dd canvas"); time.sleep(3)
    res["portal_present"] = page.evaluate("!!document.getElementById('portal')")
    res["badge"] = page.evaluate("document.body.innerText.includes('Built with Reflex')")
    if vb:
        res["vb"] = {w: page.evaluate(SAMPLE, w) for w in ["vb-map", "vb-state", "vb-cb", "vb-varval", "vb-false", "vb-true"]}
        page.click("#flip"); time.sleep(1.5)
        res["vb_after_flip"] = {w: page.evaluate(SAMPLE, w) for w in ["vb-state", "vb-varval"]}
        page.locator("#vb-map").screenshot(path=f"{shots}/{label}-vb-map.png")
    page.locator("#dd").screenshot(path=f"{shots}/{label}-dd.png")
    box = page.locator("#dd").bounding_box()
    def cell(col_x, row):
        return box["x"] + col_x, box["y"] + 36 + 34 * row + 17
    copies = []
    for r in range(6):
        x, y = cell(60, r); page.mouse.click(x, y); time.sleep(0.2)
        page.evaluate("navigator.clipboard.writeText('<none>')")
        page.evaluate("document.execCommand('copy')"); time.sleep(0.3)
        copies.append(page.evaluate("navigator.clipboard.readText()"))
    res["dd_copy"] = copies
    page.keyboard.press("Escape")
    # edit int cell row0 col1
    x, y = cell(160, 0); page.mouse.dblclick(x, y); time.sleep(0.6)
    page.keyboard.press("ControlOrMeta+a"); page.keyboard.type("42"); page.keyboard.press("Enter"); time.sleep(1)
    # edit str cell row1 col2
    x, y = cell(240, 1); page.mouse.dblclick(x, y); time.sleep(0.6)
    page.keyboard.press("ControlOrMeta+a"); page.keyboard.type("hello"); page.keyboard.press("Enter"); time.sleep(1)
    # dropdown edit row 2 (None) -> choose "false"
    x, y = cell(60, 2); page.mouse.dblclick(x, y); time.sleep(0.8)
    res["dd_overlay_text"] = page.evaluate("document.getElementById('portal')?.innerText")
    try:
        page.keyboard.type("false"); time.sleep(0.4); page.keyboard.press("Enter"); time.sleep(1)
    except Exception as e:
        res["dd_edit_err"] = str(e)
    page.keyboard.press("Escape"); time.sleep(0.5)
    res["dd_data_after"] = page.inner_text("#dd-data"); res["dd_edits"] = page.inner_text("#dd-edits")
    page.locator("#dd").screenshot(path=f"{shots}/{label}-dd-after-edit.png")
    # CMP-31 image overlay
    ib = page.locator("#img-de").bounding_box()
    page.mouse.click(ib["x"] + 60, ib["y"] + 36 + 30); time.sleep(0.3); page.mouse.click(ib["x"] + 60, ib["y"] + 36 + 30); time.sleep(1.2)
    res["img_overlay"] = page.evaluate("(() => { const p = document.getElementById('portal'); return p ? {imgs: p.querySelectorAll('img').length, text: p.innerText} : null })()")
    page.screenshot(path=f"{shots}/{label}-img-overlay.png")
    page.keyboard.press("Escape"); time.sleep(0.5)
    # plotly
    page.goto(base + "/plotly"); page.wait_for_selector("#set-fig"); time.sleep(2)
    pl = lambda: page.evaluate("[document.querySelectorAll('#plt-direct .js-plotly-plot').length, document.querySelectorAll('#plt-cond .js-plotly-plot').length, !!document.getElementById('nofig'), document.querySelectorAll('#plt-direct .bars .point').length]")
    res["plotly"] = {"initial": pl()}
    page.click("#set-fig"); time.sleep(2); res["plotly"]["set1"] = pl()
    page.click("#set-fig"); time.sleep(1.5); res["plotly"]["set2"] = pl()
    page.click("#clear-fig"); time.sleep(1.5); res["plotly"]["cleared"] = pl()
    page.click("#set-fig"); time.sleep(2); res["plotly"]["set3"] = pl()
    # moment
    page.goto(base + "/moment"); page.wait_for_selector("#plain"); time.sleep(1.5)
    res["moment"] = {i: page.inner_text(f"#{i}") for i in ["plain", "french", "plain2", "english", "fromnow"]}
    b.close()
res["console"] = console
json.dump(res, open(out, "w"), indent=1)
print(json.dumps({k: v for k, v in res.items() if k != "console"}, indent=1))
print("CONSOLE:", *[c for c in console if not any(k in c for k in ("Hey developer", "[vite]", "DevTools"))], sep="\n  ")
