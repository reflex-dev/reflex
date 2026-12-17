"""Measure toast colors vs the Radix Themes root. usage: drive_toast.py <base_url> <label>"""
import json
import sys

from playwright.sync_api import sync_playwright

BASE, LABEL = sys.argv[1], sys.argv[2]
MEASURE = """e => {
  const cs = getComputedStyle(e);
  const sec = e.closest('section');
  return {bg: cs.backgroundColor, color: cs.color,
          in_radix_root: !!e.closest('.radix-themes'),
          section_parent: sec && sec.parentElement ? sec.parentElement.tagName + '.' + sec.parentElement.className : null,
          accent3_var_here: cs.getPropertyValue('--accent-3')};
}"""
res = []
with sync_playwright() as p:
    b = p.chromium.launch()
    for scheme in ("light", "dark"):
        pg = b.new_page(color_scheme=scheme)
        errs = []
        pg.on("console", lambda m: errs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        pg.goto(BASE + "/toast")
        pg.wait_for_timeout(3000)
        probe = pg.locator("#probe").evaluate("e => getComputedStyle(e).backgroundColor")
        row = {"label": LABEL, "scheme": scheme, "probe_accent3": probe}
        for btn, text in (("#t-plain", "plain message"), ("#t-percall", "percall message")):
            pg.click(btn)
            t = pg.locator("[data-sonner-toast]").filter(has_text=text).first
            t.wait_for()
            pg.wait_for_timeout(700)
            row[btn[1:]] = t.evaluate(MEASURE)
        row["console"] = sorted(set(errs))
        pg.screenshot(path=f"{sys.path[0]}/../out/toast-{LABEL}-{scheme}.png")
        res.append(row)
        print(json.dumps(row))
        pg.close()
    b.close()
json.dump(res, open(f"{sys.path[0]}/../out/toast-{LABEL}.json", "w"), indent=1)
