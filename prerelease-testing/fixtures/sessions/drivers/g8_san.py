"""#8185: what rx.html / rx.markdown render for state-dependent and literal HTML. usage: python g8_san.py <base url>"""
import json
import sys

from playwright.sync_api import sync_playwright

URL = sys.argv[1].rstrip("/") + "/san"
PROBE = """() => {
  const out = {fired: window.__x || [], script_ran: !!window.__s};
  for (const id of ["h_state", "h_state_unsafe", "h_lit", "h_lit_san", "m_state", "m_state_unsafe", "m_lit"]) {
    const el = document.getElementById(id);
    if (!el) { out[id] = "missing"; continue; }
    const u = el.querySelector(".unsupported");
    if (u) { out[id] = u.textContent; continue; }
    out[id] = {
      text: (el.querySelector("b, strong.ok, .ok") || {}).textContent || null,
      img_onerror: [...el.querySelectorAll("img")].map(i => i.getAttribute("onerror") !== null),
      iframe: el.querySelectorAll("iframe").length, script: el.querySelectorAll("script").length,
      style_el: el.querySelectorAll("style").length, style_attr: el.querySelectorAll("[style]").length,
      js_href: [...el.querySelectorAll("a")].map(a => a.getAttribute("href")),
      ids: [...el.querySelectorAll("[id]")].map(e => e.id),
    };
  }
  return out;
}"""
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--no-proxy-server"])
    pg = b.new_page()
    errs = []
    pg.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" and "favicon" not in m.text and "404" not in m.text else None)
    pg.on("pageerror", lambda e: errs.append("pageerror " + str(e)[:160]))
    pg.goto(URL)
    pg.wait_for_selector("#swap")
    pg.wait_for_timeout(3000)
    for k, v in pg.evaluate(PROBE).items():
        print(f"load {k}: {json.dumps(v)}")
    pg.evaluate("() => { window.__x = []; }")
    pg.click("#swap")
    pg.wait_for_timeout(2000)
    r = pg.evaluate(PROBE)
    print("after swap fired:", r["fired"], "| h_state:", json.dumps(r["h_state"]), "| m_state:", json.dumps(r["m_state"]))
    print("console errors:", errs[:6])
    b.close()
