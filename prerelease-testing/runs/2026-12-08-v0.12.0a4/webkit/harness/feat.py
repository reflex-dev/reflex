"""a4 browser-side checks: python3 feat.py <safari|firefox> <dev|prod>.

#8185: state-dependent rx.html / rx.markdown are sanitized by default (prod covers the prerendered default),
literal HTML and sanitize=False still run. #8183: rx.redirect / rx.download refuse script urls; valid ones work.
"""

import json
import sys
import time
import urllib.parse

from drv import S, Browser

kind, mode = sys.argv[1], sys.argv[2]
base = {"prod": "http://localhost:8319", "dev": "http://localhost:3320"}[mode]
FLAGS = [
    "__pwned_html_default", "__pwned_html_dyn", "__pwned_md_default", "__pwned_md_dyn",
    "__unsafe_html_ran", "__unsafe_md_ran", "__literal_html_ran",
    "__pwned_redirect", "__pwned_redirect_case", "__pwned_next", "__pwned_dl", "__pwned_dl_inject", "__pwned_go_var", "__pwned_dl_var",
]
READ = """
const q = (s) => document.querySelector(s);
const html = (s) => { const e = q(s); return e ? e.innerHTML : null; };
const md = (s) => { const e = q(s); return e ? {iframes: e.querySelectorAll('iframe').length, katex: e.querySelectorAll('.katex').length,
  text: e.innerText.replace(/\\s+/g, ' ').trim().slice(0, 120)} : null; };
const fn = q('#m_default a[data-footnote-ref]') || q('#m_default sup a');
const fnTarget = fn ? document.getElementById(decodeURIComponent(fn.getAttribute('href').slice(1))) : null;
return {
  flags: Object.fromEntries(arguments[0].map(k => [k, window[k] ?? null])),
  h_literal: html('#h_literal'), h_default: html('#h_default'), h_dyn: html('#h_dyn'), h_unsafe: html('#h_unsafe'),
  m_default: md('#m_default'), m_dyn: md('#m_dyn'), m_unsafe: md('#m_unsafe'),
  footnote: fn ? {href: fn.getAttribute('href'), target_found: !!fnTarget, target_id: fnTarget && fnTarget.id} : null,
  body_outline: getComputedStyle(document.body).outlineStyle,
  errs: window.__errs || null, dl: window.__dl || null, href: location.href,
};
"""
HOOKS = """
if (!window.__errs) { window.__errs = []; const oe = console.error; console.error = function (...a) { window.__errs.push(a.map(String).join(' ').slice(0, 300)); return oe.apply(this, a); }; }
window.__dl = [];
HTMLAnchorElement.prototype.click = function () { window.__dl.push({href: this.href, download: this.download}); };
return true;
"""

b = Browser(kind, f"feat_{mode}")
out = {"browser": kind, "mode": mode}
try:
    b.get(base + "/feat/?next=" + urllib.parse.quote("javascript:window.__pwned_next=1"))
    end = time.time() + 30
    while time.time() < end:
        st = b.js("const e = document.querySelector('#loaded'); const m = document.querySelector('#m_dyn'); return [e && e.textContent, m && m.innerText];")
        if st[0] == "true" and st[1] and "dyn" in st[1]:
            break
        time.sleep(0.3)
    time.sleep(2)
    out["render"] = b.js(READ, FLAGS)
    out["errs_before_clicks"] = list(out["render"]["errs"] or [])
    b.js(HOOKS)
    for btn in ("go_js", "go_js_case", "go_data", "go_next", "dl_js", "dl_inject", "dl_upload", "dl_data", "go_var", "dl_var"):
        b.js("document.getElementById(arguments[0]).click(); return 1;", btn)
        time.sleep(1.2)
    after = b.js(READ, FLAGS)
    out["after_clicks"] = {k: after[k] for k in ("flags", "errs", "dl", "href")}
    # fetch each recorded download url from the page, synchronously via XHR
    out["fetched"] = [
        b.js("const x = new XMLHttpRequest(); x.open('GET', arguments[0], false); x.send(); return [x.status, x.responseText.slice(0, 40)];", d["href"])
        for d in (after["dl"] or [])
    ]
    b.js("document.getElementById('go_ok').click(); return 1;")
    time.sleep(2)
    out["after_go_ok"] = b.js("return [location.pathname, (document.querySelector('#other') || {}).textContent || null];")
    out["shot"] = b.shot(f"feat_{mode}")
finally:
    b.quit()
print(json.dumps(out, indent=1))
with open(f"{S}/results_feat.jsonl", "a") as f:
    f.write(json.dumps(out) + "\n")
