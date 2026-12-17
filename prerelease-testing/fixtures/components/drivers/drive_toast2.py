"""Measure toast colors vs the Radix Themes root, and the #8326 reflex-toast-portal mirror.

usage: drive_toast2.py <base_url> <label>  (writes ../out/toast-<label>.json and screenshots)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))  # output goes to ../out next to this copy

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
        row["portal"] = pg.evaluate("""() => {
          const p = document.querySelector('reflex-toast-portal');
          const sec = document.querySelector('section[aria-label^="Notifications"]');
          const chain = []; for (let e = sec; e && e !== document.documentElement; e = e.parentElement) chain.push(e.tagName + (e.className && typeof e.className === 'string' ? '.' + e.className.split(' ').join('.') : ''));
          const root = document.querySelector('.radix-themes[data-is-root-theme]') || document.querySelector('.radix-themes');
          const attrs = el => el ? Object.fromEntries([...el.attributes].map(a => [a.name, a.value])) : null;
          return {portal_el: attrs(p), section_chain: chain, nearest_theme: attrs(root),
                  template_anchors: document.querySelectorAll('template').length};
        }""")
        row["console"] = sorted(set(errs))
        pg.screenshot(path=f"{HERE}/../out/toast-{LABEL}-{scheme}.png")
        res.append(row)
        print(json.dumps(row))
        pg.close()
    b.close()
json.dump(res, open(f"{HERE}/../out/toast-{LABEL}.json", "w"), indent=1)
